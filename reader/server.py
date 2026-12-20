#!/usr/bin/python3
import codex_control
import hmac, json, os, re, secrets, subprocess, sys, tempfile, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = Path.home()/'.config/kokoro-reader'
TOKEN = (CONFIG/'token').read_text().strip()
LANGS = {'English': ['af_heart','af_alloy','af_aoede','af_bella','af_jessica','af_kore','af_nicole','af_nova','af_river','af_sarah','af_sky','am_adam','am_echo','am_eric','am_fenrir','am_liam','am_michael','am_onyx','am_puck','am_santa','bf_alice','bf_emma','bf_isabella','bf_lily','bm_daniel','bm_fable','bm_george','bm_lewis'], 'Chinese (Mandarin)': ['zf_xiaobei','zf_xiaoni','zf_xiaoxiao','zf_xiaoyi','zm_yunjian','zm_yunxi','zm_yunxia','zm_yunyang'], 'Spanish': ['ef_dora','em_alex','em_santa'], 'French': ['ff_siwis'], 'Italian': ['if_sara','im_nicola'], 'Portuguese (Brazil)': ['pf_dora','pm_alex','pm_santa']}
VOICES = {v for group in LANGS.values() for v in group}
lock = threading.RLock()
worker = None
player = None
generation = 0
last_active = time.monotonic()
active = False
last_error = ''
last_load = None
IDLE = 600

