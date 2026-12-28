import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "codex"))
from kokoro_speech import visible_text


class CodexSpeechTests(unittest.TestCase):
    def test_visible_labels_and_literal_operators(self):
        text = '**[Shared rules](/home/user/server.py:235)** · [Speech engine call](/home/user/worker.py:28)'
        self.assertEqual(visible_text(text), 'Shared rules, Speech engine call')
        self.assertEqual(visible_text('A · B and `x · y`'), 'A · B and x · y')
        self.assertEqual(visible_text('Use `**` with `server.py`.'), 'Use ** with server.py.')

    def test_skip_commands_and_code_blocks(self):
        text = '## Check\n- Ready.\n- Done.\n```sh\ngit status\n```\n\n$ ls\nNext.'
        self.assertEqual(visible_text(text), 'Check\nReady.\nDone.\nNext.')

    def test_keep_emotion_cues(self):
        text = '[Joy & Excitement]\nWe laughed.'
        self.assertEqual(visible_text(text), text)
