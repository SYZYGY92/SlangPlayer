"""Controls the mpv player that comes with muOS, over its JSON socket.

A thread reads the socket. Everything else happens in poll(), on the main thread.
"""

import json
import os
import queue
import socket
import subprocess
import threading
import time

from . import equalizer
from .library import extension

# mpv quits if it is given an option it was built without, as muOS's is for scripting
# (--ytdl, --load-scripts). BASIC is all the app cannot do without.
BASIC = ["--no-config", "--idle=yes", "--vid=no", "--ao=alsa,"]
OPTIONS = BASIC + [
    "--input-terminal=no", "--msg-level=all=error", "--sid=no", "--audio-display=no",
    "--network-timeout=15",
    "--demuxer-max-bytes=8MiB", "--demuxer-max-back-bytes=4MiB",
    "--stream-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
    "--user-agent=Mozilla/5.0 (Linux) SlangPlayer",
]
WATCHED = ["idle-active", "metadata", "media-title", "audio-codec-name", "audio-bitrate",
           "audio-params", "core-idle", "paused-for-cache", "pause", "time-pos", "duration",
           "playlist-pos", "playlist-count", "seekable", "partially-seekable", "file-size",
           "file-format", "mpv-version"]
WAITS = [1, 2, 4, 8, 15]            # seconds before each new try
FILTERS, BAND = 1, 2                # the numbers of replies about the equalizer


