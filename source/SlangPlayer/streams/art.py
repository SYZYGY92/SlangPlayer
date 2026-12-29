"""Finds album art and prepares it on a thread, so the screen never waits for it."""

import collections
import os
import threading

from . import gfx as G, tags

IMAGES = {".jpg", ".jpeg", ".png", ".webp"}
NAMES = ["cover", "folder", "front", "album", "albumart", "artwork"]
SMALL, STRIP, LARGE = 32, 56, 231   # the sizes of album art in lists, below them, and in the player
ROUND = {SMALL: 6, STRIP: 8, LARGE: 16}     # how round their corners are at most
DOT = {SMALL: 2, STRIP: 2, LARGE: 3}        # how large a dot is in the looks of old machines
# How album art can be drawn, with the names in the menu. The last two are the looks of old machines.
COVERS = {"theme": "From theme", "full": "Full picture", "dots": "Dot matrix", "arcade": "Pixels"}
KEEP = {LARGE: 8, "wide": 3}        # how many large pictures are held in memory
KEEP_SMALL = 200
WAITING = 16                        # requests that may queue up while scrolling


def _read(path):
    try:
        if os.path.getsize(path) <= tags.BIG:
            with open(path, "rb") as f:
                return f.read()
    except OSError:
        pass
    return None


def _next_to(path):
    """The path of the picture that lies next to a music file, or None."""
    folder = os.path.dirname(path)
    try:
        found = {os.path.splitext(n)[0].lower(): n for n in sorted(os.listdir(folder))
                 if os.path.splitext(n)[1].lower() in IMAGES and not n.startswith(".")}
    except OSError:
        return None
    name = next((found[n] for n in NAMES if n in found), None)
    if not name and len(found) == 1:
        name = next(iter(found.values()))
    return name and os.path.join(folder, name)


def find(path):
    """The pictures for a music file, best first: its own, then one lying next to it.
    A picture is itself."""
    if os.path.splitext(path)[1].lower() in IMAGES:
        raw = _read(path)
    else:
        raw = tags.picture(path)
        if raw:
            yield raw
        path = _next_to(path)
        raw = path and _read(path)
    if raw:
        yield raw


class Art:
    def __init__(self, gfx, cover="theme"):
        self.g = gfx
        self.cover = cover          # one of COVERS
        self.ready = collections.OrderedDict()      # what _key() gives -> texture or None
        self.last = {}              # the key of what steady() showed last, for each kind of picture
        self.wanted = []
        self.finished = collections.deque()
        self.lock = threading.Condition()
        self.busy = None
        self.running = gfx.pictures.work
        self.thread = threading.Thread(target=self._work, daemon=True)
        if self.running:
            self.thread.start()

    def _key(self, path, size):
        """Album art has the round corners of the theme, or large dots."""
        if isinstance(size, tuple):
            return path, size, None
        look = self.cover if self.cover in ("dots", "arcade") else "smooth" if self.cover == "full" else G.LOOK
        if look == "smooth":
            return path, size, min(G.CORNERS, ROUND[size])
        if look == "arcade":
            return path, size, (look, None, None)
        # That look has dark dots on whatever is behind them. Other themes have pictures there, and often light text.
        return path, size, (look, G.TEXT[:3], None if G.LOOK == "dots" else G.BG[:3])

    def get(self, path, size):
        """The picture as a texture, or None while it loads or if there is none.

        size is SMALL, STRIP or LARGE, or ("wide", blur) for a full-screen background.
        """
        key = self._key(path, size)
        if key in self.ready:
            self.ready.move_to_end(key)
            return self.ready[key]
        with self.lock:
            if self.running and key != self.busy:
                # The latest request goes first: it is the one on the screen now.
                if key in self.wanted:
                    self.wanted.remove(key)
                self.wanted.append(key)
                del self.wanted[:-WAITING]
                self.lock.notify()
        return None

    def steady(self, path, size):
        """Like get(), for what is playing. The last picture stays until it is settled whether this one exists, so that
        nothing jumps when the next song begins. Without a path there is no picture."""
        kind = self._kind((path, size))
        if not path:
            self.last.pop(kind, None)
            return None
        picture = self.get(path, size)
        if picture or self.known(path, size):
            self.last[kind] = self._key(path, size)
        elif self.last.get(kind) in self.ready:
            self.ready.move_to_end(self.last[kind])
            picture = self.ready[self.last[kind]]
        return picture

    def _work(self):
        while True:
            with self.lock:
                self.busy = None
                while self.running and not self.wanted:
                    self.lock.wait()
                if not self.running:
                    return
                self.busy = key = self.wanted.pop()
            picture, note = None, "none was found"
            try:
                for raw in find(key[0]):
                    picture = self._decode(raw, *key[1:])
                    if picture:             # if not, the next one may be of a kind that works
                        break
                    note = f"one of {len(raw)} bytes could not be opened, it begins {raw[:12].hex()}"
                if not picture and key[1] == LARGE:         # what is playing: this helps to find out why
                    print(f"art: {note} for {key[0]}", flush=True)
            except Exception as e:  # a strange picture must not end the thread
                print(f"art: {e!r}", flush=True)
            with self.lock:
                self.finished.append((key, picture))

    def _decode(self, raw, size, style):
        if isinstance(size, tuple):
            return self.g.pictures.decode(raw, G.W, G.H, size[1])
        if isinstance(style, tuple):
            return self.g.pictures.in_dots(raw, size // DOT[size], *style)
        return self.g.pictures.decode(raw, size, size, round=style)

    def known(self, path, size):
        """True once it is settled whether this picture exists."""
        return self._key(path, size) in self.ready or not self.running

    def forget(self, path):
        """The file has been replaced: load it again next time."""
        for key in [k for k in self.ready if k[0] == path]:
            self.g.forget(self.ready.pop(key))

    def poll(self):
        """Take over finished pictures. Returns True if anything was settled, even "no picture"."""
        any_new = False
        while self.finished:
            key, picture = self.finished.popleft()
            if key in self.ready:
                self.g.pictures.discard(picture)
                continue
            self.ready[key] = self.g.adopt(picture, sharp=isinstance(key[2], tuple))
            any_new = True
            kind = self._kind(key)
            for old in [k for k in self.ready if self._kind(k) == kind][:-KEEP.get(kind, KEEP_SMALL)]:
                self.g.forget(self.ready.pop(old))
        return any_new

    @staticmethod
    def _kind(key):
        return "wide" if isinstance(key[1], tuple) else key[1]

    def close(self):
        with self.lock:
            self.running = False
            self.lock.notify()
        if self.thread.is_alive():
            self.thread.join(3)
