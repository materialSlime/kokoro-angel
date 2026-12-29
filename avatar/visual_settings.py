"""Shared slider defaults and validation for Angel's temporary controls."""
import json
import math
from pathlib import Path

CONFIG = Path.home() / '.config/kokoro-avatar/visual-settings.json'
SPECS = {
    'pitch': ('Matrix spacing', 8, 32, 1, 10),
    'cell': ('Square size', 2, 30, 1, 6),
    'cell_shape': ('Matrix cell shape (0 square, 1 round)', 0, 1, 1, 0),
    'brightness': ('Brightness', .3, 3.0, .05, 1.4),
    'contrast': ('Contrast', .3, 2.0, .05, 1.6),
    'vibrancy': ('Vibrancy', 0, 3.0, .05, 1.0),
    'bloom': ('Bloom', 0, 1.5, .05, 0.55),
    'bloom_spread': ('Bloom spread', .1, 1.5, .05, 0.5),
    'matrix_red': ('Matrix red', 0, 2, .01, 0.48),
    'matrix_green': ('Matrix green', 0, 2, .05, 0.55),
    'matrix_blue': ('Matrix blue', 0, 2, .05, 0.9),
    'matrix_backing': ('Dark backing opacity', 0, 1, .05, 0.6),
    'matrix_backing_light': ('Dark backing brightness', 0, 1, .01, 0.12),
    'opacity': ('Portrait opacity', .2, 3.0, .05, 3.0),
    'sharpness': ('Sharpness', 0, 3.0, .05, 2.85),
    'portrait_scale': ('Portrait size', .65, 1.2, .01, 1.2),
    'overall_opacity': ('Overall overlay opacity', 0, 1, .05, 0.95),
    'fade_start': ('Torso fade starts', .25, .85, .01, 0.56),
    'fade_end': ('Torso fade ends', .5, 1, .01, 1.0),
    'outline_softness': ('Outline softness', 0, 20, 1, 0),
    'dim_strength': ('Background dim strength', 0, .9, .05, 0.35),
    'dim_width': ('Background dim width', .5, 1.6, .05, 1.0),
    'dim_height': ('Background dim height', .5, 1.6, .05, 1.0),
    'dim_softness': ('Background dim softness', .05, 1, .05, 0.4),
    'edge_size_min': ('Small edge cell', 2, 30, 1, 2),
    'edge_size_max': ('Large edge cell', 3, 40, 1, 3),
    'edge_density': ('Edge cell density', 0, .5, .005, 0.125),
    'edge_strength': ('Edge cutout strength', 0, 1, .05, 1.0),
    'edge_shape': ('Edge cell shape (0 square, 1 round)', 0, 1, 1, 0),
    'edge_width': ('Edge effect width', 5, 51, 2, 25),
    'edge_softness': ('Edge cell softness', 0, 4, .05, 0.0),
    'edge_glow': ('Edge glow strength', 0, 2, .05, 0.0),
    'edge_glow_radius': ('Edge glow spread', .5, 4, .1, 0.5),
    'edge_red': ('Edge glow red', 0, 2, .05, 1.0),
    'edge_green': ('Edge glow green', 0, 2, .05, 1.0),
    'edge_blue': ('Edge glow blue', 0, 2, .05, 1.0),
    'edge_speed': ('Edge animation speed', 0, 4, .1, 1.5),
    'edge_seed': ('Edge pattern', 0, 1000, 1, 0),
    'hex_radius': ('Hexagon size', 12, 45, 1, 36),
    'hex_opacity': ('Hexagon visibility', 0, 2, .05, 1.0),
    'hex_center': ('Hexagon center visibility', 0, 1, .01, 0.55),
    'hex_wall': ('Hexagon wall thickness', .25, 3, .05, 0.8),
    'hex_glow': ('Hexagon glow', 0, 3, .05, 2.1),
    'hex_red': ('Hexagon red', 0, 2, .05, 1.0),
    'hex_green': ('Hexagon green', 0, 2, .05, 1.0),
    'hex_blue': ('Hexagon blue', 0, 2, .05, 1.0),
    'hex_rounding': ('Hexagon corner roundness', 0, 2, .05, 1.65),
    'hex_seed': ('Hexagon edge pattern', 0, 1000, 1, 508),
    'scan_count': ('Scan line count', 0, 14, 1, 7),
    'scan_opacity': ('Scan line strength', 0, 1, .05, 0.3),
    'scan_speed': ('Scan line speed', 0, 50, 1, 15),
    'noise_count': ('Static fragment count', 0, 100, 1, 42),
    'noise_strength': ('Static strength', 0, 3, .05, 1.0),
    'noise_speed': ('Static speed', 0, 20, 1, 10),
    'lip_glint': ('Lip glint strength', 0, 2, .05, 0.85),
    'blink_interval': ('Blink interval (0 = off)', 0, 30, .1, 10.8),
    'expression_time': ('Expression transition time', .1, 3, .05, 0.55),
    'fade_time': ('Show / hide fade time', .05, 2, .01, 0.15),
    'pointer_margin': ('Pointer avoidance margin', 0, 200, 5, 170),
}
DEFAULTS = {key: value[4] for key, value in SPECS.items()}
GROUPS = {
    'Matrix and color': ['pitch', 'cell', 'cell_shape', 'brightness', 'contrast', 'vibrancy', 'bloom', 'bloom_spread', 'matrix_red', 'matrix_green', 'matrix_blue', 'matrix_backing', 'matrix_backing_light', 'opacity', 'sharpness'],
    'Portrait and fade': ['portrait_scale', 'overall_opacity', 'fade_start', 'fade_end', 'outline_softness', 'dim_strength', 'dim_width', 'dim_height', 'dim_softness'],
    'Glowing edge pixels': ['edge_size_min', 'edge_size_max', 'edge_density', 'edge_strength', 'edge_shape', 'edge_width', 'edge_softness', 'edge_glow', 'edge_glow_radius', 'edge_red', 'edge_green', 'edge_blue', 'edge_speed', 'edge_seed'],
    'Glass hexagons': ['hex_radius', 'hex_opacity', 'hex_center', 'hex_wall', 'hex_glow', 'hex_red', 'hex_green', 'hex_blue', 'hex_rounding', 'hex_seed'],
    'Signal and behavior': ['scan_count', 'scan_opacity', 'scan_speed', 'noise_count', 'noise_strength', 'noise_speed', 'lip_glint', 'blink_interval', 'expression_time', 'fade_time', 'pointer_margin'],
}


