"""What the app does: playing, what each button means, the menus, and all that has to be watched meanwhile."""

import random
import select
import time

from . import VERSION
from .about import Page, about
from .art import COVERS, Art
from .cards import Cards, Search
from .eq_page import EqPage
from .game_page import GamePage
from .index import Index
from .keyboard import Keyboard
from .library import Store
from .lists import Item, Menu, following, many
from .looks import BACKDROPS, Looks
from .order import Order
from .screen import SHOWN, Screen, beats
from .songs import Songs
from .stations import Stations
from .visual import KINDS, Visual

REPEATS = ["off", "all", "one"]
SCREEN_OFF = [0, 1, 2, 5, 10]       # minutes
SLEEP = [0, 15, 30, 60, 90]         # minutes
UNDO = 10                           # seconds in which going right back undoes a step to another track
HOLD = 3.31                         # seconds that SELECT is held to find something
HALT = 1.0                          # seconds that START is held to stop and clear
QUIET = {"VOLUP", "VOLDOWN"}


class App:
    def __init__(self, gfx, engine, system, data, make_pad):
        self.g, self.engine, self.system = gfx, engine, system
        self.store = Store(data)
        self.art = Art(gfx, self.store.settings["cover"])
        self.visual = Visual()
        self.index = Index(data)

        self.running = self.dirty = True
        self.queue, self.order = [], None       # what is played, and the way through it
        self.bad_files = 0
        self.left = None            # the last step to another track: its direction, the time in the track, and when
        self.in_player = self.searching = False
        self.wide = False           # the player shows only the visual, on the whole screen
        # What lies over the lists and the player. Whichever comes first here gets the buttons.
        self.keyboard = self.page = self.menu = self.game = self.full = None
        self.message, self.message_until = "", 0.0
        self.unsaved = {}           # what is to be saved, and when
        self.sleep_minutes, self.sleep_at = 0, None
        self.dark = False
        self.touched = time.monotonic()

        self.make_pad = make_pad
        self.pad = make_pad(self.on_button, self.on_dpad)
        self.pad_retry = 0.0
        self.pad_dpad = self.dpad = (0, 0)      # what the D-pad says, and what counts, also from the stick
        self.repeat_at = 0.0
        self.pressed, self.press_at = None, 0.0     # the button that is held, and when it counts again
        self.held, self.grown, self.beat = None, 0, 0       # since when SELECT is held, and what comes of it
        self.halt_at, self.play_after = None, False     # since when START is held, and if letting go of it means play

        self.battery, self.battery_at = system.battery(), 0.0
        self.wifi, self.wifi_at = None, 0.0
        self.headphones = system.headphones
        self.minute, self.counted = None, 0

        self.looks = Looks(self, data)
        self.stations, self.songs, self.search = Stations(self), Songs(self, self.index), Search(self)
        self.cards = Cards(self, self.store.settings["folder"])
        self.tabs = {"Streams": self.stations, "Library": self.songs, "Files": self.cards}
        self.tab = self.stations
        self.screen = Screen(self)
        engine.on_finished = self.on_finished
        engine.set_eq(self.store.eq)
        if self.index.folders:
            self.index.scan()       # quick: only new and changed files are opened

    @property
    def here(self):
        """The tab or search whose list is on the screen, or behind the player."""
        return self.search if self.searching else self.tab

    @property
    def level(self):
        return self.here.level

    @property
    def streaming(self):
        """True while a web stream is in use, also when it is paused or reconnecting."""
        track = self.engine.track
        return bool(track) and not track["local"]

    @property
    def bare(self):
        """Only the visual is on the screen, and what was opened over it."""
        return self.in_player and self.wide

    @property
    def sounding(self):
        """Something plays, or is about to, so that the button beside it is for pausing."""
        return bool(self.engine.track) and not self.engine.paused and self.engine.state != "error"

    # -- playing -----------------------------------------------------------

    def current(self):
        return self.queue[self.order.now] if self.queue else None

    def play(self, tracks, at):
        """Play one of these tracks, and go on with those after it."""
        self.queue, self.bad_files = list(tracks), 0
        self.arrange(at)
        self.menu, self.in_player, self.wide = None, True, False
        self.play_current()

    def play_shuffled(self, songs):
        """Begin anywhere in a list, and go on in a random order."""
        self.set_shuffle(True)
        self.play(songs, random.randrange(len(songs)))

    def play_current(self, automatic=False, start=0):
        # A pause pressed just as a track ends also holds the next one.
        self.engine.play(self.current(), keep_pause=automatic, start=start)

    def arrange(self, first):
        """Make the way through the queue. Only songs are shuffled, as a station plays day and night."""
        self.order = Order(len(self.queue), first, self.store.settings["shuffle"] and self.queue[first]["local"])
        self.left = None

    def step(self, by):
        """Go to the next track or the one before. Going right back undoes that, as a thumb may have slipped, and some
        mixes are hours long."""
        if not self.queue:
            return
        self.bad_files = 0
        if self.engine.step_inside(by):
            return
        now, left = time.monotonic(), self.left
        back = left is not None and left[0] == -by and now - left[2] < UNDO
        some = self.current()["local"] or self.engine.duration
        self.left = (by, self.engine.position, now) if some else None
        self.order.step(by)
        self.play_current(start=left[1] if back else 0)

    def go_on(self):
        """What comes after the end of a track, unless that was the last one."""
        self.left = None
        around = self.store.settings["repeat"] == "all" and self.current()["local"]
        if self.order.step(1, ends=not around):
            self.play_current(automatic=True)

    def on_finished(self, ok):
        track = self.current()
        if not ok:
            # Skip a bad file, but stop if every file in the list is bad.
            self.bad_files += 1
            if len(self.queue) > 1 and self.bad_files < len(self.queue):
                self.say(f"Could not play {track['name']}")
                self.go_on()
            return
        self.bad_files = 0
        if track["local"] and self.store.settings["repeat"] == "one":
            self.play_current(automatic=True)
        elif not any(track is stream for stream in self.store.streams):     # the saved ones do not belong together
            self.go_on()

    def stop(self):
        self.engine.stop()
        self.queue, self.order, self.left = [], None, None
        self.in_player = False

    def toggle(self):
        if self.engine.track:
            self.engine.toggle_pause()
        elif self.queue:
            self.play_current()

    def press_start(self):
        """Pause at once. What is paused goes on when START is let go, or it would be heard before it is stopped."""
        if self.queue:
            self.halt_at, self.play_after = time.monotonic(), not self.sounding
            if self.sounding:
                self.toggle()

    def let_go_start(self):
        if self.halt_at is not None:
            self.halt_at, self.dirty = None, True
            if self.play_after:
                self.toggle()

    @property
    def halting(self):
        """How much of the time that stops and clears START was held, from 0 to 1."""
        return 0 if self.halt_at is None else min(1, (time.monotonic() - self.halt_at) / HALT)

    def watch_start(self):
        if not self.queue:
            self.halt_at = None
        elif self.halting == 1:
            self.halt_at = None
            self.stop()
            self.say("Stopped and cleared")
        self.dirty = True

    def set_shuffle(self, on):
        s = self.store.settings
        s["shuffle"] = on
        if on and s["repeat"] == "one":
            s["repeat"] = "all"             # or it would never go on to another
        if self.queue:
            self.arrange(self.order.now)
        self.save()

    def next_repeat(self):
        s = self.store.settings
        s["repeat"] = following(REPEATS, s["repeat"])
        if s["repeat"] == "one" and s["shuffle"]:
            self.set_shuffle(False)
            self.say("Shuffle is off while one repeats")
        self.save()

    def next_visual(self):
        """The next one. With nothing else on the screen, that is never none."""
        kinds = [kind for kind in KINDS if kind != "off" or not self.bare]
        self.store.settings["visual"] = following(kinds, self.store.settings["visual"])
        self.save(soon=True)

    def set_wide(self, on):
        """Show nothing but the visual, or the player again."""
        self.wide = on
        if on and self.store.settings["visual"] == "off":
            self.next_visual()

    def next_cover(self):
        self.art.cover = self.store.settings["cover"] = following(list(COVERS), self.store.settings["cover"])
        self.save(soon=True)

    # -- lists -------------------------------------------------------------

    def show(self, tab):
        """Go to a tab. Its lists are still open."""
        self.in_player = False
        self.close_search()
        self.tab = tab
        if tab is self.cards:
            tab.look_again()

    def push(self, level):
        self.here.stack.append(level)

    def open_line(self):
        """What A does in a list."""
        level = self.level
        line = level.chosen
        if line is None:
            blank = level.blank()
            if blank.act:
                blank.act()
        elif line.open:
            line.open()
        elif line.track:
            # A search finds both songs and streams, which are not played as one list.
            tracks = [t for t in level.tracks() if not self.searching or t["local"] == line.track["local"]]
            self.play(tracks, next(n for n, t in enumerate(tracks) if t is line.track))

    def look_in_files(self, message):
        self.close_menu()
        self.show(self.cards)
        self.say(message)

    def refresh(self):
        """Something has changed, so make all open lists again."""
        for tab in (self.stations, self.songs, self.cards, self.search):
            tab.refresh()
        self.dirty = True

    def ask_search(self):
        before = self.search.text

        def done(text):
            if text:
                self.searching, self.in_player = True, False
                if text != self.search.text:
                    self.search.look_for(text)
            else:
                self.close_search()

        def cancel():
            self.search.look_for(before)
        self.ask("Search", before, done, on_change=self.search.look_for, on_cancel=cancel)

    def close_search(self):
        if self.searching:
            self.searching = False
            self.search.look_for("")

    def favorite(self, track):
        """Make it a favorite, or take it out of them."""
        (self.songs if track["local"] else self.stations).favorite(track)

    def favorite_item(self, track):
        def act():
            self.close_menu()
            self.favorite(track)
        return Item("Remove from Favorites" if track["url"] in self.store.favorites else "Add to Favorites", act)

    # -- saving ------------------------------------------------------------

    def save(self, soon=False):
        """Save the streams and settings in a moment, or a little later if more changes may follow."""
        self.save_with(self.store.save, soon)

    def save_lists(self, soon=False):
        self.save_with(self.store.save_lists, soon)

    def save_with(self, save, soon):
        self.store.count_favorites()
        self.unsaved[save] = time.monotonic() + .7 * soon

    def write(self, now):
        """Do what was asked for with save()."""
        for save in [save for save, due in self.unsaved.items() if now >= due]:
            del self.unsaved[save]
            if not save():
                self.say("Could not save. Is the SD card full or locked?")

    def changed(self, soon=False):
        """The streams are other ones now."""
        self.save(soon)
        self.refresh()

    # -- menus -------------------------------------------------------------

    def close_menu(self):
        self.menu = None

    def confirm(self, question, yes, act, no="Keep it"):
        def sure():
            self.close_menu()
            act()
        self.menu = Menu(question, [Item(no, self.close_menu), Item(yes, sure)])

    def ask(self, heading, text, done, address=False, on_change=None, on_cancel=None):
        """Let something be typed. done gets it, and returns what is wrong with it, if anything is."""
        def entered(typed):
            refused = done(typed.strip())
            if refused:
                self.say(refused)
            elif self.keyboard is asked:            # and not already the next question
                self.keyboard = None

        def cancel():
            self.keyboard = None
            if on_cancel:
                on_cancel()
        self.menu = None
        asked = self.keyboard = Keyboard(heading, text, entered, cancel, address, on_change)

    def open_menu(self, at=0):
        """All that can be done here. What is about the selected line, or about what is playing, comes first."""
        s, eq, now, level = self.store.settings, self.store.eq, self.current(), self.level
        more = []

        def again(act, *how):
            def do():
                act(*how)
                self.remake()
            return do
        if self.in_player:
            heading, songs, saved = now["name"], now["local"], self.stations.saved(now["url"])
            if songs:
                own = self.songs.song_items(now) + [Item("Playlists", self.songs.manage)]
            else:
                own = self.stations.stream_items(saved) if saved else [
                    Item("Save to Streams", lambda: self.stations.keep([now]))]
                more = self.stations.items()
        else:
            line, songs, more = level.chosen, self.here is not self.stations, level.items()
            own = line.items() if line else []
            heading = line.name if own else f"SlangPlayer   v{VERSION}"
        modes = [Item("Shuffle", again(self.set_shuffle, not s["shuffle"]), "On" if s["shuffle"] else "Off"),
                 Item("Repeat", again(self.next_repeat), s["repeat"].capitalize())] if songs else []
        if not self.in_player:
            modes.append(Item("Search", self.ask_search))
        modes.append(Item("Equalizer", self.open_eq, (eq["name"] or "On") if eq["on"] else "Off"))
        if self.in_player:
            modes += [Item("Visual", again(self.next_visual), KINDS.get(s["visual"], "Off")),
                      Item("Full screen", lambda: (self.close_menu(), self.set_wide(not self.wide)),
                           "On" if self.wide else "Off")]
        modes += [Item("Theme", self.looks.open_themes, self.looks.theme["name"]),
                  Item("Background", self.looks.open_background, BACKDROPS.get(s["backdrop"], "From theme")),
                  Item("Album art", again(self.next_cover), COVERS.get(s["cover"], "From theme"))]
        screen = [Item("Sleep timer", again(self.set_sleep),
                       f"{self.sleep_minutes} min" if self.sleep_minutes else "Off"),
                  Item("Screen off while playing", again(self.set_screen_off),
                       f"{s['screen_off']} min" if s["screen_off"] else "Never"),
                  Item("Turn screen off now", self.go_dark)]
        last = [Item("About", self.open_about), Item("Quit", self.quit)]
        if self.queue:                  # also after the last song, which stays on the screen
            last.insert(0, Item("Stop and clear", lambda: (self.close_menu(), self.stop())))
        items, parts = [], []
        for part in (own, more, modes, screen, last):
            parts.append(len(items))
            items += part
        self.menu = Menu(heading, items, at, parts=parts)

    def remake(self):
        """Make the menu again, as something in it has changed."""
        self.open_menu(self.menu.at)

    def set_sleep(self):
        self.sleep_minutes = following(SLEEP, self.sleep_minutes)
        self.sleep_at = time.monotonic() + self.sleep_minutes * 60 if self.sleep_minutes else None

    def set_screen_off(self):
        self.store.settings["screen_off"] = following(SCREEN_OFF, self.store.settings["screen_off"])
        self.save(soon=True)

    def open_about(self):
        self.page = about(self)         # over the menu, which is there again after it

    def open_eq(self):
        self.menu, self.full = None, EqPage(self)

    def ask_quit(self):
        self.menu = Menu("Quit SlangPlayer?", [Item("Stay", self.close_menu), Item("Quit", self.quit)])

    # -- the hidden game ---------------------------------------------------

    def watch_hold(self, now):
        """SELECT opens the menu when it is let go. While it is held, the snake at the top grows, and opens the game."""
        if self.held is None:
            self.grown = max(0, self.grown - .15)
            return
        self.grown = min(1, (now - self.held) / HOLD)
        if self.grown == 1:
            self.system.buzz(.09)
            self.open_game()
        elif beats(self.grown) >= self.beat:
            self.system.buzz(.035)
            self.beat += 1

    def open_game(self):
        self.held, self.grown = None, 0
        self.game = GamePage(self, self.screen.behind())

    def close_game(self):
        self.g.forget(self.game.behind)
        self.game = None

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
            if name == self.pressed:
                self.pressed = None
            if name == "START":
                self.let_go_start()
            if name == "SELECT" and self.held is not None:
                self.held = None
                self.open_menu()
                self.dirty = True
            return
        if self.touch():
            return
        self.held = None                # two buttons at once are often for something else
        self.let_go_start()
        self.pressed, self.press_at = name, time.monotonic() + .4
        self.press(name)

    def press(self, name):
        if self.keyboard:
            self.keyboard.button(name)
        elif self.page:
            self.page_button(name)
        elif self.menu:
            self.menu_button(name)
        elif self.game:
            self.game.button(name)
        elif self.full:
            self.full.button(name)
        elif name == "SELECT":
            # Two beats go by first, as a short press only opens the menu.
            self.held, self.beat = time.monotonic(), 2
        elif name == "MENU":
            self.ask_quit()
        elif name == "START":
            self.press_start()
        elif self.in_player:
            self.player_button(name)
        else:
            self.list_button(name)

    def repeats(self, name):
        """Whether a button that is held does the same again and again."""
        if self.keyboard:
            return name in ("B", "L1", "R1")
        if self.full and not self.menu:
            return name in ("L1", "R1", "L2", "R2")
        return name in ("L2", "R2") and not self.game and (self.menu or self.page or not self.in_player)

    def page_button(self, name):
        if name in ("L2", "R2"):
            self.page.move(Page.SHOWN - 1 if name == "R2" else 1 - Page.SHOWN)
        elif name in ("A", "B", "SELECT", "MENU"):
            self.page = None

    def menu_button(self, name):
        menu = self.menu
        if name == "A":
            menu.chosen.act()
        elif name == "X" and menu.on_x:
            menu.on_x()
        elif name == "START" and menu.on_done:
            menu.on_done()
        elif name in ("L2", "R2"):
            self.menu_move(SHOWN if name == "R2" else -SHOWN)
        elif name in ("B", "SELECT", "MENU"):
            self.menu = None
            if menu.on_cancel:
                menu.on_cancel()

    def menu_move(self, by):
        self.menu.move(by)
        if self.menu.on_move:
            self.menu.on_move()

    def player_button(self, name):
        track = self.current()
        if name == "A":
            self.toggle()
        elif name == "Y" or name == "B" and self.wide:
            self.set_wide(not self.wide)
        elif name == "B":
            self.in_player = False
        elif name == "X":
            self.stop()
        elif name in ("L1", "R1"):
            self.step(1 if name == "R1" else -1)
        elif name == "L2":
            self.next_visual()
        elif name == "R2":
            self.favorite(track)
        elif name == "L3" and track["local"]:
            self.set_shuffle(not self.store.settings["shuffle"])
            self.say("Shuffle on" if self.store.settings["shuffle"] else "Shuffle off")
        elif name == "R3" and track["local"]:
            self.say(f"Repeat {following(REPEATS, self.store.settings['repeat'])}")
            self.next_repeat()              # which says so if that turns shuffle off

    def list_button(self, name):
        here = self.here
        if name in ("L1", "R1"):
            self.next_tab(1 if name == "R1" else -1)
        elif name in ("L2", "R2"):
            self.level.move(SHOWN if name == "R2" else -SHOWN)
        elif name == "Y":
            if self.queue:
                self.in_player, self.wide = True, False
            else:
                self.say("Nothing is playing")
        elif name == "X":
            {self.stations: self.stations.add, self.cards: self.cards.add}.get(here, self.ask_search)()
        elif name == "A":
            self.open_line()
        elif name == "B" and not here.back():
            if self.searching:
                self.close_search()
            else:
                self.ask_quit()

    def next_tab(self, by):
        tabs = list(self.tabs.values())
        self.show(tabs[(tabs.index(self.tab) + by) % len(tabs)])

    def on_dpad(self, x, y):
        self.pad_dpad = x, y
        self.steer(x, y)

    def steer(self, x, y):
        """The D-pad or the left stick now points there. What is new about it counts at once, so that no tap is lost."""
        new = x if x != self.dpad[0] else 0, y if y != self.dpad[1] else 0
        if (x, y) != self.dpad:
            self.dpad, self.repeat_at = (x, y), time.monotonic() + .35
        if any(new) and not self.touch():
            self.move(*new, True)

    def move(self, x, y, fresh):
        """A direction was pressed, or is still held if this is not fresh."""
        self.held = None
        self.let_go_start()
        if self.keyboard:
            self.keyboard.dpad(x, y)
        elif self.page:
            self.page.move(y)
        elif self.menu:
            if y:
                self.menu_move(y)
        elif self.game:
            if fresh or self.game.initials:
                self.game.move(x, y)
        elif self.full:
            self.full.move(x, y, fresh)
        elif self.in_player:
            if not self.engine.seek(x * 10 - y * 60) and fresh and self.streaming:
                self.say("Live streams cannot be skipped")
        elif y:
            self.level.move(y)
        elif fresh and not self.dpad[1]:
            self.next_tab(x)

    def watch_pad(self, now):
        """Read the buttons, and repeat what is held."""
        if self.pad.fd is None or not self.pad.read():
            # The pad can vanish for a moment, for example after sleep.
            if now >= self.pad_retry:
                self.pad_retry = now + 2
                self.pad_dpad, self.pressed, self.held, self.halt_at = (0, 0), None, None, None
                self.pad = self.make_pad(self.on_button, self.on_dpad)
        x, y = self.pad_dpad
        if not (x or y) and self.pad:
            sx, sy = self.pad.sticks["lx"], self.pad.sticks["ly"]
            if max(abs(sx), abs(sy)) > 0.6:
                x, y = ((sx > 0) - (sx < 0), 0) if abs(sx) > abs(sy) else (0, (sy > 0) - (sy < 0))
        self.steer(x, y)
        if (x or y) and now >= self.repeat_at:
            seeking = self.in_player and not (self.keyboard or self.page or self.menu or self.full)
            self.repeat_at = now + (0.25 if seeking else 0.08)
            self.dirty = True
            self.move(x, y, False)
        if self.pressed and now >= self.press_at and self.repeats(self.pressed):
            self.press_at = now + (.06 if self.keyboard else .1)
            self.dirty = True
            self.press(self.pressed)

    # -- upkeep ------------------------------------------------------------

    def say(self, message):
        self.message, self.message_until = message, time.monotonic() + 3
        self.dirty = True

    def quit(self):
        self.running = False

    def go_dark(self):
        self.menu = None
        if self.game:
            self.game.pause()
        self.dark = True
        self.system.screen(False)

    def tick(self):
        """All that has to be done again and again. Returns how long it can wait until the next time."""
        now = time.monotonic()
        if self.g.quit_requested():
            self.quit()
        self.watch_pad(now)
        if self.held is not None or self.grown:
            self.watch_hold(now)
            self.dirty = True
        if self.halt_at is not None:
            self.watch_start()
        wait = 1
        if self.game:
            wait = self.game.tick(now)
        elif self.full and not (self.keyboard or self.page or self.menu):
            wait = self.full.tick(now)

        self.engine.poll()
        if self.engine.changed:
            self.engine.changed = False
            self.dirty = True
        self.learn_name()
        if self.art.poll():
            self.dirty = True
        self.watch_scan()
        # Writing takes a moment, in which the snake would stand still.
        if not (self.game and self.game.running):
            if self.songs.unread:
                self.songs.read_next()
            self.write(now)
        self.watch_time(now)
        self.watch_levels(now)
        if self.message and now >= self.message_until:
            self.message = ""
            self.dirty = True
        self.visual.kind, self.visual.alone = self.store.settings["visual"], self.bare
        seen = self.in_player and not (self.dark or self.keyboard or self.page or self.game or self.full)
        if self.visual.want(seen and self.engine.state == "playing" and self.visual.kind != "off"):
            self.dirty = True
        if self.dirty and not self.dark:
            self.dirty = False
            self.screen.draw()
        return min(wait, .2 if self.dark else .03)

    def watch_time(self, now):
        """The sleep timer, and the screen that turns off by itself."""
        busy = self.engine.state in ("playing", "buffering", "connecting", "reconnecting")
        self.system.keep_awake(busy or self.index.scanning)
        if self.sleep_at and now >= self.sleep_at:
            self.sleep_minutes, self.sleep_at = 0, None
            self.stop()
            self.say("Sleep timer: stopped")
        wait = self.store.settings["screen_off"]
        # Someone who opens the visual on the whole screen wants to watch it.
        if self.bare:
            self.touched = now
        if busy and wait and not self.dark and not self.keyboard and now - self.touched > wait * 60:
            self.go_dark()

    def watch_scan(self):
        if self.index.poll():
            self.songs.renew()
            self.refresh()
            if not self.index.scanning and self.songs.asked:
                self.songs.asked = False
                self.say(f"Library ready: {many(len(self.index.entries), 'song')}")
            self.counted = 0
        elif self.index.scanning and self.here is self.songs and self.index.done // 25 != self.counted:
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
        if self.system.headphones != self.headphones:
            self.headphones = self.system.headphones
            self.dirty = True

    def learn_name(self):
        """A stream saved without a name takes the one its station sends."""
        track = self.engine.track
        if track and track.get("auto") and self.engine.station:
            track["name"], track["auto"] = self.engine.station, False
            self.changed()

    def run(self):
        while self.running:
            wait = self.tick()
            if self.pad.fd is None:
                time.sleep(wait)
            else:
                select.select([self.pad.fd], [], [], wait)

    def close(self):
        self.store.settings["folder"] = self.cards.folder
        self.save()
        self.write(float("inf"))
        self.engine.close()
        self.visual.close()
        self.index.close()
        self.art.close()
        if self.dark:
            self.system.screen(True)
        self.system.keep_awake(False)
        self.g.close()
