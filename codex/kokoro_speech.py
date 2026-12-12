"""Shared, best-effort delivery for Codex speech hooks."""
import fcntl
import hashlib
import http.client
import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home()
CONFIG = HOME / '.config/kokoro-reader'
CACHE = HOME / '.cache/kokoro-reader'


def latest_message(payload, phase):
    """Only use messages from the current turn, even in a resumed session."""
    path = payload.get('transcript_path')
    if not isinstance(path, str) or not path:
        return None
    turn = payload.get('turn_id')
    candidate = None
    with open(path, 'rb') as source:
        source.seek(0, os.SEEK_END)
        source.seek(max(0, source.tell() - 2_000_000))
        lines = source.read().splitlines()
    for raw in reversed(lines):
        try:
            record = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(record, dict) or not isinstance(record.get('payload'), dict):
            continue
        item = record['payload']
        if record.get('type') == 'event_msg':
            if item.get('type') == 'task_started' and turn:
                return candidate if item.get('turn_id') == turn else None
            if item.get('type') == 'task_complete' and (not turn or item.get('turn_id') != turn):
                return None
        if record.get('type') != 'response_item' or item.get('type') != 'message':
            continue
        if item.get('role') == 'user':
            if not turn:
                return candidate
            continue
        if item.get('role') != 'assistant' or item.get('phase') != phase or candidate:
            continue
        content = item.get('content')
        if not isinstance(content, list):
            continue
        text = '\n'.join(part['text'] for part in content if isinstance(part, dict)
                         and part.get('type') == 'output_text' and isinstance(part.get('text'), str))
        if text.strip():
            candidate = text
    return None


def visible_text(message):
    """Read prose and inline references, skipping code blocks and shell commands."""
    from markdown_it import MarkdownIt

    parser = MarkdownIt('commonmark').enable(['table', 'strikethrough'])
    lines = []
    for block in parser.parse(message):
        if block.type != 'inline':
            continue
        parts = []
        tokens = [token for token in block.children
                  if token.type in ('link_open', 'link_close', 'softbreak', 'hardbreak')
                  or token.content]
        for index, token in enumerate(tokens):
            if (token.type == 'text' and token.content.strip() == '·'
                    and index and index + 1 < len(tokens)
                    and tokens[index - 1].type == 'link_close'
                    and tokens[index + 1].type == 'link_open'):
                parts.append(', ')
                continue
            if token.type in ('text', 'code_inline', 'image'):
                parts.append(token.content)
            elif token.type in ('softbreak', 'hardbreak'):
                parts.append('\n')
        for line in ''.join(parts).splitlines():
            if not re.match(r'^\s*(?:\$|❯|>>>|git|sudo|systemctl|python3?|npm|curl|cd)\s+\S', line):
                lines.append(line)
    return '\n'.join(lines)


def deliver(text, phase):
    token = (CONFIG / 'token').read_text().strip()
    data = {'text': text[:100000], 'source': 'codex', 'trigger': 'automatic', 'phase': phase}
    connection = http.client.HTTPConnection('127.0.0.1', 18765, timeout=0.75)
    try:
        connection.request('POST', '/read', json.dumps(data), {
            'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f'HTTP {response.status}')
        return not json.loads(response.read()).get('skipped')
    finally:
        connection.close()


def run(payload, phase):
    if payload.get('agent_id') or (CONFIG / 'codex-speech.disabled').exists():
        return
    message = payload.get('last_assistant_message') if phase == 'final_answer' else None
    if not isinstance(message, str) or not message.strip():
        message = latest_message(payload, phase)
    if not message or not message.strip():
        return
    message = visible_text(message)
    if not message.strip():
        return

    # Store only digests. A busy progress hook must never delay another tool.
    session = payload.get('session_id')
    turn = payload.get('turn_id')
    if phase == 'final_answer' and not turn:
        deliver(message, phase)
        return
    key = f'{session}:{turn}:{phase}'
    digest = hashlib.sha256(message.encode()).hexdigest()
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = 'codex-progress' if phase == 'commentary' else 'codex-final'
    path = CACHE / (name + '.json')
    with path.with_suffix('.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        send_once(path, key, digest, message, phase)


def send_once(path, key, digest, text, phase):
    try:
        state = json.loads(path.read_text())
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    if state.get(key) == digest or (CONFIG / 'codex-speech.disabled').exists():
        return
    if not deliver(text, phase):
        return
    state.pop(key, None)
    state[key] = digest
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(dict(list(state.items())[-100:])))
    temp.chmod(0o600)
    temp.replace(path)


def main(phase):
    try:
        run(json.load(sys.stdin), phase)
    except Exception as error:
        # Keep the latest failure type locally, without saving text or credentials.
        try:
            CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
            (CACHE / 'codex-hook-error').write_text(f'{phase}: {type(error).__name__}\n')
        except OSError:
            pass
    print('{}')
