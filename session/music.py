"""TempleOS's Play() (Adam/ASnd.HC) and the PC speaker.

In the original the music state (octave, duration, tempo, staccato) lives in
`music`, a global variable, and survives from one Play() to the next: a Play
that starts with "eB" plays an eighth note in the octave the previous one
left. That's why the state here is an object, `Music`, that the whole song
shares.

The lyrics go along: Play(notes, words) splits the words at \\0 and writes
word i when note i starts (LstSub). The `Player` sends the sound to
PipeWire/PulseAudio and hands over each word at the instant its note sounds.
"""
import array, queue, subprocess, threading, time

RATE = 44100
NOTE_MAP = [0, 2, 3, 5, 7, 8, 10]   # music.note_map: A B C D E F G in semitones from A

class Music:
    """CMusicGlbls. reset() is MusicSettingsRst."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.octave, self.dur, self.tempo, self.staccato = 4, 1.0, 2.5, 0.9

    def notes(self, st):
        """(frequency, on_s, off_s, tie) of each note in the string.

        Same order as Play()'s loop: tie '(', measure 'M', octave, duration;
        then the note letter, flat/sharp. A letter outside A-G (the 'R' in the
        Psalmody songs) is a rest: ona 0, no sound.
        """
        i, r = 0, []
        while i < len(st):
            tie = False
            while True:
                before = i
                if st[i] == '(':
                    tie = True; i += 1
                else:
                    while i < len(st) and st[i] == 'M':
                        i += 1
                        while i < len(st) and (st[i].isdigit() or st[i] == '/'):
                            i += 1
                    while i < len(st) and st[i].isdigit():
                        self.octave = int(st[i]); i += 1
                    while i < len(st) and st[i] in 'whqest.':
                        self.dur = {'w': 4.0, 'h': 2.0, 'q': 1.0, 'e': 0.5, 's': 0.25,
                                    't': 2.0 * self.dur / 3.0, '.': 1.5 * self.dur}[st[i]]
                        i += 1
                if i == before or i >= len(st):
                    break
            if i >= len(st):
                break
            n = ord(st[i]) - ord('A'); i += 1
            ona = 0
            if 0 <= n < 7:
                n, o = NOTE_MAP[n], self.octave
                if i < len(st) and st[i] == 'b':
                    n -= 1; i += 1
                    if n == 2: o -= 1
                elif i < len(st) and st[i] == '#':
                    n += 1; i += 1
                    if n == 3: o += 1
                ona = (o + 1) * 12 + n if n < 3 else o * 12 + n   # Note2Ona
            d = self.dur / self.tempo
            r.append((frequency(ona), d * self.staccato, d * (1 - self.staccato), tie))
        return r

def frequency(ona):
    """Ona2Freq: ona 60 is the 440 Hz A; 0 is silence."""
    return 440.0 / 32 * 2 ** (ona / 12.0) if ona else 0.0

class Wave:
    """A continuous square wave, like Snd() programming the speaker's PIT.

    The phase carries from one note to the next; with a tie the note keeps
    sounding during the time it would be off.
    """
    def __init__(self, volume=0.12):
        self.a = int(32767 * volume)
        self.phase = 0.0

    def samples(self, freq, seconds):
        n = int(seconds * RATE)
        if not freq or n <= 0:
            return bytes(2 * max(n, 0))
        step, f0, a = freq / RATE, self.phase, self.a
        buf = array.array('h', (a if (f0 + k * step) % 1.0 < 0.5 else -a for k in range(n)))
        self.phase = (f0 + n * step) % 1.0
        return buf.tobytes()

def wave(st, volume=0.12):
    """The whole string at once, with MusicSettingsRst's initial state."""
    m, w, r = Music(), Wave(volume), bytearray()
    for freq, on, off, tie in m.notes(st):
        r += w.samples(freq, on)
        r += w.samples(freq if tie else 0, off)
    return bytes(r)

def play(st, volume=0.12):
    """Plays in the background and forgets about it (God Song, sounds.py)."""
    def task():
        try:
            p = subprocess.Popen(['paplay', '--raw', '--format=s16le', '--rate=%d' % RATE,
                                  '--channels=1'], stdin=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL)
            p.communicate(wave(st, volume))
        except OSError:
            pass
    threading.Thread(target=task, daemon=True).start()

def beep():
    """The original's Beep: Snd(62) for half a second."""
    play_freq(frequency(62), 0.5)

def play_freq(freq, seconds):
    def task():
        try:
            p = subprocess.Popen(['paplay', '--raw', '--format=s16le', '--rate=%d' % RATE,
                                  '--channels=1'], stdin=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL)
            p.communicate(Wave().samples(freq, seconds))
        except OSError:
            pass
    threading.Thread(target=task, daemon=True).start()

class Player:
    """Plays a song program and hands over the events (words etc.) at the right time.

    `program` is an iterable of operations (see psalmody.Song.operations): it
    may be endless, like the songs' `while (!ScanKey)`. A thread makes the
    sound note by note and writes it to pacat, never more than AHEAD seconds
    in front of the clock, so stopping is immediate and the lyrics don't get
    ahead of the sound. Each event goes into a queue with the time it should
    show up; whoever draws calls `ready()` every now and then.
    """
    AHEAD = 0.12     # how much sound is written ahead of the clock
    LATENCY = 0.05   # pacat's --latency-msec: what is written now sounds this much later
    BLOCK = 441      # 10 ms per write

    def __init__(self, program, volume=0.12):
        self.program = program
        self.wave = Wave(volume)
        self.music = Music()
        self.events = queue.Queue()
        self.stopped = threading.Event()
        try:
            self.out = subprocess.Popen(
                ['pacat', '--playback', '--raw', '--format=s16le', '--rate=%d' % RATE,
                 '--channels=1', '--latency-msec=%d' % (self.LATENCY * 1000),
                 '--client-name=JukeBox', '--stream-name=Psalmody'],
                stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self.out = None  # without pacat the lyrics run alone, at the same pace
        self.t0 = None
        self.sample = 0
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.out:
            try:
                self.out.kill()
            except OSError:
                pass

    def _drop_out(self):
        p, self.out = self.out, None
        if p:
            try:
                p.stdin.close()
            except OSError:
                pass
            p.wait()

    def ready(self):
        """Events whose time has come, in order."""
        r, now = [], time.monotonic()
        while True:
            try:
                ev = self.events.queue[0]
            except IndexError:
                break
            if ev[0] > now:
                break
            r.append(self.events.get_nowait()[1:])
        return r

    def _time(self):
        return self.t0 + self.sample / RATE + self.LATENCY

    def _event(self, *ev):
        self.events.put((self._time(),) + ev)

    def _write(self, data):
        for i in range(0, len(data), 2 * self.BLOCK):
            if self.stopped.is_set():
                return
            wait = self.t0 + self.sample / RATE - self.AHEAD - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            block = data[i:i + 2 * self.BLOCK]
            if self.out:
                try:
                    self.out.stdin.write(block)
                    self.out.stdin.flush()
                except (ValueError, OSError):   # pacat died or found no server
                    self._drop_out()
            self.sample += len(block) // 2

    def _run(self):
        self.t0 = time.monotonic()
        try:
            for op in self.program:
                if self.stopped.is_set():
                    break
                kind = op[0]
                if kind == 'play':
                    _, st, words = op
                    for i, (freq, on, off, tie) in enumerate(self.music.notes(st)):
                        if self.stopped.is_set():
                            break
                        if words and i < len(words) and words[i]:
                            self._event('text', words[i])
                        self._write(self.wave.samples(freq, on))
                        self._write(self.wave.samples(freq if tie else 0, off))
                elif kind == 'reset':
                    self.music.reset()
                elif kind == 'tempo':
                    self.music.tempo = op[1]
                elif kind == 'staccato':
                    self.music.staccato = op[1]
                else:  # text, colors, reward: only for whoever draws
                    self._event(*op)
        finally:
            self._event('end')
            self._drop_out()
