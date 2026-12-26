"""Finds the gamepad and reports named buttons and stick positions.

Newer muOS gives apps a virtual pad, "muOS-Keys", with standard Linux codes.
Older muOS exposes the raw pad with Anbernic's own codes. Both are supported.
"""

import fcntl
import glob
import os
import struct

EVENT = struct.Struct("<qqHHi")

STANDARD = {
    "keys": {304: "A", 305: "B", 307: "X", 308: "Y", 310: "L1", 311: "R1", 312: "L2",
             313: "R2", 314: "SELECT", 315: "START", 316: "MENU", 317: "L3", 318: "R3"},
    "axes": {0: "lx", 1: "ly", 3: "rx", 4: "ry"},
}
RAW = {
    "keys": {304: "A", 305: "B", 306: "Y", 307: "X", 308: "L1", 309: "R1", 310: "SELECT",
             311: "START", 312: "MENU", 313: "L3", 314: "L2", 315: "R2", 316: "R3"},
    "axes": {1: "lx", 2: "ly", 4: "rx", 5: "ry"},
}


def _name(fd):
    buf = bytearray(256)
    fcntl.ioctl(fd, 0x81004506, buf)                  # EVIOCGNAME(256)
    return bytes(buf).split(b"\0", 1)[0].decode("utf-8", "ignore")


def _keys(fd):
    buf = bytearray(96)
    fcntl.ioctl(fd, 0x80604521, buf)                  # EVIOCGBIT(EV_KEY)
    return {i for i in range(768) if buf[i // 8] >> (i % 8) & 1}


def _range(fd, axis):
    buf = bytearray(24)
    fcntl.ioctl(fd, 0x80184540 + axis, buf)           # EVIOCGABS(axis)
    _v, lo, hi, _fuzz, _flat, _res = struct.unpack("6i", buf)
    return (lo + hi) / 2, max(1.0, (hi - lo) / 2)


class Pad:
    def __init__(self, on_button, on_dpad):
        self.on_button = on_button      # on_button(name, is_down)
        self.on_dpad = on_dpad          # on_dpad(x, y), each -1, 0 or 1
        self.sticks = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0}
        self.dpad = [0, 0]
        self.fd = None
        self.layout = STANDARD
        self.ranges = {}
        self._open()

    def _open(self):
        best = None
        for path in sorted(glob.glob("/dev/input/event*")):
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            try:
                name, keys = _name(fd), _keys(fd)
                print(f"input {path}: {name}", flush=True)
                if 304 in keys and 305 in keys:
                    layout = RAW if 306 in keys else STANDARD
                    score = 2 if name == "muOS-Keys" else 1
                    if best is None or score > best[0]:
                        ranges = {a: _range(fd, a) for a in layout["axes"]}
                        if best:
                            os.close(best[1])
                        best = (score, fd, layout, ranges, path)
                        continue
            except OSError as e:
                print(f"input {path}: {e}", flush=True)
            os.close(fd)
        if best:
            _score, self.fd, self.layout, self.ranges, path = best
            print(f"gamepad: {path}", flush=True)
        else:
            print("no gamepad found", flush=True)

    def read(self):
        """Handle waiting events. Returns False if the pad has gone."""
        while True:
            try:
                data = os.read(self.fd, EVENT.size * 64)
            except BlockingIOError:
                return True
            except OSError:
                return False
            if not data:
                return False
            for off in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _s, _us, kind, code, value = EVENT.unpack_from(data, off)
                if kind == 1 and value in (0, 1) and code in self.layout["keys"]:
                    self.on_button(self.layout["keys"][code], value == 1)
                elif kind == 3 and code in (16, 17):
                    self.dpad[code - 16] = (value > 0) - (value < 0)
                    self.on_dpad(*self.dpad)
                elif kind == 3 and code in self.ranges:
                    centre, half = self.ranges[code]
                    self.sticks[self.layout["axes"][code]] = max(-1.0, min(1.0, (value - centre) / half))
