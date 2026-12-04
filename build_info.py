"""Public code fingerprints; never include configuration or campaign data."""
import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Bump by hand for a new release line; the last number comes from Git history.
RELEASE = '2.0'


def release_version():
    """RELEASE plus the checkout's commit count, or RELEASE alone if unknown."""
    # Without its own .git, Git could count an unrelated enclosing repository.
    if not (ROOT / '.git').exists():
        return RELEASE
    try:
        # The deployed service runs as a different user from the checkout owner.
        shallow, count = (subprocess.run(
            ['git', '-c', f'safe.directory={ROOT.as_posix()}', '-C', str(ROOT), *args],
            capture_output=True, text=True, check=True, timeout=10).stdout.strip()
            for args in (('rev-parse', '--is-shallow-repository'),
                         ('rev-list', '--count', 'HEAD')))
    except (OSError, subprocess.SubprocessError):
        return RELEASE
    # A shallow clone has only part of the history, so its count would mislead.
    return f'{RELEASE}.{count}' if shallow == 'false' else RELEASE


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
