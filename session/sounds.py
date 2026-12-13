#!/usr/bin/env python3
"""Sounds: the session's events played on the PC speaker.

The original only has a handful of sounds: Beep() when something goes wrong,
and the God Song (F6). Here each session event has one, written the way
TempleOS writes music, a Play() string (music.py): "5sCEGe6C" is C, E and G
of octave 5 as sixteenths, then a high C as an eighth.

In theme.json:
  "sounds": {"on": true, "volume": 12, "login": "chime", "lock": "5sGeC",
             "workspace": "", "unlock": "night.HC"}

Each event takes one of:
  a name from the list below (LIBRARY): chime, beep, tick...
  Play() notes, like "5sCEGe6C" (any text that isn't a name)
  a Psalmody song, "name.HC": one from the JukeBox folder
    (~/.local/share/templeos/Psalmody, where F6's <Save> also puts the God
    Songs) or a full path. It plays for "song_seconds" (4 by default).
  "" for silence
An event left out of theme.json gets its default (DEFAULTS).
volume goes from 1 to 50 (percent of the square wave's full height; the
JukeBox plays at 12). "on": false silences everything.

Usage:
  sounds.py                     what each event plays
  sounds.py EVENT [SOUND]       shows or changes one event's sound
  sounds.py EVENT default       back to the default
  sounds.py play EVENT|SOUND    plays it now
  sounds.py on | off
  sounds.py volume [N]
  sounds.py list                the named sounds and the songs
"""
import json, os, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import music, palette

# the events, in the order Settings and the help show them
EVENTS = [
    ('login', 'entering the session'),
    ('logout', 'Log Out, before it closes'),
    ('lock', 'the screen locks'),
    ('unlock', 'the right password'),
    ('notification', 'a notification arrives'),
    ('critical', 'a critical one arrives'),
    ('volume-keys', 'the volume keys'),
    ('workspace', 'another workspace (C: D:...)'),
]
NAMES = [e for e, _ in EVENTS]

# named sounds; "beep" is the original's Beep(), Snd(62) for half a second
# (62 is a B; "q." at the default tempo lasts 0.6 s, 0.54 of it sounding)
LIBRARY = {
    'beep': '4q.B',
    'blip': '6sE',
    'tick': '6sC',
    'tock': '5sA',
    'chime': '5sCEGe6C',
    'farewell': '6sC5GEeC',
    'open': '5sCeG',
    'close': '5sGeC',
    'amen': '4qFhE',
    'alarm': '5sAFAFAF',
    'fanfare': '4eCEGq5C',
}
DEFAULTS = {
    'login': 'chime', 'logout': 'farewell', 'lock': 'close', 'unlock': 'open',
    'notification': 'blip', 'critical': 'beep', 'volume-keys': 'tock', 'workspace': 'tick',
}
VOLUME, SONG_SECONDS = 12, 4
VOLUME_MAX = 50
# the same event again sooner than this doesn't sound (a burst of
# notifications, a held volume key repeating)
SPACING = {'notification': 2.0, 'critical': 2.0}
SPACING_DEFAULT = 0.12

HELP = """Sound: what the session plays on each event.
Written the way TempleOS writes music, Play():
octave digit, duration (w h q e s), notes A-G
with # or b. "5sCEGe6C" is C E G as sixteenths
in octave 5, then a high C as an eighth.

Usage:
  Sound                  each event and its sound
  Sound EVENT            plays that event's sound
  Sound EVENT SOUND      changes it
  Sound EVENT default    back to the default
  Sound EVENT none       silence
  Sound play SOUND       tries a sound
  Sound on | off         all of them
  Sound volume [1-50]    how loud (12 by default)
  Sound list             named sounds and songs
  Sound --help           this help

SOUND is a name from Sound list, Play() notes,
or a JukeBox song (name.HC): those play for
4 s. F6's <Save> puts God Songs in the JukeBox.

EVENT:
%s

Examples:
  Sound login fanfare
  Sound lock 4eGEC
  Sound unlock OhGreat.HC
  Sound workspace none

Saved in the "sounds" section of
  %s
which can also be edited by hand."""

