"""The only door to the engineering vault.

Sage can read and index vault notes. Its dedicated writer can create notes, append to them, or update a named section. It has no delete,
rename, or move operation. General file and shell tools remain unable to change the configured vault.
This module enforces that in code, below the AI:

  * All vault paths are contained in the root. Approved note writes accept visible Markdown/text files; the project archiver can add a limited set of Sage workspace source files and assets. Protected Obsidian/system folders and
    symlink paths are refused. Mutation methods are bounded note create/append/section updates plus exclusive project-artifact copies. There is
    deliberately no delete, rename or move method.
  * Every path is resolved with realpath and must stay inside the vault root, so parent traversal and symlinks cannot escape it. Symlinks that point
    outside the vault are skipped when listing.
  * `protects(path)` and `command_touches_vault(text)` let the file and shell tools refuse to change anything in the vault, even when the
    user's own account could (see system_control.py).
  * `os_writable()` reports whether the operating system would let Sage's own user write to the connected vault. The dashboard warns
    when it is False because project syncing and approved note updates need write permission. This is checked with os.access, which
    never creates or touches a file.
"""
import os

from . import config, db

NOTE_SUFFIXES = frozenset({'.md', '.markdown', '.txt'})
PDF_SUFFIX = '.pdf'
MAX_NOTE_BYTES = 1_000_000
MAX_PDF_BYTES = 25_000_000
MAX_WRITE_BYTES = 1_000_000
WRITE_PROTECTED_NAMES = frozenset({'.obsidian', '.trash', '.git', 'node_modules'})
ARCHIVE_SUFFIXES = frozenset({'.md', '.markdown', '.txt', '.py', '.js', '.html', '.css', '.json', '.csv', '.tsv', '.scad', '.svg', '.xml', '.yaml', '.yml', '.toml', '.ini', '.docx', '.pdf', '.png', '.jpg', '.jpeg', '.webp', '.stl', '.step', '.stp', '.dxf', '.kicad_pcb', '.kicad_sch'})
SETTING_KEY = 'kb_vault_path'


class VaultError(Exception):
    """The vault is missing, unreadable or the path is not acceptable."""


class ReadOnlyVaultError(PermissionError):
    """A write tried to leave the vault or target a protected path or operation."""


def _real(path):
    return os.path.normcase(os.path.realpath(os.path.abspath(os.path.expanduser(str(path)))))


def inside(path, folder):
    """True when `path` is `folder` or below it, after resolving symlinks."""
    try:
        a, b = _real(path), _real(folder)
        return os.path.commonpath([a, b]) == b
    except ValueError:
        return False


def configured_root():
    """The vault path chosen in the dashboard, else SAGE_ENGINEERING_VAULT, else ''. Never guessed."""
    try:
        rows = db.rows('SELECT value FROM settings WHERE key=?', (SETTING_KEY,))
    except Exception:
        rows = []
    if rows and rows[0]['value'].strip():
        return rows[0]['value'].strip()
    return config.ENGINEERING_VAULT


def check_location(path):
    """Reject paths that would mix the vault with Sage's own writable folders. Returns the resolved path or raises VaultError."""
    text = str(path or '').strip()
    if not text:
        raise VaultError('Enter the folder of the engineering vault.')
    real = _real(text)
    own = {'Sage data folder': config.DATA, 'Sage output folder (SAGE_VAULT)': config.VAULT, 'Sage workspace': config.WORKSPACE,
           'Sage program folder': config.ROOT}
    for label, folder in own.items():
        if inside(real, folder) or inside(folder, real):
            raise VaultError(f'The engineering vault must be a separate folder: it cannot be, contain or sit inside the {label}.')
    return real


