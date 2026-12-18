"""Shared, persistent switches for automatic speech and avatar visibility."""
import fcntl
from pathlib import Path

DIRECTORY = Path.home() / '.config/kokoro-reader'
# Preserve the original filename so an existing preference survives upgrade.
DISABLED = DIRECTORY / 'codex-speech.disabled'
AVATAR_DISABLED = DIRECTORY / 'avatar.disabled'


def enabled():
    return not DISABLED.exists()


def avatar_enabled():
    return not AVATAR_DISABLED.exists()


def toggle(marker=None):
    if marker is None:
        marker = DISABLED
    DIRECTORY.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (DIRECTORY / 'codex-speech.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not marker.exists():
            marker.touch(mode=0o600)
            return False
        marker.unlink(missing_ok=True)
        return True
