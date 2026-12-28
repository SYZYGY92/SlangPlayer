"""The music library: an index of chosen folders, kept in the app's data folder.

Scanning runs on its own thread and only opens files that are new or changed.
"""

import json
import os
import re
import threading
import time

from . import tags
from .library import extension, natural, plain

MUSIC = {"mp3", "mp2", "aac", "m4a", "m4b", "mp4", "ogg", "oga", "opus", "flac", "wav", "wma",
         "aif", "aiff", "ape", "wv", "tta", "mka"}
UNKNOWN = "Unknown artist"


def inside(path, folder):
    return path == folder or path.startswith(folder.rstrip("/\\") + os.sep)


def _number(text):
    m = re.match(r"\s*(\d+)", text or "")
    return int(m[1]) if m else 0


def _artist(entry):
    return entry["l"] or entry["a"] or UNKNOWN


def _album(path, entry):
    """The name of a song's album, and what tells that apart from others with the same name."""
    name = entry["b"] or os.path.basename(os.path.dirname(path)) or "Unknown album"
    # Without an album artist, the folder does that.
    return name, (name.lower(), entry["l"].lower() if entry["l"] else os.path.dirname(path))


def describe(path):
    """One index entry: tags first, then what the file and folder names suggest."""
    found = tags.read(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    title, artist, number = found.get("title"), found.get("artist"), _number(found.get("track"))
    if not title:
        # "03 - Song", "3. Song" and "03 Song" start with a number; "99 Luftballons" does not.
        m = re.match(r"(?:(\d{1,3})\s*[-._]\s*|(0\d)\s+)(?=\S)(.+)", stem)
        title = m[3] if m else stem
        number = number or (int(m[1] or m[2]) if m else 0)
        if not artist and title.count(" - ") == 1:
            artist, title = title.split(" - ")
        title = title.replace("_", " ").strip() or stem
    return {"t": title, "a": artist or "", "b": found.get("album") or "",
            "l": found.get("albumartist") or "", "n": number, "c": _number(found.get("disc")),
            "g": re.split(r"\s*[;/]\s+|;", found.get("genre") or "")[0]}


class Index:
    def __init__(self, folder):
        self.path = os.path.join(folder, "library.json")
        self.folders = []
        self.entries = {}           # file path -> entry
        self.left_out = set()       # paths of songs that were taken out of the library
        self.done = 0               # files looked at in this scan
        self.thread = None
        self.stop = threading.Event()
        self.result = None
        self.again = False
        self.made = {}              # lists already worked out from these entries
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            self.folders = [str(p) for p in saved["folders"]]
            self.entries = {p: e for p, e in saved["tracks"].items()
                            if all(k in e for k in "tablncgms")}
            self.left_out = {str(p) for p in saved.get("left_out", [])}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"library index: {e}", flush=True)    # it can always be made again

    # -- scanning ----------------------------------------------------------

    @property
    def scanning(self):
        return self.thread is not None

    def scan(self):
        if self.thread:
            self.again = True
            self.stop.set()
            return
        self.done, self.result = 0, None
        self.stop = threading.Event()
        self.thread = threading.Thread(
            target=self._scan, daemon=True,
            args=(list(self.folders), self.entries, set(self.left_out), self.stop))
        self.thread.start()

    def _scan(self, folders, old, left_out, stop):
        new = {}

        def keep(folder):
            new.update((p, e) for p, e in old.items() if inside(p, folder))

        try:
            todo = list(reversed(folders))
            while todo and not stop.is_set():
                folder = todo.pop()
                try:
                    with os.scandir(folder) as found:
                        found = sorted(found, key=lambda e: e.name)
                except OSError as e:
                    print(f"scan: {e}", flush=True)
                    if not os.path.isdir(folder) and folder not in folders:
                        continue    # deleted while scanning
                    keep(folder)    # a card that is not in: its music may come back
                    continue
                for e in found:
                    if stop.is_set():
                        break
                    if e.name.startswith("."):
                        continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            todo.append(e.path)
                            continue
                        if extension(e.name) not in MUSIC or e.path in left_out:
                            continue
                        info = e.stat()
                    except OSError:
                        continue
                    was = old.get(e.path)
                    stamp = int(info.st_mtime), info.st_size
                    if not was or (was["m"], was["s"]) != stamp:
                        was = {**describe(e.path), "m": stamp[0], "s": stamp[1]}
                        time.sleep(0.001)       # let the screen and buttons have a turn
                    new[e.path] = was
                    self.done += 1
            if stop.is_set():
                new = {**old, **new}
        except Exception as e:      # a scan must never leave the app stuck on "Scanning"
            print(f"scan failed: {e!r}", flush=True)
            new = {**old, **new}
        self.result = new

    def poll(self):
        """Take over a finished scan. Returns True if the library changed."""
        if not self.thread or self.thread.is_alive():
            return False
        self.thread = None
        new = {p: e for p, e in (self.result or {}).items()
               if p not in self.left_out and any(inside(p, f) for f in self.folders)}
        changed = new != self.entries
        self.entries = new
        if changed:
            self.made = {}
            self.save()
        if self.again:
            self.again = False
            self.scan()
        return True

    def close(self):
        if self.thread:
            self.again = False
            self.stop.set()
            self.thread.join(3)
            self.poll()

    def save(self):
        temp = self.path + ".new"
        try:
            with open(temp, "w", encoding="utf-8") as f:
                f.write(json.dumps({"folders": self.folders, "tracks": self.entries,
                                    "left_out": sorted(self.left_out)},
                                   ensure_ascii=False, separators=(",", ":")))
            os.replace(temp, self.path)
        except (OSError, ValueError) as e:
            print(f"library index not saved: {e}", flush=True)

    def add_folder(self, path):
        """Returns False if the folder is already covered."""
        if any(inside(path, f) for f in self.folders):
            return False
        self.folders = sorted([f for f in self.folders if not inside(f, path)] + [path])
        self.save()
        self.scan()
        return True

    def remove_folder(self, path):
        self.folders = [f for f in self.folders if f != path]
        self.entries = {p: e for p, e in self.entries.items()
                        if any(inside(p, f) for f in self.folders)}
        self.left_out = {p for p in self.left_out if any(inside(p, f) for f in self.folders)}
        self.made = {}
        self.save()
        if self.thread:
            self.scan()

    def take_out(self, paths):
        """Leave songs out of the library, also in later scans. The files are not touched."""
        self.left_out |= set(paths)
        self.entries = {p: e for p, e in self.entries.items() if p not in self.left_out}
        self.made = {}
        self.save()

    def put_back(self, paths):
        """Undo take_out(). The scan this starts finds the songs again."""
        self.left_out -= set(paths)
        self.save()
        self.scan()

    # -- lists -------------------------------------------------------------

    def _make(self, key, build):
        if key not in self.made:
            self.made[key] = build()
        return self.made[key]

    def _tracks(self, pairs):
        return [{"name": e["t"], "url": p, "local": True, "artist": e["a"], "album": e["b"]}
                for p, e in pairs]

    def _sorted(self):
        return self._make("sorted", lambda: sorted(self.entries.items(), key=lambda x: natural(x[1]["t"])))

    def songs(self):
        return self._make("songs", lambda: self._tracks(self._sorted()))

    def song(self, path):
        """The song in this file, or None if it is not in the library."""
        entry = self.entries.get(path)
        return self._tracks([(path, entry)])[0] if entry else None

    def look_up(self, path):
        """The song in any file. If it is not in the library, this opens the file."""
        return self.song(path) or self._tracks([(path, describe(path))])[0]

    def _album_map(self):
        """Album key -> its (path, entry) pairs, in playing order."""
        def build():
            albums = {}
            for p, e in self.entries.items():
                name, key = _album(p, e)
                albums.setdefault(key, [name, []])[1].append((p, e))
            for _name, pairs in albums.values():
                pairs.sort(key=lambda x: (x[1]["c"], x[1]["n"] or 9999, natural(x[0])))
            return albums
        return self._make("album map", build)

    def albums(self, artist=None):
        """Rows of {"name", "artist", "path", "key", "count"}."""
        def build():
            rows = []
            for key, (name, pairs) in self._album_map().items():
                names = {_artist(e) for _p, e in pairs}
                if artist is None or artist in names:
                    rows.append({"name": name, "path": pairs[0][0], "key": key, "count": len(pairs),
                                 "artist": names.pop() if len(names) == 1 else "Various artists"})
            return sorted(rows, key=lambda r: (natural(r["name"]), natural(r["artist"])))
        return self._make(("albums", artist), build)

    def album(self, key):
        return self._tracks(self._album_map().get(key, ["", []])[1])

    def _groups(self, kind, value):
        def build():
            count = {}
            for e in self.entries.values():
                name = value(e)
                if name:
                    count[name] = count.get(name, 0) + 1
            return sorted(count.items(), key=lambda x: natural(x[0]))
        return self._make(kind, build)

    def artists(self):
        return self._groups("artists", _artist)

    def genres(self):
        return self._groups("genres", lambda e: e["g"])

    def _where(self, test):
        return self._tracks(sorted(
            ((p, e) for p, e in self.entries.items() if test(p, e)),
            key=lambda x: (natural(x[1]["l"] or x[1]["a"]), natural(x[1]["b"]), x[1]["c"],
                           x[1]["n"] or 9999, natural(x[1]["t"]))))

    def by_artist(self, name):
        return self._where(lambda p, e: _artist(e) == name)

    def by_genre(self, name):
        return self._where(lambda p, e: e["g"] == name)

    def by_folder(self, folder):
        return self._tracks(sorted(((p, e) for p, e in self.entries.items() if inside(p, folder)),
                                   key=lambda x: natural(x[0])))

    def about(self, path):
        """The artist, the genre and the key of the album of a song in the library, or None."""
        entry = self.entries.get(path)
        return entry and (_artist(entry), entry["g"], _album(path, entry)[1])

    def find(self, words, most):
        """Songs with all of these plain words, first those whose names begin with the first one."""
        texts = self._make("texts", lambda: [
            plain(f"{e['t']} {e['a']} {e['l']} {e['b']}") for _p, e in self._sorted()])
        hits = [n for n, text in enumerate(texts) if all(word in text for word in words)]
        hits.sort(key=lambda n: not texts[n].startswith(words[0]))
        songs = self.songs()
        return [songs[n] for n in hits[:most]]
