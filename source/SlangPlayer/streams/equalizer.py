"""The parametric equalizer: ten bands and a preamp, their curve, and how mpv is told about them.

Its settings are plain data that can be saved as they are: {"on", "preamp", "name", "bands"}, where each band is
{"hz", "gain", "q", "shape"}. The name is that of the preset they come from, or empty. Gains are in dB, and a high q
makes a band narrow.
"""

import math

MOST, LOWEST, HIGHEST, WIDE, NARROW = 12.0, 20.0, 20_000.0, .2, 10.0
CENTERS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16_000]
# What a band does: lift or lower the sound around its frequency, or all below or above it. And mpv's names for that.
SHAPES = {"Peak": "Peak", "Low": "Low shelf", "High": "High shelf"}
FILTERS = {"Peak": "equalizer", "Low": "bass", "High": "treble"}
RATE = 48_000


def limit(value, low, high):
    return max(low, min(high, value))


def flat():
    return {"on": False, "preamp": 0.0, "name": "Flat",
            "bands": [{"hz": float(hz), "gain": 0.0, "q": 1.4, "shape": "Peak"} for hz in CENTERS]}


def _bend(band):
    """A band as the filter b0, b1, b2, a0, a1, a2. From Robert Bristow-Johnson's "Audio EQ Cookbook"."""
    a = 10 ** (band["gain"] / 40)
    turn = 2 * math.pi * band["hz"] / RATE
    cos, alpha = math.cos(turn), math.sin(turn) / (2 * band["q"])
    if band["shape"] == "Peak":
        return 1 + alpha * a, -2 * cos, 1 - alpha * a, 1 + alpha / a, -2 * cos, 1 - alpha / a
    way = 1 if band["shape"] == "Low" else -1
    side, root = cos * way, 2 * math.sqrt(a) * alpha
    return (a * (a + 1 - (a - 1) * side + root), way * 2 * a * (a - 1 - (a + 1) * side),
            a * (a + 1 - (a - 1) * side - root),
            a + 1 + (a - 1) * side + root, way * -2 * (a - 1 + (a + 1) * side), a + 1 + (a - 1) * side - root)


def curve(eq, points):
    """How much each of these frequencies is lifted or lowered in dB, with the preamp."""
    filters = [_bend(b) for b in eq["bands"] if b["gain"]]
    out = []
    for hz in points:
        c = math.cos(2 * math.pi * hz / RATE)
        d, power = 2 * c * c - 1, 1.0
        for b0, b1, b2, a0, a1, a2 in filters:
            power *= (b0 * b0 + b1 * b1 + b2 * b2 + 2 * (b0 * b1 + b1 * b2) * c + 2 * b0 * b2 * d) / \
                (a0 * a0 + a1 * a1 + a2 * a2 + 2 * (a0 * a1 + a1 * a2) * c + 2 * a0 * a2 * d)
        out.append(eq["preamp"] + 10 * math.log10(max(power, 1e-12)))
    return out


def highest(eq):
    """The highest point of the curve. Above 0 dB loud music can distort."""
    return max(curve(eq, [LOWEST * 1000 ** (n / 100) for n in range(101)] + [b["hz"] for b in eq["bands"]]))


def safe_preamp(eq):
    """The highest preamp, in half dB, with which nothing is lifted above 0 dB."""
    return limit(eq["preamp"] - math.ceil(highest(eq) * 2 - .01) / 2, -MOST, MOST)


def _presets():
    """With the preamp just low enough that nothing distorts."""
    out = [{**flat(), "on": True}]
    for name, *gains in (
            ("Bass boost", 6, 5, 3.5, 1.5, 0, 0, 0, 0, 0, 0),
            ("Treble boost", 0, 0, 0, 0, 0, .5, 1.5, 3.5, 5, 5.5),
            ("Loudness", 6, 4.5, 2, 0, -1, -1, 0, 1.5, 4, 5),
            ("Voices", -4, -3, -1.5, 0, 1.5, 3, 3.5, 2, 0, -1),
            ("Small speaker", -9, -4, 2.5, 4, 2, 0, 0, 1, 2, 1),
            ("Late night", -7, -5, -3, -1, 0, 1, 1, 0, -2, -3)):
        eq = {**flat(), "on": True, "name": name}
        for band, gain in zip(eq["bands"], gains):
            band["gain"] = float(gain)
        eq["preamp"] = safe_preamp(eq)
        out.append(eq)
    return out


PRESETS = _presets()


def read(data):
    """Take what is understood of saved settings, and leave the rest as it is at first."""
    data = data if isinstance(data, dict) else {}

    def number(where, key, low, high, other):
        value = where.get(key, other)
        fine = isinstance(value, (int, float)) and not isinstance(value, bool) and value == value
        return float(limit(value, low, high)) if fine else other
    eq, saved = flat(), data.get("bands")
    for band, found in zip(eq["bands"], saved if isinstance(saved, list) else []):
        if isinstance(found, dict):
            band.update(hz=number(found, "hz", LOWEST, HIGHEST, band["hz"]),
                        gain=number(found, "gain", -MOST, MOST, 0.0), q=number(found, "q", WIDE, NARROW, 1.4),
                        shape=found["shape"] if found.get("shape") in SHAPES else "Peak")
    eq.update(on=data.get("on") is True, preamp=number(data, "preamp", -MOST, MOST, 0.0),
              name=str(data.get("name", "" if data else "Flat")))
    return eq


def _told(band, key):
    """The number for mpv. ffmpeg counts the width of its two shelves differently."""
    if key == "q" and band["shape"] != "Peak":
        return format(band["q"] * math.sqrt(.5), ".3f")
    return format(band[key], {"hz": ".1f", "q": ".3f", "gain": "g"}[key])


def chain(eq):
    """The filters for mpv, or an empty text if the sound stays as it is.

    All bands are always there, so that one can be changed without putting in the whole chain again. Other sample
    rates are converted first, as a filter fails if its frequency is too high for the sound.
    """
    if not eq["on"] or not eq["preamp"] and not any(b["gain"] for b in eq["bands"]):
        return ""
    parts = ["aformat=sample_fmts=fltp:sample_rates=44100|48000|88200|96000|176400|192000",
             f"volume@pre=volume={eq['preamp']:g}dB"]
    parts += [f"{FILTERS[b['shape']]}@b{n}=f={_told(b, 'hz')}:t=q:w={_told(b, 'q')}:g={_told(b, 'gain')}"
              for n, b in enumerate(eq["bands"])]
    return "lavfi=[" + ",".join(parts) + "]"


def changes(old, new):
    """What to tell the filters of a running chain, as (command, value, filter), or None if it must be put in again."""
    if not chain(old) or not chain(new) or [b["shape"] for b in old["bands"]] != [b["shape"] for b in new["bands"]]:
        return None
    out = [("volume", f"{new['preamp']:g}dB", "volume@pre")] if old["preamp"] != new["preamp"] else []
    for n, (a, b) in enumerate(zip(old["bands"], new["bands"])):
        for key, command in (("hz", "frequency"), ("q", "width"), ("gain", "gain")):
            if a[key] != b[key]:
                out.append((command, _told(b, key), f"{FILTERS[b['shape']]}@b{n}"))
    return out
