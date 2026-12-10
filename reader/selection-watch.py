#!/usr/bin/python3
"""Track selection changes without keeping clipboard text on disk."""
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

DIRECTORY = Path.home() / '.cache/kokoro-reader'
STATE = DIRECTORY / 'selections.json'
LOCK = DIRECTORY / 'selections.lock'


def focus():
    try:
        result = subprocess.run(['hyprctl', 'activewindow', '-j'], capture_output=True,
                                text=True, timeout=1, check=True)
        return json.loads(result.stdout).get('address', '')
    except (OSError, ValueError, subprocess.SubprocessError):
        return ''


def event(kind, generation):
    stamp = time.time_ns()
    window = focus()
    digest = hashlib.sha256()
    while True:
        block = sys.stdin.buffer.read(65536)
        if not block:
            break
        digest.update(block)
    with LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = json.loads(STATE.read_text())
        except (OSError, ValueError):
            return
        if state.get('generation') != generation:
            return
        previous = state[kind]
        # wl-paste immediately reports the existing selection on startup. Treat
        # it as a baseline, not as a newly highlighted selection or copy.
        state[kind] = {'initialized': True, 'timestamp': stamp if previous.get('initialized') else 0,
                       'window': window, 'digest': digest.hexdigest(),
                       'available': os.environ.get('CLIPBOARD_STATE') not in ('nil', 'clear')}
        STATE.write_text(json.dumps(state))


def main():
    DIRECTORY.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(DIRECTORY, 0o700)
    if len(sys.argv) == 4 and sys.argv[1] == 'event':
        event(sys.argv[2], sys.argv[3])
        return
    # Hold a separate lock for the lifetime of the watcher, preventing duplicates.
    with (DIRECTORY / 'watcher.lock').open('a') as watcher_lock:
        try:
            fcntl.flock(watcher_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        generation = str(time.time_ns())
        with LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            STATE.write_text(json.dumps({'generation': generation, 'primary': {}, 'clipboard': {}}))
            os.chmod(STATE, 0o600)
        children = []
        try:
            for kind in ('primary', 'clipboard'):
                args = ['wl-paste', '--type', 'text']
                if kind == 'primary':
                    args.append('--primary')
                args += ['--watch', sys.executable, str(Path(__file__).resolve()), 'event', kind, generation]
                children.append(subprocess.Popen(args))
            while all(child.poll() is None for child in children):
                time.sleep(1)
        finally:
            for child in children:
                if child.poll() is None:
                    child.terminate()
            # With no watcher, fall back to the normal clipboard, not old metadata.
            with LOCK.open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    if json.loads(STATE.read_text()).get('generation') == generation:
                        STATE.unlink()
                except (OSError, ValueError):
                    pass


if __name__ == '__main__':
    main()
