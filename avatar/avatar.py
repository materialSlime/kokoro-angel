#!/usr/bin/python3
"""A click-through Kokoro companion, shown while the reader is active."""
import json
import math
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import cairo
from PIL import Image, ImageChops, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parent
FRAMES = ROOT / 'frames-v6'
WIDTH, HEIGHT = 740, 430
MAX_OPACITY = 0.95
POINTER_MARGIN = 55
TOKEN = Path.home() / '.config/kokoro-reader/token'
normal = cairo.ImageSurface.create_from_png(str(FRAMES / 'neutral.png'))


def image_geometry(surface):
    scale = min((WIDTH - 56) / surface.get_width(), (HEIGHT - 62) / surface.get_height())
    return ((WIDTH - surface.get_width() * scale) / 2,
            (HEIGHT - surface.get_height() * scale) / 2, scale)


def paint_image(cr, surface, opacity=1):
    cr.save()
    left, top, scale = image_geometry(surface)
    cr.translate(left, top)
    cr.scale(scale, scale)
    cr.set_source_surface(surface)
    # Start the fade near the shoulders and taper across the existing torso.
    fade = cairo.LinearGradient(0, 0, 0, surface.get_height())
    for point, strength in ((0, 1), (0.56, 1), (0.68, 0.86), (0.80, 0.55),
                            (0.90, 0.25), (0.97, 0.07), (1, 0)):
        fade.add_color_stop_rgba(point, 1, 1, 1, strength * opacity)
    cr.mask(fade)
    cr.restore()


def portrait_edge_mask():
    """Keep generated frame edges consistent while allowing hair to move."""
    frame = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH, HEIGHT)
    paint_image(cairo.Context(frame), normal)
    frame.flush()
    image = Image.frombytes('RGBA', (WIDTH, HEIGHT), bytes(frame.get_data()),
                            'raw', 'BGRa', frame.get_stride(), 1)
    return image.getchannel('A').filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(3))


EDGE_MASK = portrait_edge_mask()


def prepared_frame(surface):
    """Render and color-grade a matching portrait as one intact frame."""
    frame = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH, HEIGHT)
    paint_image(cairo.Context(frame), surface)
    frame.flush()
    # Cairo stores premultiplied BGRA; Pillow converts to straight RGBA so
    # contrast and warmth do not alter the original transparency or geometry.
    image = Image.frombytes('RGBA', (WIDTH, HEIGHT), bytes(frame.get_data()),
                            'raw', 'BGRa', frame.get_stride(), 1)
    red, green, blue, alpha = image.split()
    # Some generated variants have an opaque fringe; cap it to a softly
    # expanded master silhouette rather than letting the edge flash.
    alpha = ImageChops.darker(alpha, EDGE_MASK)
    rgb = Image.merge('RGB', (red, green, blue))
    rgb = ImageEnhance.Contrast(rgb).enhance(1.10)
    red, green, blue = rgb.split()
    red = red.point(lambda value: min(255, round(value * 1.025 + 2)))
    blue = blue.point(lambda value: max(0, round(value * 0.975)))
    graded = Image.merge('RGBA', (red, green, blue, alpha))
    pixels = bytearray(graded.tobytes('raw', 'BGRa'))
    return cairo.ImageSurface.create_for_data(pixels, cairo.FORMAT_ARGB32, WIDTH, HEIGHT)


MOODS = ('happy', 'curious', 'concerned', 'tender', 'playful', 'longing')


def load_prepared(name):
    return prepared_frame(cairo.ImageSurface.create_from_png(str(FRAMES / f'{name}.png')))


BASE = prepared_frame(normal)
POSES = {name: [load_prepared(f'{name}-{i}') for i in range(1, 5)] for name in MOODS}
HAIR_POSES = {'neutral': [BASE] + [load_prepared(f'hair{i}') for i in range(1, 4)]}
HAIR_POSES.update({name: [POSES[name][-1]] + [load_prepared(f'{name}-hair{i}')
                                                  for i in range(1, 3)] for name in MOODS})
