"""MPRIS controls and audio focus for one Kokoro reading."""
import sys
from threading import Event
from gi.repository import Gio, GLib

ROOT = 'org.mpris.MediaPlayer2'
PLAYER = ROOT + '.Player'
NAME = ROOT + '.kokoro'
PATH = '/org/mpris/MediaPlayer2'
PROPS = 'org.freedesktop.DBus.Properties'
DBUS = 'org.freedesktop.DBus'
BUS_PATH = '/org/freedesktop/DBus'
V = GLib.Variant

XML = f'''<node><interface name="{ROOT}">
  <method name="Raise"/><method name="Quit"/>
  <property name="CanQuit" type="b" access="read"/>
  <property name="CanRaise" type="b" access="read"/>
  <property name="HasTrackList" type="b" access="read"/>
  <property name="Identity" type="s" access="read"/>
  <property name="SupportedUriSchemes" type="as" access="read"/>
  <property name="SupportedMimeTypes" type="as" access="read"/>
</interface><interface name="{PLAYER}">
  <method name="Pause"/><method name="Play"/><method name="PlayPause"/><method name="Stop"/>
  <method name="Next"/><method name="Previous"/>
  <method name="Seek"><arg type="x" direction="in"/></method>
  <method name="SetPosition"><arg type="o" direction="in"/><arg type="x" direction="in"/></method>
  <method name="OpenUri"><arg type="s" direction="in"/></method>
  <signal name="Seeked"><arg type="x"/></signal>
  <property name="PlaybackStatus" type="s" access="read"/>
  <property name="Rate" type="d" access="readwrite"/>
  <property name="MinimumRate" type="d" access="read"/>
  <property name="MaximumRate" type="d" access="read"/>
  <property name="Volume" type="d" access="readwrite"/>
  <property name="Position" type="x" access="read"/>
  <property name="Metadata" type="a{{sv}}" access="read"/>
  <property name="CanGoNext" type="b" access="read"/>
  <property name="CanGoPrevious" type="b" access="read"/>
  <property name="CanSeek" type="b" access="read"/>
  <property name="CanPause" type="b" access="read"/>
  <property name="CanPlay" type="b" access="read"/>
  <property name="CanControl" type="b" access="read"/>
</interface></node>'''


