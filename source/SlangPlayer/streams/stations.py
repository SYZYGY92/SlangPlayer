"""The first tab: the saved streams, the groups they are sorted into, and the favorites among them."""

from . import library
from .lists import Blank, Item, Level, Line, Menu, Tab, Ticks, many


class Stations(Tab):
    group = None                    # the name of the group that is open

    def top(self):
        return Level("", self.lines, self.line, self.items, lambda: Blank(
            "No streams yet", "Add one by its address, or import an .m3u or .pls file from the menu.", "Add a stream",
            self.add))

    def back(self):
        self.group = None
        return super().back()

    def line(self, stream, note=None):
        return Line("♪", stream["name"], stream["url"].split("://", 1)[-1] if note is None else note, stream,
                    items=lambda: self.stream_items(stream))

    def lines(self):
        """Favorites and groups first, then the streams outside of groups."""
        def holder(mark, name, inside, items, open_it):
            return Line(mark, name, many(len(inside), "stream"), items=items, open=open_it,
                        has=lambda address: any(s["url"] == address for s in inside))
        favorites = [s for s in self.store.streams if s["favorite"]]
        return ([holder("♥", "Favorites", favorites, None, self.open_favorites)] if favorites else []) + [
            holder("▸", name, self.inside(name), lambda name=name: self.group_items(name),
                   lambda name=name: self.open_group(name)) for name in self.groups()] + [
            s for s in self.store.streams if not s["group"]]

    def open_favorites(self):
        self.app.push(Level("Favorites", lambda: [s for s in self.store.streams if s["favorite"]], self.line,
                            self.items))

    def items(self):
        """What the menu offers wherever streams are."""
        some = bool(self.store.streams)
        return [Item("Add a stream", self.add)] + ([Item("New group", self.new_group)] if some else []) + [
            Item("Import from .m3u or .pls", self.import_them)] + (
            [Item("Export all to .m3u", self.export)] if some else [])

    # -- one stream --------------------------------------------------------

    def stream_items(self, stream):
        # In the player and among what a search found there is no place to move it to.
        moves = [] if self.app.in_player or self.app.searching else [
            Item("Move up", lambda: self.shift(stream, -1)), Item("Move down", lambda: self.shift(stream, 1))]
        return [self.app.favorite_item(stream),
                Item("Move to a group", lambda: self.move_to_group(stream), stream["group"]),
                Item("Rename", lambda: self.rename(stream)),
                Item("Change address", lambda: self.change_address(stream)),
                *moves, Item("Delete", lambda: self.delete(stream))]

    def saved(self, address):
        """The saved stream with this address, or None."""
        return next((s for s in self.store.streams if s["url"] == address), None)

    def favorite(self, track):
        self.store.add(track["url"], track["name"], track.get("group", ""))     # if it was played from a playlist file
        stream = self.saved(track["url"])
        stream["favorite"] = not stream["favorite"]
        self.app.say("Added to Favorites" if stream["favorite"] else "Removed from Favorites")
        self.app.changed()

    def refuse(self, address, stream=None):
        """What is wrong with an address, or None."""
        if not address:
            return "That is not a web address"
        return "That stream is already saved" if self.saved(address) not in (None, stream) else None

    def add(self):
        """Ask for a new stream. It goes into the group that is open."""
        def address(text):
            url = library.clean_address(text)
            return self.refuse(url) or self.app.ask(
                "Name (leave empty for automatic)", "", lambda name: named(url, name))

        def named(url, name):
            self.store.add(url, name, self.group or "" if self.app.tab is self else "")
            self.app.show(self)
            self.app.say("Stream saved")
            self.app.changed()
            self.level.at = len(self.level) - 1
        self.app.ask("Stream address", "https://", address, True)

    def rename(self, stream):
        def done(name):
            stream.update(name=name or library.name_from(stream["url"]), auto=not name)
            self.app.changed()
        self.app.ask("Name (leave empty for automatic)", stream["name"], done)

    def change_address(self, stream):
        def done(text):
            address = library.clean_address(text)
            refused = self.refuse(address, stream)
            if not refused and address != stream["url"]:
                stream["url"] = address
                self.app.changed()
                if self.app.engine.track is stream:
                    self.app.play_current()
            return refused
        self.app.ask("Stream address", stream["url"], done, True)

    def shift(self, stream, by):
        """Move a stream to the place of its neighbor in the list on the screen."""
        listed, streams = self.level.tracks(), self.store.streams
        to = next(n for n, s in enumerate(listed) if s is stream) + by
        if 0 <= to < len(listed):
            place = [n for wanted in (listed[to], stream) for n, s in enumerate(streams) if s is wanted]
            streams.insert(place[0], streams.pop(place[1]))
            self.app.changed(soon=True)
            self.level.find(stream)
            self.app.remake()

    def delete(self, stream):
        def delete():
            self.store.streams.remove(stream)
            self.settle()
        self.app.confirm(f"Delete {stream['name']}?", "Delete", delete)

    # -- groups ------------------------------------------------------------

    def groups(self):
        return sorted({s["group"] for s in self.store.streams if s["group"]},
                      key=lambda name: (library.natural(name), name))

    def inside(self, name):
        return [s for s in self.store.streams if s["group"] == name]

    def open_group(self, name):
        self.group = name
        self.app.push(Level(lambda: self.group or "", lambda: self.inside(self.group), self.line,
                            lambda: self.group_items(self.group) + self.items()))

    def group_items(self, name):
        def rename():
            def renamed(new):
                if self.group == name:
                    self.group = new
                self.regroup(lambda s: new if s["group"] == name else s["group"])
            self.ask_group(name, renamed)

        def remove():
            self.regroup(lambda s: "" if s["group"] == name else s["group"])
        return [Item("Choose its streams", lambda: self.choose(name, {s["url"] for s in self.inside(name)})),
                Item("Rename group", rename),
                Item("Remove group", lambda: self.app.confirm(
                    f"Remove the group {name}? Its streams are kept.", "Remove it", remove))]

    def settle(self):
        """Save changes, and close the open group if they left it empty."""
        if self.group and not self.inside(self.group):
            self.back()
        self.app.changed()

    def regroup(self, to):
        for stream in self.store.streams:
            stream["group"] = to(stream)
        self.settle()

    def ask_group(self, before, then):
        def done(name):
            if not name:
                return "Type a name for the group"
            # The same name in other capitals is the same group.
            return then(next((g for g in self.groups() if g.lower() == name.lower() and g != before), name))
        self.app.ask("Name of the group", before, done)

    def new_group(self, first=None):
        self.ask_group("", lambda name: self.choose(name, {
            s["url"] for s in self.store.streams if s["group"] == name or s is first}))

    def choose(self, name, chosen):
        """Tick the streams of a group. Nothing changes before Done."""
        def done():
            self.app.close_menu()
            self.app.say("Group saved" if chosen else "No streams were chosen, so there is no group")
            self.regroup(lambda s: name if s["url"] in chosen else "" if s["group"] == name else s["group"])
        self.app.menu = Menu(f"Choose the streams for {name}", Ticks(
            self.store.streams, chosen, lambda s: "" if s["group"] == name else s["group"]), on_done=done)

    def move_to_group(self, stream):
        def to(name):
            self.app.close_menu()
            self.app.say(f"Moved to {name}" if name else "Taken out of its group")
            self.regroup(lambda s: name if s is stream else s["group"])
        self.app.menu = Menu(f"Move {stream['name']} to", [
            Item(name, lambda name=name: to(name)) for name in self.groups() if name != stream["group"]] + [
            Item("New group", lambda: self.new_group(stream))] + (
            [Item("No group", lambda: to(""))] if stream["group"] else []))

    # -- playlist files ----------------------------------------------------

    def keep(self, tracks):
        """Save streams that were found in a playlist file."""
        added = sum(self.store.add(t["url"], t["name"], t.get("group", "")) for t in tracks if not t["local"])
        self.app.close_menu()
        self.app.say(f"{added} saved to Streams" if added else "Already in Streams")
        if added:
            self.app.changed()

    def import_them(self):
        """Offer the playlists on the cards. The ones elsewhere can be opened under Files."""
        found = library.find_playlists([row["path"] for row in library.list_folder(None)])
        self.app.menu = Menu(
            "Import streams from" if found else
            "No playlist found. Copy an .m3u or .pls file to the top of the SD card, not into a folder.",
            [Item(name, lambda tracks=tracks: self.keep(tracks), many(len(tracks), "stream"))
             for name, _path, tracks in found]
            + [Item("Look in Files", lambda: self.app.look_in_files("Open a playlist, then press SELECT to save it"))])

    def export(self):
        self.app.close_menu()
        try:
            path = library.export(self.store.streams, library.list_folder(None)[0]["path"])
        except (OSError, IndexError) as e:
            print(f"export: {e}", flush=True)
            self.app.say("The SD card could not be written")
        else:
            self.app.say(f"Saved as {library.nice_path(path)}")
