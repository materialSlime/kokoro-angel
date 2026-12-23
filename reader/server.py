#!/usr/bin/python3
import hmac, json, math, os, re, secrets, subprocess, sys, tempfile, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from expression import expression_for, expression_with_context, section_mood
import codex_control
import signal
import gi
gi.require_version('Gst', '1.0')
from gi.repository import GLib, Gst
from desktop_media import DesktopMedia

ROOT = Path(__file__).resolve().parent
CONFIG = Path.home()/'.config/kokoro-reader'
TOKEN = (CONFIG/'token').read_text().strip()
LANGS = {'English': ['af_heart','af_alloy','af_aoede','af_bella','af_jessica','af_kore','af_nicole','af_nova','af_river','af_sarah','af_sky','am_adam','am_echo','am_eric','am_fenrir','am_liam','am_michael','am_onyx','am_puck','am_santa','bf_alice','bf_emma','bf_isabella','bf_lily','bm_daniel','bm_fable','bm_george','bm_lewis'], 'Chinese (Mandarin)': ['zf_xiaobei','zf_xiaoni','zf_xiaoxiao','zf_xiaoyi','zm_yunjian','zm_yunxi','zm_yunxia','zm_yunyang'], 'Spanish': ['ef_dora','em_alex','em_santa'], 'French': ['ff_siwis'], 'Italian': ['if_sara','im_nicola'], 'Portuguese (Brazil)': ['pf_dora','pm_alex','pm_santa']}
VOICES = {v for group in LANGS.values() for v in group}
lock = threading.RLock()
playback_changed = threading.Condition(lock)
desktop = None
paused = False
elapsed_us = 0
output_volume = 1.0
worker = None
player = None
generation = 0
last_active = time.monotonic()
active = False
active_kind = None
active_source = None
preview_id = None
expression = 'neutral'
last_error = ''
last_load = None
IDLE = 600