def validate(value):
    if not isinstance(value, dict) or set(value) - set(SPECS):
        raise ValueError('Invalid settings')
    value = {**DEFAULTS, **value}
    result = {}
    for key, (_, low, high, _, _) in SPECS.items():
        raw = value[key]
        if isinstance(raw, bool) or not isinstance(raw, (float, int)) or not math.isfinite(raw) or not low <= raw <= high:
            raise ValueError('Invalid ' + key)
        if key in ('pitch', 'cell', 'cell_shape', 'outline_softness', 'edge_size_min', 'edge_size_max', 'edge_shape', 'edge_width', 'edge_seed', 'hex_radius', 'hex_seed', 'scan_count', 'scan_speed', 'noise_count', 'noise_speed', 'pointer_margin'):
            if int(raw) != raw:
                raise ValueError(key + ' must be an integer')
            result[key] = int(raw)
        else:
            result[key] = round(float(raw), 3)
    if result['cell'] >= result['pitch']:
        raise ValueError('Square size must be smaller than matrix spacing')
    if result['edge_size_min'] > result['edge_size_max']:
        raise ValueError('Small edge cell must not exceed large edge cell')
    if result['edge_width'] % 2 == 0:
        raise ValueError('Edge effect width must be odd')
    if result['fade_end'] <= result['fade_start']:
        raise ValueError('Torso fade end must be later than its start')
    return result


def load():
    try:
        return validate(json.loads(CONFIG.read_text()))
    except (OSError, ValueError, TypeError):
        return DEFAULTS.copy()
