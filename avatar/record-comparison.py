#!/usr/bin/python3
"""Render a wallpaper-free comparison of Angel's frames and Kokoro voices."""
import argparse
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import types
import wave
from datetime import datetime
from pathlib import Path

import cairo

ROOT = Path(__file__).resolve().parent
READER = ROOT.parent / 'kokoro-reader'
sys.path.insert(0, str(READER))
from expression import expression_for
from normalize import normalize_text

VOICES = ('af_heart', 'af_bella', 'bf_emma', 'bf_isabella')
LINES = (
    ('neutral', 'Hello. I am Angel, and this is my voice.'),
    ('happy', 'I am so happy to see you.'),
    ('curious', 'I wonder what we will discover together?'),
    ('concerned', 'I am sorry you had a difficult day.'),
    ('tender', 'Let me offer you some gentle comfort.'),
    ('playful', 'I might tease you with a playful little grin.'),
    ('longing', 'I whisper softly, longing for you to stay.'),
)
W, H = 1280, 500
GAP = 0.7
INTRO = 0.55


def log(message):
    print(message, flush=True)


def renderer(version):
    """Use the current renderer with the original images from each set."""
    module = types.ModuleType('angel_comparison_' + version)
    module.__file__ = str(ROOT / 'avatar.py')
    source = (ROOT / 'avatar.py').read_text()
    exec(compile(source, module.__file__, 'exec'), module.__dict__)
    directory = ROOT / ('frames-' + version)
    module.FRAMES = directory
    # Keep the earlier saved versions in their own original visual style.
    module.DOT_MATRIX = False
    neutral = directory / 'neutral.png'
    if not neutral.exists():
        # The oldest set stored its shared neutral and blink images outside
        # the expression directory.
        neutral = ROOT / 'avatar.png'
    module.normal = cairo.ImageSurface.create_from_png(str(neutral))
    module.EDGE_MASK, module.PIXEL_MASKS, module.PIXEL_GLOWS = module.portrait_edge_mask()
    module.BASE = module.prepared_frame(module.normal)
    module.POSES = {}
    # Historical frame sets have no matching v8 breeze images.
    module.HAIR_POSES = {}
    for mood in ('happy', 'curious', 'concerned', 'tender', 'playful', 'longing'):
        images = sorted(directory.glob(mood + '-[0-9].png'))
        if not images:
            raise RuntimeError(f'No {mood} frames in {directory}')
        module.POSES[mood] = [module.prepared_frame(cairo.ImageSurface.create_from_png(str(p))) for p in images]
    blinks = sorted(directory.glob('blink-[0-9].png')) or sorted(ROOT.glob('blink-[0-9].png'))
    module.BLINKS = [module.prepared_frame(cairo.ImageSurface.create_from_png(str(p))) for p in blinks]
    return module


def synthesize(temp, voices):
    env = os.environ.copy()
    env['DISABLE_MANGOHUD'] = '1'
    env['LD_LIBRARY_PATH'] = str(READER / 'runtime/lib')
    env['ESPEAK_DATA_PATH'] = str(READER / 'runtime/share/kokopop')
    proc = subprocess.Popen([sys.executable, str(READER / 'worker.py')], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, env=env)
    try:
        ready_line = proc.stdout.readline()
        if not ready_line:
            raise RuntimeError('Kokoro worker exited while loading. Check Vulkan availability.')
        ready = json.loads(ready_line)
        if 'error' in ready:
            raise RuntimeError(ready['error'])
        clips = {}
        for voice in voices:
            for index, (mood, text) in enumerate(LINES):
                log(f'Generating {voice}: {mood} ({index + 1}/{len(LINES)})')
                path = temp / f'{voice}-{index}.wav'
                proc.stdin.write(json.dumps({'text': normalize_text(text), 'voice': voice, 'path': str(path)}) + '\n')
                proc.stdin.flush()
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError('Kokoro worker exited during synthesis.')
                result = json.loads(line)
                if 'error' in result:
                    raise RuntimeError(result['error'])
                clips[voice, index] = path
        return clips
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def make_audio(temp, clips, sections):
    """Build one PCM track and use sample counts as the animation timeline."""
    timeline = []
    first = next(iter(clips.values()))
    with wave.open(str(first), 'rb') as sample:
        params = sample.getparams()
    rate, frame_size = params.framerate, params.nchannels * params.sampwidth
    count = 0
    audio_path = temp / 'performance.wav'
    with wave.open(str(audio_path), 'wb') as out:
        out.setparams(params)

        def silence(seconds):
            nonlocal count
            frames = round(seconds * rate)
            out.writeframesraw(bytes(frames * frame_size))
            count += frames

        for section, voice in sections:
            silence(INTRO)
            for index, (mood, text) in enumerate(LINES):
                with wave.open(str(clips[voice, index]), 'rb') as source:
                    if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (params.nchannels, params.sampwidth, rate):
                        raise RuntimeError('Kokoro returned incompatible audio formats.')
                    length = source.getnframes()
                    start = count / rate
                    out.writeframesraw(source.readframes(length))
                    count += length
                timeline.append((start, count / rate, section, voice, mood, text))
                silence(GAP)
    return audio_path, timeline, count / rate