class Vault:
    """A bounded view of one vault folder with a small, no-delete note writer."""

    def __init__(self, root):
        self.root = _real(root)
        self.display_root = os.path.abspath(os.path.expanduser(str(root)))

    # ---- status
    def exists(self):
        return os.path.isdir(self.root)

    def readable(self):
        return self.exists() and os.access(self.root, os.R_OK | os.X_OK)

    def os_writable(self):
        """Would the operating system let Sage's user write here? (Informational; os.access touches nothing.)"""
        return self.exists() and os.access(self.root, os.W_OK)

    # ---- paths
    def resolve(self, rel):
        """Absolute real path of a vault-relative path; raises ReadOnlyVaultError if it leaves the vault."""
        text = str(rel or '').replace('\\', '/').lstrip('/')
        target = _real(os.path.join(self.root, *[p for p in text.split('/') if p]))
        if not (target == self.root or target.startswith(self.root + os.sep)):
            raise ReadOnlyVaultError('That path is outside the engineering vault.')
        return target

    def relative(self, path):
        return os.path.relpath(_real(path), self.root).replace('\\', '/')

    # ---- reading
    def walk(self):
        """Yield (absolute path, vault-relative path, mtime, size) for each readable note and PDF. Hidden folders (.obsidian, .trash, .git) are skipped."""
        for current, dirs, files in os.walk(self.root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != 'node_modules')
            for name in sorted(files):
                if name.startswith('.'):
                    continue
                suffix = os.path.splitext(name)[1].lower()
                if suffix not in NOTE_SUFFIXES and suffix != PDF_SUFFIX:
                    continue
                path = os.path.join(current, name)
                try:
                    if os.path.islink(path) and not inside(path, self.root):
                        continue
                    info = os.stat(path)
                except OSError:
                    continue
                limit = MAX_PDF_BYTES if suffix == PDF_SUFFIX else MAX_NOTE_BYTES
                if 0 < info.st_size <= limit:
                    yield path, os.path.relpath(path, self.root).replace('\\', '/'), info.st_mtime, info.st_size

    def stat(self, rel):
        return os.stat(self.resolve(rel))

    def read_bytes(self, rel, limit=MAX_NOTE_BYTES):
        with open(self.resolve(rel), 'rb') as handle:           # the only way a vault file is ever opened
            return handle.read(int(limit) + 1)[:int(limit)]

    def read_text(self, rel, limit=MAX_NOTE_BYTES):
        raw = self.read_bytes(rel, limit)
        if b'\x00' in raw[:2000]:
            raise VaultError('That file is not text.')
        return raw.decode('utf-8', errors='replace')

    # ---- bounded note writing. No method in this module removes, renames or moves a vault file.
    def _write_target(self, rel, create_dirs=False):
        text = str(rel or '').replace('\\', '/')
        if not text or text.startswith('/') or ':' in text or '\x00' in text:
            raise ReadOnlyVaultError('Use a vault-relative note path.')
        parts = text.split('/')
        if any(part in ('', '.', '..') or part.startswith('.') or part.lower() in WRITE_PROTECTED_NAMES for part in parts):
            raise ReadOnlyVaultError('Hidden, protected and parent-traversal paths cannot be changed.')
        if os.path.splitext(parts[-1])[1].lower() not in NOTE_SUFFIXES:
            raise ReadOnlyVaultError('Sage can only write Markdown or plain-text notes.')
        if not self.exists():
            raise VaultError('The engineering vault folder is not available.')
        parent = self.root
        for part in parts[:-1]:
            parent = os.path.join(parent, part)
            if os.path.lexists(parent) and os.path.islink(parent):
                raise ReadOnlyVaultError('Sage will not write through a symbolic link.')
            if not os.path.exists(parent):
                if not create_dirs:
                    raise VaultError('That folder does not exist in the engineering vault.')
                os.mkdir(parent)
            if not os.path.isdir(parent) or not inside(parent, self.root):
                raise ReadOnlyVaultError('That path is outside the engineering vault or is not a folder.')
        target = os.path.join(parent, parts[-1])
        if os.path.lexists(target) and os.path.islink(target):
            raise ReadOnlyVaultError('Sage will not write through a symbolic link.')
        if os.path.exists(target) and not os.path.isfile(target):
            raise VaultError('That path is not a regular note file.')
        if not inside(target, self.root):
            raise ReadOnlyVaultError('That path is outside the engineering vault.')
        return target

    @staticmethod
    def _text_bytes(text):
        raw = str(text or '').encode('utf-8')
        if len(raw) > MAX_WRITE_BYTES:
            raise VaultError(f'Note content is too large (maximum {MAX_WRITE_BYTES} bytes).')
        return raw

    def create_text(self, rel, text):
        """Create one new note; fails rather than overwriting an existing file."""
        target = self._write_target(rel, create_dirs=True)
        raw = self._text_bytes(text)
        with open(target, 'xb') as handle:
            handle.write(raw)
        return {'path': self.relative(target), 'created': True, 'updated': False}

    def archive_file(self, rel, content, max_bytes=25_000_000):
        """Add a project artifact without overwriting or deleting an existing vault file."""
        text = str(rel or '').replace('\\', '/')
        parts = text.split('/')
        if not text or text.startswith('/') or ':' in text or '\x00' in text or any(
                part in ('', '.', '..') or part.startswith('.') or part.lower() in WRITE_PROTECTED_NAMES for part in parts):
            raise ReadOnlyVaultError('Use a visible, vault-relative project artifact path.')
        if os.path.splitext(parts[-1])[1].lower() not in ARCHIVE_SUFFIXES:
            raise ReadOnlyVaultError('That project artifact type is not allowed in the vault.')
        if not self.exists() or not self.os_writable():
            raise VaultError('The engineering vault is not writable by Sage.')
        raw = content.encode('utf-8') if isinstance(content, str) else bytes(content)
        if len(raw) > int(max_bytes):
            raise VaultError('That project artifact exceeds the archive size limit.')
        target = self._write_target_archive(text, create_dirs=True)
        original = target
        version = 2
        while os.path.lexists(target):
            if os.path.islink(target) or not os.path.isfile(target):
                raise ReadOnlyVaultError('Sage will not replace a non-file or symbolic link.')
            try:
                with open(target, 'rb') as handle:
                    if handle.read(int(max_bytes) + 1) == raw:
                        return {'path': self.relative(target), 'created': False, 'unchanged': True}
            except OSError:
                pass
            stem, suffix = os.path.splitext(original)
            target = f'{stem} ({version}){suffix}'
            version += 1
        with open(target, 'xb') as handle:
            handle.write(raw)
        return {'path': self.relative(target), 'created': True, 'unchanged': False}

    def _write_target_archive(self, rel, create_dirs=False):
        """Resolve an archive target with the same containment and symlink protections as note writes."""
        text = str(rel or '').replace('\\', '/')
        if not text or text.startswith('/') or ':' in text or '\x00' in text:
            raise ReadOnlyVaultError('Use a vault-relative project artifact path.')
        parts = text.split('/')
        if any(part in ('', '.', '..') or part.startswith('.') or part.lower() in WRITE_PROTECTED_NAMES for part in parts):
            raise ReadOnlyVaultError('Hidden, protected and parent-traversal paths cannot be changed.')
        parent = self.root
        for part in parts[:-1]:
            parent = os.path.join(parent, part)
            if os.path.lexists(parent) and os.path.islink(parent):
                raise ReadOnlyVaultError('Sage will not write through a symbolic link.')
            if not os.path.exists(parent):
                if not create_dirs:
                    raise VaultError('That folder does not exist in the engineering vault.')
                os.mkdir(parent)
            if not os.path.isdir(parent) or not inside(parent, self.root):
                raise ReadOnlyVaultError('That path is outside the engineering vault or is not a folder.')
        target = os.path.join(parent, parts[-1])
        if os.path.lexists(target) and os.path.islink(target):
            raise ReadOnlyVaultError('Sage will not write through a symbolic link.')
        if not inside(target, self.root):
            raise ReadOnlyVaultError('That path is outside the engineering vault.')
        return target

    def append_text(self, rel, text):
        """Append to an existing note without replacing any existing content."""
        target = self._write_target(rel)
        raw = self._text_bytes(text)
        if not os.path.isfile(target):
            raise VaultError('That note does not exist; use the create action first.')
        if os.path.getsize(target) + len(raw) > MAX_WRITE_BYTES:
            raise VaultError(f'The note would exceed {MAX_WRITE_BYTES} bytes.')
        with open(target, 'ab') as handle:
            handle.write(raw)
        return {'path': self.relative(target), 'created': False, 'updated': True}

    def _replace_note(self, target, text):
        raw = self._text_bytes(text)
        if os.path.exists(target) and os.path.getsize(target) > MAX_WRITE_BYTES:
            raise VaultError(f'That note is larger than the {MAX_WRITE_BYTES}-byte edit limit.')
        if not os.path.isfile(target):
            raise VaultError('That note does not exist.')
        with open(target, 'r+b') as handle:
            handle.seek(0)
            handle.write(raw)
            handle.truncate()

    def update_section(self, rel, heading, content):
        """Replace the body of one uniquely named Markdown heading, preserving all other note text."""
        target = self._write_target(rel)
        if not os.path.isfile(target):
            raise VaultError('That note does not exist.')
        if os.path.getsize(target) > MAX_WRITE_BYTES:
            raise VaultError(f'That note is larger than the {MAX_WRITE_BYTES}-byte edit limit.')
        text = self.read_text(rel, MAX_WRITE_BYTES)
        title = ' '.join(str(heading or '').split())
        if not title or len(title) > 160:
            raise VaultError('Give the exact heading to update.')
        import re
        found = list(re.finditer(r'(?m)^(#{1,6})[ \t]+' + re.escape(title) + r'[ \t]*#*[ \t]*\r?$', text))
        if len(found) != 1:
            raise VaultError('The heading must match exactly one section in that note.')
        match = found[0]
        level = len(match.group(1))
        next_heading = re.search(r'(?m)^#{1,' + str(level) + r'}[ \t]+', text[match.end():])
        body_start = match.end()
        body_end = body_start + next_heading.start() if next_heading else len(text)
        newline = '\r\n' if '\r\n' in text else '\n'
        body = str(content or '').strip().replace('\r\n', '\n').replace('\n', newline)
        updated = text[:body_start] + newline + newline + body + newline + newline + text[body_end:].lstrip('\r\n')
        if len(updated.encode('utf-8')) > MAX_WRITE_BYTES:
            raise VaultError(f'The note would exceed {MAX_WRITE_BYTES} bytes.')
        self._replace_note(target, updated)
        return {'path': self.relative(target), 'created': False, 'updated': True, 'section': title}

    def upsert_managed_section(self, rel, key, content):
        """Create/update a marked section while preserving all user text outside the markers."""
        import re
        key = str(key or '')
        if not re.fullmatch(r'[A-Z0-9_-]{1,48}', key):
            raise VaultError('Invalid managed section key.')
        target = self._write_target(rel, create_dirs=True)
        start = f'<!-- SAGE:MANAGED:{key}:START -->'
        end = f'<!-- SAGE:MANAGED:{key}:END -->'
        if not os.path.exists(target):
            section = start + '\n' + str(content or '').strip() + '\n' + end
            return self.create_text(rel, section + '\n')
        if os.path.getsize(target) > MAX_WRITE_BYTES:
            raise VaultError(f'That note is larger than the {MAX_WRITE_BYTES}-byte edit limit.')
        text = self.read_text(rel, MAX_WRITE_BYTES)
        newline = '\r\n' if '\r\n' in text else '\n'
        section = start + newline + str(content or '').strip().replace('\r\n', '\n').replace('\n', newline) + newline + end
        starts, ends = text.count(start), text.count(end)
        if starts != ends or starts > 1:
            raise VaultError('The Sage-managed section markers are damaged or duplicated; no change was made.')
        if starts == 1:
            a, b = text.index(start), text.index(end) + len(end)
            updated = text[:a] + section + text[b:]
        else:
            updated = text.rstrip() + newline + newline + section + newline
        if updated == text:
            return {'path': self.relative(target), 'created': False, 'updated': False, 'unchanged': True, 'managed_section': key}
        if len(updated.encode('utf-8')) > MAX_WRITE_BYTES:
            raise VaultError(f'The note would exceed {MAX_WRITE_BYTES} bytes.')
        self._replace_note(target, updated)
        return {'path': self.relative(target), 'created': False, 'updated': True, 'managed_section': key}


def current():
    """The configured vault as a Vault, or None when no path is set."""
    root = configured_root()
    return Vault(root) if root else None


# ---- guards used by the tools that can change files on this machine

def protects(path):
    """True when `path` is inside the engineering vault (so file tools must refuse to change it)."""
    root = configured_root()
    return bool(root) and inside(path, root)


def command_touches_vault(text):
    """True when a shell command mentions the vault folder by path. Used to refuse commands that could change it; best effort, because
    the dedicated vault writer is the only application path allowed to change it."""
    root = configured_root()
    if not root:
        return False
    variants = {os.path.abspath(os.path.expanduser(root)).replace('\\', '/'), _real(root).replace('\\', '/')}
    flat = str(text or '').replace('\\', '/')
    return any(v and v in flat for v in variants)