class Engine:
    def __init__(self, sock_path):
        self.sock_path = sock_path
        self.log_path = os.path.join(os.path.dirname(sock_path), "mpv.log")
        self.options = OPTIONS
        self.proc = None
        self.sock = None
        self.inbox = queue.Queue()
        self.outbox = []            # commands waiting for the socket
        self.launched = 0.0
        self.paused = False         # what the user asked for; kept from one track to the next
        self.track = None
        self.on_finished = lambda ok: None      # called when a track ends for good
        self.eq = equalizer.flat()
        self.eq_told = None         # the settings that mpv has, or None if it has no filters
        self.eq_at = 0.0            # when they were last put in as a whole
        self.eq_quick = True        # this mpv can change a filter while it runs
        self.eq_failed = False      # this mpv has no such filters
        self.changed = True
        self.props = {}             # kept between tracks: mpv only reports what changes
        self.load_id = 1000
        self._clear()
        self._launch()

    # -- the mpv process ---------------------------------------------------

    def _launch(self):
        self._drop()
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass
        self.inbox = queue.Queue()
        self.outbox = [{"command": ["observe_property", i, p]} for i, p in enumerate(WATCHED, 1)]
        self.outbox.append({"command": ["request_log_messages", "error"]})
        self.launched = time.monotonic()
        self.props = {}
        self.only_hls = False       # this mpv was told to read everything as HLS
        self.moved = False          # and to begin somewhere inside the next file
        self.eq_told, self.eq_at = None, 0.0
        try:
            with open(self.log_path, "wb") as log:
                self.proc = subprocess.Popen(
                    ["mpv", *self.options, f"--input-ipc-server={self.sock_path}"],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        except OSError as e:
            print(f"mpv did not start: {e}", flush=True)
            self.proc = None

    def _closed(self, now):
        """mpv has quit by itself. Note why, and start it again."""
        try:
            with open(self.log_path, encoding="utf-8", errors="replace") as f:
                said = [line.strip() for line in f.read()[-2000:].splitlines() if line.strip()]
        except OSError:
            said = []
        print(f"mpv closed, code {self.proc.returncode}", *said, sep="\n  ", flush=True)
        self.detail = said[0] if said else ""
        if self.options is OPTIONS and now - self.launched < 5:
            print("trying mpv with basic options", flush=True)
            self.options = BASIC
            self._launch()
            if self.track:
                self._load()
        elif self.track:
            self._again(now, "The player closed unexpectedly")

    def _connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(self.sock_path)
        except OSError:
            s.close()
            raise
        return s

    def _read(self, sock, inbox):
        rest = b""
        while True:
            try:
                chunk = sock.recv(65536)
            except OSError:
                chunk = b""
            if not chunk:
                return
            *lines, rest = (rest + chunk).split(b"\n")
            for line in lines:
                try:
                    inbox.put(json.loads(line.decode("utf-8", "replace")))
                except ValueError:
                    pass

    def _drop(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(1.5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.proc = None

    def _send(self, *command, reply=0):
        self.outbox.append({"command": list(command), "request_id": reply})
        self._flush()

    def _flush(self):
        if not self.sock or not self.outbox:
            return
        data = "".join(json.dumps(c) + "\n" for c in self.outbox)
        self.outbox = []
        try:
            self.sock.sendall(data.encode())
        except OSError as e:
            print(f"mpv connection: {e}", flush=True)

    # -- the equalizer -----------------------------------------------------

    def set_eq(self, eq):
        """Equalize the sound like this from now on. mpv hears of it in poll()."""
        self.eq = {**eq, "bands": [dict(b) for b in eq["bands"]]}

    def _tell_eq(self, now):
        """Bring the filters in line with the settings."""
        if self.eq is self.eq_told or not self.proc or self.eq_failed:
            return
        chain = equalizer.chain(self.eq)
        few = equalizer.changes(self.eq_told, self.eq) if self.eq_told and self.eq_quick else None
        if few is not None:
            for change in few:
                self._send("af-command", "eq", *change, reply=BAND)
        elif chain:
            # Older versions need the whole chain again, which can click, so not too often.
            if now - self.eq_at < 0.25:
                return
            self.eq_at = now
            self._send("af", "add", "@eq:" + chain, reply=FILTERS)
        elif self.eq_told:
            self._send("af", "remove", "@eq")
        self.eq_told = self.eq if chain else None

    # -- what the app asks for ---------------------------------------------

    def _new_file(self):
        self.started = False        # mpv has begun opening the current file
        self.sounding = False       # its sound has begun
        self.meta = {}              # its tags
        self.complete = False       # it was heard to its end

    def _clear(self):
        self._new_file()
        self.accepted = False       # mpv has taken the latest request to play
        self.ended = None           # how the last file ended
        self.tries = 0
        self.retry_at = None
        self.playing_since = None
        self.error = ""
        self.detail = ""            # mpv's own words for the last problem

    def play(self, track, keep_pause=False, start=0):
        """Play a track, or go on in it after so many seconds."""
        if not keep_pause:
            self.paused = False
        self._clear()
        self.track = track
        self._load(start)

    def _load(self, start=0):
        if not self.proc or self.proc.poll() is not None:
            self._launch()
        if not self.proc:
            self._fail("The mpv player is missing from this muOS version")
            return
        url = self.track["url"]
        self._new_file()
        self.accepted, self.ended, self.retry_at = False, None, None
        self.load_id += 2
        # Some HLS streams hide behind a name that mpv does not recognise.
        path = url.split("?")[0]
        looks_hls = "hls" in url.lower() or "m3u8" in url.lower()
        force = self.tries % 2 == 0 if extension(path) == "hls" else (
            looks_hls and self.tries % 2 == 1)
        print(f"play: {time.strftime('%H:%M:%S')} {url}" + (" as HLS" if force else ""), flush=True)
        if force:
            self._send("set_property", "demuxer-lavf-format", "hls")
            self._send("set_property", "demuxer-lavf-o", "allowed_extensions=ALL")
            self.only_hls = True
        elif self.only_hls:
            # Older mpv versions cannot clear the format again: they look for a format without
            # a name, and then nothing plays. A new mpv is the only sure way back.
            self._launch()
            if not self.proc:
                self._fail("The mpv player did not start again")
                return
        if start or self.moved:
            self._send("set_property", "start", f"{start:.1f}" if start else "none")
            self.moved = bool(start)
        self._send("set_property", "pause", self.paused)
        self._send("loadfile", url, "replace", reply=self.load_id)
        self.changed = True

    def stop(self):
        self.track = None
        self._clear()
        self._send("stop")
        self.changed = True

    def toggle_pause(self):
        if self.state == "error":
            self.play(self.track)
        elif self.track:
            self.paused = not self.paused
            self._send("set_property", "pause", self.paused)

    def seek(self, seconds):
        if self.duration:
            self._send("seek", seconds, "relative")
            return True
        return False

    def step_inside(self, by):
        """Move inside a web playlist that holds several streams."""
        count, pos = self.props.get("playlist-count") or 0, self.props.get("playlist-pos")
        if pos is None or not 0 <= pos + by < count:
            return False
        self._send("playlist-next" if by > 0 else "playlist-prev", "force")
        return True

    # -- what the app shows ------------------------------------------------

    @property
    def state(self):
        if not self.track:
            return "stopped"
        if self.error:
            return "error"
        if self.retry_at:
            return "reconnecting"
        if not self.sounding:
            return "connecting"
        if self.props.get("pause"):
            return "paused"
        if self.props.get("paused-for-cache") or self.props.get("core-idle"):
            return "buffering"
        return "playing"

    @property
    def live(self):
        """True for a stream with no end. mpv gives those a "duration" too: what it has stored."""
        p = self.props
        if self.track and self.track["local"] or p.get("seekable") and not p.get("partially-seekable"):
            return False
        # A whole file from a server that cannot skip still has a size. An HLS size is only
        # that of its index.
        return not p.get("file-size") or "hls" in str(p.get("file-format"))

    @property
    def duration(self):
        d = self.props.get("duration")
        return d if self.sounding and isinstance(d, (int, float)) and d > 0 and not self.live else 0

    @property
    def position(self):
        return (self.props.get("time-pos") or 0) if self.sounding else 0

    def _set_meta(self, data):
        self.meta = {str(k).lower(): v for k, v in data.items()} if isinstance(data, dict) else {}

    def _meta(self, *names):
        for n in names:
            if isinstance(self.meta.get(n), str) and self.meta[n].strip():
                return self.meta[n].strip()
        return ""

    @property
    def station(self):
        return self._meta("icy-name")

    @property
    def title(self):
        """The song now playing, if the stream or file says."""
        song, artist = self._meta("icy-title", "title"), self._meta("artist")
        if song and artist and not self._meta("icy-title"):
            return f"{artist} - {song}"
        if song:
            return song
        # In a web playlist, mpv's title is the name of the chosen entry.
        if (self.props.get("playlist-count") or 0) > 1:
            return self.props.get("media-title") or ""
        return ""

    @property
    def song(self):
        return self._meta("title")

    @property
    def artist(self):
        return self._meta("artist", "album_artist")

    @property
    def album(self):
        return self._meta("album")

    @property
    def quality(self):
        parts = []
        if self.props.get("audio-codec-name"):
            parts.append(str(self.props["audio-codec-name"]).upper().split("_")[0])
        rate = self.props.get("audio-bitrate")
        if rate:
            parts.append(f"{round(rate / 1000)} kbps")
        params = self.props.get("audio-params") or {}
        if params.get("samplerate"):
            parts.append(f"{params['samplerate'] / 1000:g} kHz")
        return "  ".join(parts)

    # -- main thread upkeep ------------------------------------------------

    def poll(self):
        now = time.monotonic()
        if self.proc and not self.sock:
            try:
                self.sock = self._connect()
                threading.Thread(target=self._read, args=(self.sock, self.inbox),
                                 daemon=True).start()
            except OSError:
                if now - self.launched > 10 and self.track and not self.error:
                    self._fail("The mpv player did not respond")
        self._tell_eq(now)
        self._flush()
        while True:
            try:
                self._handle(self.inbox.get_nowait(), now)
            except queue.Empty:
                break
        if self.proc and self.proc.poll() is not None and not self.error and not self.retry_at \
                and (self.track or self.options is OPTIONS and now - self.launched < 5):
            self._closed(now)
        if self.state == "playing":
            self.playing_since = self.playing_since or now
            if now - self.playing_since > 30:
                self.tries = 0
        else:
            self.playing_since = None
        if self.retry_at and now >= self.retry_at:
            self._load()

    def _handle(self, msg, now):
        event, reply = msg.get("event"), msg.get("request_id")
        if not event:
            if reply == self.load_id:
                self.accepted = True        # anything before this was about the last track
            elif reply == self.load_id + 1 and self.sounding:
                self._set_meta(msg.get("data"))
                self.changed = True
            elif reply == BAND and msg.get("error") != "success" and self.eq_quick:
                self.eq_quick, self.eq_told = False, {}
            elif reply == FILTERS and msg.get("error") != "success":
                print(f"equalizer: {msg.get('error')}", flush=True)
                self.eq_failed = self.changed = True
        elif event == "property-change":
            name, data = msg.get("name"), msg.get("data")
            old = self.props.get(name)
            self.props[name] = data
            if name == "mpv-version" and data:
                print(f"player: {data}", flush=True)
            if name == "metadata" and self.meta:
                self._set_meta(data)
            if name == "time-pos":
                if data and self.duration:
                    self.complete = data >= self.duration - 3
                # The clock shows whole seconds, so that is all that needs a redraw.
                self.changed |= (old is None) != (data is None) or int(old or 0) != int(data or 0)
            elif old != data:
                self.changed = True
            if name == "idle-active" and data and self.track and self.ended:
                self._over(now)
        elif event == "start-file" and self.accepted:
            self._new_file()
            self.started = True
            self.changed = True
        elif event == "playback-restart" and self.started and not self.sounding:
            self.sounding = self.changed = True
            self._send("get_property", "metadata", reply=self.load_id + 1)
        elif event == "end-file" and self.started:
            if msg.get("reason") in ("eof", "error"):
                local = self.track and self.track["local"]
                self.ended = "error" if msg["reason"] == "error" else (
                    "finished" if local or self.complete else "dropped")
                if msg.get("file_error"):
                    self.detail = str(msg["file_error"])
        elif event == "log-message":
            self.detail = str(msg.get("text", "")).strip() or self.detail
            print(f"mpv: {time.strftime('%H:%M:%S')} {msg.get('prefix')}: {self.detail}", flush=True)

    def _over(self, now):
        ended, self.ended = self.ended, None
        if ended == "finished":
            self.track = None
            self.changed = True
            self.on_finished(True)
        elif self.track["local"]:
            self._fail("This file could not be played")
            self.on_finished(False)
        else:
            self._again(now, "Could not play this stream" if ended == "error"
                        else "The stream stopped")

    def _again(self, now, why):
        if self.tries < len(WAITS):
            self.retry_at = now + WAITS[self.tries]
            self.tries += 1
            self.changed = True
        else:
            self._fail(why)

    def _fail(self, why):
        self.error = why
        self.retry_at = None
        self.changed = True
        print(f"error: {why} ({self.detail})", flush=True)

    def close(self):
        self.track = None
        self._drop()
