"""Measures the sound that is playing, for the moving picture on the playing screen.

muOS's sound server, PipeWire, passes a copy of its output to pw-record, which runs only while
the picture is on the screen.
"""

import array
import cmath
import math
import operator
import os
import subprocess
import sys
import threading
import time

# What can be chosen, with the names in the menu.
KINDS = {"bars": "10 bands", "bars31": "31 bands", "level": "Level meter", "wave": "Waveform", "scope": "Oscilloscope",
         "scope_xy": "Oscilloscope XY", "off": "Off"}
RATE = 22050
WINDOW = 1024                       # samples looked at each time, about 1/20 second
SIZE = 512                          # samples in the frequency measurement
POINTS = 149                        # points along the waveform
GHOSTS = 6                          # older waveforms that fade away behind the newest
HOLD = 1.5                          # seconds a level peak stays before it sinks
RANGE = 48                          # decibels from the bottom of the level meter to its top
# The oscilloscope shows a 25th of a second as a ring of so many points, each of four samples. The last ones fade into
# what is right before the first, so that the ring closes.
RING, SEAM, TRACES = 220, 36, 4
# It opens from its middle: fully at the loudest of the last while, and not at all at so many decibels less.
SHUT = 30
HALF = .07                          # seconds in which it closes by half when nothing plays
APART = 6                           # how many times larger XY can show what is different between the two sides
EDGES = [40 * 250 ** (n / 10) for n in range(11)]       # ten bands, 40 Hz to 10 kHz
COMMAND = ["pw-record", "--format=s16", f"--rate={RATE}", "--channels=2", "--latency=40ms",
           "-P", "stream.capture.sink=true", "-"]

_COS = [math.cos(2 * math.pi * n / RING) for n in range(RING)]
_SIN = [math.sin(2 * math.pi * n / RING) for n in range(RING)]
_LATE = [(n / SEAM) ** 2 * (3 - 2 * n / SEAM) for n in range(SEAM)]
_HANN = [0.5 - 0.5 * math.cos(2 * math.pi * i / (SIZE - 1)) for i in range(SIZE)]
_TURNS = {n: [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)]
          for n in (2 ** p for p in range(1, 10))}


def _bins():
    out, low = [], 1
    for edge in EDGES[1:]:
        high = max(low + 1, round(edge * SIZE / RATE))
        out.append((low, high))
        low = high
    return out


BINS = _bins()

# 31 narrow bands over the same range. The low ones need a finer measurement: the last 0.2 seconds
# of the sound with only every eighth sample kept, after a filter takes out what is too high.
SLOW, SPLIT, TAPS = 8, 800, 64      # samples per kept one, Hz between low and high, filter length
FINE = [40 * 250 ** (n / 31) for n in range(32)]


def _filter():
    middle, cut = (TAPS - 1) / 2, 2 * 1250 / RATE
    taps = [math.sin(math.pi * cut * (i - middle)) / (math.pi * (i - middle))
            * (0.54 - 0.46 * math.cos(2 * math.pi * i / (TAPS - 1))) for i in range(TAPS)]
    return [t / sum(taps) for t in taps]


def _fine_bins():
    """For each band: is it a low one, its first bin, and the bin after its last."""
    out = []
    for low, high in zip(FINE, FINE[1:]):
        slow = high <= SPLIT
        wide = RATE / SIZE / (SLOW if slow else 1)
        first = round(low / wide)
        out.append((slow, first, max(first + 1, round(high / wide))))
    return out


_FILTER, FINE_BINS = _filter(), _fine_bins()


class Bass:
    """Keeps the recent low part of the sound, for the 31 bands."""

    def __init__(self):
        self.rest, self.kept = [], [0.0] * SIZE

    def feed(self, raw):
        left, right = _sides(raw)
        x = self.rest + [v / 65536 for v in map(operator.add, left, right)]
        at = 0
        while at + TAPS <= len(x):
            self.kept.append(sum(map(operator.mul, _FILTER, x[at:at + TAPS])))
            at += SLOW
        self.rest, self.kept = x[at:], self.kept[-SIZE:]


def _sides(raw):
    samples = array.array("h", raw)
    if sys.byteorder == "big":
        samples.byteswap()
    return samples[::2], samples[1::2]


def _fft(x):
    n = len(x)
    if n == 1:
        return x
    even, odd = _fft(x[::2]), _fft(x[1::2])
    odd = list(map(operator.mul, odd, _TURNS[n]))
    return list(map(operator.add, even, odd)) + list(map(operator.sub, even, odd))


class Trace:
    """Values from -1 to 1 along a line, and how large that is drawn, from 0 to 1. path is where it was drawn, so that
    it need not be worked out again."""

    __slots__ = "values", "size", "path"

    def __init__(self, values, size=1.0):
        self.values, self.size, self.path = values, size, None


