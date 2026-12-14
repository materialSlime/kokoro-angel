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
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
FRAMES = ROOT / 'frames-v7'
WIDTH, HEIGHT = 740, 430
MAX_OPACITY = 0.95
POINTER_MARGIN = 55
CELL_PATTERN_SEED = 0xA511E9B3
BORDER_PATTERN_SEED = 0x6C8E9CF5
TOKEN = Path.home() / '.config/kokoro-reader/token'
normal = cairo.ImageSurface.create_from_png(str(FRAMES / 'neutral.png'))


def image_geometry(surface):
    # All poses use the neutral canvas geometry even if generated PNGs differ
    # by a pixel; the original pixels are neither stretched nor warped.
    width, height = normal.get_width(), normal.get_height()
    scale = min((WIDTH - 56) / width, (HEIGHT - 62) / height)
    return ((WIDTH - width * scale) / 2, (HEIGHT - height * scale) / 2, scale)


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
    """Give the generated portrait a gently translucent, consistent edge."""
    frame = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH, HEIGHT)
    paint_image(cairo.Context(frame), normal)
    frame.flush()
    image = Image.frombytes('RGBA', (WIDTH, HEIGHT), bytes(frame.get_data()),
                            'raw', 'BGRa', frame.get_stride(), 1)
    alpha = image.getchannel('A')
    # The bright fringe extends inside the original outline, so pull the
    # matte inward before blurring it. Keep the face itself unchanged.
    softened = alpha.filter(ImageFilter.MinFilter(13)).filter(ImageFilter.GaussianBlur(8))
    left, top, scale = image_geometry(normal)
    image_width = normal.get_width() * scale
    image_height = normal.get_height() * scale
    face_guard = Image.new('L', (WIDTH, HEIGHT), 0)
    ImageDraw.Draw(face_guard).ellipse(
        (round(left + image_width * 0.31), round(top + image_height * 0.21),
         round(left + image_width * 0.69), round(top + image_height * 0.73)),
        fill=255)
    face_guard = face_guard.filter(ImageFilter.GaussianBlur(8))
    softened = Image.composite(alpha, softened, face_guard)
    silhouette = alpha.point(lambda value: 255 if value > 45 else 0)
    inner = silhouette.filter(ImageFilter.MinFilter(25))
    ring = ImageChops.subtract(silhouette, inner).filter(ImageFilter.GaussianBlur(1.5))
    ring = ImageChops.subtract(ring, face_guard)
    # Only sample edge pixels outside the face guard. Their own colors become
    # the tiny luminous fragments as the pixels disappear.
    candidates = []
    for y in range(0, HEIGHT, 15):
        for x in range(0, WIDTH, 15):
            if ring.getpixel((x, y)) < 64 or face_guard.getpixel((x, y)):
                continue
            red, green, blue, source_alpha = image.getpixel((x, y))
            if source_alpha > 45:
                candidates.append((x, y, red / 255, green / 255, blue / 255, source_alpha / 255))
    clear = Image.new('L', (WIDTH, HEIGHT), 255)
    masks, glows = [], []
    glow_guard_pixels = bytearray(ImageChops.invert(face_guard).tobytes())
    glow_guard = cairo.ImageSurface.create_for_data(glow_guard_pixels, cairo.FORMAT_A8, WIDTH, HEIGHT)
    for step in range(16):
        cutouts = Image.new('L', (WIDTH, HEIGHT), 255)
        painter = ImageDraw.Draw(cutouts)
        glow = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH, HEIGHT)
        glow_cr = cairo.Context(glow)
        glow_cr.push_group()
        for x, y, red, green, blue, source_alpha in candidates:
            noise = ((x * 73856093) ^ (y * 19349663) ^ ((step + 1) * 83492791) ^ CELL_PATTERN_SEED) & 0xffffffff
            noise ^= noise >> 16
            noise = (noise * 0x7feb352d) & 0xffffffff
            noise ^= noise >> 15
            if noise % 8:
                continue
            size = 9 if noise & 8 else 15
            painter.rectangle((x, y, x + size - 1, y + size - 1), fill=0)
            cx, cy = x + size / 2, y + size / 2
            bloom = cairo.RadialGradient(cx, cy, 0, cx, cy, size * 1.8)
            glow_strength = max(0.55, source_alpha)
            bloom.add_color_stop_rgba(0, red, green, blue, 0.65 * glow_strength)
            bloom.add_color_stop_rgba(0.35, red, green, blue, 0.24 * glow_strength)
            bloom.add_color_stop_rgba(1, red, green, blue, 0)
            glow_cr.set_source(bloom)
            glow_cr.arc(cx, cy, size * 1.8, 0, math.tau)
            glow_cr.fill()
        glow_cr.pop_group_to_source()
        glow_cr.mask_surface(glow_guard, 0, 0)
        cutouts = Image.composite(cutouts, clear, ring).filter(ImageFilter.GaussianBlur(0.45))
        pixels = bytearray(cutouts.tobytes())
        masks.append(cairo.ImageSurface.create_for_data(pixels, cairo.FORMAT_A8, WIDTH, HEIGHT))
        glows.append(glow)
    return softened, masks, glows


