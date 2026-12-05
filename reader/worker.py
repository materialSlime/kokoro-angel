#!/usr/bin/python3
import ctypes as c, json, os, sys, time
from pathlib import Path
root = Path(__file__).resolve().parent
class Options(c.Structure):
    _fields_ = [('threads', c.c_int32), ('backend', c.c_int32)]
class Audio(c.Structure):
    _fields_ = [('samples', c.POINTER(c.c_float)), ('count', c.c_size_t), ('rate', c.c_int32)]
lib = c.CDLL(str(root / 'runtime/lib/libkokopop.so'))
lib.kokopop_model_load.argtypes = [c.c_char_p, c.POINTER(Options), c.POINTER(c.c_void_p)]
lib.kokopop_synthesize_text.argtypes = [c.c_void_p, c.c_char_p, c.c_char_p, c.c_float, c.POINTER(Audio)]
lib.kokopop_write_wav.argtypes = [c.c_char_p, c.POINTER(Audio)]
lib.kokopop_audio_free.argtypes = [c.POINTER(Audio)]
lib.kokopop_last_error.restype = c.c_char_p
lib.kokopop_model_backend.argtypes = [c.c_void_p]
model = c.c_void_p()
start = time.monotonic()
code = lib.kokopop_model_load(os.fsencode(root / 'kokoro.gguf'), c.byref(Options(4, 4)), c.byref(model))
if code or lib.kokopop_model_backend(model) != 4:
    print(json.dumps({'error': (lib.kokopop_last_error() or b'Vulkan backend unavailable').decode(errors='replace')}), flush=True)
    sys.exit(1)
print(json.dumps({'ready': True, 'load_seconds': time.monotonic()-start, 'pid': os.getpid()}), flush=True)
for line in sys.stdin:
    try:
        req = json.loads(line)
        audio = Audio()
        t = time.monotonic()
        code = lib.kokopop_synthesize_text(model, req['text'].encode(), req['voice'].encode(), 1.0, c.byref(audio))
        if code:
            raise RuntimeError((lib.kokopop_last_error() or b'Synthesis failed').decode(errors='replace'))
        try:
            if lib.kokopop_write_wav(os.fsencode(req['path']), c.byref(audio)):
                raise RuntimeError('Failed to write audio')
            result = {'seconds': time.monotonic()-t, 'audio_seconds': audio.count / audio.rate}
        finally:
            lib.kokopop_audio_free(c.byref(audio))
        print(json.dumps(result), flush=True)
    except Exception as e:
        print(json.dumps({'error': str(e)}), flush=True)
