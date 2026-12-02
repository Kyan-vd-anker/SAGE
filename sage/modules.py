"""Modules: self-contained features that plug into Sage through one hook, so the core does not have to know about them.

A module is a folder with a `module.json` manifest and a Python file (default `module.py`) that defines `register(api)`:

    {"name": "octoprint", "description": "...", "version": "1.0.0", "entrypoint": "module.py"}

    def register(api):
        api.tool(name, description, json_schema, handler, keywords=(...), permission='safe')   # an agent tool; handler(args) -> result
        api.route('GET', '/api/thing', lambda q: {...})                                            # GET handler(q), q(key, default='') -> value
        api.route('POST', '/api/thing', lambda body: {...})                                        # POST handler(body: dict)
        api.schedule_action('thing_sync', handler, 'what it does')                                # appears in the schedules list; handler(payload)
        api.brief_section(lambda now: ['Thing: all quiet'])                                       # lines added to the daily brief
        api.guard('tool_name', lambda request_text, args: 'refusal text' or None)                 # extra check before a tool runs

Where modules live (both are scanned, built-in first, and a name can only be used once):
    sage/addons/<name>/            ships with Sage and is updated with it. Setting SAGE_PLUGINS never hides these.
    <SAGE_PLUGINS>/modules/<name>/ yours (default plugins/modules/). The *.json tool plugins in plugins/ are a different, simpler kind.

SAGE_DISABLE_MODULES=octoprint,other switches modules off by name: they are listed but never imported.
A module that fails to import or register is recorded with its error and skipped; it can never stop Sage starting.
Only run modules you trust: they are ordinary Python with Sage's permissions.
"""
import importlib.util
import json
import re
import sys
import threading
from pathlib import Path

from . import config

BUILTIN_DIR = Path(__file__).resolve().parent / 'addons'
_NAME = re.compile(r'^[a-z][a-z0-9_]{0,39}$')
_METHODS = ('GET', 'POST')
_lock = threading.RLock()
_modules = {}          # name -> Module, in discovery order
_state = {'loaded': False}


class Module:
    def __init__(self, meta, folder):
        self.name = str(meta.get('name', ''))
        self.description = str(meta.get('description', ''))
        self.version = str(meta.get('version', ''))
        self.folder = Path(folder)
        self.builtin = self.folder.parent == BUILTIN_DIR
        self.enabled = False
        self.error = ''
        self.python = None
        self.tools = {}        # name -> {'description', 'schema', 'handler', 'keywords', 'permission'}
        self.routes = {}       # (METHOD, path) -> handler
        self.actions = {}      # name -> (handler, description)
        self.brief = []        # callables(now) -> list[str]
        self.offer_rules = []  # callables(now) -> list[candidate dict], see offers.py
        self.guards = {}       # tool name -> callable(request_text, args) -> str | None

    def summary(self):
        return {'name': self.name, 'description': self.description, 'version': self.version, 'builtin': self.builtin,
                'enabled': self.enabled, 'error': self.error or None, 'tools': sorted(self.tools),
                'routes': sorted(f'{m} {p}' for m, p in self.routes), 'actions': sorted(self.actions), 'brief': bool(self.brief)}


class API:
    """What register(api) receives. Registration only records things; they go live once register() returns without an error."""

    def __init__(self, module):
        self._m = module

    def tool(self, name, description, schema, handler, keywords=(), permission='safe'):
        if not _NAME.match(str(name)):
            raise ValueError(f'Bad tool name {name!r}')
        if permission not in ('safe', 'confirm'):
            raise ValueError("A module tool is 'safe' or 'confirm'")
        if not callable(handler):
            raise ValueError('Tool handler must be callable')
        self._m.tools[name] = {'description': str(description), 'schema': schema, 'handler': handler,
                               'keywords': tuple(str(k).lower() for k in keywords), 'permission': permission}

    def route(self, method, path, handler):
        method = str(method).upper()
        if method not in _METHODS or not str(path).startswith('/api/') or not callable(handler):
            raise ValueError('route(method GET/POST, path starting /api/, handler)')
        self._m.routes[(method, str(path))] = handler

    def schedule_action(self, name, handler, description=''):
        if not _NAME.match(str(name)) or not callable(handler):
            raise ValueError('schedule_action(name, handler, description)')
        self._m.actions[name] = (handler, str(description))

    def brief_section(self, fn):
        if not callable(fn):
            raise ValueError('brief_section needs a callable')
        self._m.brief.append(fn)

    def offer_rule(self, fn):
        if not callable(fn):
            raise ValueError('offer_rule needs a callable')
        self._m.offer_rules.append(fn)

    def guard(self, tool_name, fn):
        if not callable(fn):
            raise ValueError('guard needs a callable')
        self._m.guards[str(tool_name)] = fn


def disabled_names():
    return {str(n).strip().lower() for n in config.DISABLED_MODULES}


def roots():
    found = [BUILTIN_DIR]
    user = Path(config.PLUGIN_DIR) / 'modules'
    try:
        if user.resolve() != BUILTIN_DIR.resolve():
            found.append(user)
    except OSError:
        pass
    return found


