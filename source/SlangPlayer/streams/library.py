"""Saved streams, playlists, settings, playlist files and folder browsing.

A track is a dict: {"name", "url", "local"}. "url" is a web address or a file path. Songs of the Library also have
an "artist" and an "album".
"""

import json
import os
import re
import unicodedata
from urllib.parse import unquote, urlsplit

from . import equalizer

AUDIO = {
    "mp3", "mp2", "aac", "m4a", "m4b", "mp4", "m4v", "ogg", "oga", "opus", "flac", "wav",
    "wma", "aif", "aiff", "ape", "wv", "tta", "mka", "mkv", "webm", "mov", "ac3", "dts",
    "amr", "caf", "au", "ts", "3gp",
}
PLAYLISTS = {"m3u", "m3u8", "pls", "hls", "asx", "wax", "wvx"}
IMAGES = {"jpg", "jpeg", "png", "webp"}
WEB = ("http://", "https://", "rtmp://", "rtmps://", "rtsp://", "mms://", "mmsh://")
ROOTS = [("SD card 1", "/mnt/mmc"), ("SD card 2", "/mnt/sdcard"), ("USB drive", "/mnt/usb")]
MAX_PLAYLIST = 4 * 1024 * 1024


def extension(path):
    return os.path.splitext(path)[1][1:].lower()


def natural(text):
    """Sort key that puts "2" before "10", and "The Band" under B."""
    text = text.lower()
    if text.startswith("the "):
        text = text[4:]
    return [(0, int(p), "") if p.isdecimal() else (1, 0, p)
            for p in re.split(r"(\d+)", text) if p]


def plain(text):
    """For comparing in a search: without capitals and accents."""
    if text.isascii():
        return text.lower()
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).lower()


def nice_path(path):
    """A path that begins with the name of its card."""
    for name, root in ROOTS:
        if path == root or path.startswith(root + os.sep):
            return name + path[len(root):]
    return path


def is_web(address):
    return address.lower().startswith(WEB)


def clean_address(text):
    """Return a playable web address, or None if it does not look like one."""
    # The question begins with "https://", and some type a whole address behind that.
    text = re.sub(r"^https?://(?=[a-z]+://)", "", "".join(text.split()), flags=re.I)
    if text.lower().startswith("icy://"):
        text = "http://" + text[6:]
    if "://" not in text:
        text = "http://" + text
    if not is_web(text):
        return None
    try:
        parts = urlsplit(text)
        parts.port  # raises ValueError if the port is not a number
        return text if parts.hostname else None
    except ValueError:
        return None


def name_from(address):
    """A readable name for an address that came without one."""
    if not is_web(address):
        return os.path.basename(address) or address
    try:
        host = urlsplit(address).hostname or address
    except ValueError:
        return address
    last = unquote(address.split("?")[0].split("#")[0].rstrip("/").rsplit("/", 1)[-1])
    if extension(last) in AUDIO | PLAYLISTS and len(last) > 4:
        return f"{last} ({host})"
    return host[4:] if host.startswith("www.") else host


def _decode(raw):
    for codec in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(codec)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def _track(entry, name, folder, group=""):
    entry = entry.strip()
    if not entry:
        return None
    if is_web(entry):
        return {"name": name or name_from(entry), "url": entry, "local": False, "group": group}
    if entry.lower().startswith("file://"):
        entry = unquote(entry[7:])
    elif "://" in entry:
        return None                 # never hand unknown address types to the player
    path = os.path.normpath(os.path.join(folder, entry.replace("\\", "/")))
    return {"name": name or os.path.basename(path), "url": path, "local": True}


