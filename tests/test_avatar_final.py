import importlib.util
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'reader'))
sys.path.insert(0, str(ROOT / 'avatar'))
spec = importlib.util.spec_from_file_location('angel_final', ROOT / 'avatar/avatar.py')
angel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(angel)
expression_spec = importlib.util.spec_from_file_location('project_expression', ROOT / 'reader/expression.py')
expression = importlib.util.module_from_spec(expression_spec)
expression_spec.loader.exec_module(expression)


class AngelFinalTests(unittest.TestCase):
    def test_all_loops_are_complete(self):
        for emotion in set(angel.MOOD_MAP.values()):
            files = sorted((angel.FRAMES / emotion).glob('*.png'))
            self.assertEqual([f.name for f in files], [f'{i:03d}.png' for i in range(44)], emotion)

    def test_reference_timing_and_loop(self):
        self.assertEqual(angel.frame_index(0), 0)
        self.assertEqual(angel.frame_index(9 - 1e-6), 43)
        self.assertEqual(angel.frame_index(9), 0)
        self.assertEqual(angel.frame_index(9 + 9 / 44 + 1e-6), 1)

    def test_new_emotions_and_legacy_moods_have_loops(self):
        for mood in ('neutral', 'happy', 'excited', 'sad', 'angry', 'fearful',
                     'surprised', 'confused', 'thinking', 'concerned', 'talking', 'sleepy'):
            self.assertIn(mood, angel.MOOD_MAP)
            self.assertEqual(expression.section_mood(f'[{mood.title()}]'), mood)
        for mood in ('curious', 'tender', 'playful', 'longing'):
            self.assertIn(mood, angel.MOOD_MAP)
        self.assertEqual(expression.expression_for('She felt terrified.'), 'fearful')
        self.assertEqual(expression.expression_for('I am confused.'), 'confused')
        self.assertEqual(expression.expression_for('I am excited.'), 'excited')

    def test_ordinary_speech_does_not_trigger_a_smile(self):
        for text in ('Thanks, that looks great.', 'The update was successful.',
                     'I found an error in the file.', 'Welcome to the project.'):
            self.assertEqual(expression.expression_for(text), 'neutral', text)
        self.assertEqual(expression.expression_for('I am happy!'), 'happy')
        self.assertEqual(angel.MOOD_MAP[expression.expression_for('Move it gently.')], 'Neutral')
        self.assertEqual(expression.expression_with_context('The files are saved.', 'happy', 0), ('neutral', 0))

    def test_frames_retain_transparency_and_native_size(self):
        surface = angel.load_frame('Concerned', 0)
        self.assertEqual((surface.get_width(), surface.get_height()), (720, 720))
        self.assertEqual(surface.get_format(), angel.cairo.FORMAT_ARGB32)
        self.assertEqual(angel.PORTRAIT_SIZE, 360)

    def test_dark_background_fades_to_transparent_edges(self):
        blank = angel.cairo.ImageSurface(angel.cairo.FORMAT_ARGB32, 720, 720)
        output = angel.cairo.ImageSurface(angel.cairo.FORMAT_ARGB32, angel.WIDTH, angel.HEIGHT)
        settings = dict(angel.visual_settings.DEFAULTS, dim_strength=.6)
        with patch.object(angel, 'load_frame', return_value=blank), patch.object(
                angel.visual_settings, 'load', return_value=settings):
            angel.draw(angel.cairo.Context(output), 0, opacity=1)
        output.flush()
        data = output.get_data()
        alpha = lambda x, y: data[y * output.get_stride() + x * 4 + 3]
        self.assertGreater(alpha(252, 224), 145)
        self.assertEqual(alpha(0, 0), 0)
        self.assertLess(alpha(252, 10), alpha(252, 100))
        self.assertLess(alpha(10, 224), alpha(252, 224))


if __name__ == '__main__':
    unittest.main()