def _import(module, entry):
    spec = importlib.util.spec_from_file_location(f'sage_module_{module.name}', entry)
    if spec is None or spec.loader is None:
        raise ImportError(f'Cannot load {entry}')
    python = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = python
    try:
        spec.loader.exec_module(python)
    except BaseException:
        sys.modules.pop(spec.name, None)
        raise
    return python


def _commit_actions(module):
    from . import scheduler
    for name, value in module.actions.items():
        if name in scheduler.ACTIONS and scheduler.ACTIONS[name] is not value:
            raise ValueError(f'Schedule action {name!r} already exists')
    scheduler.ACTIONS.update(module.actions)


def _load_one(folder, seen):
    manifest = folder / 'module.json'
    try:
        meta = json.loads(manifest.read_text(encoding='utf-8-sig'))
        if not isinstance(meta, dict):
            raise ValueError('module.json must be a JSON object')
    except Exception as exc:
        module = Module({'name': folder.name}, folder)
        module.error = f'Invalid module.json: {exc}'
        return module
    module = Module(meta, folder)
    if not _NAME.match(module.name):
        module.error = 'Module name must be lowercase letters, digits and underscores'
        return module
    if module.name in seen:
        module.error = 'A module with this name was already loaded'
        return module
    if module.name in disabled_names():
        module.error = ''
        return module
    try:
        entry = (folder / str(meta.get('entrypoint') or 'module.py')).resolve()
        if folder.resolve() not in entry.parents:
            raise ValueError('entrypoint must be inside the module folder')
        python = _import(module, entry)
        register = getattr(python, 'register', None)
        if not callable(register):
            raise AttributeError('module has no register(api) function')
        register(API(module))
        _commit_actions(module)
        module.python = python
        module.enabled = True
    except BaseException as exc:
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        module.error = f'{type(exc).__name__}: {exc}'[:300]
        module.tools.clear(), module.routes.clear(), module.actions.clear(), module.brief.clear(), module.guards.clear()
    return module


def load(force=False):
    """Discover and register every module. Safe to call often: it only does the work once."""
    with _lock:
        if _state['loaded'] and not force:
            return
        _modules.clear()
        for root in roots():
            if not root.is_dir():
                continue
            for folder in sorted(p for p in root.iterdir() if p.is_dir() and (p / 'module.json').exists()):
                module = _load_one(folder, _modules)
                _modules.setdefault(module.name or folder.name, module)
        _state['loaded'] = True


def reset():
    """Forget everything (tests, or after editing a module). Schedule actions a module added stay until restart."""
    with _lock:
        for module in _modules.values():
            sys.modules.pop(f'sage_module_{module.name}', None)
        _modules.clear()
        _state['loaded'] = False


def _active():
    load()
    return [m for m in _modules.values() if m.enabled]


def listing():
    load()
    return [m.summary() for m in _modules.values()]


def get(name):
    """The loaded Python module of an enabled module (for code that needs its helpers), or None."""
    load()
    module = _modules.get(name)
    return module.python if module and module.enabled else None


# ------------------------------------------------------------------ tools

def _tool(name):
    for module in _active():
        if name in module.tools:
            return module.tools[name]
    return None


def has_tool(name):
    return _tool(name) is not None


def tool_definitions():
    """[(name, description, schema)] for every enabled module tool."""
    return [(n, t['description'], t['schema']) for m in _active() for n, t in m.tools.items()]


def tool_permission(name):
    tool = _tool(name)
    return tool['permission'] if tool else None


def tool_triggers():
    return {n: t['keywords'] for m in _active() for n, t in m.tools.items() if t['keywords']}


def run_tool(name, args):
    tool = _tool(name)
    if tool is None:
        raise ValueError('Unknown module tool')
    return tool['handler'](args)


def guard(name, request_text, args):
    """A refusal message from a module's guard for this tool, or None when it may go ahead."""
    for module in _active():
        check = module.guards.get(name)
        if check:
            refusal = check(request_text, args)
            if refusal:
                return str(refusal)
    return None


# ------------------------------------------------------------------ routes and brief

def route(method, path, arg):
    """-> (handled, value). `arg` is the query getter for GET and the parsed body for POST."""
    for module in _active():
        handler = module.routes.get((method, path))
        if handler:
            return True, handler(arg)
    return False, None


def brief_lines(now):
    """Lines every enabled module wants in the daily brief. A broken section is skipped, never fatal."""
    lines = []
    for module in _active():
        for section in module.brief:
            try:
                lines.extend(str(x) for x in (section(now) or []) if str(x).strip())
            except Exception:
                continue
    return lines

def offer_candidates(now):
    """Offer candidates from every enabled module's rules. A broken rule is skipped, never fatal."""
    found = []
    for module in _active():
        for rule in module.offer_rules:
            try:
                found.extend(c for c in (rule(now) or []) if isinstance(c, dict))
            except Exception:
                continue
    return found
