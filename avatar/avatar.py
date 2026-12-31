#!/usr/bin/python3
"""Transparent, click-through Angel companion driven by Kokoro playback."""
import json
import math
import subprocess
import sys
import threading
import time
import urllib.request
from functools import lru_cache
from pathlib import Path

import cairo
from PIL import Image, ImageChops, ImageFilter
import visual_settings

sys.path.insert(0, str(Path.home() / '.local/share/kokoro-reader'))
import codex_control

ROOT = Path(__file__).resolve().parent
FRAMES = ROOT / 'frames-final'
TOKEN = Path.home() / '.config/kokoro-reader/token'
SOURCE_SIZE = 720
PORTRAIT_SIZE = 360
PAD_X, PAD_Y = 72, 44
WIDTH, HEIGHT = 504, 476
FRAME_COUNT = 44
LOOP_SECONDS = 9

# Preserve existing reader moods while mapping them onto the supplied loops.
MOOD_MAP = {
    'neutral': 'Neutral', 'happy': 'Happy', 'excited': 'Excited',
    'sad': 'Sad', 'angry': 'Angry', 'fearful': 'Fearful',
    'surprised': 'Surprised', 'confused': 'Confused', 'thinking': 'Thinking',
    'concerned': 'Concerned', 'talking': 'Talking', 'sleepy': 'Sleepy',
    'curious': 'Thinking', 'tender': 'Neutral', 'playful': 'Excited',
    'longing': 'Neutral',
}
POSES = {mood: name for mood, name in MOOD_MAP.items() if mood != 'neutral'}


def frame_index(seconds):
    """Sample the original 44-frame, nine-second loop without interpolation."""
    return int((seconds % LOOP_SECONDS) * FRAME_COUNT / LOOP_SECONDS) % FRAME_COUNT


@lru_cache(maxsize=16)
def load_frame(emotion, index):
    path = FRAMES / emotion / f'{index:03d}.png'
    return cairo.ImageSurface.create_from_png(str(path))


@lru_cache(maxsize=32)
def load_shadow(emotion, index, softness, width, height):
    """Build a softly expanded shadow from the frame's own alpha silhouette."""
    factor = 4
    portrait = PORTRAIT_SIZE // factor
    with Image.open(FRAMES / emotion / f'{index:03d}.png') as image:
        alpha = image.getchannel('A').resize((portrait, portrait), Image.Resampling.BOX)
    # Join the dot grid into a silhouette and ignore the faintest outer glow.
    alpha = alpha.point(lambda v: min(255, max(0, (v - 15) * 6)))
    alpha = alpha.filter(ImageFilter.MaxFilter(7))
    w, h = max(1, round(portrait * width)), max(1, round(portrait * height))
    alpha = alpha.resize((w, h), Image.Resampling.BILINEAR)
    low_width, low_height = WIDTH // factor, HEIGHT // factor
    mask = Image.new('L', (low_width, low_height))
    x = PAD_X // factor + (portrait - w) // 2
    y = PAD_Y // factor + (portrait - h) // 2
    mask.paste(alpha, (x, y))
    mask = mask.filter(ImageFilter.GaussianBlur(3 + 10 * softness))
    # Feather the edge of the padded surface too, avoiding a hard cut-off.
    edge = bytes(min(255, 64 * min(x, y, low_width - 1 - x, low_height - 1 - y))
                 for y in range(low_height) for x in range(low_width))
    mask = ImageChops.multiply(mask, Image.frombytes('L', (low_width, low_height), edge))
    mask = mask.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR)
    return cairo.ImageSurface.create_for_data(bytearray(mask.tobytes()), cairo.FORMAT_A8,
                                              WIDTH, HEIGHT, WIDTH)


