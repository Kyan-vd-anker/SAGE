import importlib.util
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from . import config, db

# Plugins that ship with Sage run in-process. Anything else (for example a plugin Sage generated) runs in its own process.
SHIPPED = frozenset({'calculator', 'export_plugin', 'fluid_properties', 'launch_app', 'password_generation',
                     'pdf_reader', 'plot_maker', 'web_search', 'workspace_files', 'workspace_write'})
_RUNNER = ("import importlib.util,json,sys\n"
           "try:\n"
           " s=importlib.util.spec_from_file_location('plugin',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)\n"
           " a,c=json.load(sys.stdin);out={'ok':json.loads(json.dumps(getattr(m,sys.argv[2])(a,c),default=str))}\n"
           "except BaseException as e:\n"
           " out={'error':str(e),'type':type(e).__name__}\n"
           "sys.stdout.write('\\x00RESULT'+json.dumps(out))\n")
_ENV_KEEP = ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'LANG', 'LC_ALL')


def _run_isolated(module_path, function, arguments, timeout=30):
    """Run a plugin in a separate Python process: no Sage secrets in its environment, workspace as its folder, hard time limit.
    shortcut: this is process isolation, not a sandbox; it can still read files the Sage user can. Use a container for hostile code."""
    workspace = Path(config.WORKSPACE); workspace.mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items() if key in _ENV_KEEP}
    try:
        done = subprocess.run([sys.executable, '-E', '-c', _RUNNER, str(module_path), function],
                              input=json.dumps([arguments, {'workspace': str(workspace)}]), capture_output=True, text=True,
                              timeout=timeout, cwd=str(workspace), env=env, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f'Plugin exceeded its {timeout}-second limit') from None
    marker = done.stdout.rfind('\x00RESULT')
    if marker < 0:
        raise RuntimeError('Plugin crashed: ' + (done.stderr or 'no output').strip()[-300:])
    out = json.loads(done.stdout[marker + 7:])
    if 'error' in out:
        raise {'ValueError': ValueError, 'PermissionError': PermissionError}.get(out['type'], RuntimeError)(out['error'])
    return out['ok']


_ISSUED = {}   # one-time approval tokens: token -> (name+arguments, expiry)


def call_from_request(body):
    """The web API entry. approved=true only counts when it carries the one-time token the earlier pending_approval preview handed out
    for these exact arguments, so one blind request can no longer approve and run a plugin."""
    name, arguments = body.get('name', ''), body.get('arguments', {})
    key = str(name) + json.dumps(arguments, sort_keys=True, default=str)
    now = time.time()
    for token in [t for t, (_, expiry) in _ISSUED.items() if expiry < now]: _ISSUED.pop(token, None)
    approved = False
    if body.get('approved') is True:
        entry = _ISSUED.pop(str(body.get('approval_token', '')), None)
        if not entry or entry[0] != key:
            raise PermissionError('That approval has expired or does not match. Run the plugin again and approve the new preview.')
        approved = True
    result = call(name, arguments, approved=approved, dry_run=body.get('dry_run') is True)
    if isinstance(result, dict) and result.get('status') == 'pending_approval':
        token = secrets.token_urlsafe(16); _ISSUED[token] = (key, now + 300); result['approval_token'] = token
    return result

def discover():
    found = []
    if not config.PLUGIN_DIR.exists(): return found
    for manifest in config.PLUGIN_DIR.glob('*.json'):
        try:
            meta = json.loads(manifest.read_text(encoding='utf-8'))
            meta['_manifest'] = str(manifest)
            found.append(meta)
        except Exception as exc:
            found.append({"name": manifest.stem, "description": f"Invalid plugin metadata: {exc}", "permission": "blocked"})
    return found

def call(name, arguments, approved=False, dry_run=False):
    meta = next((p for p in discover() if p.get('name') == name), None)
    if not meta: raise ValueError('Unknown plugin')
    permission = meta.get('permission', 'blocked')
    if not isinstance(arguments,dict): raise ValueError('Plugin inputs must be a JSON object')
    schema=meta.get('input_schema') or {}; properties=schema.get('properties',{})
    # Small local models often send numbers/booleans as strings; coerce the obvious cases before validating.
    for key,value in list(arguments.items()):
        kind=properties.get(key,{}).get('type')
        if kind in ('integer','number') and isinstance(value,str):
            try: arguments[key]=int(value) if kind=='integer' else float(value)
            except ValueError: pass
        elif kind=='boolean' and isinstance(value,str) and value.strip().lower() in ('true','false'):
            arguments[key]=value.strip().lower()=='true'
    missing=[key for key in schema.get('required',[]) if key not in arguments]
    if missing: raise ValueError('Missing required plugin input(s): '+', '.join(missing))
    if schema.get('additionalProperties') is False:
        extra=set(arguments)-set(properties)
        if extra: raise ValueError('Unexpected plugin input(s): '+', '.join(sorted(extra)))
    for key,value in arguments.items():
        spec=properties.get(key,{})
        if 'enum' in spec and value not in spec['enum']: raise ValueError(f'Invalid value for {key}')
        expected=spec.get('type')
        valid={'string':lambda v:isinstance(v,str),'integer':lambda v:isinstance(v,int) and not isinstance(v,bool),'number':lambda v:isinstance(v,(int,float)) and not isinstance(v,bool),'boolean':lambda v:isinstance(v,bool),'object':lambda v:isinstance(v,dict),'array':lambda v:isinstance(v,list)}
        if expected in valid and not valid[expected](value): raise ValueError(f'Plugin input {key} must be {expected}')
    if permission == 'blocked':
        db.log_action(name, arguments, 'blocked', 'Plugin is disabled')
        raise PermissionError('This plugin is blocked')
    if permission == 'confirm' and not approved:
        db.log_action(name, arguments, 'pending_approval', 'Awaiting explicit approval')
        return {"status": "pending_approval", "preview": {"plugin": name, "arguments": arguments}}
    if dry_run:
        db.log_action(name, arguments, 'dry_run', 'No action executed')
        return {"status": "dry_run", "preview": {"plugin": name, "arguments": arguments}}
    module_path = Path(meta['_manifest']).parent / meta['entrypoint'].split(':')[0]
    if module_path.suffix != '.py': module_path = module_path.with_suffix('.py')
    try:
        if name in SHIPPED:
            spec = importlib.util.spec_from_file_location('sage_user_plugin_' + name, module_path)
            if not spec or not spec.loader: raise ValueError('Plugin entrypoint cannot be loaded')
            module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
            func = getattr(module, meta['entrypoint'].split(':')[1])
            result = func(arguments, {"workspace": str(config.WORKSPACE)})
        else:
            result = _run_isolated(module_path, meta['entrypoint'].split(':')[1], arguments)
    except Exception as exc:
        db.log_action(name, arguments, 'failed', str(exc))
        raise
    db.log_action(name, arguments, 'completed', '[output hidden: sensitive]' if meta.get('sensitive_output') else result)
    return {"status": "completed", "result": result}
