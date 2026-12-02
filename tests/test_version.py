"""VERSION is the single source of truth for the release number.

config.VERSION reads it; scripts/publish-release.ps1 is the only thing that writes it (together with the changelog
header and the git tag). These tests catch the three copies drifting apart.
"""
import re
import subprocess
import unittest
from pathlib import Path

from sage import config

ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(r'^\d+\.\d+\.\d+$')


def _changelog_version():
    """The first released header, skipping '## Unreleased'."""
    for line in (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8-sig').splitlines():
        match = re.match(r'^## (\d+\.\d+\.\d+)\b', line)
        if match:
            return match.group(1)
    return None


def _latest_tag():
    try:
        out = subprocess.run(['git', 'tag', '--list', 'v*', '--sort=-v:refname'], cwd=ROOT, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    tags = [t for t in out.stdout.split() if SEMVER.match(t[1:])]
    return tags[0][1:] if tags else None


class VersionTests(unittest.TestCase):
    def test_version_file_is_semver_and_used_by_config(self):
        text = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
        self.assertRegex(text, SEMVER)
        self.assertEqual(config.VERSION, text)

    def test_changelog_head_matches_version(self):
        self.assertEqual(_changelog_version(), config.VERSION,
                         'CHANGELOG.md top release must equal VERSION. Release with scripts/publish-release.ps1; do not edit either by hand.')

    def test_latest_tag_is_not_ahead_of_version(self):
        tag = _latest_tag()
        if tag is None:
            self.skipTest('no git checkout or no release tags (release zip or shallow clone)')
        as_tuple = lambda v: tuple(int(x) for x in v.split('.'))
        if as_tuple(tag) > as_tuple(config.VERSION):
            self.fail(f'tag v{tag} is newer than VERSION {config.VERSION}: VERSION is stale')
        if as_tuple(tag) < as_tuple(config.VERSION):
            # publish-release.ps1 tags in a separate clone and then writes VERSION here, so the tag only arrives on the next fetch
            self.skipTest(f'VERSION {config.VERSION} is ahead of the newest local tag v{tag}: run `git fetch --tags`')

    def test_no_hardcoded_release_number_in_sources(self):
        pattern = re.compile(re.escape(config.VERSION))
        offenders = [str(p.relative_to(ROOT)) for p in (ROOT / 'sage').glob('*.py') if pattern.search(p.read_text(encoding='utf-8', errors='replace'))]
        self.assertEqual(offenders, [], 'read config.VERSION instead of repeating the number')


if __name__ == '__main__':
    unittest.main()