def label(cr, text, x, y, size, color=(0.8, 0.91, 1), center=False, bold=False):
    cr.select_font_face('Sans', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size)
    cr.set_source_rgb(*color)
    if center:
        ext = cr.text_extents(text)
        x -= ext.width / 2 + ext.x_bearing
    cr.move_to(x, y)
    cr.show_text(text)


def render_video(output, audio, timeline, duration, versions, fps):
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-n', '-f', 'rawvideo',
           '-pix_fmt', 'bgra', '-s', f'{W}x{H}', '-r', str(fps), '-i', 'pipe:0',
           '-i', str(audio), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
           '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', str(output)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frame = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    cr = cairo.Context(frame)
    layer_width, layer_height = versions['v7'].WIDTH, versions['v7'].HEIGHT
    layer = cairo.ImageSurface(cairo.FORMAT_ARGB32, layer_width, layer_height)
    cursor = 0
    count = math.ceil(duration * fps)
    last_section = None
    try:
        for i in range(count):
            t = i / fps
            while cursor + 1 < len(timeline) and t >= timeline[cursor + 1][0]:
                cursor += 1
            start, end, section, voice, mood, text = timeline[cursor]
            if (section, voice) != last_section:
                log('Rendering ' + (section if section.startswith('visual-') else voice + ' voice comparison'))
                last_section = (section, voice)
            progress = max(0, min(1, (t - start) / 0.55, (end + 0.55 - t) / 0.55))
            cr.set_operator(cairo.OPERATOR_SOURCE)
            cr.set_source_rgb(0.025, 0.045, 0.075)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
            title = 'ANGEL  /  FRAME COMPARISON' if section.startswith('visual-') else 'ANGEL  /  VOICE COMPARISON'
            label(cr, title, W / 2, 32, 21, center=True, bold=True)
            selected = (section.removeprefix('visual-'),) if section.startswith('visual-') else ('v7',)
            for j, version in enumerate(selected):
                center = W * (j + 0.5) / len(selected)
                label(cr, version.upper() + '  /  ' + voice.upper(), center, 62, 16, center=True)
                module = versions[version]
                module.draw(cairo.Context(layer), t, pose=mood, pose_progress=progress)
                scale = min(0.82, 352 / layer_height)
                cr.save()
                cr.translate(center - layer_width * scale / 2, 72)
                cr.scale(scale, scale)
                cr.set_source_surface(layer, 0, 0)
                cr.paint()
                cr.restore()
            label(cr, mood.upper() + '  ·  ' + voice.upper(), W / 2, 443, 15, (0.36, 0.76, 0.94), center=True, bold=True)
            label(cr, text, W / 2, 474, 20, center=True)
            frame.flush()
            proc.stdin.write(frame.get_data())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError('FFmpeg could not encode the video.')
    except BaseException:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, help='Output directory (default: a new timestamped folder in ~/Videos/Angel).')
    parser.add_argument('--fps', type=int, default=20, choices=range(10, 61), metavar='10-60')
    parser.add_argument('--visual-voice', choices=VOICES + ('af_nicole',), default='af_bella',
                        help='Kokoro voice for the three visual versions (default: af_bella).')
    parser.add_argument('--visuals-only', action='store_true',
                        help='Only create the three visual performances.')
    args = parser.parse_args()
    if not shutil.which('ffmpeg'):
        parser.error('ffmpeg is required')
    for mood, text in LINES:
        if expression_for(text) != mood:
            raise RuntimeError(f'Text for {mood} triggers {expression_for(text)} instead.')
    destination = args.output_dir or Path.home() / 'Videos/Angel' / ('performances-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
    destination = destination.expanduser().absolute()
    destination.mkdir(parents=True, exist_ok=True)
    short_voice = args.visual_voice.removeprefix('af_').removeprefix('bf_')
    performances = [(f'visual-{v}-{short_voice}.mp4', 'visual-' + v, args.visual_voice) for v in ('v5', 'v6', 'v7')]
    if not args.visuals_only:
        performances += [(f'voice-{v.removeprefix("af_").removeprefix("bf_")}-v7.mp4', 'voices', v) for v in VOICES]
    for name, _, _ in performances:
        if (destination / name).exists():
            parser.error(f'Output already exists: {destination / name}')
    log('Preparing the three saved portrait sets...')
    versions = {v: renderer(v) for v in ('v5', 'v6', 'v7')}
    with tempfile.TemporaryDirectory(prefix='angel-comparison-') as folder:
        temp = Path(folder)
        clips = synthesize(temp, tuple(dict.fromkeys(voice for _, _, voice in performances)))
        for name, section, voice in performances:
            audio, timeline, duration = make_audio(temp, clips, [(section, voice)])
            output = destination / name
            log(f'Encoding {name} ({duration:.1f} seconds)...')
            try:
                render_video(output, audio, timeline, duration, versions, args.fps)
            except BaseException:
                # FFmpeg was given a previously nonexistent output path.
                output.unlink(missing_ok=True)
                raise
            log(f'Finished: {output}')
    log(f'All performances saved in {destination}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(f'Angel comparison: {exc}', file=sys.stderr)
        sys.exit(1)
