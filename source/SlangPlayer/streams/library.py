"""Saved streams, settings, playlist files and folder browsing.

A track is a dict: {"name", "url", "local"}. "url" is a web address or a file path.
"""

import json
import os
import re
from urllib.parse import unquote, urlsplit

AUDIO = {
    "mp3", "mp2", "aac", "m4a", "m4b", "mp4", "m4v", "ogg", "oga", "opus", "flac", "wav",
    "wma", "aif", "aiff", "ape", "wv", "tta", "mka", "mkv", "webm", "mov", "ac3", "dts",
    "amr", "caf", "au", "ts", "3gp",
}
PLAYLISTS = {"m3u", "m3u8", "pls", "hls"}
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


def is_web(address):
    return address.lower().startswith(WEB)


def clean_address(text):
    """Return a playable web address, or None if it does not look like one."""
    text = "".join(text.split())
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


def _track(entry, name, folder):
    entry = entry.strip()
    if not entry:
        return None
    if is_web(entry):
        return {"name": name or name_from(entry), "url": entry, "local": False}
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
    else:
        name = ""
        for line in text.splitlines():
            line = line.strip()
            if line.upper().startswith("#EXTINF"):
                # The name follows the first comma that is outside quotes.
                name = re.sub(r'"[^"]*"', "", line).partition(",")[2].strip()
            elif line and not line.startswith("#"):
                tracks.append(_track(line, name, folder))
                name = ""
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
        lines += ["#EXTINF:-1," + " ".join(s["name"].split()), s["url"].strip()]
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
    """Saved streams and settings, kept in the app's data folder."""

    DEFAULTS = {"shuffle": False, "repeat": "off", "screen_off": 2, "folder": None,
                "theme": "Snake", "backdrop": "theme", "blur": 4, "fade": 70, "theme_blur": 0, "visual": "bars"}

    def __init__(self, folder):
        self.path = os.path.join(folder, "streams.json")
        self.streams = []
        self.settings = dict(self.DEFAULTS)
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            for s in saved["streams"]:
                self.streams.append({"name": str(s["name"]), "url": str(s["url"]),
                                     "auto": bool(s.get("auto")), "local": False})
            for key in self.DEFAULTS:
                value = saved.get("settings", {}).get(key, self.DEFAULTS[key])
                if key == "folder" or type(value) is type(self.DEFAULTS[key]):
                    self.settings[key] = value
            for key in ("blur", "theme_blur"):
                self.settings[key] = max(0, min(5, self.settings[key]))
            self.settings["fade"] = max(0, min(100, self.settings["fade"]))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"could not read saved streams: {e}", flush=True)
            try:
                os.replace(self.path, self.path + ".damaged")
            except OSError:
                pass

    def save(self):
        """Write to a new file first, so a flat battery cannot destroy the list."""
        streams = [{k: s[k] for k in ("name", "url", "auto")} for s in self.streams]
        temp = self.path + ".new"
        try:
            with open(temp, "w", encoding="utf-8") as f:
                json.dump({"streams": streams, "settings": self.settings}, f, indent=1,
                          ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, self.path)
            return True
        except OSError as e:
            print(f"could not save: {e}", flush=True)
            return False

    def add(self, url, name=""):
        """Add a stream. Returns False if the address is already saved."""
        if any(s["url"] == url for s in self.streams):
            return False
        self.streams.append({"name": name or name_from(url), "url": url, "auto": not name,
                             "local": False})
        return True