def notify(message):
    subprocess.Popen(['notify-send', 'Kokoro reader', message], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def voice():
    try: v = json.loads((CONFIG/'settings.json').read_text())['voice']
    except (OSError, ValueError, KeyError): v = 'af_heart'
    if v not in VOICES:
        raise ValueError('The selected voice is unavailable. Choose a voice from the menu.')
    return v

def validate_speed(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not .5 <= value <= 2.0:
        raise ValueError('Speed must be between 0.5 and 2.0.')
    return float(value)

def speed():
    return validate_speed(read_settings().get('speed', 2.0))

def save_setting(name, value):
    with lock:
        data = read_settings()
        data[name] = value
        fd, temp = tempfile.mkstemp(prefix='settings-', dir=CONFIG)
        try:
            with os.fdopen(fd, 'w') as file:
                json.dump(data, file)
            os.chmod(temp, 0o600)
            os.replace(temp, CONFIG/'settings.json')
        finally:
            if os.path.exists(temp): os.unlink(temp)

def stop():
    global generation, worker, player, active, last_active
    with lock:
        generation += 1
        active = False
        for proc in (player, worker):
            if proc and proc.poll() is None:
                proc.kill()
        player = worker = None
        last_active = time.monotonic()

def chunks(text):
    # Small chunks start playback sooner and stay below the model's token limit.
    parts = re.split(r'(?<=[.!?。！？])\s+|\n+', text.strip())
    out = []
    for part in parts:
        part = part.strip()
        while len(part) > 300:
            cut = part.rfind(' ', 0, 300)
            if cut < 80: cut = 300
            out.append(part[:cut].strip()); part = part[cut:].strip()
        if part: out.append(part)
    return out

def run_job(text, selected, selected_speed, job):
    global worker, player, active, last_active, last_error, last_load
    path = None
    try:
        for part in chunks(text):
            with lock:
                if generation != job: return
                if worker is None or worker.poll() is not None:
                    env = os.environ.copy()
                    env['LD_LIBRARY_PATH'] = str(ROOT/'runtime/lib')
                    env['ESPEAK_DATA_PATH'] = str(ROOT/'runtime/share/kokopop')
                    worker = subprocess.Popen([sys.executable, str(ROOT/'worker.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
                    needs_load = True
                else: needs_load = False
                current = worker
            if needs_load:
                line = current.stdout.readline()
                if not line: raise RuntimeError('Model worker exited during startup; check the service logs.')
                ready = json.loads(line)
                if 'error' in ready: raise RuntimeError(ready['error'])
                with lock: last_load = ready['load_seconds']
            with lock:
                if generation != job: return
                fd, path = tempfile.mkstemp(prefix='kokoro-', suffix='.wav', dir=os.environ.get('XDG_RUNTIME_DIR'))
                os.close(fd)
                current.stdin.write(json.dumps({'text': part, 'voice': selected, 'speed': selected_speed, 'path': path})+'\n'); current.stdin.flush()
            line = current.stdout.readline()
            if not line: raise RuntimeError('Model worker stopped unexpectedly; check the service logs.')
            result = json.loads(line)
            if 'error' in result: raise RuntimeError(result['error'])
            with lock:
                if generation != job: return
                player = subprocess.Popen(['pw-play', path], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                playing = player
            _, err = playing.communicate()
            if playing.returncode and generation == job:
                raise RuntimeError('Audio playback failed: '+err.decode(errors='replace').strip())
            os.unlink(path); path = None
    except Exception as e:
        with lock:
            if generation == job:
                last_error = str(e)
                print('Kokoro reader:', e, file=sys.stderr, flush=True)
                notify(str(e))
    finally:
        if path:
            try: os.unlink(path)
            except OSError: pass
        with lock:
            if generation == job:
                active = False; player = None; last_active = time.monotonic()

def idle_monitor():
    global worker
    while True:
        time.sleep(5)
        with lock:
            if not active and worker and time.monotonic()-last_active >= IDLE:
                worker.terminate(); worker = None
                print('Model unloaded after inactivity', flush=True)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def reply(self, code, data):
        b = json.dumps(data).encode()
        self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def authorized(self):
        return hmac.compare_digest(self.headers.get('Authorization',''), 'Bearer '+TOKEN)
    def do_GET(self):
        if not self.authorized(): return self.reply(403, {'error':'Unauthorized'})
        try:
            if self.path == '/status':
                with lock: data = {'loaded': bool(worker and worker.poll() is None), 'active':active, 'voice':voice(),'speed':speed(), 'languages':LANGS, 'last_error':last_error, 'load_seconds':last_load}
                return self.reply(200, data)
            self.reply(404, {'error':'Not found'})
        except Exception as e: self.reply(400, {'error':str(e)})
    def do_POST(self):
        global generation, active, last_error
        if not self.authorized(): return self.reply(403, {'error':'Unauthorized'})
        try:
            size = int(self.headers.get('Content-Length','0'))
            if size <= 0 or size > 500000: raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(size))
            if self.path == '/stop':
                stop(); return self.reply(200, {'ok':True})
            if self.path == '/speed':
                value = validate_speed(data.get('speed'))
                save_setting('speed', value)
                return self.reply(200, {'speed':value})
            if self.path == '/voice':
                v = data.get('voice')
                if v not in VOICES: raise ValueError('Voice unavailable in the installed model.')
                tmp = CONFIG/'settings.tmp'; tmp.write_text(json.dumps({'voice':v})); os.chmod(tmp,0o600); tmp.replace(CONFIG/'settings.json')
                return self.reply(200, {'voice':v})
            if self.path == '/read':
                text = data.get('text','')
                if not isinstance(text,str) or not text.strip(): raise ValueError('There is no text to read.')
                if len(text)>100000: raise ValueError('Text is too long (maximum 100,000 characters).')
                if data.get('trigger') == 'automatic' and not codex_control.enabled():
                    return self.reply(200, {'ok':True,'skipped':True})
                selected = voice()
                stop()
                with lock:
                    active = True; last_error = ''; job = generation
                threading.Thread(target=run_job, args=(text,selected,speed(),job), daemon=True).start()
                return self.reply(200, {'ok':True,'voice':selected})
            self.reply(404, {'error':'Not found'})
        except (ValueError, TypeError, json.JSONDecodeError) as e: self.reply(400, {'error':str(e)})
        except Exception as e: self.reply(500, {'error':str(e)})

if __name__ == '__main__':
    threading.Thread(target=idle_monitor, daemon=True).start()
    server = ThreadingHTTPServer(('127.0.0.1', 18765), Handler)
    print('Kokoro reader listening on 127.0.0.1:18765', flush=True)
    server.serve_forever()