def read_playlist(path):
    """Return the tracks in a playlist file, or None if it is itself one HLS stream."""
    with open(path, "rb") as f:
        text = _decode(f.read(MAX_PLAYLIST))
    folder = os.path.dirname(path)
    if "#EXT-X-" in text:
        return None
    tracks = []
    if re.search(r"^\s*\[playlist\]", text, re.I | re.M):
        files, titles = {}, {}
        for line in text.splitlines():
            m = re.match(r"\s*(file|title)(\d+)\s*=(.*)", line, re.I)
            if m:
                (files if m[1].lower() == "file" else titles)[int(m[2])] = m[3].strip()
        for n in sorted(files):
            tracks.append(_track(files[n], titles.get(n, ""), folder))
    elif re.match(r"\s*(<\?xml[^>]*>\s*)?<asx\b", text, re.I):
        name, wanted = "", True         # of several addresses in one entry, all but the first are only spare ones
        parts = r"""<(entry)\b|<title>([^<]*)</title>|<ref\b[^>]*\bhref\s*=\s*["']?([^"'>\s]+)"""
        for m in re.finditer(parts, text, re.I):
            if m[1]:
                wanted = True
            elif m[3] is None:
                name = m[2].replace("&amp;", "&").strip()
            elif wanted:
                tracks.append(_track(m[3].replace("&amp;", "&"), name, folder))
                wanted = False
    else:
        name = group = ""
        for line in text.splitlines():
            line = line.strip()
            if line.upper().startswith("#EXTINF"):
                # The name follows the first comma that is outside quotes.
                name = re.sub(r'"[^"]*"', "", line).partition(",")[2].strip()
                m = re.search(r'group-title="([^"]*)"', line, re.I)
                group = m[1].strip() if m else ""
            elif line and not line.startswith("#"):
                tracks.append(_track(line, name, folder, group))
                name = group = ""
    return [t for t in tracks if t]


def find_playlists(roots):
    """Playlists with web streams, at the top of each card or in a folder made for them.

    Returns (file name, path, tracks), leaving out files that cannot be read.
    """
    found = []
    for root in roots:
        try:
            rows = list_folder(root)
        except OSError:
            continue
        for row in list(rows):
            if row["kind"] == "folder" and row["name"].lower() in ("playlist", "playlists", "streams"):
                try:
                    rows += list_folder(row["path"])
                except OSError:
                    pass
        for row in rows:
            if row["kind"] != "playlist":
                continue
            try:
                tracks = [t for t in read_playlist(row["path"]) or [] if not t["local"]]
            except OSError as e:
                print(f"playlist: {e}", flush=True)
                continue
            if tracks:
                found.append((row["name"], row["path"], tracks))
    return found


def list_folder(path):
    """Return rows for a folder; path None lists the storage cards."""
    if path is None:
        return [{"kind": "folder", "name": n, "path": p} for n, p in ROOTS if os.path.isdir(p)
                and (p == ROOTS[0][1] or os.path.ismount(p))]
    folders, lists, files, themes, images = [], [], [], [], []
    with os.scandir(path) as found:
        for e in found:
            if e.name.startswith("."):
                continue
            row = {"name": e.name, "path": os.path.join(path, e.name)}
            if e.is_dir():
                folders.append({"kind": "folder", **row})
            elif extension(e.name) in PLAYLISTS:
                lists.append({"kind": "playlist", **row})
            elif extension(e.name) in AUDIO:
                track = {"name": e.name, "url": row["path"], "local": True}
                files.append({"kind": "track", "track": track, **row})
            elif extension(e.name) == "pstheme":
                themes.append({"kind": "theme", **row})
            elif extension(e.name) in IMAGES:
                images.append({"kind": "image", **row})
    return [r for group in (folders, themes, lists, files, images)
            for r in sorted(group, key=lambda r: natural(r["name"]))]


def export(streams, folder):
    """Write streams to a new .m3u file in this folder. Returns its path."""
    lines = ["#EXTM3U"]
    for s in streams:
        group = ' group-title="' + s["group"].replace('"', "'") + '"' if s.get("group") else ""
        lines += [f"#EXTINF:-1{group}," + " ".join(s["name"].split()), s["url"].strip()]
    n = 1
    while True:
        path = os.path.join(folder, "SlangPlayer" + (f" {n}" if n > 1 else "") + ".m3u")
        try:
            with open(path, "x", encoding="utf-8", newline="\n") as f:     # never replaces a file
                f.write("\n".join(lines) + "\n")
                f.flush()
                os.fsync(f.fileno())
            return path
        except FileExistsError:
            n += 1


