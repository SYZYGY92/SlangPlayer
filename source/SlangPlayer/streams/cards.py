"""The third tab: the storage cards and their folders, with the music, playlists, themes and pictures in them. And the
search, whose results come from everywhere."""

import os

from . import library
from .index import inside
from .library import plain
from .lists import Blank, Item, Level, Line, Tab

FOUND = 300                         # songs that a search shows at most


class Cards(Tab):
    def __init__(self, app, folder):
        super().__init__(app)
        self.open_again(folder)

    def top(self):
        return Level("", lambda: [self.app.songs.favorites_line()] + library.list_folder(None), self.line)

    @property
    def folder(self):
        """The folder that is open, or None."""
        return next((level.key for level in reversed(self.stack) if isinstance(level.key, str)), None)

    def refresh(self):
        """Only the lists in memory. A folder is read again when this tab is opened."""
        for level in self.stack:
            if not isinstance(level.key, str):
                level.refresh()

    def look_again(self):
        """Files may have changed since the folder was read, or the card is gone."""
        while True:
            try:
                return self.level.refresh()
            except OSError as e:
                print(f"folder: {e}", flush=True)
                self.stack.pop()

    # -- folders -----------------------------------------------------------

    def line(self, row):
        kind, name, path = row["kind"], row["name"], row["path"]
        if kind == "track":
            return self.track_line(row["track"])
        if kind == "folder":
            return Line("▸", name, open=lambda: self.open_folder(path), items=lambda: [
                Item("Add selected to Library", lambda: self.app.songs.add_folder(path))])
        mark, open_it = {"playlist": ("≡", self.open_playlist), "theme": ("◆", self.app.looks.add),
                         "image": ("▣", self.app.looks.use_picture)}[kind]
        return Line(mark, name, open=lambda: open_it(path))

    def track_line(self, track):
        if track["local"]:
            return Line("♪", track["name"], track=track, cover=track["url"],
                        items=lambda: self.app.songs.song_items(track))
        return Line("♪", track["name"], track=track, items=lambda: [
            Item("Save to Streams", lambda: self.app.stations.keep([track]))])

    def track_items(self, level):
        """What can be done with all that a folder or a playlist holds."""
        tracks = level.tracks()
        web = [t for t in tracks if not t["local"]]
        return self.app.songs.songs_items([t for t in tracks if t["local"]]) + (
            [Item(f"Save all {len(web)} to Streams", lambda: self.app.stations.keep(web))] if len(web) > 1 else [])

    def folder_level(self, path):
        def items():
            return self.track_items(level) + [
                Item("Add open folder to Library", lambda: self.app.songs.add_folder(path))]
        level = Level(library.nice_path(path), lambda: library.list_folder(path), self.line, items, key=path)
        return level

    def open_folder(self, path):
        try:
            self.app.push(self.folder_level(path))
        except OSError as e:
            print(f"folder: {e}", flush=True)
            self.app.say("That folder could not be opened")

    def open_again(self, folder):
        """Open the folder from the last time, with all those above it."""
        root = next((path for _name, path in library.ROOTS if folder and inside(folder, path)), None)
        if root is None:
            return
        steps = [root]
        for name in os.path.relpath(folder, root).split(os.sep) if folder != root else ():
            steps.append(os.path.join(steps[-1], name))
        for path in steps:
            level = self.level
            level.at = next(
                (n for n, row in enumerate(level.inside) if isinstance(row, dict) and row["path"] == path), 0)
            try:
                self.stack.append(self.folder_level(path))
            except OSError:
                return

    def open_playlist(self, path):
        try:
            tracks = library.read_playlist(path)
        except OSError as e:
            print(f"playlist: {e}", flush=True)
            return self.app.say("That playlist could not be opened")
        name = os.path.basename(path)
        if tracks is None:          # one HLS stream, not a list
            self.app.play([{"name": name, "url": path, "local": True}], 0)
        elif not tracks:
            self.app.say("That playlist is empty")
        else:
            level = Level(library.nice_path(path), lambda: tracks, self.track_line, lambda: self.track_items(level))
            self.app.push(level)

    def add(self):
        """What X does: put the selected folder into the Library, or else the open one."""
        row = self.level.inside[self.level.at] if len(self.level) else None
        path = row["path"] if isinstance(row, dict) and row.get("kind") == "folder" else self.level.key
        if isinstance(path, str):
            self.app.songs.add_folder(path)


class Search(Tab):
    text = ""

    def top(self):
        return Level("Search", lambda: self.matches(self.text), blank=lambda: Blank("Nothing found") if self.text else
                     Blank("Search", "Finds streams, playlists, artists, albums and songs."))

    def look_for(self, text):
        self.text = text
        del self.stack[1:]
        self.level.refresh()
        self.level.at = 0

    def matches(self, text):
        """Everything with all of these words."""
        words = plain(text).split()
        if not words:
            return []
        stations, songs = self.app.stations, self.app.songs

        def hit(name):
            name = plain(name)
            return all(word in name for word in words)
        lines = [stations.line(s, "Stream") for s in self.store.streams if hit(f"{s['name']} {s['group']}")] + [
            songs.playlist_line(p) for p in self.store.playlists[1:] if hit(p["name"])] + [
            songs.artist_line(a, "Artist") for a in songs.index.artists() if hit(a[0])] + [
            songs.album_line(a, "Album") for a in songs.index.albums() if hit(a["name"])] + [
            songs.song_line(s) for s in songs.index.find(words, FOUND)]
        # Names that begin with the first word come first.
        return sorted(lines, key=lambda line: not plain(line.name).startswith(words[0]))
