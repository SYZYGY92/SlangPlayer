"""The screens and what the buttons do."""

import os
import random
import select
import time
from typing import Callable, NamedTuple, Optional

from . import VERSION, gfx as G, library
from .art import Art, find
from .index import Index
from .keyboard import Keyboard
from .library import Store
from .themes import Themes
from .visual import GHOSTS, Visual

ROW, TOP, SHOWN = 36, 46, 9         # list row height, first row, rows on screen
LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.txt")
SNAKE_WIDE = 20             # columns of the letter art that are the snake
TABS = ["streams", "library", "files"]
REPEATS = {"off": "all", "all": "one", "one": "off"}
SCREEN_OFF = [0, 1, 2, 5, 10]       # minutes
SLEEP = [0, 15, 30, 60, 90]         # minutes
STATES = {"stopped": "Stopped", "connecting": "Connecting…", "reconnecting": "Reconnecting…",
          "buffering": "Buffering…", "playing": "Playing", "paused": "Paused"}
BACKDROPS = {"theme": "From theme", "art": "Album art", "picture": "My picture"}
BLURS = {0: "Off", 2: "Light", 4: "Medium", 5: "Strong"}
FADES = [40, 50, 60, 70, 80, 90]    # percent of the theme's background color over the picture
VISUALS = {"bars": "10 bands", "bars31": "31 bands", "level": "Level bars", "wave": "Waveform",
           "off": "Off"}
QUIET = {"VOLUP", "VOLDOWN"}