class Store:
    """Saved streams, playlists and settings, kept in the app's data folder."""

    DEFAULTS = {"shuffle": False, "repeat": "off", "screen_off": 2, "folder": None, "theme": "Snake",
                "backdrop": "theme", "blur": 4, "fade": 70, "theme_blur": 0, "visual": "bars", "cover": "theme",
                "eq": {}, "presets": [], "snake": {}}

    def __init__(self, folder):
        self.path = os.path.join(folder, "streams.json")
        self.lists_path = os.path.join(folder, "playlists.json")
        self.streams = []
        # The first one is always there and holds the favorite songs.
        self.playlists = [{"id": 0, "name": "Favorites", "songs": []}]
        self.settings = {key: type(value)(value) if isinstance(value, (dict, list)) else value
                         for key, value in self.DEFAULTS.items()}
        self.scores = []            # the best results in the hidden game: [who, points, seconds], the best first
        self.feats = []             # what was achieved in it
        self.initials = ""          # the last ones that were given for a high score
        self._open(self.path, self._read)
        self._open(self.lists_path, self._read_lists)
        self.eq = equalizer.read(self.settings["eq"])
        self.presets = [equalizer.read(p) for p in self.settings["presets"]]
        self.favorites = set()      # the addresses of all favorites, both streams and songs
        self.count_favorites()

    @staticmethod
    def _open(path, read):
        try:
            with open(path, encoding="utf-8") as f:
                read(json.load(f))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"could not read {os.path.basename(path)}: {e}", flush=True)
            try:
                os.replace(path, path + ".damaged")
            except OSError:
                pass

    def _read(self, saved):
        for s in saved["streams"]:
            self.streams.append({
                "name": str(s["name"]), "url": str(s["url"]), "auto": bool(s.get("auto")), "local": False,
                "group": str(s.get("group") or ""), "favorite": bool(s.get("favorite"))})
        for key in self.DEFAULTS:
            value = saved.get("settings", {}).get(key, self.DEFAULTS[key])
            if key == "folder" or type(value) is type(self.DEFAULTS[key]):
                self.settings[key] = value
        s = self.settings
        for key in ("blur", "theme_blur"):
            s[key] = max(0, min(5, s[key]))
        s["fade"] = max(0, min(100, s["fade"]))
        s["presets"] = [p for p in s["presets"] if isinstance(p, dict)]
        if s["shuffle"] and s["repeat"] == "one":       # up to 0.3.3 both could be on
            s["repeat"] = "all"
        snake = s["snake"]
        self.initials = str(snake.get("initials", ""))[:3]
        self.scores = [[str(who), int(points), int(seconds)] for who, points, seconds in snake.get("scores", [])]
        self.feats = [str(f) for f in snake.get("feats", [])]

    def _read_lists(self, saved):
        lists = [{"id": int(p["id"]), "name": str(p["name"]), "songs": [
            {"name": str(s["name"]), "url": str(s["url"]), "local": True, "artist": str(s.get("artist", "")),
             "album": str(s.get("album", ""))} for s in p["songs"]]} for p in saved["playlists"]]
        self.playlists[0]["songs"] = next((p["songs"] for p in lists if p["id"] == 0), [])
        self.playlists += [p for p in lists if p["id"] != 0]

    @staticmethod
    def _write(path, data):
        """Write to a new file first, so a flat battery cannot destroy the old one."""
        try:
            with open(path + ".new", "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(path + ".new", path)
            return True
        except OSError as e:
            print(f"could not save: {e}", flush=True)
            return False

    def save(self):
        self.count_favorites()
        self.settings.update(eq=self.eq, presets=self.presets,
                             snake={"initials": self.initials, "scores": self.scores, "feats": self.feats})
        return self._write(self.path, {
            "streams": [{k: s[k] for k in ("name", "url", "auto", "group", "favorite")} for s in self.streams],
            "settings": self.settings})

    def save_lists(self):
        self.count_favorites()
        return self._write(self.lists_path, {"playlists": [
            {**p, "songs": [{k: s.get(k, "") for k in ("name", "url", "artist", "album")} for s in p["songs"]]}
            for p in self.playlists]})

    def count_favorites(self):
        self.favorites = {s["url"] for s in self.streams if s["favorite"]}
        self.favorites |= {s["url"] for s in self.playlists[0]["songs"]}

    def playlist(self, number):
        return next((p for p in self.playlists if p["id"] == number), None)

    def add(self, url, name="", group=""):
        """Add a stream. Returns False if the address is already saved."""
        if any(s["url"] == url for s in self.streams):
            return False
        self.streams.append({"name": name or name_from(url), "url": url, "auto": not name, "local": False,
                             "group": group, "favorite": False})
        return True