EDGE_MASK, PIXEL_MASKS, PIXEL_GLOWS = portrait_edge_mask()


def prepared_frame(surface):
    """Render a matching portrait as one intact frame."""
    frame = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH, HEIGHT)
    paint_image(cairo.Context(frame), surface)
    frame.flush()
    # Cairo stores premultiplied BGRA; Pillow converts to straight RGBA so
    # the edge adjustment does not alter the original geometry or colors.
    image = Image.frombytes('RGBA', (WIDTH, HEIGHT), bytes(frame.get_data()),
                            'raw', 'BGRa', frame.get_stride(), 1)
    red, green, blue, alpha = image.split()
    # Soften the portrait's outline consistently without changing its pixels.
    alpha = ImageChops.darker(alpha, EDGE_MASK)
    graded = Image.merge('RGBA', (red, green, blue, alpha))
    pixels = bytearray(graded.tobytes('raw', 'BGRa'))
    return cairo.ImageSurface.create_for_data(pixels, cairo.FORMAT_ARGB32, WIDTH, HEIGHT)


MOODS = ('happy', 'curious', 'concerned', 'tender', 'playful', 'longing')


def load_prepared(name):
    return prepared_frame(cairo.ImageSurface.create_from_png(str(FRAMES / f'{name}.png')))


BASE = prepared_frame(normal)
POSES = {name: [load_prepared(f'{name}-{i}') for i in range(1, 5)] for name in MOODS}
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


