"""The second tab: the music Library, sorted in several ways, with the favorite songs and the playlists."""

import os

from .index import inside
from .library import natural, nice_path
from .lists import Blank, Item, Level, Line, Menu, Tab, Ticks, many

FAVORITES = 0                       # the number of the list that holds them


class Songs(Tab):
    def __init__(self, app, index):
        self.index = index
        self.asked = False          # someone waits for the scan that runs
        self.unread = []            # songs of lists that are only known by the names of their files so far
        super().__init__(app)

    def top(self):
        return Level("", self.lines, items=self.items, blank=self.blank)

    def blank(self):
        if self.index.scanning:
            return Blank("Scanning…")
        return Blank("Your Library is empty", "Choose a folder with music. It is sorted by artist, album and genre.",
                     "Choose a folder", self.pick_folder)

    def lines(self):
        ix, lists = self.index, self.store.playlists

        def kind(name, things, line):
            return Line("▸", name, str(len(things())), open=lambda: self.app.push(Level(name, things, line)))
        if not ix.folders and len(lists) == 1 and not lists[0]["songs"]:
            return []
        first = [self.favorites_line(), Line("≡", "Playlists", str(len(lists) - 1), open=self.open_playlists)]
        return first + ([
            kind("Artists", ix.artists, self.artist_line), kind("Albums", ix.albums, self.album_line),
            kind("Genres", ix.genres, self.genre_line),
            Line("▸", "Songs", str(len(ix.entries)), open=lambda: self.open_songs("Songs", ix.songs)),
            kind("Folders", lambda: ix.folders, self.folder_line)] if ix.folders else [])

    def items(self):
        def scan():
            self.app.close_menu()
            self.app.say("Scanning…")
            self.asked = True
            self.index.scan()
        some, out = bool(self.index.folders), len(self.index.left_out)
        return ([Item("Scan for changes", scan)] if some else []) + [
            Item("New playlist", self.new_playlist), Item("Add a folder", self.pick_folder)] + (
            [Item("Put back songs", self.open_left_out, str(out))] if out else [])

    # -- songs -------------------------------------------------------------

    def song_line(self, song, note="artist", within=None):
        """within is the number of the playlist that this line belongs to."""
        return Line("♪", song["name"], song.get(note, ""), song, song["url"],
                    items=lambda: self.song_items(song, within))

    def song_items(self, song, within=None):
        """What can be done with a song. Only the lists of the Library itself can leave it out."""
        items = [self.app.favorite_item(song), Item("Add to a playlist", lambda: self.add_to_playlist([song]))]
        if within is not None:
            if within != FAVORITES:
                items.append(Item("Remove from this playlist", lambda: self.remove(within, song)))
            items += [Item("Move up", lambda: self.shift(within, song, -1)),
                      Item("Move down", lambda: self.shift(within, song, 1))]
        elif not self.app.in_player and self.app.here is not self.app.cards and song["url"] in self.index.entries:
            items.append(Item("Take out this song", lambda: self.take_out(song["name"], [song])))
        return items

    def songs_items(self, songs):
        """What can be done with several songs."""
        return [Item(f"Shuffle {many(len(songs), 'song')}", lambda: self.app.play_shuffled(songs)),
                Item("Add all to a playlist", lambda: self.add_to_playlist(songs))] if songs else []

    def open_songs(self, name, songs, note="artist"):
        level = Level(name, songs, lambda song: self.song_line(song, note), lambda: self.songs_items(level.inside))
        self.app.push(level)

    def group_line(self, mark, name, note, songs, place, value, open_it, cover=None, what="these songs"):
        """A line for all songs that have the same artist, genre or album. place says which of these three."""
        def has(address):
            about = self.index.about(address)
            return about is not None and about[place] == value

        def items():
            inside = songs()
            return self.songs_items(inside) + [Item(f"Take out {what}", lambda: self.take_out(name, inside))]
        return Line(mark, name, note, cover=cover, has=has, items=items, open=open_it)

    def artist_line(self, artist, note=None):
        name, count = artist
        return self.group_line("▸", name, many(count, "song") if note is None else note,
                               lambda: self.index.by_artist(name), 0, name, lambda: self.open_artist(name))

    def genre_line(self, genre):
        name, count = genre
        return self.group_line("▸", name, many(count, "song"), lambda: self.index.by_genre(name), 1, name,
                               lambda: self.open_songs(name, lambda: self.index.by_genre(name)))

    def album_line(self, album, note=None):
        def songs():
            return self.index.album(album["key"])
        return self.group_line("◉", album["name"], album["artist"] if note is None else note, songs, 2, album["key"],
                               lambda: self.open_songs(album["name"], songs), album["path"], "this album")

    def open_artist(self, name):
        def songs():
            return self.index.by_artist(name)

        def lines():
            albums = self.index.albums(name)
            return [Line("▸", "All songs", many(len(songs()), "song"), items=lambda: self.songs_items(songs()),
                         open=lambda: self.open_songs(name, songs, "album"))] + albums if albums else []
        self.app.push(Level(name, lines, lambda album: self.album_line(album, many(album["count"], "song")),
                            lambda: self.songs_items(songs())))

    # -- which folders and songs are in it ---------------------------------

    def folder_line(self, path):
        def remove():
            self.index.remove_folder(path)
            self.settle()
        return Line("▸", nice_path(path), has=lambda address: inside(address, path), items=lambda: [
            Item("Take out this folder", lambda: self.app.confirm(
                f"Take {nice_path(path)} out of the Library? No files are deleted.", "Take it out", remove))],
            open=lambda: self.open_songs(os.path.basename(path) or path, lambda: self.index.by_folder(path)))

    def pick_folder(self):
        self.app.look_in_files("Select a folder, then press X")

    def add_folder(self, path):
        self.app.close_menu()
        self.asked = True
        if self.index.add_folder(path):
            self.app.say(f"Scanning {os.path.basename(path) or path}")
        else:
            self.app.say("Already in the Library")
            self.index.scan()
        self.app.refresh()

    def settle(self):
        """Leave the lists that have become empty."""
        self.app.refresh()
        for tab in (self, self.app.search):
            while len(tab.stack) > 1 and tab.level.key is None and not len(tab.level):
                tab.back()

    def take_out(self, name, songs):
        def remove():
            self.index.take_out([s["url"] for s in songs])
            self.settle()
            self.app.say(f"{many(len(songs), 'song')} taken out")
        count, kept = (f" ({len(songs)} songs)", "No files are deleted.") if len(songs) > 1 else (
            "", "The file is not deleted.")
        self.app.confirm(f"Take {self.app.g.fit(name, 15, 340)}{count} out of the Library? {kept}", "Take it out",
                         remove)

    def open_left_out(self):
        """The songs that were taken out, to put them back."""
        def back(paths):
            self.app.close_menu()
            self.asked = True
            self.index.put_back(paths)
            self.app.say(f"Putting back {many(len(paths), 'song')}")
        paths = sorted(self.index.left_out, key=lambda p: natural(os.path.basename(p)))
        self.app.menu = Menu("Songs to put back", [
            Item("All of them", lambda: back(paths), many(len(paths), "song"))] + [
            Item(os.path.splitext(os.path.basename(p))[0], lambda p=p: back([p]), os.path.basename(os.path.dirname(p)))
            for p in paths])

    # -- favorites and playlists -------------------------------------------

    def songs_of(self, number):
        found = self.store.playlist(number)
        return found["songs"] if found else []

    def favorites_line(self):
        """All favorite songs. Both the Library and Files begin with them."""
        songs = self.songs_of(FAVORITES)
        return Line("♥", "Favorites", many(len(songs), "song"),
                    has=lambda address: any(s["url"] == address for s in songs),
                    items=lambda: self.songs_items(songs), open=lambda: self.open_playlist(FAVORITES))

    def open_playlists(self):
        def items():
            return [Item("New playlist", self.new_playlist)]
        self.app.push(Level("Playlists", lambda: self.store.playlists[1:], self.playlist_line, items, lambda: Blank(
            "No playlists yet", "Put songs together in the order you like.", "New playlist", self.new_playlist)))

    def playlist_line(self, playlist):
        songs, number = playlist["songs"], playlist["id"]
        return Line("≡", playlist["name"], many(len(songs), "song"), cover=songs[0]["url"] if songs else None,
                    has=lambda address: any(s["url"] == address for s in songs),
                    items=lambda: self.playlist_items(number), open=lambda: self.open_playlist(number))

    def open_playlist(self, number):
        favorites = number == FAVORITES

        def items():
            return self.songs_items(self.songs_of(number)) if favorites else self.playlist_items(number)

        def blank():
            if favorites:
                return Blank("No favorites yet", "Press R2 while a song plays, or use a song's menu.")
            return Blank("No songs yet", "Choose some here, or use a song's menu to add it.", "Choose songs",
                         lambda: self.choose_songs(number))
        self.app.push(Level(lambda: (self.store.playlist(number) or {"name": ""})["name"],
                            lambda: self.songs_of(number)[:],
                            lambda song: self.song_line(song, within=number), items, blank, number))

    def playlist_items(self, number):
        songs = self.songs_of(number)
        play = [Item("Play", lambda: self.app.play(songs, 0)),
                Item(f"Shuffle {many(len(songs), 'song')}", lambda: self.app.play_shuffled(songs))] if songs else []
        return play + [
            Item("Choose songs", lambda: self.choose_songs(number)),
            Item("Rename playlist", lambda: self.rename_playlist(number)),
            Item("Delete playlist", lambda: self.delete_playlist(number))]

    def save(self, soon=False):
        """Save the playlists, and show what has changed in them."""
        self.app.save_lists(soon)
        self.app.refresh()

    def entry(self, song):
        """A song as the lists keep it. Of one from Files only the file's name is known, so its tags are read soon."""
        known = self.index.song(song["url"])
        if known:
            return known
        kept = {"name": song["name"], "url": song["url"], "local": True, "artist": song.get("artist", ""),
                "album": song.get("album", "")}
        if "artist" not in song:
            self.unread.append(kept)
        return kept

    def read_next(self):
        """Read the tags of one song that needs it."""
        song = self.unread.pop()
        song.update(self.index.look_up(song["url"]))
        if not self.unread:
            self.save()

    def renew(self):
        """After a scan the lists take over what it has found out about their songs."""
        changed = False
        for song in (s for p in self.store.playlists for s in p["songs"]):
            known = self.index.song(song["url"])
            if known and known != song:
                song.update(known)
                changed = True
        if changed:
            self.app.save_lists()

    def favorite(self, song):
        songs = self.songs_of(FAVORITES)
        at = next((n for n, s in enumerate(songs) if s["url"] == song["url"]), None)
        if at is None:
            songs.append(self.entry(song))
        else:
            del songs[at]
        self.app.say("Added to Favorites" if at is None else "Removed from Favorites")
        self.save()

    def remove(self, number, song):
        self.app.close_menu()
        songs = self.songs_of(number)
        songs[:] = [s for s in songs if s["url"] != song["url"]]
        self.save()

    def shift(self, number, song, by):
        songs = self.songs_of(number)
        at = next((n for n, s in enumerate(songs) if s is song), None)
        if at is not None and 0 <= at + by < len(songs):
            songs[at], songs[at + by] = songs[at + by], songs[at]
            self.save(soon=True)
            self.app.level.find(song)
            self.app.remake()

    def ask_name(self, before, then):
        def done(name):
            if not name:
                return "Type a name for the playlist"
            if name.lower() in (p["name"].lower() for p in self.store.playlists if p["name"] != before):
                return "There already is a list with that name"
            return then(name)
        self.app.ask("Name of the playlist", before, done)

    def new_playlist(self, songs=()):
        def make(name):
            number = max(p["id"] for p in self.store.playlists) + 1
            self.store.playlists.append({"id": number, "name": name, "songs": [self.entry(s) for s in songs]})
            self.save()
            if not songs and self.index.entries:
                self.choose_songs(number)
            else:
                self.app.say("Playlist saved")
        self.ask_name("", make)

    def rename_playlist(self, number):
        def rename(name):
            self.store.playlist(number)["name"] = name
            self.save()
        self.ask_name(self.store.playlist(number)["name"], rename)

    def delete_playlist(self, number):
        def delete():
            self.store.playlists.remove(self.store.playlist(number))
            for tab in (self, self.app.search):
                tab.stack[1:] = [level for level in tab.stack[1:] if level.key != number]
            self.save()
        self.app.confirm(f"Delete the playlist {self.store.playlist(number)['name']}? The music files are kept.",
                         "Delete", delete)

    def choose_songs(self, number):
        """Tick the songs of a playlist. Nothing changes before Done."""
        songs = self.songs_of(number)
        # Songs from Files are not in the Library, but may be in the list.
        every = [s for s in songs if s["url"] not in self.index.entries] + self.index.songs()
        chosen = {s["url"] for s in songs}
        if not every:
            return self.app.say("There are no songs to choose from")

        def done():
            self.app.close_menu()
            had = {s["url"] for s in songs}
            songs[:] = [s for s in songs if s["url"] in chosen] + [
                s for s in every if s["url"] in chosen and s["url"] not in had]
            self.app.say("Playlist saved")
            self.save()
        self.app.menu = Menu(f"Choose the songs for {self.store.playlist(number)['name']}", Ticks(every, chosen),
                             on_done=done)

    def add_to_playlist(self, songs):
        one, ticked = len(songs) == 1, False

        def put(playlist, new):
            self.app.close_menu()
            name = playlist["name"]
            if one and not new:
                playlist["songs"][:] = [s for s in playlist["songs"] if s["url"] != songs[0]["url"]]
                self.app.say(f"Removed from {name}")
            else:
                playlist["songs"] += [self.entry(s) for s in new]
                self.app.say(f"Already in {name}" if not new else f"Added to {name}" if one
                             else f"{many(len(new), 'song')} added to {name}")
            self.save()
        items = []
        for playlist in self.store.playlists[1:]:
            had = {s["url"] for s in playlist["songs"]}
            new = [s for s in songs if s["url"] not in had]
            ticked |= not new
            items.append(Item(playlist["name"], lambda p=playlist, new=new: put(p, new),
                              many(len(had), "song") if new else "✓"))
        self.app.menu = Menu(f"Add {songs[0]['name'] if one else many(len(songs), 'song')} to",
                             items + [Item("New playlist", lambda: self.new_playlist(songs))],
                             hint="Choose a ticked playlist to take the song out of it" if ticked and one else "")

    def manage(self):
        """All playlists in a menu, for the playing screen."""
        def opened(playlist):
            self.app.menu = Menu(playlist["name"], self.playlist_items(playlist["id"]))
        self.app.menu = Menu("Playlists", [
            Item(p["name"], lambda p=p: opened(p), many(len(p["songs"]), "song")) for p in self.store.playlists[1:]] + [
            Item("New playlist", self.new_playlist)])