BLINKS = [load_prepared(f'blink-{i}') for i in range(1, 3)]


def paint_patch(cr, patch, opacity):
    if opacity > 0:
        cr.set_source_surface(patch, 0, 0)
        cr.paint_with_alpha(min(opacity, 1))


def blink_amount(t):
    phase = t % 10.8
    if 5.0 <= phase < 5.46:
        phase -= 5.0
    if phase < 0.16:
        return smoothstep(phase / 0.16)
    if phase < 0.24:
        return 1.0
    if phase < 0.46:
        return 1.0 - smoothstep((phase - 0.24) / 0.22)
    return 0.0


def smoothstep(value):
    value = max(0.0, min(1.0, value))
    return value * value * (3 - 2 * value)


def pointer_near(position, bounds, margin=POINTER_MARGIN):
    x, y = position
    left, top, width, height = bounds
    return (left - margin <= x <= left + width + margin and
            top - margin <= y <= top + height + margin)



def draw(cr, t, opacity=MAX_OPACITY, pose='neutral', pose_progress=0):
    cr.set_operator(cairo.OPERATOR_CLEAR)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)
    cr.push_group()
    # Select one matching image at a time, with no warping or face overlays.
    cr.save()
    portrait = BASE
    if pose in POSES and pose_progress < 1:
        frames = POSES[pose]
        index = min(len(frames), max(0, round(pose_progress * len(frames))))
        if index:
            portrait = frames[index - 1]
    else:
        # Whole generated images, not warped geometry or facial patches.
        # Keep expressions and hair movement together in each image.
        hair = HAIR_POSES[pose if pose in POSES else 'neutral']
        sequence = (0, 1, 2, 1, 0, 3) if len(hair) == 4 else (0, 1, 2, 1)
        portrait = hair[sequence[int(t / 0.32) % len(sequence)]]
    blink = blink_amount(t)
    if pose == 'neutral' and blink >= 1 / (2 * len(BLINKS)):
        index = min(len(BLINKS) - 1, max(0, round(blink * len(BLINKS)) - 1))
        portrait = BLINKS[index]
    paint_patch(cr, portrait, 1)
    left, top, scale = image_geometry(normal)
    image_width = normal.get_width() * scale
    # A tiny animated highlight on the closed lips; no mouth or lip-sync motion.
    shine = 0.25 + 0.45 * (1 + math.sin(t * 1.3)) / 2
    lip_x = left + image_width * 0.484
    lip_y = top + normal.get_height() * scale * 0.60
    glow = cairo.RadialGradient(lip_x, lip_y, 0, lip_x, lip_y, 2.4)
    glow.add_color_stop_rgba(0, 1, 1, 1, shine)
    glow.add_color_stop_rgba(1, 1, 0.8, 1, 0)
    cr.set_source(glow)
    cr.arc(lip_x, lip_y, 2.4, 0, 2 * math.pi)
    cr.fill()
    # Moving scan lines are masked by the portrait's alpha, so they stay
    # inside the hologram instead of drawing a rectangle on the desktop.
    for i in range(7):
        y = top + ((t * 15 + i * 53) % (normal.get_height() * scale))
        cr.save()
        cr.rectangle(left, y, normal.get_width() * scale, 1.3)
        cr.clip()
        cr.set_source_rgba(0.78, 0.92, 1, 0.30)
        cr.mask_surface(portrait, 0, 0)
        cr.restore()
    # Short, flickering horizontal fragments suggest signal noise while
    # staying inside the active portrait and leaving the border pattern fixed.
    tick = int(t * 8)
    cr.save()
    cr.push_group()
    for i in range(42):
        seed = ((tick * 1103515245 + i * 2654435761) ^ (i * 374761393)) & 0xffffffff
        x = left + (seed % max(1, int(image_width)))
        y = top + ((seed >> 10) % max(1, int(normal.get_height() * scale)))
        length = 5 + ((seed >> 20) % 34)
        cr.set_source_rgba(0.72, 0.91, 1, 0.18 + ((seed >> 27) % 4) * 0.045)
        cr.rectangle(x, y, length, 0.8 + ((seed >> 25) % 2) * 0.5)
        cr.fill()
    for i in range(3):
        seed = ((tick + i * 17) * 2246822519) & 0xffffffff
        x = left + (seed % max(1, int(image_width)))
        y = top + ((seed >> 10) % max(1, int(normal.get_height() * scale)))
        cr.set_source_rgba(0.82, 0.94, 1, 0.3)
        cr.rectangle(x, y, 45 + ((seed >> 21) % 100), 1.8)
        cr.fill()
    cr.pop_group_to_source()
    cr.mask_surface(portrait, 0, 0)
    cr.restore()
    cr.restore()
    cr.pop_group_to_source()
    cr.paint_with_alpha(max(0.0, min(1.0, opacity)))