def show_help(out=sys.stdout):
    path = palette.theme_file().replace(os.path.expanduser('~'), '~', 1)
    events = '\n'.join('  %-13s %s' % e for e in EVENTS)
    print(HELP % (events, path), file=out)

# ---------------------------------------------------------------- reading
def options(theme=None):
    """theme.json's "sounds" with the defaults filled in. ValueError if wrong."""
    if theme is None:
        theme = palette.read_theme()
    s = theme.get('sounds')
    if s is None:
        s = {}
    if not isinstance(s, dict):
        raise ValueError('"sounds" in theme.json must be an object, like {"on": true}')
    o = {'on': s.get('on', True), 'volume': s.get('volume', VOLUME),
         'song_seconds': s.get('song_seconds', SONG_SECONDS)}
    if not isinstance(o['on'], bool):
        raise ValueError('sounds: "on" must be true or false')
    for key, top in (('volume', VOLUME_MAX), ('song_seconds', 60)):
        if not isinstance(o[key], (int, float)) or not 0 < o[key] <= top:
            raise ValueError('sounds: "%s" goes from 1 to %d' % (key, top))
    for e in NAMES:
        v = s.get(e, DEFAULTS[e])
        if v is None:
            v = ''
        if not isinstance(v, str):
            raise ValueError('sounds: "%s" must be text (a name, notes or a song)' % e)
        o[e] = v
    unknown = set(s) - set(NAMES) - {'on', 'volume', 'song_seconds'}
    if unknown:
        raise ValueError('sounds: "%s" is not an event (there are: %s)'
                         % (sorted(unknown)[0], ', '.join(NAMES)))
    return o

def song_path(value):
    """The file of a "name.HC" value, or None if it isn't a song."""
    if not value.endswith('.HC'):
        return None
    path = os.path.expanduser(value)
    if os.sep in value:
        return path
    import psalmody
    return os.path.join(psalmody.FOLDER, value)

def notes_ok(st):
    """Play() goes over anything, so this only checks that some note sounds."""
    try:
        return any(f for f, *_ in music.Music().notes(st))
    except (IndexError, ValueError):
        return False

def describe(value):
    """For the listing: what a value is."""
    if not value:
        return 'silence'
    if value in LIBRARY:
        return '%s (%s)' % (value, LIBRARY[value])
    p = song_path(value)
    if p:
        return value + ('' if os.path.isfile(p) else '  (song not found)')
    return value if notes_ok(value) else value + '  (no note in it)'

def duration(value, o):
    """How long it lasts, in seconds (logout waits for it)."""
    if not value:
        return 0.0
    if song_path(value):
        return float(o['song_seconds'])
    st = LIBRARY.get(value, value)
    try:
        return sum(on + off for _, on, off, _ in music.Music().notes(st))
    except (IndexError, ValueError):
        return 0.0

# ---------------------------------------------------------------- playing
_last = {}

def _log(event, value):
    log = os.environ.get('TEMPLEOS_SOUND_LOG')
    if log:
        try:
            with open(log, 'a') as f:
                f.write('%s %s\n' % (event, value))
        except OSError:
            pass

def play_value(value, o, event='-'):
    """Plays in the background. Returns how long it lasts."""
    if not value:
        return 0.0
    _log(event, value)
    amp = o['volume'] / 100.0
    path = song_path(value)
    if path:
        import psalmody
        try:
            song = psalmody.Song(path)
        except OSError as e:
            print('sounds: %s: %s' % (value, e.strerror), file=sys.stderr)
            return 0.0
        player = music.Player(song.operations(), volume=amp)
        threading.Timer(o['song_seconds'], player.stop).start()
        return float(o['song_seconds'])
    st = LIBRARY.get(value, value)
    music.play(st, amp)
    return duration(st, o)

