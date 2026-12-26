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

RATE = 22050
WINDOW = 1024                       # samples looked at each time, about 1/20 second
SIZE = 512                          # samples in the frequency measurement
POINTS = 149                        # points along the waveform
GHOSTS = 6                          # older waveforms that fade away behind the newest
HOLD = 1.5                          # seconds a level peak stays before it sinks
EDGES = [40 * 250 ** (n / 10) for n in range(11)]       # ten bands, 40 Hz to 10 kHz
COMMAND = ["pw-record", "--format=s16", f"--rate={RATE}", "--channels=2", "--latency=40ms",
           "-P", "stream.capture.sink=true", "-"]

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


class Frame:
    """What one moment of sound looks like. Every number is between 0 and 1, the wave -1 to 1."""

    def __init__(self, raw, gain, bass=None):
        left, right = _sides(raw)
        self.levels = [self._level(left), self._level(right)]
        mono = [v / 65536 for v in map(operator.add, left, right)]

        # Start where the wave crosses zero going up, so that it holds still.
        start = next((i for i in range(1, WINDOW - SIZE) if mono[i - 1] <= 0 < mono[i]), 0)
        part = mono[start:start + SIZE]
        peak = max(max(part), -min(part))
        gain.wave = max(peak, gain.wave * 0.97, 0.03)
        self.wave = [part[i * (SIZE - 1) // (POINTS - 1)] / gain.wave for i in range(POINTS)]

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
        self.wave, self.top = 0.03, -50.0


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
        self.trail = []             # older waveforms, newest first
        self.fine = False           # measure 31 bands instead of 10

    def want(self, on):
        """Call often. Starts or stops listening. Returns True when there is something new."""
        if not on:
            if self.proc:
                self._stop()
            return False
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
        frame, self.frame = self.frame, None
        if not frame:
            return False
        self._show(frame, time.monotonic())
        return True

    def _show(self, frame, now):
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
        self.wave = frame.wave

    wave = [0.0] * POINTS

    @staticmethod
    def _settle(shown, caps, new):
        for i, v in enumerate(new):
            shown[i] = max(v, shown[i] - 0.09)
            caps[i] = max(shown[i], caps[i] - 0.02)

    def _listen(self, proc):
        held, need, gain, fd = b"", WINDOW * 4, Gain(), proc.stdout.fileno()
        bass = None
        while True:
            try:
                data = os.read(fd, 65536)
            except (OSError, ValueError):
                return
            if not data:
                return
            held += data
            whole = len(held) // 4 * 4
            if whole >= need:
                # If the computer is busy, skip to the newest sound and stay in time.
                raw, new, held = held[whole - need:whole], held[:whole], held[whole:]
                if proc is self.proc:
                    bass = (bass or Bass()) if self.fine else None
                    if bass:
                        bass.feed(new)
                    self.frame = Frame(raw, gain, bass)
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
        self.wave, self.trail = [0.0] * POINTS, []

    def close(self):
        if self.proc:
            self._stop()
