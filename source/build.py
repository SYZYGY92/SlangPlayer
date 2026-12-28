"""Packs the app into a .muxapp file, which is a zip with one folder inside, and makes the
Theme Maker page with the same built-in themes as the app. SlangPlayer for Android has the same page."""

import base64
import json
import re
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE / "SlangPlayer"
version = re.search(r'"(.+)"', (APP / "streams" / "__init__.py").read_text())[1]
# Python on the handheld only notices new code if its date or size changes, so every build
# needs its own date.
now = time.localtime()[:6]
target = HERE.parent / f"SlangPlayer_{version}.muxapp"

with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
    for path in sorted(APP.rglob("*")):
        inside = path.relative_to(APP)
        if path.is_dir() or "__pycache__" in inside.parts or inside.parts[0] == "data":
            continue
        raw = path.read_bytes()
        if path.suffix in (".sh", ".py"):
            raw = raw.replace(b"\r\n", b"\n")       # Linux needs plain line endings
        info = zipfile.ZipInfo(f"SlangPlayer/{inside.as_posix()}", now)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.create_system = 3                      # keep the Linux permissions below
        info.external_attr = (0o100755 if path.suffix == ".sh" else 0o100644) << 16
        z.writestr(info, raw)
print(target)

page = (HERE / "theme_maker.html").read_text(encoding="utf-8")
themes = [json.loads((APP / "streams" / "snake.pstheme").read_text(encoding="utf-8")),
          *json.loads((APP / "streams" / "themes.json").read_text(encoding="utf-8"))]
themes = json.dumps([{"format": "pocket-streams-theme", "version": 1, **theme} for theme in themes])
assert page.count("/*THEMES*/[]") == 1 and page.count('"LOGO"') == 2
maker = HERE.parent / "Theme Maker.html"
logo = "data:image/svg+xml;base64," + base64.b64encode(
    (HERE.parent / "logo" / "slangplayer_icon.svg").read_bytes()).decode()
maker.write_text(page.replace("/*THEMES*/[]", themes.replace("</", "<\\/")).replace('"LOGO"', f'"{logo}"'),
                 encoding="utf-8", newline="\n")
print(maker)