def draw(cr, t, opacity=None, pose='neutral', pose_progress=1.0, previous_pose='neutral'):
    """Draw at half size with crisp pixels; blend only between expressions."""
    settings = visual_settings.load()
    if opacity is None:
        opacity = settings['overall_opacity']
    index = frame_index(t)
    current = MOOD_MAP.get(pose, 'Neutral')
    previous = MOOD_MAP.get(previous_pose, 'Neutral')
    mix = min(1.0, max(0.0, pose_progress))
    mix = mix * mix * (3.0 - 2.0 * mix)
    cr.set_operator(cairo.OPERATOR_CLEAR)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)
    cr.push_group()
    # Blend the soft silhouette-shaped shadows as the expression changes.
    if settings['dim_strength']:
        cr.push_group()
        cr.set_operator(cairo.OPERATOR_ADD)
        for emotion, weight in ((previous, 1 - mix), (current, mix)):
            if weight <= 0:
                continue
            mask = load_shadow(emotion, index, settings['dim_softness'],
                               settings['dim_width'], settings['dim_height'])
            cr.set_source_rgba(1, 1, 1, weight)
            cr.mask_surface(mask, 0, 0)
        cr.set_operator(cairo.OPERATOR_OVER)
        shadow = cr.pop_group()
        cr.set_source_rgba(0, 0, 0, settings['dim_strength'])
        cr.mask(shadow)
    # Blend expression frames separately so the veil remains underneath.
    cr.push_group()
    cr.save()
    cr.translate(PAD_X, PAD_Y)
    cr.scale(PORTRAIT_SIZE / SOURCE_SIZE, PORTRAIT_SIZE / SOURCE_SIZE)
    if current == previous or mix >= 1:
        cr.set_source_surface(load_frame(current, index), 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()
    else:
        cr.set_operator(cairo.OPERATOR_ADD)
        cr.set_source_surface(load_frame(previous, index), 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint_with_alpha(1 - mix)
        cr.set_source_surface(load_frame(current, index), 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint_with_alpha(mix)
        cr.set_operator(cairo.OPERATOR_OVER)
    cr.restore()
    cr.pop_group_to_source()
    cr.paint()
    cr.pop_group_to_source()
    cr.paint_with_alpha(min(1.0, max(0.0, opacity)))


def reader_state():
    token = TOKEN.read_text().strip()
    request = urllib.request.Request('http://127.0.0.1:18765/status',
                                     headers={'Authorization': 'Bearer ' + token})
    with urllib.request.urlopen(request, timeout=1) as response:
        return json.load(response)


def pointer_is_near(margin):
    """Find the layer and compare its bounds with Hyprland's cursor position."""
    try:
        def query(*args):
            return json.loads(subprocess.run(['hyprctl', '-j', *args], capture_output=True,
                              text=True, timeout=0.8, check=True).stdout)
        cursor = query('cursorpos')
        for display in query('layers').values():
            for layers in display['levels'].values():
                for layer in layers:
                    if layer.get('namespace') == 'kokoro-avatar':
                        x, y = cursor['x'], cursor['y']
                        return (layer['x'] + PAD_X - margin <= x <= layer['x'] + PAD_X + PORTRAIT_SIZE + margin and
                                layer['y'] + PAD_Y - margin <= y <= layer['y'] + PAD_Y + PORTRAIT_SIZE + margin)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        pass
    return None


def main():
    if '--preview' in sys.argv:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH, HEIGHT)
        draw(cairo.Context(surface), 0)
        surface.write_to_png(str(ROOT / 'preview.png'))
        return
    import gi
    gi.require_version('Gtk', '3.0')
    gi.require_version('GtkLayerShell', '0.1')
    from gi.repository import Gtk, GtkLayerShell, GLib

    window = Gtk.Window()
    window.set_app_paintable(True)
    window.set_decorated(False)
    window.set_default_size(WIDTH, HEIGHT)
    visual = window.get_screen().get_rgba_visual()
    if visual:
        window.set_visual(visual)
    GtkLayerShell.init_for_window(window)
    GtkLayerShell.set_namespace(window, 'kokoro-avatar')
    GtkLayerShell.set_layer(window, GtkLayerShell.Layer.OVERLAY)
    GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.TOP, True)
    GtkLayerShell.set_margin(window, GtkLayerShell.Edge.TOP, 0)
    GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE)

    def make_click_through(widget):
        gdk_window = widget.get_window()
        if gdk_window:
            gdk_window.set_pass_through(True)
            gdk_window.input_shape_combine_region(cairo.Region(), 0, 0)
        return False

    window.connect('realize', make_click_through)
    window.connect('map', lambda widget: GLib.idle_add(make_click_through, widget))
    state = {'mapped': False, 'active': False, 'near': None, 'opacity': 0.0,
             'pose': 'neutral', 'previous': 'neutral', 'mix': 1.0,
             'active_since': 0.0, 'last_frame': time.monotonic()}

    def paint(_window, cr):
        draw(cr, time.monotonic() - state['active_since'], state['opacity'],
             state['pose'], state['mix'], state['previous'])
        return False

    window.connect('draw', paint)
    window.connect('destroy', Gtk.main_quit)

    def update(active, near, mood):
        if active and not state['active']:
            state['active_since'] = time.monotonic()
            state['near'] = None
        state['active'] = active
        mood = mood if active and mood in MOOD_MAP else 'neutral'
        if state['pose'] != mood:
            state['previous'], state['pose'], state['mix'] = state['pose'], mood, 0.0
        if active:
            if near is not None:
                state['near'] = near
            if not state['mapped']:
                state['mapped'] = True
                window.show_all()
        return False

    def frame():
        now = time.monotonic()
        elapsed = min(now - state['last_frame'], 0.15)
        state['last_frame'] = now
        settings = visual_settings.load()
        pending = state['near'] is None and now - state['active_since'] < 1.0
        target = settings['overall_opacity'] if state['active'] and not pending and not state['near'] else 0.0
        state['opacity'] += (target - state['opacity']) * (1 - math.exp(-elapsed / settings['fade_time']))
        state['mix'] = min(1.0, state['mix'] + elapsed / settings['expression_time'])
        if abs(state['opacity'] - target) < .003:
            state['opacity'] = target
        if state['mapped']:
            window.queue_draw()
            if not state['active'] and state['opacity'] == 0:
                window.hide()
                state['mapped'] = False
        return True

    def poll():
        while True:
            try:
                reading = reader_state()
                active = bool(reading.get('active')) and not reading.get('paused') and codex_control.avatar_enabled()
                mood = reading.get('expression', 'neutral')
            except (OSError, ValueError):
                active, mood = False, 'neutral'
            near = pointer_is_near(visual_settings.load()['pointer_margin']) if active else None
            GLib.idle_add(update, active, near, mood)
            time.sleep(.3)

    threading.Thread(target=poll, daemon=True).start()
    GLib.timeout_add(40, frame)
    Gtk.main()


if __name__ == '__main__':
    main()