def glass_overlay():
    """Cache the glass so rounded bloom does not slow the animation."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH, HEIGHT)
    cr = cairo.Context(surface)
    # Rounded glass hexagons fade toward the broken outer edge.
    radius = 25
    for col in range(-1, int(WIDTH / (radius * 1.5)) + 2):
        cx = col * radius * 1.5
        for row in range(-1, int(HEIGHT / (math.sqrt(3) * radius)) + 2):
            cy = row * math.sqrt(3) * radius + (col % 2) * math.sqrt(3) * radius / 2
            distance = math.hypot((cx - WIDTH / 2) / (WIDTH / 2 - 12),
                                  (cy - HEIGHT / 2) / (HEIGHT / 2 - 12))
            fade = math.sqrt(max(0.0, 1.0 - distance))
            if fade == 0:
                continue
            # Ease the glass away from the center instead of a hard face box.
            center = math.hypot((cx - WIDTH / 2) / 215,
                                (cy - HEIGHT * 0.46) / 160)
            center_strength = smoothstep(center)
            alpha = fade * (0.14 + 0.58 * center_strength)

            def hex_path(dx=0, dy=0, inset=0):
                r = radius - inset
                points = [(cx + dx + r * math.cos(math.pi * side / 3),
                           cy + dy + r * math.sin(math.pi * side / 3))
                          for side in range(6)]
                # Round each corner by curving between points on its two edges.
                curve = min(0.32, 7.0 / r)
                for side, (x, y) in enumerate(points):
                    px, py = points[(side - 1) % 6]
                    nx, ny = points[(side + 1) % 6]
                    entry = (x + (px - x) * curve, y + (py - y) * curve)
                    exit = (x + (nx - x) * curve, y + (ny - y) * curve)
                    if side == 0:
                        cr.move_to(*entry)
                    else:
                        cr.line_to(*entry)
                    cr.curve_to(x, y, x, y, *exit)
                cr.close_path()

            # Layer broad, faint strokes to give the glass edges a soft bloom.
            for width, strength in ((8.0, 0.045), (5.0, 0.08), (2.8, 0.13)):
                hex_path()
                cr.set_source_rgba(0.35, 0.80, 1.0, alpha * strength)
                cr.set_line_width(width)
                cr.stroke()
            # A faint shadow, translucent fill, and bright upper bevel give
            # each cell the depth of embossed glass rather than flat lines.
            hex_path(0.8, 1.2)
            cr.set_source_rgba(0.02, 0.14, 0.28, alpha * 0.45)
            cr.set_line_width(2.4)
            cr.stroke()
            hex_path()
            fill = cairo.LinearGradient(cx, cy - radius, cx, cy + radius)
            fill.add_color_stop_rgba(0, 0.85, 0.97, 1.0, alpha * 0.31)
            fill.add_color_stop_rgba(0.24, 0.65, 0.91, 1.0, alpha * 0.16)
            fill.add_color_stop_rgba(0.48, 0.28, 0.61, 0.88, alpha * 0.025)
            fill.add_color_stop_rgba(1, 0.35, 0.75, 1.0, alpha * 0.13)
            cr.set_source(fill)
            cr.fill_preserve()
            edge = cairo.LinearGradient(cx, cy - radius, cx, cy + radius)
            edge.add_color_stop_rgba(0, 0.92, 0.99, 1.0, alpha)
            edge.add_color_stop_rgba(0.5, 0.42, 0.81, 1.0, alpha * 0.55)
            edge.add_color_stop_rgba(1, 0.24, 0.62, 0.95, alpha * 0.38)
            cr.set_source(edge)
            cr.set_line_width(2.2)
            cr.stroke()
            hex_path(inset=2.2)
            inner = cairo.LinearGradient(cx, cy - radius, cx, cy + radius)
            inner.add_color_stop_rgba(0, 1, 1, 1, alpha * 0.78)
            inner.add_color_stop_rgba(0.42, 0.75, 0.96, 1, alpha * 0.19)
            inner.add_color_stop_rgba(1, 0.3, 0.72, 1, alpha * 0.12)
            cr.set_source(inner)
            cr.set_line_width(0.85)
            cr.stroke()
            # A small bright reflection tracks the upper-left bevel.
            top = cy - math.sqrt(3) * radius / 2
            cr.move_to(cx - radius * 0.80, cy - radius * 0.24)
            cr.line_to(cx - radius * 0.48, top + 2.2)
            cr.curve_to(cx - radius * 0.40, top + 0.7,
                        cx - radius * 0.34, top + 0.7,
                        cx - radius * 0.25, top + 0.7)
            cr.line_to(cx + radius * 0.12, top + 0.7)
            cr.set_source_rgba(0.96, 1, 1, alpha * 0.9)
            cr.set_line_width(1.2)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.stroke()
    return surface


GLASS = glass_overlay()


def fractured_border_mask():
    """Keep the center intact and break the outer glow into hexagonal cells."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, WIDTH, HEIGHT)
    cr = cairo.Context(surface)
    cr.save()
    cr.translate(WIDTH / 2, HEIGHT / 2)
    cr.scale(WIDTH / 2 - 12, HEIGHT / 2 - 12)
    cr.set_source_rgba(1, 1, 1, 1)
    cr.arc(0, 0, 0.70, 0, math.tau)
    cr.fill()
    cr.restore()
    radius = 25
    for col in range(-1, int(WIDTH / (radius * 1.5)) + 2):
        cx = col * radius * 1.5
        for row in range(-1, int(HEIGHT / (math.sqrt(3) * radius)) + 2):
            cy = row * math.sqrt(3) * radius + (col % 2) * math.sqrt(3) * radius / 2
            distance = math.hypot((cx - WIDTH / 2) / (WIDTH / 2 - 12),
                                  (cy - HEIGHT / 2) / (HEIGHT / 2 - 12))
            # Use a stable variation so the same broken edge appears every time.
            noise = ((col * 73856093) ^ (row * 19349663) ^ BORDER_PATTERN_SEED) & 0xffffffff
            limit = 0.75 + 0.27 * ((noise % 101) / 100)
            if distance > limit:
                continue
            opacity = 1.0 if distance < 0.72 else 0.48 + 0.52 * ((noise % 17) / 16)
            cr.set_source_rgba(1, 1, 1, opacity)
            for side in range(6):
                angle = math.pi * side / 3
                x = cx + (radius + 0.7) * math.cos(angle)
                y = cy + (radius + 0.7) * math.sin(angle)
                if side == 0:
                    cr.move_to(x, y)
                else:
                    cr.line_to(x, y)
            cr.close_path()
            cr.fill()
    return surface


