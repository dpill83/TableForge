"""Public code fingerprints; never include configuration or campaign data."""
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Versions are counted forward from this commit on main. To start a new major
# line, change these three together.
MAJOR = 2
BASE_MINOR = 26
BASE_COMMIT = 'b8b4ab191e67c1d61bad2c78cf79c9588593e5d0'
FEATURE_MARKER = re.compile(r'^Release:[ \t]*feature[ \t]*$', re.IGNORECASE | re.MULTILINE)


def git(*args):
    # The deployed service runs as a different user from the checkout owner.
    return subprocess.run(
        ['git', '-c', f'safe.directory={ROOT.as_posix()}', '-C', str(ROOT), *args],
        capture_output=True, encoding='utf-8', errors='replace', check=True, timeout=10).stdout


def count_version(head, log):
    """Apply each first-parent step since BASE_COMMIT, oldest first.

    A step is a feature if its commit, or any commit it merged in, is marked.
    Returns None when head does not descend from BASE_COMMIT that way.
    """
    commits = {}
    for record in log.split('\x1e'):
        if record.strip():
            sha, parents, message = record.lstrip('\n').split('\x1f', 2)
            commits[sha] = (parents.split(), message)
    steps = []
    while head != BASE_COMMIT:
        if head not in commits or not commits[head][0]:
            return None
        steps.append(head)
        head = commits[head][0][0]
    minor, patch, counted = BASE_MINOR, 0, set()
    for step in reversed(steps):
        pending, feature = [step], False
        while pending:
            sha = pending.pop()
            if sha in commits and sha not in counted:
                counted.add(sha)
                parents, message = commits[sha]
                feature = feature or bool(FEATURE_MARKER.search(message))
                pending.extend(parents)
        minor, patch = (minor + 1, 0) if feature else (minor, patch + 1)
    return f'{MAJOR}.{minor}.{patch}'


def release_version():
    """The version from Git history, or the major number alone if unknown."""
    unknown = str(MAJOR)
    # Without its own .git, Git could read an unrelated enclosing repository.
    if not (ROOT / '.git').exists():
        return unknown
    try:
        # A shallow clone can hide commits that carry the feature marker.
        if git('rev-parse', '--is-shallow-repository').strip() != 'false':
            return unknown
        head = git('rev-parse', 'HEAD').strip()
        log = git('log', '--format=%H%x1f%P%x1f%B%x1e', f'{BASE_COMMIT}..{head}')
    except (OSError, subprocess.SubprocessError):
        return unknown
    return count_version(head, log) or unknown


def fingerprint(files):
    digest = hashlib.sha256()
    for file in sorted(files):
        digest.update(file.relative_to(ROOT).as_posix().encode('utf-8'))
        digest.update(b'\0')
        # Normalize checkout line endings so Windows and Linux IDs agree.
        digest.update(file.read_bytes().replace(b'\r\n', b'\n'))
        digest.update(b'\0')
    return digest.hexdigest()[:12]


def server_build():
    return fingerprint(list(ROOT.glob('*.py')) + list((ROOT / 'prompts').rglob('*.md')))


def ui_build():
    return fingerprint(file for file in (ROOT / 'web').rglob('*')
                       if file.is_file() and file.suffix in {'.html', '.js', '.css', '.svg'})


# Keep the running process identity stable even after files are replaced.
RUNNING_VERSION = release_version()
RUNNING_SERVER_BUILD = server_build()


def status():
    installed = server_build()
    return {'version': RUNNING_VERSION, 'serverBuild': RUNNING_SERVER_BUILD,
            'installedServerBuild': installed, 'uiBuild': ui_build(),
            'restartRequired': installed != RUNNING_SERVER_BUILD}