class Frame:
    """What one moment of sound looks like. Every number is between 0 and 1, the wave and the ring -1 to 1."""

    def __init__(self, raw, gain, bass=None, ring=False, pairs=False, bands=True):
        left, right = _sides(raw)
        self.levels = [self._level(left[-WINDOW:]), self._level(right[-WINDOW:])]
        mono = [v / 65536 for v in map(operator.add, left, right)]
        self.ring = None
        if ring:
            start = self._start(mono[SEAM * 4:-RING * 4]) + SEAM * 4
            sides = [self._around(side, start) for side in (left, right)]
            # Quiet parts are soon enlarged, as the size of the ring already shows how loud it is.
            gain.reach = max(max(map(max, sides)), -min(map(min, sides)), gain.reach * 0.985, 0.1)
            self.ring = [[v / gain.reach for v in side] for side in sides]
            now = max(self.levels)
            gain.loud = max(now, gain.loud - .0005, .45)
            self.size = max(0.0, 1 - (gain.loud - now) * RANGE / SHUT) ** 1.3
        self.pairs = self._pairs(left[-WINDOW:], right[-WINDOW:], gain) if pairs else None

        start = self._start(mono[:-SIZE])
        part = mono[start:start + SIZE]
        peak = max(max(part), -min(part))
        gain.wave = max(peak, gain.wave * 0.97, 0.03)
        self.wave = [part[i * (SIZE - 1) // (POINTS - 1)] / gain.wave for i in range(POINTS)]

        self.bands = None
        if not bands:
            return
        # Music has less energy in the high bands, so they are lifted a little.
        high = list(map(operator.mul, mono[-SIZE:], _HANN))
        if bass:
            power = [p * (1 + 0.105 * n) for n, p in enumerate(self._fine(high, bass.kept))]
        else:
            spectrum = _fft(high)
            power = [max(map(abs, spectrum[a:b])) * 4 / SIZE * (1 + 0.35 * n)
                     for n, (a, b) in enumerate(BINS)]
        loud = [20 * math.log10(p + 1e-6) for p in power]
        gain.top = max(max(loud), gain.top - 0.25, -50)
        self.bands = [max(0.0, min(1.0, 1 + (v - gain.top) / 42)) for v in loud]

    @staticmethod
    def _start(mono):
        """Where the sound goes up through zero to its strongest part. A picture that starts there holds still."""
        best = at = 0
        most = total = 0.0
        before = 1.0                # nothing counts before the first crossing
        for n, now in enumerate(mono):
            if before <= 0 < now:
                at, total = n, 0.0
            before = now
            total += now
            if total > most and at:
                most, best = total, at
        return best

    @staticmethod
    def _around(side, start):
        """One side of the sound for the ring, without what would only move that as a whole: its mean, and a wave as
        long as the ring."""
        part = side[start - SEAM * 4:start + RING * 4]
        ring = [(a + b + c + d) / 131072 for a, b, c, d in zip(part[::4], part[1::4], part[2::4], part[3::4])]
        before, ring = ring[:SEAM], ring[SEAM:]
        for n, late in enumerate(_LATE, RING - SEAM):
            ring[n] += (before[n - RING + SEAM] - ring[n]) * late
        mean = sum(ring) / RING
        x, y = (sum(map(operator.mul, ring, turn)) * 2 / RING for turn in (_COS, _SIN))
        return [v - mean - x * c - y * s for v, c, s in zip(ring, _COS, _SIN)]

    @staticmethod
    def _pairs(left, right, gain):
        """Two lines of (across, up). Across is what both sides have in common at a moment, so that music lies flat, and
        up is how much the left one is above the right one, or in the second line below it. Four samples make a point.
        Most music has little that is different, so that is enlarged by itself."""
        a, b = ([sum(four) for four in zip(side[::4], side[1::4], side[2::4], side[3::4])] for side in (left, right))
        both, apart = list(map(operator.add, a, b)), list(map(operator.sub, a, b))
        gain.pairs = max(max(both), -min(both), gain.pairs * .995, 20000)
        gain.apart = max(max(apart), -min(apart), gain.apart * .985, gain.pairs / APART)
        both, apart = [v / gain.pairs for v in both], [v / gain.apart for v in apart]
        return [list(zip(both, apart)), [(v, -w) for v, w in zip(both, apart)]]

    @staticmethod
    def _fine(high, kept):
        """The strength of 31 bands. One transform measures both sounds, as one is made the
        imaginary part, and the two results are then taken apart."""
        both = _fft(list(map(complex, map(operator.mul, kept, _HANN), high)))
        out = []
        for slow, a, b in FINE_BINS:
            sign = 1 if slow else -1
            out.append(max(abs(both[k] + sign * both[-k].conjugate()) for k in range(a, b))
                       * 2 / SIZE)
        return out

    @staticmethod
    def _level(side):
        rms = math.sqrt(sum(map(operator.mul, side, side)) / len(side)) / 32768
        return max(0.0, min(1.0, 1 + (20 * math.log10(rms * 1.414 + 1e-6)) / 48))


class Gain:
    """Follows how loud the sound is, so that quiet music also moves."""

    def __init__(self):
        self.wave, self.top, self.reach, self.loud, self.pairs, self.apart = 0.03, -50.0, 1.0, 0.45, 20000, 0


class Visual:
    def __init__(self):
        self.frame = None           # the latest Frame, replaced whole by the thread
        self.proc = None
        self.fails = 0
        self.wait_until = 0.0
        self.bands = [0.0] * 10     # as drawn: up at once, down slowly
        self.caps = [0.0] * 10
        self.levels = [0.0, 0.0]
        self.tops = [0.0, 0.0]      # peaks, which stay a while and then sink
        self.held = [0.0, 0.0]      # until when they stay
        self.wave = Trace([0.0] * POINTS)
        self.trail = []             # older waveforms, newest first
        self.traces = []            # the left and the right side around the ring, newest first
        self.knots = []             # the two lines of the oscilloscope XY, newest first
        self.size = 0.0             # how far the oscilloscope is open
        self.then = 0.0             # when that was last looked at
        self.kind = "bars"
        self.alone = False          # without the three small bars of the header, so only some kinds need the bands

    def want(self, on):
        """Call often. Starts or stops listening. Returns True when there is something new."""
        if not on:
            if self.proc:
                self._stop()
            return self._shut(time.monotonic())
        if self.proc and self.proc.poll() is not None:
            self._stop()
            self.fails += 1
            self.wait_until = time.monotonic() + 3
            if self.fails == 3:
                print("visual: pw-record keeps closing, so there is no picture", flush=True)
        if not self.proc and self.fails < 3 and time.monotonic() >= self.wait_until:
            try:
                self.proc = subprocess.Popen(COMMAND, stdin=subprocess.DEVNULL,
                                             stdout=subprocess.PIPE)
                threading.Thread(target=self._listen, args=(self.proc,), daemon=True).start()
            except OSError as e:
                print(f"visual: {e}", flush=True)
                self.fails = 3
        if not self.proc:
            return self._shut(time.monotonic())
        frame, self.frame = self.frame, None
        if not frame:
            return False
        self._show(frame, time.monotonic())
        return True

    def _show(self, frame, now):
        if frame.bands:
            if len(self.bands) != len(frame.bands):
                self.bands, self.caps = [0.0] * len(frame.bands), [0.0] * len(frame.bands)
            self._settle(self.bands, self.caps, frame.bands)
        tops = self.tops[:]
        self._settle(self.levels, self.tops, frame.levels)
        for i, top in enumerate(tops):
            if self.levels[i] >= top:
                self.held[i] = now + HOLD
            else:
                sunk = top if now < self.held[i] else top - 0.012
                self.tops[i] = max(self.levels[i], sunk)
        self.trail = [self.wave, *self.trail][:GHOSTS]
        self.wave = Trace(frame.wave)
        self.then = now
        if frame.ring:              # opens quickly and closes slowly, so that it moves with the beat
            self.size += (frame.size - self.size) * (.45 if frame.size > self.size else .16)
            self.traces = [[Trace(side, self.size) for side in frame.ring], *self.traces][:TRACES]
        else:
            self.traces, self.size = [], 1.0 if frame.pairs else 0.0
        self.knots = [[Trace(line) for line in frame.pairs], *self.knots][:TRACES] if frame.pairs else []

    def _shut(self, now):
        """The oscilloscope goes back to its middle. Returns False once it is gone."""
        if not (self.traces or self.knots):
            return False
        self.size *= .5 ** (max(0, min(.1, now - self.then)) / HALF)
        self.then = now
        if self.size < .03:
            self.traces, self.knots, self.size = [], [], 0.0
        for trace in (line for pair in self.traces + self.knots for line in pair):
            trace.size = min(trace.size, self.size)
        return True

    @staticmethod
    def _settle(shown, caps, new):
        for i, v in enumerate(new):
            shown[i] = max(v, shown[i] - 0.09)
            caps[i] = max(shown[i], caps[i] - 0.02)

    def _listen(self, proc):
        held, gain, fd, bass = b"", Gain(), proc.stdout.fileno(), None
        new = b""                   # what came since the last frame
        while True:
            try:
                data = os.read(fd, 65536)
            except (OSError, ValueError):
                return
            if not data:
                return
            new += data
            whole = len(new) // 4 * 4
            if whole >= WINDOW * 4:
                # If the computer is busy, skip to the newest sound and stay in time.
                fresh, new = new[:whole], new[whole:]
                held = (held + fresh)[-WINDOW * 6:]
                if proc is self.proc:
                    bass = (bass or Bass()) if self.kind == "bars31" else None
                    if bass:
                        bass.feed(fresh)
                    ring = self.kind == "scope" and len(held) == WINDOW * 6
                    self.frame = Frame(held if ring else held[-WINDOW * 4:], gain, bass, ring, self.kind == "scope_xy",
                                       not self.alone or self.kind.startswith("bars"))
                    self.fails = 0

    def _stop(self):
        proc, self.proc, self.frame = self.proc, None, None
        proc.terminate()
        try:
            proc.wait(1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        self.bands, self.caps = [0.0] * 10, [0.0] * 10
        self.levels, self.tops, self.held = [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]
        self.wave, self.trail = Trace([0.0] * POINTS), []

    def close(self):
        if self.proc:
            self._stop()