def clock(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def following(options, value):
    return options[(options.index(value) + 1) % len(options)] if value in options else options[0]


def many(n, what):
    return f"{n} {what}" + ("" if n == 1 else "s")


class Rows:
    """A list with a selected row."""

    def __init__(self, items=(), at=0):
        self.items, self.at, self.top = list(items), at, 0
        self.move(0)

    def move(self, by, wrap=False):
        last = len(self.items) - 1
        at = self.at + by
        if wrap and last >= 0:
            at = 0 if at > last else last if at < 0 else at
        self.at = max(0, min(last, at))
        self.top = max(0, min(max(self.top, self.at - SHOWN + 1), self.at))

    @property
    def item(self):
        return self.items[self.at] if self.items else None


class Menu(NamedTuple):
    heading: str
    rows: Rows                      # of (label, value, action)
    on_move: Optional[Callable] = None
    on_cancel: Optional[Callable] = None
    on_x: Optional[Callable] = None


def read_logo():
    """The letter art at the top of About, as lines for a Page. Each holds two rows of it."""
    try:
        with open(LOGO, encoding="utf-8") as f:
            rows = f.read().rstrip("\n").split("\n")
    except OSError:
        return []
    rows += [""] * (len(rows) % 2)
    return [("art", "\n".join(rows[n:n + 2])) for n in range(0, len(rows), 2)]


class Page:
    """Text to read and scroll. Lines are (style, text), style being title, text, item, more or art."""

    SHOWN = 15

    def __init__(self, heading, lines):
        self.heading, self.lines, self.top = heading, lines, 0

    def move(self, by):
        self.top = max(0, min(self.top + by, len(self.lines) - self.SHOWN))


class Level:
    """One step into the library: its heading, how to make its rows, and the rows."""

    def __init__(self, heading, build):
        self.heading, self.build = heading, build
        self.rows = Rows(build())

    def refresh(self):
        self.rows = Rows(self.build(), self.rows.at)


class App:
    def __init__(self, gfx, engine, system, data, make_pad):
        self.g, self.engine, self.system = gfx, engine, system
        self.store = Store(data)
        self.themes = Themes(data)
        self.show_theme(self.store.settings["theme"])
        self.art = Art(gfx)
        self.visual = Visual()
        self.index = Index(data)
        self.my_picture = os.path.join(data, "background.jpg")
        self.shown = None           # the background picture on the screen now
        self.make_pad = make_pad
        self.pad = make_pad(self.on_button, self.on_dpad)
        self.pad_retry = 0.0
        engine.on_finished = self.on_finished

        self.running = True
        self.dirty = True
        self.tab = "streams"
        self.view = "list"          # list or player
        self.streams = Rows(self.store.streams)
        self.levels = [Level("", self.library_home)]
        self.folder = None          # None is the list of storage cards
        self.playlist = None        # path of the playlist file that is open
        self.files = Rows()
        self.open_folder(self.store.settings["folder"], quiet=True)
        self.page = None            # text shown over the menu
        self.menu = None
        self.keyboard = None
        self.queue, self.order, self.at = [], [], 0
        self.bad_files = 0
        self.message, self.message_until = "", 0.0
        self.sleep_minutes, self.sleep_at = 0, None
        self.dark = False
        self.touched = time.monotonic()
        self.pad_dpad = (0, 0)
        self.dpad, self.repeat_at = (0, 0), 0.0
        self.delete_at = None       # when a held B deletes the next letter
        self.battery = system.battery()
        self.battery_at = 0.0
        self.wifi, self.wifi_at = None, 0.0
        self.minute = None
        self.counted = 0
        if self.index.folders:
            self.index.scan()       # quick: only new and changed files are opened

    @property
    def rows(self):
        return {"streams": self.streams, "files": self.files,
                "library": self.levels[-1].rows}[self.tab]

    @property
    def streaming(self):
        """True while a web stream is in use, also when it is paused or reconnecting."""
        track = self.engine.track
        return bool(track) and not track["local"]

    # -- playing -----------------------------------------------------------

    def start_queue(self, tracks, at):
        self.queue, self.bad_files = list(tracks), 0
        self.make_order(at)
        self.play_current()

    def make_order(self, first):
        self.order = list(range(len(self.queue)))
        self.at = first
        if self.store.settings["shuffle"] and self.order:
            self.order.remove(first)
            random.shuffle(self.order)
            self.order.insert(0, first)
            self.at = 0

    def play_current(self, automatic=False):
        # A pause pressed just as a track ends also holds the next one.
        self.engine.play(self.queue[self.order[self.at]], keep_pause=automatic)

    def current(self):
        return self.queue[self.order[self.at]] if self.queue else None

    def step(self, by, automatic=False):
        """Go to another track. Returns False at the end of the list."""
        if not self.queue:
            return False
        if not automatic:
            self.bad_files = 0
            if self.engine.step_inside(by):
                return True
        at = self.at + by
        if not 0 <= at < len(self.order):
            if automatic and self.store.settings["repeat"] != "all":
                return False
            at %= len(self.order)
        self.at = at
        self.play_current(automatic)
        return True

    def on_finished(self, ok):
        track = self.current()
        if not ok:
            # Skip a bad file, but stop if every file in the list is bad.
            self.bad_files += 1
            if len(self.queue) > 1 and self.bad_files < len(self.queue):
                self.say(f"Could not play {track['name']}")
                self.step(1, automatic=True)
            return
        self.bad_files = 0
        if self.store.settings["repeat"] == "one":
            self.play_current(automatic=True)
        elif track in self.store.streams:
            self.say("Finished")
        else:
            self.step(1, automatic=True)

    def stop(self):
        self.engine.stop()
        self.queue, self.order, self.at = [], [], 0
        self.view = "list"

    def toggle(self):
        if self.engine.track:
            self.engine.toggle_pause()
        elif self.queue:
            self.play_current()

    def play_row(self, rows):
        """Play the selected row, followed by the other tracks of its list."""
        tracks = [r for r in rows.items if r["kind"] == "track"]
        self.start_queue([r["track"] for r in tracks],
                         next(i for i, r in enumerate(tracks) if r is rows.item))
        self.view = "player"

    # -- files -------------------------------------------------------------

    def open_folder(self, path, select_path=None, quiet=False):
        try:
            rows = library.list_folder(path)
        except OSError as e:
            print(f"folder: {e}", flush=True)
            if not quiet:
                self.say("That folder could not be opened")
                return
            path, rows = None, library.list_folder(None)
        at = next((i for i, r in enumerate(rows) if r["path"] == select_path), 0)
        self.folder, self.playlist, self.files = path, None, Rows(rows, at)

    def open_playlist(self, path):
        try:
            tracks = library.read_playlist(path)
        except OSError as e:
            print(f"playlist: {e}", flush=True)
            self.say("That playlist could not be opened")
            return
        if tracks is None:          # one HLS stream, not a list
            self.start_queue([{"name": os.path.basename(path), "url": path, "local": True}], 0)
            self.view = "player"
        elif not tracks:
            self.say("That playlist is empty")
        else:
            self.playlist = path
            self.files = Rows([{"kind": "track", "name": t["name"], "path": t["url"], "track": t}
                               for t in tracks])

    def choose_file(self):
        row = self.files.item
        if not row:
            return
        if row["kind"] == "folder":
            self.open_folder(row["path"])
        elif row["kind"] == "playlist":
            self.open_playlist(row["path"])
        elif row["kind"] == "theme":
            self.import_theme(row["path"])
        elif row["kind"] == "image":
            self.use_picture(row["path"])
        else:
            self.play_row(self.files)

    def go_up(self):
        """Leave the open playlist or folder. Returns False at the top."""
        if self.playlist:
            self.open_folder(self.folder, self.playlist)
        elif self.folder is None:
            return False
        elif self.folder in [p for _n, p in library.ROOTS]:
            self.open_folder(None, self.folder)
        else:
            self.open_folder(os.path.dirname(self.folder), self.folder)
        return True

    # -- library -----------------------------------------------------------

    def library_home(self):
        ix = self.index
        if not ix.folders:
            return []

        def row(name, n, build):
            return {"kind": "group", "name": name, "note": str(n),
                    "open": lambda: self.enter(name, build)}
        return [
            row("Artists", len(ix.artists()), self.artist_rows),
            row("Albums", len(ix.albums()), self.album_rows),
            row("Genres", len(ix.genres()), lambda: self.group_rows(ix.genres(), ix.by_genre)),
            row("Songs", len(ix.entries), lambda: self.song_rows(ix.songs())),
            row("Folders", len(ix.folders), self.folder_rows)]

    def enter(self, heading, build):
        self.levels.append(Level(heading, build))

    def song_rows(self, tracks, show="artist"):
        return [{"kind": "track", "name": t["name"], "note": t.get(show, ""), "track": t}
                for t in tracks]

    def group_rows(self, groups, songs):
        return [{"kind": "group", "name": name, "note": many(n, "song"),
                 "songs": lambda name=name: songs(name),
                 "open": lambda name=name: self.enter(name, lambda: self.song_rows(songs(name)))}
                for name, n in groups]

    def album_rows(self, artist=None):
        return [{"kind": "album", "name": a["name"], "note": "" if artist else a["artist"],
                 "path": a["path"], "songs": lambda a=a: self.index.album(a["key"]),
                 "open": lambda a=a: self.enter(
                     a["name"], lambda: self.song_rows(self.index.album(a["key"])))}
                for a in self.index.albums(artist)]

    def artist_rows(self):
        def one(name):
            albums = self.album_rows(name)
            every = {"kind": "group", "name": "All songs", "note": "", "open": lambda: self.enter(
                name, lambda: self.song_rows(self.index.by_artist(name), "album"))}
            return [every] + albums if albums else []
        return [{"kind": "group", "name": name, "note": many(n, "song"),
                 "songs": lambda name=name: self.index.by_artist(name),
                 "open": lambda name=name: self.enter(name, lambda: one(name))}
                for name, n in self.index.artists()]

    def folder_rows(self):
        return [{"kind": "indexed", "name": self.nice_path(f), "note": "", "path": f,
                 "open": lambda f=f: self.enter(
                     os.path.basename(f) or f, lambda: self.song_rows(self.index.by_folder(f)))}
                for f in self.index.folders]

    def refresh_library(self):
        for level in self.levels:
            level.refresh()
        self.dirty = True

    def add_folder(self, path):
        if self.index.add_folder(path):
            self.say(f"Scanning {os.path.basename(path) or path}")
        else:
            self.say("Already in the Library")
            self.index.scan()
        self.menu = None
        self.refresh_library()

    def remove_folder(self, path):
        def remove():
            self.menu = None
            self.index.remove_folder(path)
            self.levels = self.levels[:1]
            self.refresh_library()
        self.menu = Menu(f"Take {self.nice_path(path)} out of the Library? No files are deleted.",
                         Rows([("Keep it", "", self.close_menu), ("Take it out", "", remove)]))

    def take_out(self, name, tracks):
        def remove():
            self.menu = None
            self.index.take_out([t["url"] for t in tracks])
            self.refresh_library()
            while len(self.levels) > 1 and not self.levels[-1].rows.items:
                self.levels.pop()       # that was the last song in there
            self.say(f"{many(len(tracks), 'song')} taken out")
        files = "The file is not deleted." if len(tracks) == 1 else "No files are deleted."
        what = name if len(tracks) == 1 else f"{name} ({len(tracks)} songs)"
        self.menu = Menu(f"Take {self.g.fit(what, 15, 500)} out of the Library? {files}",
                         Rows([("Keep it", "", self.close_menu), ("Take it out", "", remove)]))

    def open_left_out(self):
        """The songs that were taken out, to put them back."""
        def back(paths):
            self.menu = None
            self.index.put_back(paths)
            self.say(f"Putting back {many(len(paths), 'song')}")
        paths = sorted(self.index.left_out, key=lambda p: library.natural(os.path.basename(p)))
        self.menu = Menu("Taken out (A puts back, B closes)", Rows(
            [("All of them", many(len(paths), "song"), lambda: back(paths))]
            + [(os.path.splitext(os.path.basename(p))[0], os.path.basename(os.path.dirname(p)),
                lambda p=p: back([p])) for p in paths]))

    def pick_folder(self):
        self.menu = None
        self.tab, self.view = "files", "list"
        self.say("Select a folder, then press X")

    def search(self):
        def done(text):
            self.keyboard = None
            if text.strip():
                self.levels = self.levels[:1]
                self.enter(f"Search: {text.strip()}",
                           lambda: self.song_rows(self.index.search(text)))
        self.ask("Search songs, artists and albums", "", done)

    # -- themes ------------------------------------------------------------

    def show_theme(self, which):
        self.g.set_theme(self.themes.get(which), self.store.settings["theme_blur"])

    def use_theme(self, which):
        self.store.settings["theme"] = which
        self.show_theme(which)

    def import_theme(self, path):
        try:
            which = self.themes.add(path)
        except ValueError as e:
            self.say(f"Not added: {e}")
            return
        self.use_theme(which)
        self.say("Theme added")
        self.save()

    def open_themes(self):
        """A list that shows each theme as you move to it."""
        before = self.store.settings["theme"]
        self.themes.look_on_cards([path for _name, path in library.ROOTS])
        choices = self.themes.choices()

        def keep():
            which = choices[self.menu.rows.at][0]
            if which.startswith("card:"):
                try:
                    which = self.themes.add(which[5:])      # it must also work without the card
                except ValueError as e:
                    self.say(f"Not added: {e}")
                    return
            self.use_theme(which)
            self.menu = None
            self.save()

        def cancel():
            self.show_theme(before)

        def remove():
            which, name, source = choices[self.menu.rows.at]
            if source != "Imported":
                self.say("Built-in themes cannot be deleted" if not source
                         else "This one is a file on the SD card")
                return

            def delete():
                self.themes.remove(which)
                self.use_theme(Store.DEFAULTS["theme"] if before == which else before)
                self.save()
                self.open_themes()
            self.menu = Menu(f"Delete the theme {name}?", Rows([
                ("Keep it", "", self.open_themes), ("Delete", "", delete)]), None, cancel)

        at = next((i for i, c in enumerate(choices) if c[0] == before), 0)
        self.menu = Menu("Themes (A uses, B cancels, X deletes)", Rows(
            [(name, source, keep) for _w, name, source in choices], at),
            lambda: self.show_theme(choices[self.menu.rows.at][0]),
            cancel, remove)
        self.menu.on_move()

    # -- background --------------------------------------------------------

    def backdrop(self):
        """The picture to draw behind everything, or None for the theme's own background."""
        s, track = self.store.settings, self.current()
        path = None
        if s["backdrop"] == "picture":
            path = self.my_picture
        elif s["backdrop"] == "art" and track and track["local"]:
            path = track["url"]
        if not path:
            self.shown = None
            return None
        key = (path, ("wide", s["blur"]))
        picture = self.art.get(*key)
        if picture or self.art.known(*key):
            self.shown = key
        elif self.shown:            # keep the last one until the next is ready
            picture = self.art.get(*self.shown)
        return picture

    def use_picture(self, path):
        """Keep a copy, so the background stays when the original is moved."""
        try:
            raw = find(path)
            surface = self.g.decode(raw, 64, 48) if raw else None
            if not surface:
                self.say("That picture could not be used")
                return
            self.g.discard(surface)
            with open(self.my_picture + ".new", "wb") as f:
                f.write(raw)
            os.replace(self.my_picture + ".new", self.my_picture)
        except OSError as e:
            print(f"background: {e}", flush=True)
            self.say("The picture could not be saved")
            return
        self.art.forget(self.my_picture)
        self.store.settings["backdrop"] = "picture"
        self.save()
        self.say("Set as background")
        self.open_background(1)

    def open_background(self, at=0):
        s = self.store.settings

        def change(key, value, row):
            s[key] = value
            self.save()
            self.open_background(row)

        def show():
            kinds = [k for k in BACKDROPS if k != "picture" or os.path.exists(self.my_picture)]
            change("backdrop", following(kinds, s["backdrop"]), 0)

        def choose():
            self.menu = None
            self.tab, self.view = "files", "list"
            self.say("Open a picture to use it")

        def blur_theme():
            s["theme_blur"] = following(list(BLURS), s["theme_blur"])
            self.show_theme(s["theme"])
            self.save()
            self.open_background(1)
        items = [("Show", BACKDROPS.get(s["backdrop"], "From theme"), show)]
        if s["backdrop"] != "theme":
            items += [
                ("Blur", BLURS.get(s["blur"], "Custom"),
                 lambda: change("blur", following(list(BLURS), s["blur"]), 1)),
                ("Fade", f"{s['fade']}%", lambda: change("fade", following(FADES, s["fade"]), 2))]
        elif self.g.back:           # the theme has a picture of its own
            items.append(("Blur", BLURS.get(s["theme_blur"], "Custom"), blur_theme))
        items.append(("Choose a picture", "", choose))
        self.menu = Menu("Background (A changes, B closes)", Rows(items, at))

    # -- saved streams -----------------------------------------------------

    def save(self):
        if not self.store.save():
            self.say("Could not save. Is the SD card full or locked?")

    def ask(self, heading, text, done):
        def cancel():
            self.keyboard = None
        self.menu = None
        self.keyboard = Keyboard(heading, text, done, cancel)

    def address_ok(self, text, ignore=None):
        url = library.clean_address(text)
        if not url:
            self.say("That is not a web address")
        elif any(s["url"] == url and s is not ignore for s in self.store.streams):
            self.say("That stream is already saved")
        else:
            return url
        return None

    def add_stream(self):
        def got_address(text):
            url = self.address_ok(text)
            if url:
                self.ask("Name (leave empty for automatic)", "", lambda name: got_name(url, name))

        def got_name(url, name):
            self.keyboard = None
            self.store.add(url, name.strip())
            self.streams = Rows(self.store.streams, len(self.store.streams) - 1)
            self.tab, self.view = "streams", "list"
            self.say("Stream saved")
            self.save()

        self.ask("Stream address", "https://", got_address)

    def edit_address(self, stream):
        def done(text):
            url = self.address_ok(text, stream)
            if url:
                self.keyboard = None
                stream["url"] = url
                self.save()
        self.ask("Stream address", stream["url"], done)

    def rename(self, stream):
        def done(text):
            self.keyboard = None
            stream["auto"] = not text.strip()
            stream["name"] = text.strip() or library.name_from(stream["url"])
            self.save()
        self.ask("Name", stream["name"], done)

    def shift_stream(self, by):
        at, to = self.streams.at, self.streams.at + by
        if 0 <= to < len(self.store.streams):
            s = self.store.streams
            s[at], s[to] = s[to], s[at]
            self.streams = Rows(s, to)
            self.save()

    def confirm_delete(self, stream):
        def delete():
            self.store.streams.remove(stream)
            self.streams = Rows(self.store.streams, self.streams.at)
            self.menu = None
            self.save()
        self.menu = Menu(f"Delete {stream['name']}?", Rows([
            ("Keep it", "", self.close_menu), ("Delete", "", delete)]))

    def save_tracks(self, tracks):
        added = sum(self.store.add(t["url"], t["name"]) for t in tracks if not t["local"])
        self.streams = Rows(self.store.streams, self.streams.at)
        self.menu = None
        self.say(f"{added} saved to Streams" if added else "Already in Streams")
        if added:
            self.save()

    # -- menu --------------------------------------------------------------

    def close_menu(self):
        self.menu = None

    def set_option(self, key, value):
        self.store.settings[key] = value
        if key == "shuffle" and self.queue:
            self.make_order(self.order[self.at])
        self.save()
        self.open_menu(self.menu.rows.at)

    def set_sleep(self):
        self.sleep_minutes = following(SLEEP, self.sleep_minutes)
        self.sleep_at = time.monotonic() + self.sleep_minutes * 60 if self.sleep_minutes else None
        self.open_menu(self.menu.rows.at)

    def export_streams(self):
        self.menu = None
        cards = [row["path"] for row in library.list_folder(None)]
        try:
            path = library.export(self.store.streams, cards[0])
        except (OSError, IndexError) as e:
            print(f"export: {e}", flush=True)
            self.say("The SD card could not be written")
            return
        self.say(f"Saved as {self.nice_path(path)}")

    def import_streams(self):
        """Offer the playlists on the cards. The ones elsewhere can be opened under Files."""
        def look():
            self.menu = None
            self.tab, self.view = "files", "list"
            self.say("Open a playlist, then press SELECT to save it")

        cards = [row["path"] for row in library.list_folder(None)]
        rows = [(name, many(len(tracks), "stream"), lambda tracks=tracks: self.save_tracks(tracks))
                for name, _path, tracks in library.find_playlists(cards)]
        heading = "Import streams from" if rows else \
            "No playlist found. Copy an .m3u file to the top of the SD card, not into a folder."
        self.menu = Menu(heading, Rows(rows + [("Look in Files", "", look)]))

    def stream_items(self):
        stream = self.streams.item
        items = [("Add a stream", "", self.add_stream)]
        if stream:
            items += [
                ("Change address", "", lambda: self.edit_address(stream)),
                ("Rename", "", lambda: self.rename(stream)),
                ("Move up", "", lambda: self.shift_stream(-1)),
                ("Move down", "", lambda: self.shift_stream(1)),
                ("Delete", "", lambda: self.confirm_delete(stream))]
        items.append(("Import from .m3u", "", self.import_streams))
        if stream:
            items.append(("Export all to .m3u", "", self.export_streams))
        return items

    def library_items(self):
        def scan():
            self.menu = None
            self.index.scan()
        row = self.rows.item
        items = [("Add a folder", "", self.pick_folder)]
        if row and row["kind"] == "indexed":
            items.append(("Take out this folder", "", lambda: self.remove_folder(row["path"])))
        elif row and row["kind"] == "track":
            items.append(("Take out this song", "",
                          lambda: self.take_out(row["name"], [row["track"]])))
        elif row and row.get("songs"):
            what = "Take out this album" if row["kind"] == "album" else "Take out these songs"
            items.append((what, "", lambda: self.take_out(row["name"], row["songs"]())))
        if self.index.left_out:
            items.append(("Put back songs", str(len(self.index.left_out)), self.open_left_out))
        if self.index.folders:
            items += [("Search", "", self.search), ("Scan for changes", "", scan)]
        return items

    def file_items(self):
        row, items = self.files.item, []
        if self.playlist:
            if not row["track"]["local"]:
                items.append(("Save to Streams", "", lambda: self.save_tracks([row["track"]])))
            tracks = [r["track"] for r in self.files.items if not r["track"]["local"]]
            if len(tracks) > 1:
                items.append((f"Save all {len(tracks)} to Streams", "",
                              lambda: self.save_tracks(tracks)))
            return items
        if row and row["kind"] == "folder":
            items.append(("Add selected to Library", "", lambda: self.add_folder(row["path"])))
        if self.folder:
            items.append(("Add open folder to Library", "", lambda: self.add_folder(self.folder)))
        return items

    def open_menu(self, at=0):
        items = []
        if self.view == "list":
            items = {"streams": self.stream_items, "library": self.library_items,
                     "files": self.file_items}[self.tab]()
        s = self.store.settings
        theme = next((n for w, n, _i in self.themes.choices() if w == s["theme"]),
                     Store.DEFAULTS["theme"])
        items += [
            ("Shuffle", "On" if s["shuffle"] else "Off",
             lambda: self.set_option("shuffle", not s["shuffle"])),
            ("Repeat", {"off": "Off", "all": "All", "one": "One"}.get(s["repeat"], "Off"),
             lambda: self.set_option("repeat", REPEATS.get(s["repeat"], "off"))),
            ("Theme", theme, self.open_themes),
            ("Background", BACKDROPS.get(s["backdrop"], "From theme"), self.open_background),
            ("Visual", VISUALS.get(s["visual"], "Off"),
             lambda: self.set_option("visual", following(list(VISUALS), s["visual"]))),
            ("Sleep timer", f"{self.sleep_minutes} min" if self.sleep_minutes else "Off",
             self.set_sleep),
            ("Screen off while playing", f"{s['screen_off']} min" if s["screen_off"] else "Never",
             lambda: self.set_option("screen_off", following(SCREEN_OFF, s["screen_off"]))),
            ("Turn screen off now", "", self.go_dark)]
        if self.queue:              # also after the last song, which stays on the screen
            items.append(("Stop and clear", "", lambda: (self.stop(), self.close_menu())))
        items += [("About", "", self.open_about), ("Quit", "", self.quit)]
        self.menu = Menu(f"SlangPlayer   v{VERSION}", Rows(items, at))

    def open_page(self, heading, parts):
        """Show text over the menu. B goes back to the menu."""
        lines = []
        for style, text in parts:
            if style == "art":
                lines.append((style, text))
                continue
            if style == "title" and lines:
                lines.append(("text", ""))
            for n, line in enumerate(self.g.wrap(text, 15, 500, 20)):
                lines.append(("more" if n and style == "item" else style, line))
        self.page = Page(heading, lines)

    def open_about(self):
        self.open_page("About", read_logo() + [
            ("title", f"SlangPlayer v{VERSION}"),
            ("text", "Plays web audio streams and the music on your SD card."),
            ("text", "Made for the Anbernic RG35XX Pro with muOS."),
            ("title", "Developer"),
            ("text", "SYZYGY92"),
            ("text", "github.com/SYZYGY92/SlangPlayer"),
            ("title", "On this handheld"),
            ("item", many(len(self.store.streams), "saved stream")),
            ("item", many(len(self.index.songs()), "song") + " in the Library"),
            ("item", f"Player: {self.engine.props.get('mpv-version') or 'not running'}"),
            ("title", "If something does not play"),
            ("text", "Quit the app, then look in this file for the reason:"),
            ("text", "MUOS/application/SlangPlayer/data/launch.log"),
            ("title", "Credits"),
            ("text", "Sound by mpv. The font is DejaVu Sans.")])

    def ask_quit(self):
        self.menu = Menu("Quit SlangPlayer?", Rows([
            ("Stay", "", self.close_menu), ("Quit", "", self.quit)]))

    # -- buttons -----------------------------------------------------------

    def touch(self):
        """Note that someone is there. Returns True if that only lit the screen."""
        self.touched = time.monotonic()
        self.dirty = True
        if self.dark:
            self.dark = False
            self.battery_at = self.wifi_at = 0.0
            self.system.screen(True)
            return True
        return False

    def on_button(self, name, down):
        if name in QUIET:
            return
        if not down:
            if name == "B":
                self.delete_at = None
            return
        if self.touch():
            return
        if self.keyboard:
            if name == "B":
                self.delete_at = time.monotonic() + 0.4
            self.keyboard.button(name)
        elif self.page:
            if name in ("L2", "R2"):
                self.page.move(Page.SHOWN - 1 if name == "R2" else 1 - Page.SHOWN)
            elif name in ("A", "B", "SELECT", "MENU"):
                self.page = None
        elif self.menu:
            self.menu_button(name)
        elif name == "MENU":
            self.ask_quit()
        elif name == "SELECT":
            self.open_menu()
        elif name == "START":
            self.toggle()
        elif self.view == "player":
            self.player_button(name)
        else:
            self.list_button(name)

    def menu_button(self, name):
        menu = self.menu
        if name == "A":
            menu.rows.item[2]()
        elif name == "X" and menu.on_x:
            menu.on_x()
        elif name in ("L2", "R2"):
            menu.rows.move(SHOWN if name == "R2" else -SHOWN)
            if menu.on_move:
                menu.on_move()
        elif name in ("B", "SELECT", "MENU"):
            self.menu = None
            if menu.on_cancel:
                menu.on_cancel()

    def player_button(self, name):
        if name == "A":
            self.toggle()
        elif name in ("B", "Y"):
            self.view = "list"
        elif name == "X":
            self.stop()
        elif name in ("L1", "R1"):
            self.step(1 if name == "R1" else -1)
        elif name in ("L2", "R2"):
            kinds = list(VISUALS)
            self.store.settings["visual"] = following(
                kinds if name == "R2" else kinds[::-1], self.store.settings["visual"])
            self.say(f"Visual: {VISUALS[self.store.settings['visual']]}")
            self.save()

    def list_button(self, name):
        rows = self.rows
        if name in ("L1", "R1"):
            self.tab = TABS[(TABS.index(self.tab) + (1 if name == "R1" else -1)) % len(TABS)]
            if self.tab == "files" and not self.playlist:
                # The card may have changed since the list was read.
                row = self.files.item
                self.open_folder(self.folder, row and row["path"], quiet=True)
        elif name in ("L2", "R2"):
            rows.move(SHOWN if name == "R2" else -SHOWN)
        elif name == "Y":
            if self.queue:
                self.view = "player"
            else:
                self.say("Nothing is playing")
        elif name == "X":
            self.list_x()
        elif name == "A":
            if self.tab == "files":
                self.choose_file()
            elif self.tab == "library":
                if not self.index.folders:
                    self.pick_folder()
                elif rows.items and rows.item["kind"] == "track":
                    self.play_row(rows)
                elif rows.items:
                    rows.item["open"]()
            elif rows.items:
                self.start_queue(self.store.streams, rows.at)
                self.view = "player"
            else:
                self.add_stream()
        elif name == "B":
            if self.tab == "library" and len(self.levels) > 1:
                self.levels.pop()
            elif not (self.tab == "files" and self.go_up()):
                self.ask_quit()

    def list_x(self):
        if self.tab == "streams":
            self.add_stream()
        elif self.tab == "library":
            if self.index.folders:
                self.search()
            else:
                self.pick_folder()
        elif not self.playlist:
            row = self.files.item
            if row and row["kind"] == "folder":
                self.add_folder(row["path"])
            elif self.folder:
                self.add_folder(self.folder)

    def on_dpad(self, x, y):
        self.pad_dpad = (x, y)

    def move(self, x, y):
        if self.touch():
            return
        if self.keyboard:
            self.keyboard.dpad(x, y)
        elif self.page:
            self.page.move(y)
        elif self.menu:
            if y:
                self.menu.rows.move(y, wrap=True)
                if self.menu.on_move:
                    self.menu.on_move()
        elif self.view == "player":
            if not self.engine.seek(x * 10 - y * 60) and x:
                self.say("Live streams cannot be skipped")
        elif y:
            self.rows.move(y, wrap=True)

    def read_dpad(self, now):
        """The D-pad and left stick move things, and repeat when held."""
        x, y = self.pad_dpad
        if not (x or y) and self.pad:
            sx, sy = self.pad.sticks["lx"], self.pad.sticks["ly"]
            if max(abs(sx), abs(sy)) > 0.6:
                x, y = ((sx > 0) - (sx < 0), 0) if abs(sx) > abs(sy) else (0, (sy > 0) - (sy < 0))
        if (x, y) != self.dpad:
            self.dpad, self.repeat_at = (x, y), now + 0.35
            if x or y:
                self.move(x, y)
        elif (x or y) and now >= self.repeat_at:
            self.repeat_at = now + (0.25 if self.view == "player" and not self.menu else 0.08)
            self.move(x, y)

    # -- upkeep ------------------------------------------------------------

    def say(self, message):
        self.message, self.message_until = message, time.monotonic() + 3
        self.dirty = True

    def quit(self):
        self.running = False

    def go_dark(self):
        self.menu = None
        self.dark = True
        self.system.screen(False)

    def tick(self):
        now = time.monotonic()
        if self.g.quit_requested():
            self.quit()
        if self.pad.fd is None or not self.pad.read():
            # The pad can vanish for a moment, for example after sleep.
            if now >= self.pad_retry:
                self.pad_retry = now + 2
                self.pad_dpad = (0, 0)
                self.pad = self.make_pad(self.on_button, self.on_dpad)
        self.read_dpad(now)
        if self.delete_at and now >= self.delete_at and self.keyboard:
            self.delete_at = now + 0.06
            self.keyboard.button("B")
            self.dirty = True

        self.engine.poll()
        if self.engine.changed:
            self.engine.changed = False
            self.dirty = True
        self.learn_name()
        if self.art.poll():
            self.dirty = True
        self.watch_scan()
        busy = self.engine.state in ("playing", "buffering", "connecting", "reconnecting")
        self.system.keep_awake(busy or self.index.scanning)
        if self.sleep_at and now >= self.sleep_at:
            self.sleep_minutes, self.sleep_at = 0, None
            self.stop()
            self.say("Sleep timer: stopped")
        wait = self.store.settings["screen_off"]
        if busy and wait and not self.dark and not self.keyboard \
                and now - self.touched > wait * 60:
            self.go_dark()
        if self.message and now >= self.message_until:
            self.message = ""
            self.dirty = True
        self.watch_levels(now)
        seen = self.view == "player" and not self.dark and not self.keyboard
        self.visual.fine = self.store.settings["visual"] == "bars31"
        if self.visual.want(seen and self.engine.state == "playing"
                            and self.store.settings["visual"] != "off"):
            self.dirty = True
        if self.dirty and not self.dark:
            self.dirty = False
            self.draw()

    def watch_scan(self):
        if self.index.poll():
            self.refresh_library()
            if not self.index.scanning and self.counted:
                self.say(f"Library ready: {many(len(self.index.entries), 'song')}")
            self.counted = 0
        elif self.index.scanning and self.tab == "library" and self.index.done // 25 != self.counted:
            self.counted = self.index.done // 25
            self.dirty = True

    def watch_levels(self, now):
        minute = int(time.time() // 60)
        if minute != self.minute:
            self.minute = minute
            self.dirty = True
        if now >= self.battery_at and not self.dark:
            self.battery_at = now + 2
            battery = self.system.battery()
            if battery != self.battery:
                self.battery = battery
                self.dirty = True
        if not self.streaming:
            self.wifi_at = 0.0      # measure at once when a stream starts
        elif now >= self.wifi_at and not self.dark:
            self.wifi_at = now + 10
            self.system.ask_wifi()
        if self.system.wifi != self.wifi:
            self.wifi = self.system.wifi
            self.dirty = True

    def learn_name(self):
        """A stream saved without a name takes the one its station sends."""
        track = self.engine.track
        if track and track.get("auto") and self.engine.station:
            track["name"], track["auto"] = self.engine.station, False
            self.save()

    def run(self):
        while self.running:
            self.tick()
            wait = 0.2 if self.dark else 0.03
            if self.pad.fd is None:
                time.sleep(wait)
            else:
                select.select([self.pad.fd], [], [], wait)

    def close(self):
        self.store.settings["folder"] = self.folder
        self.store.save()
        self.engine.close()
        self.visual.close()
        self.index.close()
        self.art.close()
        if self.dark:
            self.system.screen(True)
        self.system.keep_awake(False)
        self.g.close()

    # -- drawing -----------------------------------------------------------

    def draw(self):
        g = self.g
        g.begin(self.backdrop(), self.store.settings["fade"])
        if self.keyboard:
            self.keyboard.draw(g)
            self.hints("A Type", "B Delete", "X Space", "Y Shift", "L1/R1 Cursor", "START Done",
                       "SELECT Cancel")
        else:
            self.draw_header()
            if self.view == "player":
                self.draw_player()
                self.hints("A Pause", "X Stop and clear", "L1/R1 Track", "D-pad Skip", "B Back",
                           "SELECT Menu")
            else:
                self.draw_list()
                self.draw_strip()
                first = {"streams": ("A Play", "X Add"),
                         "library": ("A Open", "B Back", "X Search"),
                         "files": ("A Open", "B Up", "X Add to Library")}[self.tab]
                self.hints(*first, "Y Playing", "L1/R1 Tabs", "SELECT Menu")
            if self.page:
                self.draw_page()
            elif self.menu:
                self.draw_menu()
        if self.message:
            wide = min(600, g.width(self.message, 17) + 40)
            g.box(320 - wide / 2, 392, wide, 40, G.ACCENT, round=G.CORNERS)
            g.text(self.message, 320, 412, 17, G.BG, "centre", wide - 20)
        g.end()

    def hints(self, *items):
        """Button help along the bottom, spread evenly."""
        g = self.g
        g.panel(0, 450, G.W, 30)
        spare = G.W - 24 - sum(g.width(i, 13) for i in items)
        x, gap = 12, spare / max(1, len(items) - 1)
        for item in items:
            key, _, what = item.partition(" ")
            wide = g.width(item, 13)
            g.text(key, x, 465, 13, G.ACCENT)
            g.text(what, x + wide, 465, 13, G.SOFT, "right")
            x += wide + gap

    def nice_path(self, path):
        for name, root in library.ROOTS:
            if path == root or path.startswith(root + "/"):
                return name + path[len(root):]
        return path

    def eq_levels(self):
        """Low, middle and high sound for the header glyph, or a fixed shape without a visual."""
        bands = self.visual.bands
        if self.visual.proc and any(bands):
            low, high = len(bands) * 3 // 10, len(bands) * 7 // 10
            return max(bands[:low]), max(bands[low:high]), max(bands[high:])
        return 0.5, 1.0, 0.7

    def draw_header(self):
        g = self.g
        g.panel(0, 0, G.W, 38)
        x = 16
        for tab in TABS if self.view == "list" else ():
            on = self.tab == tab
            wide = g.text(tab.capitalize(), x, 18, 17, G.TEXT if on else G.SOFT)
            if on:
                g.box(x, 35, wide, 3, G.ACCENT)
            x += wide + 22
        if self.view == "player":
            for n, level in enumerate(self.eq_levels()):
                tall = 3 + round(13 * level)
                g.box(x + n * 6, 27 - tall, 4, tall, G.ACCENT)
            g.text("Now Playing", x + 26, 18, 17, G.TEXT)
        right = G.W - 12
        if self.battery:
            g.battery(right - 30, 12, *self.battery)
            right -= 36
            right -= g.text(f"{self.battery[0]}%", right, 19, 13, G.SOFT, "right") + 12
        if self.streaming and self.wifi is not None:
            g.wifi(right - 22, 10, self.wifi)
            right -= 34
        right -= g.text(time.strftime("%H:%M"), right, 18, 15, G.SOFT, "right") + 14
        where = ""
        if self.view == "list" and self.tab == "files" and (self.playlist or self.folder):
            where = self.nice_path(self.playlist or self.folder)
        elif self.view == "list" and self.tab == "library":
            where = f"Scanning… {self.index.done}" if self.index.scanning \
                else self.levels[-1].heading
        if where:
            g.text(g.fit(where, 13, right - x, keep_end=self.tab == "files"), x, 19, 13, G.SOFT)

    def draw_rows(self, rows, x, y, wide, shown, paint):
        g = self.g
        top = max(0, min(rows.top, len(rows.items) - shown))
        top = max(min(top, rows.at), rows.at - shown + 1)
        for n, item in enumerate(rows.items[top:top + shown]):
            on = top + n == rows.at
            if on and G.STYLE == "bar":
                g.box(x, y + n * ROW, wide, ROW - 2, G.SELECT, 255, G.CORNERS)
                g.box(x, y + n * ROW + 7, 4, ROW - 16, G.ACCENT, round=2)
            elif on:
                g.box(x, y + n * ROW, wide, ROW - 2, G.SELECT, round=G.CORNERS)
            paint(item, y + n * ROW + ROW // 2 - 1, on)
        if len(rows.items) > shown:
            full = shown * ROW - 2
            size = max(20, full * shown / len(rows.items))
            at = (full - size) * top / (len(rows.items) - shown)
            g.box(x + wide + 3, y, 3, full, G.LINE)
            g.box(x + wide + 3, y + at, 3, size, G.SOFT)

    def draw_list(self):
        g, playing = self.g, self.current()

        def is_playing(track):
            return playing is not None and track is not None and track["url"] == playing["url"]

        def stream_row(s, y, on):
            main = G.SELECT_TEXT if on else G.ACCENT if s is playing else G.TEXT
            used = g.text(s["name"], 24, y, color=main, room=330)
            if s is playing:
                g.text("♪", 34 + used, y, 15, main)
            g.text(g.fit(s["url"].split("://", 1)[1], 13, 230), 612, y, 13,
                   G.SELECT_TEXT if on else G.SOFT, "right")

        def row(r, y, on):
            kind, x = r["kind"], 54
            now = is_playing(r.get("track"))
            main = G.SELECT_TEXT if on else G.ACCENT if now else G.TEXT
            soft = G.SELECT_TEXT if on else G.SOFT
            cover = self.art.get(r["path"], 32) if kind == "album" else None
            if cover:
                g.picture(cover, 18, y - 16, 32, 32)
                x = 60
            else:
                mark = {"folder": "▸", "playlist": "≡", "track": "♪", "theme": "◆", "image": "▣", "group": "▸",
                        "album": "◉", "indexed": "▸"}[kind]
                quiet = kind == "track" and not now
                g.text(mark, 34, y, 17, main if on else G.SOFT if quiet else G.ACCENT, "centre")
            note = r.get("note", "")
            used = g.text(note, 612, y, 13, soft, "right", 200) + 16 if note else 0
            g.text(r["name"], x, y, color=main, room=608 - x - used)

        rows = self.rows
        if rows.items:
            self.draw_rows(rows, 10, TOP, 612, SHOWN, stream_row if self.tab == "streams" else row)
            return
        text = {"streams": ("No streams yet", "Press A to add one by typing its address.",
                            "Or press SELECT and import an .m3u or .pls file."),
                "library": ("Your Library is empty", "Press A, then choose a folder with music.",
                            "It is sorted by artist, album and genre."),
                "files": ("Nothing to play here", "", "")}[self.tab]
        if self.tab == "library" and self.index.folders:
            text = ("Nothing found", "", "")
        g.text(text[0], 320, 170, 24, align="centre")
        g.text(text[1], 320, 212, 17, G.SOFT, "centre")
        g.text(text[2], 320, 240, 15, G.SOFT, "centre")

    def status(self):
        e = self.engine
        return e.error if e.state == "error" else STATES[e.state]

    def cover(self, size):
        track = self.current()
        return self.art.get(track["url"], size) if track and track["local"] else None

    def draw_strip(self):
        """What is playing, below the list."""
        g, track, x = self.g, self.current(), 20
        g.box(0, 376, G.W, 1, G.LINE)
        if not track:
            g.text("Nothing playing", 20, 412, 15, G.SOFT)
            return
        cover = self.cover(60)
        if cover:
            g.picture(cover, 12, 383, 60, 60)
            x = 86
        g.text(track["name"], x, 398, room=620 - x)
        wide = g.text(self.status(), x, 426, 15,
                      G.WARN if self.engine.state == "error" else G.ACCENT, room=600 - x)
        more = self.engine.artist if track["local"] else self.engine.title
        if 600 - x - wide > 40:
            g.text(more, x + 16 + wide, 426, 15, G.SOFT, room=600 - x - wide)

    def draw_player(self):
        g, e, track = self.g, self.engine, self.current()
        if not track:
            return
        cover = self.cover(256)
        if cover:
            g.box(22, 56, 260, 260, G.LINE)
            g.picture(cover, 24, 58, 256, 256)
            x, room, align = 304, 316, "left"
        else:
            x, room, align = 320, 580, "centre"

        if track["local"]:
            title = e.song or track["name"]
            under = [e.artist or track.get("artist", ""), e.album or track.get("album", "")]
        else:
            title = e.title or track["name"]
            under = [track["name"] if title != track["name"] else ""]
        lines = g.wrap(title, 24, room, 3)
        under = [u for u in under if u]
        y = (142 if cover else 146) - 16 * len(lines) - 6 * len(under)
        for line in lines:
            g.text(line, x, y, 24, align=align)
            y += 34
        for n, line in enumerate(under):
            g.text(line, x, y + 6 + 26 * n, 17 if n == 0 else 15, G.SOFT, align, room)

        y = 270 if cover else 262
        g.text(self.status(), x, y, 17, G.WARN if e.state == "error" else G.ACCENT, align, room)
        if e.state == "error":
            g.text(e.detail, x, y + 26, 13, G.SOFT, align, room)
            g.text("Press A to try again", x, y + 50, 15, G.SOFT, align)
        else:
            g.text(e.quality, x, y + 26, 15, G.SOFT, align, room)
            if e.duration:
                g.box(24, 346, 592, 6, G.LINE, round=3)
                g.box(24, 346, 592 * min(1, e.position / e.duration), 6, G.ACCENT, round=3)
                g.text(clock(e.position), 24, 370, 15, G.SOFT)
                g.text(clock(e.duration), 616, 370, 15, G.SOFT, "right")
            elif e.state != "connecting":
                g.text(clock(e.position), 320, 350, 24, align="centre")

        s, notes = self.store.settings, []
        if len(self.queue) > 1:
            notes.append(f"{self.order[self.at] + 1} of {len(self.queue)}")
        if s["shuffle"]:
            notes.append("Shuffle")
        if s["repeat"] != "off":
            notes.append(f"Repeat {s['repeat']}")
        if self.sleep_at:
            notes.append(f"Sleep in {max(1, round((self.sleep_at - time.monotonic()) / 60))} min")
        drawn = s["visual"] in VISUALS and s["visual"] != "off"
        g.text("     ".join(notes), 320, 372 if drawn else 424, 15, G.SOFT, "centre")
        if drawn:
            self.draw_visual(s["visual"], 24, 388, 592, 54)

    def draw_visual(self, kind, x, y, w, h):
        g, v = self.g, self.visual
        if kind == "wave":
            step, middle = w / (len(v.wave) - 1), y + h // 2
            across = [x + n * step for n in range(len(v.wave))]
            for age in range(len(v.trail), -1, -1):         # oldest first, newest on top
                wave = v.trail[age - 1] if age else v.wave
                points = [(at, middle - p * (h // 2 - 2)) for at, p in zip(across, wave)]
                if age:
                    g.line(points, G.ACCENT, 170 * (GHOSTS + 1 - age) // (GHOSTS + 1), 1)
                else:
                    g.line(points, G.ACCENT)
        elif kind == "level":
            for n, (level, top) in enumerate(zip(v.levels, v.tops)):
                row = y + 8 + n * 22
                g.text("LR"[n], x, row + 7, 13, G.SOFT)
                g.box(x + 18, row, w - 18, 14, G.LINE, round=min(G.CORNERS, 7))
                g.box(x + 18, row, (w - 18) * level, 14, G.ACCENT, round=min(G.CORNERS, 7))
                if top > 0.01:
                    g.box(x + 18 + (w - 21) * top, row, 3, 14, G.TEXT)
        else:
            wide, gap = w / len(v.bands), 2 if len(v.bands) == 10 else 1
            round_by = min(G.CORNERS, 6 if gap == 2 else 3)
            for n, (band, cap) in enumerate(zip(v.bands, v.caps)):
                left = x + round(n * wide) + gap
                tall = max(2, round((h - 5) * band))
                g.box(left, y + h - tall, wide - 2 * gap, tall, G.ACCENT, round=round_by)
                g.box(left, y + h - 5 - (h - 5) * cap, wide - 2 * gap, 2, G.TEXT)

    def draw_page(self):
        g, page = self.g, self.page
        g.box(0, 0, G.W, G.H, (0, 0, 0), 150)
        g.box(38, 10, 564, 430, G.LINE, round=G.CORNERS and G.CORNERS + 2)
        g.box(40, 12, 560, 426, G.BG, round=G.CORNERS)
        g.text(page.heading, 60, 36, 17, G.SOFT)
        for n, (style, text) in enumerate(page.lines[page.top:page.top + Page.SHOWN]):
            y = 70 + 24 * n
            if style == "art":
                for half, row in enumerate(text.split("\n")):
                    for col, letter in enumerate(row):
                        if letter != " ":       # one by one, as the font is not evenly spaced
                            g.text(letter, 64 + 7 * col, y - 6 + 12 * half, 13,
                                   G.ACCENT if col < SNAKE_WIDE else G.TEXT, "centre")
                continue
            if style == "item":
                g.box(62, y - 2, 4, 4, G.ACCENT)
            g.text(text, 76 if style in ("item", "more") else 60, y, 15,
                   G.ACCENT if style == "title" else G.TEXT)
        if len(page.lines) > Page.SHOWN:
            tall = 360 * Page.SHOWN / len(page.lines)
            g.box(588, 58, 3, 360, G.LINE)
            g.box(588, 58 + 360 * page.top / len(page.lines), 3, tall, G.ACCENT)
        self.hints("D-pad Scroll", "L2/R2 Page", "B Back")

    def draw_menu(self):
        g = self.g
        rows = self.menu.rows
        shown = min(10, len(rows.items))
        heading = g.wrap(self.menu.heading, 15, 360, 3)
        head = 26 + 20 * len(heading)
        high = head + shown * ROW + 8
        y = max(4, 225 - high // 2)
        g.box(0, 0, G.W, G.H, (0, 0, 0), 150)
        g.box(118, y - 2, 404, high + 4, G.LINE, round=G.CORNERS and G.CORNERS + 2)
        g.box(120, y, 400, high, G.BG, round=G.CORNERS)
        for n, line in enumerate(heading):
            g.text(line, 140, y + 23 + 20 * n, 15, G.SOFT)

        def paint(item, at, on):
            used = g.text(item[1], 496, at, 17, G.SELECT_TEXT if on else G.ACCENT, "right", 150)
            g.text(item[0], 142, at, color=G.SELECT_TEXT if on else G.TEXT, room=340 - used)

        self.draw_rows(rows, 128, y + head - 2, 378, shown, paint)
