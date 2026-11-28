"""The only door to the engineering vault, and it opens one way.

Sage may read, list and search the engineering vault. It may never create, edit, delete, rename or move anything in it.
This module enforces that in code, below the AI:

  * `Vault` exposes read operations only (walk, stat, read_bytes, read_text, resolve). There is no write, delete, rename, mkdir or
    open-for-writing method to call, and files are opened with mode 'rb' and nothing else. tests/test_kb.py asserts both facts, and that no
    other module in the knowledge-base subsystem opens a vault path for writing.
  * Every path is resolved with realpath and must stay inside the vault root, so '..' and symlinks cannot escape it. Symlinks that point
    outside the vault are skipped when listing.
  * `protects(path)` and `command_touches_vault(text)` let the file and shell tools refuse to change anything in the vault, even when the
    user's own account could (see system_control.py).
  * `os_writable()` reports whether the operating system would let Sage's own user write to the vault. The recommended setup (the vault
    owned by root, see scripts/setup-engineering-vault.sh) makes that False, so the OS refuses writes too. The dashboard shows a warning
    when it is True. It is checked with os.access, which never creates or touches a file.
"""
import os

from . import config, db

NOTE_SUFFIXES = frozenset({'.md', '.markdown', '.txt'})
PDF_SUFFIX = '.pdf'
MAX_NOTE_BYTES = 1_000_000
MAX_PDF_BYTES = 25_000_000
SETTING_KEY = 'kb_vault_path'


class VaultError(Exception):
    """The vault is missing, unreadable or the path is not acceptable."""


class ReadOnlyVaultError(PermissionError):
    """Something tried to reach outside the vault or change it."""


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
    """A read-only view of one vault folder."""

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
    the real barrier is the operating system (vault owned by root)."""
    root = configured_root()
    if not root:
        return False
    variants = {os.path.abspath(os.path.expanduser(root)).replace('\\', '/'), _real(root).replace('\\', '/')}
    flat = str(text or '').replace('\\', '/')
    return any(v and v in flat for v in variants)
