"""TempleOS's God keys, ported from Adam/God/ and Adam/ASnd.HC.

The original's oracle: each keyboard or mouse event keeps the instant it
happened (KbdMsEvtTime, in CPU cycles). The low bits of that instant, minus
the finest GOD_BAD_BITS, go into a queue; GodBits(n) takes n bits from it.
When bits run out, the original opens the "Timer/Latch/OKAY" dialog and uses
the instant of the click. Here the clock is perf_counter_ns() at the moment
the key arrives.

  F7        GodWord: a word from Vocab.DD (17 bits)
  Shift+F7  GodBiblePassage: 20 lines of the Bible starting at a line (21 bits)
  F6        GodSong: two measures x2 + two measures x2, in Play() notation
"""
import os, time
from collections import deque
from music import Music

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOD_BAD_BITS, GOD_GOOD_BITS = 4, 24

class Oracle:
    def __init__(self):
        self.queue = deque()

    @staticmethod
    def clock():
        return time.perf_counter_ns() >> GOD_BAD_BITS

    def insert(self, n=None, bits=GOD_GOOD_BITS):
        """GodBitsIns: the least significant bit goes in first."""
        n = self.clock() if n is None else n
        for _ in range(bits):
            self.queue.append(n & 1)
            n >>= 1

    def has(self, n):
        return len(self.queue) >= n

    def bits(self, n):
        r = 0
        for _ in range(n):
            r = (r << 1) + self.queue.popleft()
        return r

    def clear(self):
        self.queue.clear()

# ---------------------------------------------------------------- word and passage
_words = None
def words():
    global _words
    if _words is None:
        _words = open(os.path.join(ROOT, 'data', 'vocab.txt')).read().split()
    return _words

def word(oracle):
    return words()[oracle.bits(17) % len(words())]

# ST_BIBLE_BOOKS from Adam/God/GodBible.HC ('_' in place of the space)
BOOKS = [b.replace('_', ' ') for b in (
    'Genesis Exodus Leviticus Numbers Deuteronomy Joshua Judges Ruth '
    '1_Samuel 2_Samuel 1_Kings 2_Kings 1_Chronicles 2_Chronicles Ezra Nehemiah '
    'Esther Job Psalms Proverbs Ecclesiastes Song_of_Songs Isaiah Jeremiah '
    'Lamentations Ezekiel Daniel Hosea Joel Amos Obadiah Jonah Micah Nahum '
    'Habakkuk Zephaniah Haggai Zechariah Malachi Matthew Mark Luke John Acts '
    'Romans 1_Corinthians 2_Corinthians Galatians Ephesians Philippians '
    'Colossians 1_Thessalonians 2_Thessalonians 1_Timothy 2_Timothy Titus '
    'Philemon Hebrews James 1_Peter 2_Peter 1_John 2_John 3_John Jude '
    'Revelation').split()]
# ST_BIBLE_BOOK_LINES from Adam/God/GodBible.HC: the line (1 = first) where each book starts
BOOK_STARTS = [297, 5068, 9123, 12005, 15977, 19168, 21329, 23598, 23902, 26892, 29345, 32241,
               34961, 37633, 40756, 41671, 42963, 43605, 46190, 53793, 56267, 56966, 57332,
               61806, 66736, 67217, 71804, 73189, 73876, 74130, 74615, 74697, 74860, 75241,
               75416, 75604, 75806, 75932, 76684, 76908, 79970, 81941, 85266, 87803, 90914,
               92110, 93323, 94088, 94514, 94869, 95153, 95402, 95647, 95772, 96090, 96320,
               96440, 96500, 97370, 97687, 97976, 98163, 98506, 98552, 98597, 98684, 100111]

_bible = None
def bible():
    global _bible
    if _bible is None:
        _bible = open(os.path.join(ROOT, 'data', 'Bible.TXT'), encoding='latin1').read().splitlines()
    return _bible

def verse(line):
    """BibleLine2Verse: 'Book chap:verse' of the first numbered line from `line` on."""
    book = None
    for i in range(len(BOOKS)):
        if BOOK_STARTS[i] <= line < BOOK_STARTS[i + 1]:
            book = BOOKS[i]
    if book is None:
        return ''
    for t in bible()[line - 1:line + 40]:
        p = t.split(' ', 1)[0]
        if p[:1].isdigit() and ':' in p:
            return '%s %s' % (book, p)
    return book

def passage(oracle, n=20):
    total = min(BOOK_STARTS[-1] - 1, len(bible()))
    start = oracle.bits(21) % (total - (n - 1)) + 1
    return verse(start), bible()[start - 1:start - 1 + n]

# ---------------------------------------------------------------- song (GodSongStr)
DUR_4, DUR_8_8, DUR_3_3_3, DUR_16_16_16_16, DUR_8DOT_16, DUR_8_16_16, DUR_16_16_8 = range(7)
NORMAL = [DUR_4, DUR_4, DUR_8_8, DUR_3_3_3, DUR_16_16_16_16]

def song_str(oracle, octave=4):
    """Generator: it `yield`s whenever the queue is out of bits; returns the Play() string.

    It's GodSongStr with Normal complexity, no rests and in 4/4 (the defaults
    of the original's form). It starts by emptying the queue, like the
    FifoU8Flush there.
    """
    def bits(n):
        while not oracle.has(n):
            yield
        return oracle.bits(n)

    buf = []
    state = [octave + 1]
    buf.append(str(state[0]))

    def note(k):
        k //= 2
        target = octave if k < 3 else octave + 1
        if state[0] != target:
            state[0] = target
            buf.append(str(target))
        buf.append('G' if k == 0 else chr(k - 1 + ord('A')))

    oracle.clear()
    last = -1
    for _ in range(8):
        n = yield from bits(8)
        dur = NORMAL[n % 5]
        if dur == DUR_8_8:
            if last != DUR_8_8:
                buf.append('e')
            note((yield from bits(4)))
            note((yield from bits(4)))
        elif dur == DUR_3_3_3:
            if last != DUR_3_3_3:
                buf.append('et')
            for _ in range(3):
                note((yield from bits(4)))
        elif dur == DUR_16_16_16_16:
            if last != DUR_16_16_16_16:
                buf.append('s')
            k, k2 = (yield from bits(4)), (yield from bits(4))
            for x in (k, k2, k, k2):
                note(x)
        else:
            if last != DUR_4:
                buf.append('q')
            note((yield from bits(4)))
        last = dur
    return ''.join(buf)

def song(oracle):
    """GodSong: st1 st1 st2 st2."""
    a = yield from song_str(oracle)
    b = yield from song_str(oracle)
    return a + a + b + b

# ---------------------------------------------------------------- Play() and the PC speaker
# The Play() engine lives in music.py (the JukeBox uses the same one); these
# are kept here for the callers.
from music import RATE, wave, play  # noqa: E402,F401

def notes(st):
    return Music().notes(st)
