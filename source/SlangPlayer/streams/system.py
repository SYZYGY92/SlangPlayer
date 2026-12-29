"""Battery and Wi-Fi levels, headphones, screen light and staying awake."""

import glob
import os
import re
import subprocess
import threading
import time

from .headphones import Headphones


def _text(folder, name):
    try:
        with open(os.path.join(folder, name)) as f:
            return f.read().strip()
    except OSError:
        return ""


def _write(path, text):
    with open(path, "w") as f:
        f.write(text)


def to_percent(dbm):
    """The usual scale: -50 dBm or better is 100%, -100 dBm is nothing."""
    return max(0, min(100, 2 * (dbm + 100)))


def wifi_level(report, table):
    """Signal percent from iw's report or the kernel's table. 0 is not connected, None unknown."""
    found = re.search(r"signal:\s*(-?\d+)", report)
    if found:
        return to_percent(int(found[1]))
    if "Not connected" in report:
        return 0
    found = re.search(r"^\s*\w+:\s+\S+\s+(\d+)\.?\s+(-?\d+)", table, re.M)
    if found:
        quality, level = int(found[1]), int(found[2])
        return to_percent(level) if level < 0 else min(100, level or quality)
    return None


def wifi_words(level, report, routes, names):
    """What the log says about the network. It names no network and no address, as people share their log."""
    band = re.search(r"freq:\s*(\d+)", report)
    parts = ["state unknown" if level is None else "connected" if level else "not connected"]
    if band and level:
        parts.append("2.4 GHz" if int(band[1]) < 3000 else "5 GHz")
    if not re.search(r"^\S+\s+0{8}\s", routes, re.M):
        parts.append("no way to the internet")
    if not re.search(r"^\s*nameserver\s+\S", names, re.M):
        parts.append("no name server")
    return ", ".join(parts)


class System:
    def __init__(self, app_dir, run_dir):
        self.scripts = os.path.join(app_dir, "system")
        self.run_dir = run_dir
        self.owner = os.environ.get("STREAMS_OWNER", str(os.getpid()))
        self.awake = False
        self.wifi = None            # the latest level, for the screen
        self.wifi_said = ""         # what the log last said about it
        self.asking = None
        self.bluetooth = Headphones().start()
        self.power_signs = ""       # what the log last said about the charger
        self.motor = None           # where to turn it on, with what, and with what it goes off again

    def battery(self, base="/sys/class/power_supply", muos="/run/muos/battery"):
        """Return (percent, is_plugged_in), or None."""
        percent, status, plugs = None, "", {}
        for folder in sorted(glob.glob(os.path.join(base, "*"))):
            level = _text(folder, "capacity")
            if level.isdigit() and _text(folder, "type") in ("Battery", ""):
                if percent is None:
                    percent, status = min(100, int(level)), _text(folder, "status")
            elif _text(folder, "online") in ("0", "1"):
                plugs[os.path.basename(folder)] = _text(folder, "online")
        if percent is None:
            return None
        # The plug itself is the best sign. A battery can go on saying "Full" once unplugged.
        flag = _text(muos, "charging")
        plugged = "1" in plugs.values() if plugs else flag == "1" if flag in ("0", "1") \
            else status in ("Charging", "Full")
        signs = f"plugs {plugs}, muOS {flag or 'none'}, status {status or 'none'}"
        if signs != self.power_signs:
            self.power_signs = signs
            print(f"power: {signs}", flush=True)
        return percent, plugged

    @property
    def headphones(self):
        """Whether Bluetooth headphones are connected."""
        return self.bluetooth.on

    def ask_wifi(self):
        """Measure the signal on a thread, because the tool can take a moment."""
        if not self.asking or not self.asking.is_alive():
            self.asking = threading.Thread(target=self._ask_wifi, daemon=True)
            self.asking.start()

    def _ask_wifi(self):
        cards = sorted(glob.glob("/sys/class/net/*/wireless"))
        name = os.path.basename(os.path.dirname(cards[0])) if cards else "wlan0"
        try:
            report = subprocess.run(["iw", "dev", name, "link"], timeout=4, text=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError, ValueError):
            report = ""
        self.wifi = wifi_level(report, _text("/proc/net", "wireless"))
        words = wifi_words(self.wifi, report, _text("/proc/net", "route"), _text("/etc", "resolv.conf"))
        if words != self.wifi_said:
            self.wifi_said = words
            print(f"wifi: {time.strftime('%H:%M:%S')} {words}" + (f", signal {self.wifi}%" if self.wifi else ""),
                  flush=True)

    def buzz(self, seconds, muos="/opt/muos/device/config/board"):
        """Let the motor run for a moment as muOS itself does it, if this device has one."""
        if self.motor is None:
            path = _text(muos, "rumble")
            self.motor = (path, *(_text(muos, "rumble_values").split() + ["1", "0"])[:2]) \
                if path.startswith("/sys/") and os.access(path, os.W_OK) else ()
            print(f"motor: {path if self.motor else 'none'}", flush=True)
        if self.motor:
            # Not a daemon, as nothing would turn it off if the app were closed in this moment.
            threading.Thread(target=self._buzz, args=(seconds, *self.motor)).start()

    @staticmethod
    def _buzz(seconds, path, on, off):
        try:
            try:
                _write(path, on)
                time.sleep(seconds)
            finally:
                _write(path, off)
        except OSError as e:
            print(f"motor: {e}", flush=True)

    def _script(self, name, *args):
        try:
            subprocess.run(["sh", os.path.join(self.scripts, name), *args], timeout=5,
                           stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"{name}: {e}", flush=True)

    def screen(self, on):
        self._script("screen.sh", "on" if on else "off", self.run_dir)

    def keep_awake(self, on):
        if on != self.awake:
            self.awake = on
            self._script("keep_awake.sh", "on" if on else "off", self.owner, self.run_dir)