def reader_state():
    token = TOKEN.read_text().strip()
    request = urllib.request.Request('http://127.0.0.1:18765/status',
                                     headers={'Authorization': 'Bearer ' + token})
    with urllib.request.urlopen(request, timeout=1) as response:
        return json.load(response)


def pointer_is_near():
    """Find our mapped layer and compare it with Hyprland's global cursor position."""
    try:
        def query(*args):
            result = subprocess.run(['hyprctl', '-j', *args], capture_output=True,
                                    text=True, timeout=0.8, check=True)
            return json.loads(result.stdout)
        cursor = query('cursorpos')
        displays = query('layers')
        for display in displays.values():
            for layers in display['levels'].values():
                for layer in layers:
                    if layer.get('namespace') == 'kokoro-avatar':
                        bounds = tuple(layer[k] for k in ('x', 'y', 'w', 'h'))
                        return pointer_near((cursor['x'], cursor['y']), bounds)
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
    # With neither horizontal edge anchored, layer-shell centers the surface.
    GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.TOP, True)
    GtkLayerShell.set_margin(window, GtkLayerShell.Edge.TOP, 44)
    GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE)
    window.connect('realize', lambda w: w.get_window().input_shape_combine_region(cairo.Region(), 0, 0))
    state = {'mapped': False, 'active': False, 'near': None, 'opacity': 0.0,
             'mood': 'neutral', 'pose': 'neutral', 'pose_progress': 0.0,
             'active_since': 0.0, 'last_frame': time.monotonic()}
    window.connect('draw', lambda w, cr: (draw(cr, time.monotonic(), state['opacity'], state['pose'], state['pose_progress']), False)[1])
    window.connect('destroy', Gtk.main_quit)

    def update(active, near, mood):
        if active and not state['active']:
            state['active_since'] = time.monotonic()
            state['near'] = None
        state['active'] = active
        state['mood'] = mood if active and mood in POSES else 'neutral'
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
        # Wait briefly for layer geometry before fading in to avoid a flash
        # when the pointer is already over the avatar as it appears.
        pending = state['near'] is None and now - state['active_since'] < 1.0
        target = MAX_OPACITY if state['active'] and not pending and not state['near'] else 0.0
        state['opacity'] += (target - state['opacity']) * (1 - math.exp(-elapsed / 0.32))
        if state['pose'] != state['mood']:
            state['pose_progress'] = max(0.0, state['pose_progress'] - elapsed / 0.55)
            if state['pose_progress'] == 0:
                state['pose'] = state['mood']
        elif state['pose'] != 'neutral':
            state['pose_progress'] = min(1.0, state['pose_progress'] + elapsed / 0.55)
        if abs(state['opacity'] - target) < 0.003:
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
                active = bool(reading.get('active'))
                mood = reading.get('expression', 'neutral')
            except (OSError, ValueError):
                active = False
                mood = 'neutral'
            near = pointer_is_near() if active else None
            GLib.idle_add(update, active, near, mood)
            time.sleep(0.3)

    threading.Thread(target=poll, daemon=True).start()
    GLib.timeout_add(40, frame)
    Gtk.main()


if __name__ == '__main__':
    main()