BORDER_MASK = fractured_border_mask()


def draw(cr, t, opacity=MAX_OPACITY, pose='neutral', pose_progress=0):
    cr.set_operator(cairo.OPERATOR_CLEAR)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)
    cr.push_group()
    # Draw the original embossed glass and its stable broken edge behind Angel.
    cr.set_source_surface(GLASS, 0, 0)
    cr.mask_surface(BORDER_MASK, 0, 0)
    # Select one matching image at a time, with no warping or face overlays.
    cr.save()
    portrait = BASE
    if pose in POSES:
        # Choose a whole generated frame; do not warp the image or use patches.
        frames = POSES[pose]
        index = min(len(frames), max(0, round(pose_progress * len(frames))))
        if index:
            portrait = frames[index - 1]
    blink = blink_amount(t)
    if pose == 'neutral' and blink >= 1 / (2 * len(BLINKS)):
        index = min(len(BLINKS) - 1, max(0, round(blink * len(BLINKS)) - 1))
        portrait = BLINKS[index]
    # Mask the complete portrait and signal effects together, without
    # changing the source frames or their geometry.
    cr.push_group()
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
    portrait_group = cr.pop_group()
    phase = t * 1.5
    slot = math.floor(phase)
    mix = smoothstep(phase - slot)

    def pattern_index(value):
        return (value * 7 + (value // len(PIXEL_MASKS)) * 3) % len(PIXEL_MASKS)

    first, second = pattern_index(slot), pattern_index(slot + 1)
    # Crossfade the alpha masks, so individual gaps appear and disappear
    # smoothly rather than jumping to another pattern all at once.
    cr.push_group()
    cr.set_operator(cairo.OPERATOR_ADD)
    for index, strength in ((first, 1 - mix), (second, mix)):
        cr.set_source_surface(PIXEL_MASKS[index], 0, 0)
        cr.paint_with_alpha(strength)
    cr.set_operator(cairo.OPERATOR_OVER)
    mask = cr.pop_group()
    cr.set_source(portrait_group)
    cr.mask(mask)
    for index, strength in ((first, 1 - mix), (second, mix)):
        cr.set_source_surface(PIXEL_GLOWS[index], 0, 0)
        cr.paint_with_alpha(strength)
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