def notify(message):
    subprocess.Popen(['notify-send', 'Kokoro reader', message], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def read_settings():
    try:
        data = json.loads((CONFIG/'settings.json').read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def voice():
    v = read_settings().get('voice', 'af_heart')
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

def position():
    with lock:
        if player is not None:
            ok, ns = player.query_position(Gst.Format.TIME)
            if ok:
                return elapsed_us + max(0, ns // 1000)
        return elapsed_us

def set_volume(level):
    global output_volume
    with lock:
        output_volume = level
        if player is not None:
            player.set_property('volume', level)

def media_control(action):
    global paused
    with lock:
        if not active:
            return
        if action == 'Stop':
            stop()
            return
        want_pause = action == 'Pause' or (action == 'PlayPause' and not paused)
        if paused == want_pause:
            return
        if player is not None:
            state = Gst.State.PAUSED if want_pause else Gst.State.PLAYING
            if player.set_state(state) == Gst.StateChangeReturn.FAILURE:
                stop()
                raise RuntimeError('Could not change speech playback state.')
        paused = want_pause
        playback_changed.notify_all()
        if desktop:
            desktop.state(paused)

def stop(replacing=False):
    global generation, worker, player, active, active_kind, active_source, preview_id, last_active, expression, paused, elapsed_us
    with lock:
        generation += 1
        if player is not None:
            player.set_state(Gst.State.NULL)
            player = None
        if active and worker is not None:
            if worker.poll() is None:
                worker.kill()
            worker = None
        active = paused = False
        elapsed_us = 0
        active_kind = active_source = preview_id = None
        expression = 'neutral'
        playback_changed.notify_all()
        if desktop and not replacing:
            desktop.finish()
        last_active = time.monotonic()

def play_chunk(path, job, mood):
    global player, elapsed_us, expression
    with playback_changed:
        playback_changed.wait_for(lambda: generation != job or not paused)
        if generation != job:
            return
        expression = mood
        output = Gst.ElementFactory.make('playbin')
        output.set_property('uri', Path(path).as_uri())
        output.set_property('volume', output_volume)
        output.set_property('audio-sink', Gst.ElementFactory.make('pulsesink'))
        bus = output.get_bus()
        if desktop:
            desktop.take_focus()
        player = output
    try:
        with lock:
            if generation != job:
                return
            state = Gst.State.PAUSED if paused else Gst.State.PLAYING
            if output.set_state(state) == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError('Could not start speech playback.')
        while True:
            msg = bus.timed_pop_filtered(200 * Gst.MSECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            with lock:
                if generation != job:
                    return
                if msg is not None:
                    if msg.type == Gst.MessageType.ERROR:
                        raise RuntimeError(msg.parse_error()[0].message)
                    elapsed_us = position()
                    return
    finally:
        with lock:
            output.set_state(Gst.State.NULL)
            if player is output:
                player = None

ABBREVIATIONS = {
    'dr.': 'Doctor', 'mr.': 'Mister', 'mrs.': 'Missus', 'ms.': 'Miz',
    'prof.': 'Professor', 'e.g.': 'for example', 'i.e.': 'that is',
}
ABBREVIATION = re.compile(
    r'(?<![\w./@-])(' + '|'.join(map(re.escape, ABBREVIATIONS)) + r')(\.*)(?![\w./@-])', re.I
)


def expand_abbreviation(match):
    key = match.group(1).lower()
    words = ABBREVIATIONS[key]
    # An additional sentence stop after an abbreviation needs only one period.
    if match.group(2):
        return words + '.'
    if key in ('e.g.', 'i.e.') and re.match(r'[ \t]*(?:\n|$)', match.string[match.end():]):
        return words + '.'
    return words


def chunks(text):
    # Small chunks start playback sooner and stay below the model's token limit.
    text = ABBREVIATION.sub(expand_abbreviation, text)
    parts = re.split(r'(?<=[.!?。！？])\s+|\n+', text.strip())
    out = []
    for part in parts:
        part = part.strip()
        # Kokoro can generate audible noise for a period with no spoken text.
        if re.fullmatch(r'[.\s…]+', part):
            continue
        while len(part) > 300:
            cut = part.rfind(' ', 0, 300)
            if cut < 80:
                # Prefer a whole reference over splitting a URL or path at character 300.
                end = part.find(' ', 300)
                token = part[cut + 1:end if end >= 0 else None]
                if not re.search(r'[./_]', token):
                    cut = 300
                elif cut < 0:
                    if end < 0:
                        break
                    cut = end
            out.append(part[:cut].strip()); part = part[cut:].strip()
        if part: out.append(part)
    return out

def speech_chunks(text, *, group=False):
    """Return spoken chunks with optional explicit emotion-section cues."""
    result, mood = [], None
    for line in text.splitlines():
        # Strip Markdown heading markers before splitting plain selections and clipboard text.
        line = line.strip()
        if re.match(r'^#{1,6}(?:\s|$)', line):
            line = re.sub(r'\s+#+$', '', line)
            line = re.sub(r'^#{1,6}(?:\s+|$)', '', line)
        heading = section_mood(line)
        if heading is not None:
            mood = heading
            continue
        parts = chunks(line)
        if group:
            parts = group_sentences(parts, mood)
        result.extend((part, mood) for part in parts)
    return result


def group_sentences(parts, mood):
    """Keep short sentences together within a line and a single expression."""
    grouped = []
    for part in parts:
        if grouped and grouped[-1].endswith('.') and len(grouped[-1]) + len(part) < 160:
            if mood is not None or expression_for(grouped[-1]) == expression_for(part):
                grouped[-1] += ' ' + part
                continue
        grouped.append(part)
    return grouped


SPOKEN_REFERENCE = re.compile(
    r'(?P<url>(?:https?://|www\.)[^\s<>"\x27]+)'
    r'|(?<![\w./])(?P<whole>[0-9]+)\.(?P<fraction>[0-9]+)(?![\w/]|\.\w)'
    r'|(?<=\w)\.py(?:\.$|(?=$|[\s,;:!?)\]"\x27]))',
    re.I,
)


def pronounce_reference(match):
    if match['url']:
        # Keep sentence punctuation outside the address.
        address = re.sub(r'(?<=\w)\.(?=\w)', ' dot ', match['url'])
        scheme, separator, rest = address.partition('://')
        if separator:
            return ' '.join(scheme.upper()) + separator + rest
        return address
    if match['fraction']:
        return match['whole'] + ' point ' + ' '.join(match['fraction'])
    # Kokoro reads the Python extension as "pie" without a letter break.
    return ' dot P Y'


def synthesis_text(part):
    return SPOKEN_REFERENCE.sub(pronounce_reference, part)


def synthesize(part, selected, selected_speed, job, path):
    global worker, last_load
    with lock:
        if generation != job:
            return
        needs_load = worker is None or worker.poll() is not None
        if needs_load:
            env = os.environ.copy()
            env['DISABLE_MANGOHUD'] = '1'
            env['LD_LIBRARY_PATH'] = str(ROOT/'runtime/lib')
            env['ESPEAK_DATA_PATH'] = str(ROOT/'runtime/share/kokopop')
            worker = subprocess.Popen([sys.executable, str(ROOT/'worker.py')], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, text=True, env=env)
        current = worker
    if needs_load:
        line = current.stdout.readline()
        if not line:
            raise RuntimeError('Model worker exited during startup; check the service logs.')
        ready = json.loads(line)
        if 'error' in ready:
            raise RuntimeError(ready['error'])
        with lock:
            if generation != job:
                return
            last_load = ready['load_seconds']
    with lock:
        if generation != job:
            return
        current.stdin.write(json.dumps({'text': synthesis_text(part), 'voice': selected,
                                        'speed': selected_speed, 'path': str(path)})+'\n')
        current.stdin.flush()
    line = current.stdout.readline()
    if not line:
        raise RuntimeError('Model worker stopped unexpectedly; check the service logs.')
    result = json.loads(line)
    if 'error' in result:
        raise RuntimeError(result['error'])


def run_job(text, selected, selected_speed, job):
    global player, active, active_kind, active_source, preview_id, last_active, last_error, expression, paused
    try:
        previous_expression, neutral_count = 'neutral', 0
        parts = iter(speech_chunks(text, group=False))
        current = next(parts, None)
        if current is None:
            return
        with (tempfile.TemporaryDirectory(prefix='kokoro-', dir=os.environ.get('XDG_RUNTIME_DIR')) as folder,
              ThreadPoolExecutor(max_workers=1) as executor):
            path = Path(folder) / '0.wav'
            synthesize(current[0], selected, selected_speed, job, path)
            while current is not None:
                with playback_changed:
                    playback_changed.wait_for(lambda: generation != job or not paused)
                    if generation != job:
                        return
                part, explicit_mood = current
                if explicit_mood is not None:
                    mood, neutral_count = explicit_mood, 0
                else:
                    mood, neutral_count = expression_with_context(part, previous_expression, neutral_count)
                previous_expression = mood
                following = next(parts, None)
                if following is not None:
                    next_path = Path(folder) / ('1.wav' if path.name == '0.wav' else '0.wav')
                    pending = executor.submit(synthesize, following[0], selected, selected_speed, job, next_path)
                play_chunk(path, job, mood)
                path.unlink(missing_ok=True)
                if following is None:
                    break
                pending.result()
                current, path = following, next_path
    except Exception as e:
        with lock:
            if generation == job:
                last_error = str(e)
                print('Kokoro reader:', e, file=sys.stderr, flush=True)
                notify(str(e))
    finally:
        with lock:
            if generation == job:
                active = paused = False; active_kind = None; active_source = None; preview_id = None; expression = 'neutral'; player = None; last_active = time.monotonic()
                if desktop: desktop.finish()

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
                with lock: data = {'loaded': bool(worker and worker.poll() is None), 'active':active, 'paused':paused, 'active_kind':active_kind, 'active_source':active_source, 'expression':expression, 'voice':voice(), 'speed':speed(), 'languages':LANGS, 'last_error':last_error, 'load_seconds':last_load}
                return self.reply(200, data)
            self.reply(404, {'error':'Not found'})
        except Exception as e: self.reply(400, {'error':str(e)})
    def do_POST(self):
        global generation, active, active_kind, active_source, preview_id, last_error, expression
        if not self.authorized(): return self.reply(403, {'error':'Unauthorized'})
        try:
            size = int(self.headers.get('Content-Length','0'))
            if size <= 0 or size > 500000: raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(size))
            if self.path == '/stop':
                stop(); return self.reply(200, {'ok':True})
            if self.path == '/stop-preview':
                with lock:
                    if active and active_kind == 'preview' and data.get('preview_id') == preview_id:
                        stop()
                return self.reply(200, {'ok': True})
            if self.path in ('/stop-automatic', '/stop-codex'):
                with lock:
                    matches = ((self.path == '/stop-automatic' and active_kind == 'automatic') or
                               (self.path == '/stop-codex' and active_kind == 'automatic' and active_source == 'codex'))
                    if active and matches: stop()
                return self.reply(200, {'ok': True})
            if self.path == '/voice':
                v = data.get('voice')
                if v not in VOICES: raise ValueError('Voice unavailable in the installed model.')
                save_setting('voice', v)
                return self.reply(200, {'voice':v})
            if self.path == '/speed':
                value = validate_speed(data.get('speed'))
                save_setting('speed', value)
                return self.reply(200, {'speed':value})
            if self.path == '/preview':
                selected = data.get('voice')
                if selected not in VOICES: raise ValueError('Voice unavailable in the installed model.')
                prefix, _, name = selected.partition('_')
                samples = {'z': '你好，很高兴认识你。这是我的声音。',
                           'e': 'Hola, mucho gusto. Así suena mi voz.',
                           'f': 'Bonjour, enchantée. Voici le son de ma voix.',
                           'i': 'Ciao, piacere di conoscerti. Questa è la mia voce.',
                           'p': 'Olá, muito prazer. Esta é a minha voz.'}
                text = samples.get(prefix[0], f"Hello, I'm {name.replace('_', ' ').title()}. This is how I sound.")
                selected_speed = speed()
                with lock:
                    if active and active_kind != 'preview':
                        return self.reply(409, {'error': 'Stop or finish the current reading to hear a sample.'})
                    stop(replacing=True)
                    active = True; active_kind = 'preview'; active_source = None; preview_id = secrets.token_urlsafe(16)
                    expression = 'neutral'; last_error = ''; job = generation; this_preview = preview_id
                    if desktop: desktop.start(job, "Voice preview")
                threading.Thread(target=run_job, args=(text, selected, selected_speed, job), daemon=True).start()
                return self.reply(200, {'ok': True, 'preview_id': this_preview})
            if self.path == '/read':
                text = data.get('text','')
                if not isinstance(text,str) or not text.strip(): raise ValueError('There is no text to read.')
                if len(text)>100000: raise ValueError('Text is too long (maximum 100,000 characters).')
                parts = speech_chunks(text, group=False)
                if not parts: raise ValueError('There is no spoken text to read.')
                source = data.get('source')
                if source is not None and (not isinstance(source, str) or len(source) > 80):
                    raise ValueError('Source must be a short string.')
                # Older Codex hooks only supplied source. Other existing clients
                # remain manual unless they explicitly identify an automatic trigger.
                trigger = data.get('trigger', 'automatic' if source == 'codex' else 'manual')
                if trigger not in ('automatic', 'manual'):
                    raise ValueError('Trigger must be automatic or manual.')
                selected = voice()
                selected_speed = speed()
                with lock:
                    if trigger == 'automatic' and not codex_control.enabled():
                        return self.reply(200, {'ok': True, 'skipped': True})
                    if active and trigger == 'automatic' and source == 'codex':
                        # Only a completed response may replace Codex progress.
                        if (active_kind != 'automatic' or active_source != 'codex'
                                or data.get('phase') == 'commentary'):
                            return self.reply(200, {'ok': True, 'skipped': True})
                    stop(replacing=True)
                    active = True; active_kind = 'automatic' if trigger == 'automatic' else 'read'; active_source = source; expression = parts[0][1] if parts[0][1] is not None else expression_for(parts[0][0]); last_error = ''; job = generation
                    if desktop: desktop.start(job, "Reading aloud")
                threading.Thread(target=run_job, args=(text,selected,selected_speed,job), daemon=True).start()
                return self.reply(200, {'ok':True,'voice':selected,'speed':selected_speed})
            self.reply(404, {'error':'Not found'})
        except (ValueError, TypeError, json.JSONDecodeError) as e: self.reply(400, {'error':str(e)})
        except Exception as e: self.reply(500, {'error':str(e)})

if __name__ == '__main__':
    Gst.init(None)
    try:
        desktop = DesktopMedia(media_control, position, set_volume)
    except GLib.Error as error:
        print('Desktop media controls unavailable:', error.message, file=sys.stderr)
    threading.Thread(target=idle_monitor, daemon=True).start()
    server = ThreadingHTTPServer(('127.0.0.1', 18765), Handler)
    print('Kokoro reader listening on 127.0.0.1:18765', flush=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    loop = GLib.MainLoop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, loop.quit)
    try:
        loop.run()
    finally:
        server.shutdown()
        stop()