def play(event):
    """An event happened: plays its sound if it has one. Never raises.

    Reads theme.json every time (a few hundred bytes), so a change made in
    Settings or with Sound is heard on the next event, without restarting.
    """
    try:
        o = options()
    except (ValueError, OSError) as e:
        print('sounds:', e, file=sys.stderr)
        return 0.0
    if not o['on']:
        return 0.0
    if event == 'critical' and os.environ.get('TEMPLEOS_BEEP') == '0':
        return 0.0    # the older switch, from before there were sounds
    now = time.monotonic()
    if now - _last.get(event, -99) < SPACING.get(event, SPACING_DEFAULT):
        return 0.0
    _last[event] = now
    try:
        return play_value(o[event], o, event)
    except Exception as e:   # a sound never takes a program down
        print('sounds: %s: %s' % (event, e), file=sys.stderr)
        return 0.0

# ---------------------------------------------------------------- command line
def write(change):
    theme = palette.read_theme()
    s = dict(theme.get('sounds') or {})
    change(s)
    if s:
        theme['sounds'] = s
    else:
        theme.pop('sounds', None)
    options(theme)     # ValueError before writing anything wrong
    os.makedirs(palette.config_dir(), exist_ok=True)
    palette._write(palette.theme_file(), json.dumps(theme, indent=2, ensure_ascii=False) + '\n')

def songs():
    import psalmody
    try:
        psalmody.prepare()
        return [os.path.basename(s.path) for s in psalmody.list_songs()]
    except OSError:
        return []

def check(value):
    """The value as it will be saved, or ValueError."""
    if value in ('none', ''):
        return ''
    if value in LIBRARY:
        return value
    p = song_path(value)
    if p:
        if not os.path.isfile(p):
            raise ValueError('could not find the song %s (Sound list shows them)' % value)
        return value
    if not notes_ok(value):
        raise ValueError('"%s" is not a sound name and has no note in it '
                         '(Sound --help explains the notes)' % value)
    return value

def main(a):
    if a and a[0] in ('-h', '--help', 'help'):
        show_help()
        return 0
    try:
        o = options()
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    wait = lambda seconds: time.sleep(min(seconds, 10) + 0.2)  # paplay runs in a thread
    if not a:
        print('sounds %s, volume %d' % ('on' if o['on'] else 'off', o['volume']))
        for e, what in EVENTS:
            print('  %-13s %s' % (e, describe(o[e])))
        return 0
    if a == ['list']:
        print('Named sounds:')
        for n, st in LIBRARY.items():
            print('  %-9s %s' % (n, st))
        s = songs()
        if s:
            print('Songs (JukeBox):')
            for n in s:
                print('  ' + n)
        return 0
    if a[0] in ('on', 'off') and len(a) == 1:
        write(lambda s: s.__setitem__('on', a[0] == 'on'))
        return 0
    if a[0] == 'volume':
        if len(a) == 1:
            print(o['volume'])
            return 0
        try:
            v = int(a[1])
        except ValueError:
            v = 0
        if not 1 <= v <= VOLUME_MAX:
            print('volume goes from 1 to %d' % VOLUME_MAX, file=sys.stderr)
            return 1
        write(lambda s: s.__setitem__('volume', v))
        wait(play_value('tock', dict(o, volume=v)))
        return 0
    if a[0] == 'play' and len(a) == 2:
        value = o[a[1]] if a[1] in NAMES else a[1]
        try:
            value = check(value)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        wait(play_value(value, o))
        return 0
    if a[0] in NAMES and len(a) <= 2:
        e = a[0]
        if len(a) == 1:
            print(describe(o[e]))
            wait(play_value(o[e], o, e))
            return 0
        if a[1] == 'default':
            write(lambda s: s.pop(e, None))
            value = DEFAULTS[e]
        else:
            try:
                value = check(a[1])
            except ValueError as err:
                print(err, file=sys.stderr)
                return 1
            write(lambda s: s.__setitem__(e, value))
        wait(play_value(value, o, e))
        return 0
    print('did not understand: %s' % ' '.join(a), file=sys.stderr)
    show_help(sys.stderr)
    return 2

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
