"""Finds album art and prepares it on a thread, so the screen never waits for it."""

import collections
import os
import threading

from . import tags
from .gfx import H, W

IMAGES = {".jpg", ".jpeg", ".png", ".webp"}
NAMES = ["cover", "folder", "front", "album", "albumart", "artwork"]
KEEP = 60                           # finished pictures held in memory
KEEP_WIDE = 3                       # the same for full-screen ones, which are much larger
WAITING = 16                        # requests that may queue up while scrolling


def find(path):
    """The picture for a music file: its own, or one lying next to it. A picture is itself."""
    if os.path.splitext(path)[1].lower() in IMAGES:
        try:
            if os.path.getsize(path) <= tags.BIG:
                with open(path, "rb") as f:
                    return f.read()
        except OSError:
            pass
        return None
    raw = tags.picture(path)
    if raw:
        return raw
    folder = os.path.dirname(path)
    try:
        found = {os.path.splitext(n)[0].lower(): n for n in sorted(os.listdir(folder))
                 if os.path.splitext(n)[1].lower() in IMAGES and not n.startswith(".")}
        name = next((found[n] for n in NAMES if n in found), None)
        if not name and len(found) == 1:
            name = next(iter(found.values()))
        if name and os.path.getsize(os.path.join(folder, name)) <= tags.BIG:
            with open(os.path.join(folder, name), "rb") as f:
                return f.read()
    except OSError:
        pass
    return None


class Art:
    def __init__(self, gfx):
        self.g = gfx
        self.ready = collections.OrderedDict()      # (path, size) -> texture or None
        self.wanted = []
        self.finished = collections.deque()
        self.lock = threading.Condition()
        self.busy = None
        self.running = gfx.images
        self.thread = threading.Thread(target=self._work, daemon=True)
        if self.running:
            self.thread.start()

    def get(self, path, size):
        """The picture as a texture, or None while it loads or if there is none.

        size is the side of a square, or ("wide", blur) for a full-screen background.
        """
        key = (path, size)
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

    def _work(self):
        while True:
            with self.lock:
                self.busy = None
                while self.running and not self.wanted:
                    self.lock.wait()
                if not self.running:
                    return
                self.busy = key = self.wanted.pop()
            picture = None
            try:
                raw = find(key[0])
                wide = isinstance(key[1], tuple)
                shape = (W, H, key[1][1]) if wide else (key[1], key[1])
                picture = self.g.decode(raw, *shape) if raw else None
            except Exception as e:  # a strange picture must not end the thread
                print(f"art: {e!r}", flush=True)
            with self.lock:
                self.finished.append((key, picture))

    def known(self, path, size):
        """True once it is settled whether this picture exists."""
        return (path, size) in self.ready or not self.running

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
                self.g.discard(picture)
                continue
            self.ready[key] = self.g.adopt(picture) if picture else None
            any_new = True
            wide = [k for k, v in self.ready.items() if v and isinstance(k[1], tuple)]
            for old in wide[:-KEEP_WIDE] + list(self.ready)[:max(0, len(self.ready) - KEEP)]:
                self.g.forget(self.ready.pop(old, None))
        return any_new

    def close(self):
        with self.lock:
            self.running = False
            self.lock.notify()
        if self.thread.is_alive():
            self.thread.join(3)
