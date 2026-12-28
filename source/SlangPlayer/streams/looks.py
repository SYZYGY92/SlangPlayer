"""The menu of themes, and the picture that lies behind everything."""

import json
import os
import re

from . import library
from .art import find
from .draft import EDITOR
from .library import Store
from .lists import Item, Menu, following
from .theme_page import ThemePage
from .themes import Themes

BACKDROPS = {"theme": "From theme", "art": "Album art", "picture": "My picture"}
BLURS = {0: "Off", 2: "Light", 4: "Medium", 5: "Strong"}
PERCENT = {0: 0, 2: 40, 4: 75, 5: 95}       # as much blur in the editor
FADES = [40, 50, 60, 70, 80, 90]    # percent of the theme's background color over the picture


class Looks:
    def __init__(self, app, data):
        self.app, self.settings = app, app.store.settings
        self.themes = Themes(data)
        self.themes.found = "found" in app.store.feats
        self.my_picture = os.path.join(data, "background.jpg")
        self.editor = None          # a theme is being made
        self.show(self.settings["theme"])

    # -- themes ------------------------------------------------------------

    def show(self, which):
        self.theme = self.themes.get(which)
        self.app.g.set_theme(self.theme, self.settings["theme_blur"])

    def use(self, which):
        self.settings["theme"] = which
        self.show(which)
        self.app.save()

    def add(self, path):
        """Import a theme file, and use it."""
        try:
            which = self.themes.add(path)
        except ValueError as e:
            return self.app.say(f"Not added: {e}")
        self.app.say("Theme added")
        self.use(which)

    def open_themes(self):
        """A list that shows each theme as you move to it."""
        before = self.settings["theme"]
        self.themes.look_on_cards([path for _name, path in library.ROOTS])
        choices = self.themes.choices()

        def back():
            self.show(before)

        def then(act):
            def do():
                self.app.close_menu()
                back()
                act()
            return do

        def moved():
            self.show(choices[menu.at][0] if menu.at < len(choices) else before)

        def use(which):
            if which.startswith("card:"):
                try:
                    which = self.themes.add(which[5:])      # it must also work without the card
                except ValueError as e:
                    return self.app.say(f"Not added: {e}")
            self.app.close_menu()
            self.use(which)

        def remove():
            if menu.at >= len(choices):
                return None
            which, name, source = choices[menu.at]
            if source != "Added":
                return self.app.say("This one is a file on the SD card" if source == "SD card"
                                    else "Stock themes cannot be deleted")

            def delete():
                self.themes.remove(which)
                self.use(Store.DEFAULTS["theme"] if before == which else before)
                self.open_themes()
            back()
            return self.app.confirm(f"Delete the theme {name}?", "Delete", delete)
        name, own = self.theme["name"], self.themes.added(before)
        items = [Item(name, lambda which=which: use(which), source) for which, name, source in choices] + [
            Item(f"Edit {name}" if own else f"Make my own from {name}", then(self.edit)),
            Item("Transparency", then(lambda: self.edit("clear"))),
            Item("Background picture", then(lambda: self.edit("picture")))]
        if own:
            items.append(Item(f"Save {name} as a file", then(lambda: self.save_file(before))))
        items.append(Item("Copy the stock themes to the SD card", then(self.save_stock)))
        menu = self.app.menu = Menu(
            "Themes", items, next((n for n, choice in enumerate(choices) if choice[0] == before), 0),
            parts=[len(choices)], on_move=moved, on_cancel=back, on_x=remove,
            deletes=[n for n, choice in enumerate(choices) if choice[2] == "Added"])

    # -- making themes -----------------------------------------------------

    def edit(self, page=""):
        """Open the editor, for the theme itself if it was added, or for a copy of a stock theme."""
        s, app = self.settings, self.app
        app.close_menu()
        app.g.set_theme(EDITOR)
        self.editor = app.full = ThemePage(app, s["theme"], page, blur=PERCENT.get(s["theme_blur"], 0))

    def frame_picture(self):
        """Make the picture from the setting for the background a part of a theme, where it can be moved and zoomed."""
        s, app = self.settings, self.app
        raw = next(find(self.my_picture), None)
        raw = raw and app.g.pictures.packed(raw, self.theme["colors"]["background"])
        if not raw:
            return app.say("That picture could not be opened")
        app.close_menu()
        app.g.set_theme(EDITOR)
        self.editor = app.full = ThemePage(app, s["theme"], picture=(raw, min(95, s["fade"])),
                                           blur=PERCENT.get(s["blur"], 0))

    def close_editor(self):
        self.editor = self.app.full = None
        self.show(self.settings["theme"])

    def saved(self, which, reframed):
        """Use a theme from the editor once that is closed. What was seen there is what is seen then."""
        self.settings.update(theme=which, theme_blur=0)
        if reframed:
            self.settings["backdrop"] = "theme"
        self.app.save()

    def folder(self):
        """The folder for themes at the top of the first card. Raises OSError if there is no card."""
        root = library.list_folder(None)[0]["path"]
        name = next((n for n in os.listdir(root) if n.lower() == "themes"), "Themes")
        os.makedirs(os.path.join(root, name), exist_ok=True)
        return os.path.join(root, name)

    def write(self, files, replace=False):
        """Put theme files on the card, where they can be copied and passed on. files has their contents by their names.
        Returns the first one that is there already, unless they are to be replaced, or None."""
        app = self.app
        try:
            folder = self.folder()
            for name, data in files.items():
                path = os.path.join(folder, (re.sub(r"[^\w -]+", "", name).strip() or "Theme") + ".pstheme")
                if os.path.exists(path) and not replace:
                    if len(files) == 1:
                        return path
                    continue
                with open(path + ".new", "w", encoding="utf-8") as f:
                    json.dump(data, f)
                os.replace(path + ".new", path)
        except (OSError, IndexError) as e:
            print(f"themes: {e}", flush=True)
            app.say("The SD card could not be written")
        else:
            app.say(f"Saved as {library.nice_path(path)}" if len(files) == 1 else
                    f"The stock themes are in {library.nice_path(folder)}")
        return None

    def save_file(self, which):
        files = {self.themes.get(which)["name"]: self.themes.file(which)}
        there = self.write(files)
        if there:
            self.app.confirm(f"{library.nice_path(there)} is there already. Replace it?", "Replace it",
                             lambda: self.write(files, True))

    def save_stock(self):
        self.write({t["name"]: self.themes.files[t["name"]] for t in self.themes.stock()})

    # -- background --------------------------------------------------------

    def backdrop(self):
        """The picture to draw behind everything, or None for the theme's own background."""
        s, track, path = self.settings, self.app.current(), None
        if self.editor:
            return None
        if s["backdrop"] == "picture":
            path = self.my_picture
        elif s["backdrop"] == "art" and track and track["local"]:
            path = track["url"]
        return self.app.art.steady(path, ("wide", s["blur"]))

    def use_picture(self, path):
        """Keep a copy, so the background stays when the original is moved."""
        pictures = self.app.g.pictures
        try:
            raw = next(find(path), None)
            picture = raw and pictures.decode(raw, 64, 48)
            if not picture:
                return self.app.say("That picture could not be used")
            pictures.discard(picture)
            with open(self.my_picture + ".new", "wb") as f:
                f.write(raw)
            os.replace(self.my_picture + ".new", self.my_picture)
        except OSError as e:
            print(f"background: {e}", flush=True)
            return self.app.say("The picture could not be saved")
        self.app.art.forget(self.my_picture)
        self.settings["backdrop"] = "picture"
        self.app.say("Set as background")
        self.app.save()
        self.open_background(1)

    def open_background(self, at=0):
        s = self.settings

        def item(name, key, options, value):
            def change():
                s[key] = following(options, s[key])
                if key == "theme_blur":
                    self.show(s["theme"])
                self.app.save(soon=True)
                self.open_background(self.app.menu.at)
            return Item(name, change, value)
        kinds = [kind for kind in BACKDROPS if kind != "picture" or os.path.exists(self.my_picture)]
        items = [item("Show", "backdrop", kinds, BACKDROPS.get(s["backdrop"], "From theme"))]
        if s["backdrop"] != "theme":
            items += [item("Blur", "blur", list(BLURS), BLURS.get(s["blur"], "Custom")),
                      item("Fade", "fade", FADES, f"{s['fade']}%")]
        elif self.theme["image"]:
            items.append(item("Blur", "theme_blur", list(BLURS), BLURS.get(s["theme_blur"], "Custom")))
        if s["backdrop"] == "picture" or s["backdrop"] == "theme" and self.theme["image"]:
            items.append(Item("Move and zoom", self.frame_picture if s["backdrop"] == "picture" else
                              lambda: self.edit("picture")))
        items.append(Item("Choose a picture", lambda: self.app.look_in_files("Open a picture to use it")))
        self.app.menu = Menu("Background", items, at)
