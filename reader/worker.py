#!/usr/bin/python3
import ctypes as c, json, os, sys, time
from pathlib import Path
root = Path(__file__).resolve().parent
class Options(c.Structure):
    _fields_ = [('threads', c.c_int32), ('backend', c.c_int32)]
class Audio(c.Structure):
    _fields_ = [('samples', c.POINTER(c.c_float)), ('count', c.c_size_t), ('rate', c.c_int32)]


def playback_audio(audio):
    """Shorten silent padding without cutting quiet consonants or internal pauses."""
    start, end = 0, audio.count
    # Values below one 16-bit PCM step can be nonzero in the float buffer.
    floor = 1 / 32768
    while start < end and abs(audio.samples[start]) < floor:
        start += 1
    if start == end:
        return audio
    while end > start and abs(audio.samples[end - 1]) < floor:
        end -= 1
    start = max(0, start - audio.rate // 25)
    end = min(audio.count, end + audio.rate // 7)
    # The original buffer is still owned and freed by Kokoro.
    samples = c.cast(c.byref(audio.samples.contents, start * c.sizeof(c.c_float)), c.POINTER(c.c_float))
    return Audio(samples, end - start, audio.rate)


lib = c.CDLL(str(root / 'runtime/lib/libkokopop.so'))
lib.kokopop_model_load.argtypes = [c.c_char_p, c.POINTER(Options), c.POINTER(c.c_void_p)]
lib.kokopop_synthesize_text.argtypes = [c.c_void_p, c.c_char_p, c.c_char_p, c.c_float, c.POINTER(Audio)]
lib.kokopop_write_wav.argtypes = [c.c_char_p, c.POINTER(Audio)]
lib.kokopop_audio_free.argtypes = [c.POINTER(Audio)]
lib.kokopop_last_error.restype = c.c_char_p
lib.kokopop_model_backend.argtypes = [c.c_void_p]
model = c.c_void_p()
start = time.monotonic()
backends = {'auto': 0, 'cpu': 1, 'vulkan': 4}
requested = os.environ.get('KOKORO_BACKEND', 'auto').lower()
if requested not in backends:
    print(json.dumps({'error': 'KOKORO_BACKEND must be auto, cpu, or vulkan'}), flush=True)
    sys.exit(1)
code = lib.kokopop_model_load(os.fsencode(root / 'kokoro.gguf'), c.byref(Options(4, backends[requested])), c.byref(model))
if code:
    print(json.dumps({'error': (lib.kokopop_last_error() or b'Model load failed').decode(errors='replace')}), flush=True)
    sys.exit(1)
backend_id = lib.kokopop_model_backend(model)
backend_name = {1: 'cpu', 4: 'vulkan'}.get(backend_id, str(backend_id))
print(json.dumps({'ready': True, 'load_seconds': time.monotonic()-start, 'pid': os.getpid(), 'backend': backend_name}), flush=True)
for line in sys.stdin:
    try:
        req = json.loads(line)
        audio = Audio()
        t = time.monotonic()
        code = lib.kokopop_synthesize_text(model, req['text'].encode(), req['voice'].encode(), float(req.get('speed', 1.0)), c.byref(audio))
        if code:
            raise RuntimeError((lib.kokopop_last_error() or b'Synthesis failed').decode(errors='replace'))
        try:
            playback = playback_audio(audio)
            if lib.kokopop_write_wav(os.fsencode(req['path']), c.byref(playback)):
                raise RuntimeError('Failed to write audio')
            result = {'seconds': time.monotonic()-t, 'audio_seconds': playback.count / playback.rate}
        finally:
            lib.kokopop_audio_free(c.byref(audio))
        print(json.dumps(result), flush=True)
    except Exception as e:
        print(json.dumps({'error': str(e)}), flush=True)
