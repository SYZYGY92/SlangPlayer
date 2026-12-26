#!/usr/bin/env python3
"""SlangPlayer: plays web audio streams and local music on muOS."""

import os
import re
import shutil
import signal
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from streams import VERSION  # noqa: E402
from streams.app import App  # noqa: E402
from streams.engine import Engine  # noqa: E402
from streams.gfx import Gfx  # noqa: E402
from streams.library import ROOTS  # noqa: E402
from streams.pad import Pad  # noqa: E402
from streams.system import System  # noqa: E402


def log_filters():
    """Note which sound effects this mpv has, for a later version with an equalizer and effects."""
    names = ["lowpass", "highpass", "equalizer", "aecho", "afir", "flanger", "aphaser"]
    try:
        said = subprocess.run(["mpv", "--no-config", "--af=help"], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20).stdout
    except (OSError, subprocess.SubprocessError) as e:
        print(f"filters: {e}", flush=True)
        return
    text = said.decode("utf-8", "replace")
    has = [n for n in names if re.search(rf"^\s*{n}\b", text, re.M)]
    print("filters:", " ".join(has) or "none", flush=True)


def bring_over(data):
    """Up to 0.2.6 the app was called Pocket Streams, in a folder of its own. On the first start
    under the new name, copy its streams, library, themes and settings. The old ones stay."""
    if os.path.exists(os.path.join(data, "streams.json")):
        return
    apps = [os.path.dirname(HERE)] + [os.path.join(p, "MUOS", "application") for _n, p in ROOTS]
    old = next((p for p in (os.path.join(a, "Pocket Streams", "data") for a in apps)
                if os.path.isfile(os.path.join(p, "streams.json"))), None)
    if not old:
        return
    files = [os.path.relpath(os.path.join(where, n), old)
             for where, _folders, names in os.walk(old) for n in names if not n.endswith(".log")]
    # The streams go last: once they are here, this is done and does not run again.
    for name in sorted(files, key=lambda n: n == "streams.json"):
        target = os.path.join(data, name)
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(os.path.join(old, name), target + ".part")
            os.replace(target + ".part", target)
        except OSError as e:
            print(f"bring over {name}: {e}", flush=True)
    print(f"brought over {len(files)} files from {old}", flush=True)


def main():
    print(f"version {VERSION}", flush=True)
    run = os.environ.get("STREAMS_RUN", "/tmp/slangplayer")
    data = os.path.join(HERE, "data")
    os.makedirs(run, exist_ok=True)
    os.makedirs(data, exist_ok=True)
    bring_over(data)

    gfx = Gfx(os.path.join(HERE, "fonts", "DejaVuSans.ttf"))
    engine = Engine(os.path.join(run, "mpv.sock"))
    app = App(gfx, engine, System(HERE, run), data, Pad)
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    threading.Thread(target=log_filters, daemon=True).start()
    try:
        app.run()
    finally:
        app.close()


if __name__ == "__main__":
    main()