class DesktopMedia:
    def __init__(self, control, position, volume):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.control, self.position, self.volume = control, position, volume
        self.registered = False
        self.holding = False
        self.interrupted = []
        self.props = {
            'Identity': V('s', 'Kokoro Reader'),
            'SupportedUriSchemes': V('as', []), 'SupportedMimeTypes': V('as', []),
            'PlaybackStatus': V('s', 'Stopped'), 'Metadata': V('a{sv}', {}),
            'Volume': V('d', 1.0),
        }
        for key in ('Rate', 'MinimumRate', 'MaximumRate'):
            self.props[key] = V('d', 1.0)
        for key in ('CanQuit', 'CanRaise', 'HasTrackList', 'CanGoNext', 'CanGoPrevious',
                    'CanSeek', 'CanControl', 'CanPlay', 'CanPause'):
            self.props[key] = V('b', key in ('CanControl', 'CanPlay', 'CanPause'))
        for iface in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
            self.bus.register_object(PATH, iface, self.method, self.get, self.set)

    def call(self, dest, path, iface, method, args=None):
        return self.bus.call_sync(dest, path, iface, method, args, None,
                                  Gio.DBusCallFlags.NO_AUTO_START, 650, None).unpack()

    def method(self, conn, sender, path, iface, name, args, reply):
        if iface == PLAYER and name in ('Play', 'Pause', 'PlayPause', 'Stop'):
            try:
                self.control(name)
            except Exception as error:
                reply.return_dbus_error(DBUS + '.Error.Failed', str(error))
                return
        elif name not in ('Next', 'Previous', 'Seek', 'SetPosition'):
            reply.return_dbus_error(DBUS + '.Error.NotSupported', 'Unsupported by Kokoro')
            return
        reply.return_value(None)

    def get(self, conn, sender, path, iface, prop):
        if prop == 'Position':
            return V('x', self.position())
        return self.props[prop]

    def set(self, conn, sender, path, iface, prop, value):
        if prop == 'Volume':
            level = max(0., min(1., value.unpack()))
            self.volume(level)
            self.changed(Volume=V('d', level))
            return True
        return prop == 'Rate' and value.unpack() == 1.

    def changed(self, **values):
        self.props.update(values)
        if self.registered:
            self.bus.emit_signal(None, PATH, PROPS, 'PropertiesChanged',
                                 V('(sa{sv}as)', (PLAYER, values, [])))

    def start(self, job, title):
        self.changed(PlaybackStatus=V('s', 'Playing'), Metadata=V('a{sv}', {
            'mpris:trackid': V('o', f'/org/mpris/MediaPlayer2/reading/{job}'),
            'xesam:title': V('s', title), 'xesam:artist': V('as', ['Kokoro'])}))
        if not self.registered:
            result, = self.call(DBUS, BUS_PATH, DBUS, 'RequestName', V('(su)', (NAME, 4)))
            self.registered = result in (1, 4)

    def state(self, paused):
        self.changed(PlaybackStatus=V('s', 'Paused' if paused else 'Playing'))

    def properties(self, owner):
        return self.call(owner, PATH, PROPS, 'GetAll', V('(s)', (PLAYER,)))[0]

    @staticmethod
    def track(props):
        meta = props.get('Metadata', {})
        return tuple(meta.get(k) for k in ('mpris:trackid', 'xesam:url', 'xesam:title'))

    @staticmethod
    def watch_interruption(conn, sender, path, iface, signal, args, state):
        track, overridden = state
        _, changed, _ = args.unpack()
        status = changed.get('PlaybackStatus')
        metadata = changed.get('Metadata')
        if ((status is not None and status != 'Paused') or
                (metadata is not None and DesktopMedia.track(changed) != track)):
            overridden.set()

    def take_focus(self):
        if self.holding:
            return
        self.holding = True
        names, = self.call(DBUS, BUS_PATH, DBUS, 'ListNames')
        for name in names:
            if not name.startswith(ROOT + '.'):
                continue
            instance = name[len(ROOT) + 1:].split('.')[0]
            if instance in ('kokoro', 'playerctld', 'kdeconnect'):
                continue
            try:
                owner, = self.call(DBUS, BUS_PATH, DBUS, 'GetNameOwner', V('(s)', (name,)))
                props = self.properties(owner)
                if props.get('PlaybackStatus') == 'Playing' and props.get('CanPause'):
                    track, overridden = self.track(props), Event()
                    watch = self.bus.signal_subscribe(
                        owner, PROPS, 'PropertiesChanged', PATH, PLAYER, Gio.DBusSignalFlags.NONE,
                        self.watch_interruption, (track, overridden))
                    try:
                        self.call(owner, PATH, PLAYER, 'Pause')
                    except GLib.Error:
                        self.bus.signal_unsubscribe(watch)
                        raise
                    self.interrupted.append((name, owner, track, watch, overridden))
            except GLib.Error as error:
                print(f'Kokoro: could not pause {name}: {error.message}', file=sys.stderr)

    def finish(self):
        if self.registered:
            self.changed(PlaybackStatus=V('s', 'Stopped'), Metadata=V('a{sv}', {}))
            self.call(DBUS, BUS_PATH, DBUS, 'ReleaseName', V('(s)', (NAME,)))
            self.registered = False
        for name, owner, track, watch, overridden in self.interrupted:
            self.bus.signal_unsubscribe(watch)
            if overridden.is_set():
                continue
            try:
                current, = self.call(DBUS, BUS_PATH, DBUS, 'GetNameOwner', V('(s)', (name,)))
                if current != owner:
                    continue
                props = self.properties(owner)
                if props.get('PlaybackStatus') == 'Paused' and self.track(props) == track:
                    self.call(owner, PATH, PLAYER, 'Play')
            except GLib.Error:
                continue  # The player may have exited during the reading.
        self.interrupted.clear()
        self.holding = False
