"""Tells whether Bluetooth headphones are connected.

muOS leaves Bluetooth to BlueZ, which other programs ask over D-Bus. The Python of muOS has no module for that, so the
little that is needed is here. A thread asks, and then sleeps until BlueZ says that something has changed. It also asks
again every few seconds, as the sign on the screen would stay there if such a message were ever lost.
"""

import os
import socket
import struct
import threading
import time

PLACES = ("/run/dbus/system_bus_socket", "/var/run/dbus/system_bus_socket")
BUS, BLUEZ, DEVICE = "org.freedesktop.DBus", "org.bluez", "org.bluez.Device1"
WAY = "org.bluez.MediaTransport1"       # what sound is sent through, there as long as a device can get some
NEWS = [f"type='signal',sender='{BLUEZ}',interface='{BUS}.Properties',member='PropertiesChanged',arg0='{DEVICE}'",
        f"type='signal',sender='{BLUEZ}',interface='{BUS}.ObjectManager',member='InterfacesRemoved'",
        f"type='signal',sender='{BUS}',interface='{BUS}',member='NameOwnerChanged',arg0='{BLUEZ}'"]
# What a device says it can do, if it is there to be listened to: play music, be a headset (two kinds), or LE Audio.
LISTEN = ("0000110b", "00001108", "0000111e", "0000184e")
CALL, RETURN, ERROR = 1, 2, 3
PATH, INTERFACE, MEMBER, REPLY_TO, DESTINATION, SIGNATURE = 1, 2, 3, 5, 6, 8
NO_START = 2                            # a flag: do not start BlueZ if Bluetooth is off
NUMBERS = {"y": ("B", 1), "b": ("I", 4), "n": ("h", 2), "q": ("H", 2), "i": ("i", 4), "u": ("I", 4), "h": ("I", 4),
           "x": ("q", 8), "t": ("Q", 8), "d": ("d", 8)}
LARGEST = 1 << 24                       # bytes of a message, longer ones are not real
AGAIN = 15                              # seconds until the next try if there is no D-Bus
EVERY = 5                               # seconds until the next look if there is no news


def for_listening(device):
    """Whether this is the kind of device that sound is sent to. A computer can say so too, but is not meant here."""
    icon = device.get("Icon", "")
    return icon.startswith("audio-") or icon not in ("phone", "computer") and any(
        what.lower().startswith(LISTEN) for what in device.get("UUIDs", []))


# -- the language of D-Bus -----------------------------------------------------

def split(signature):
    """The first whole type of a signature, and the rest."""
    if signature[0] == "a":
        first, rest = split(signature[1:])
        return "a" + first, rest
    deep = 0
    for n, letter in enumerate(signature):
        deep += (letter in "({") - (letter in ")}")
        if not deep:
            return signature[:n + 1], signature[n + 1:]
    raise ValueError("a signature without an end")


class Reader:
    def __init__(self, raw, order="<", at=0):
        self.raw, self.order, self.at = raw, order, at

    def take(self, size):
        if self.at + size > len(self.raw):
            raise ValueError("a message was cut off")
        self.at += size
        return self.raw[self.at - size:self.at]

    def number(self, kind):
        letter, size = NUMBERS[kind]
        self.take(-self.at % size)
        return struct.unpack(self.order + letter, self.take(size))[0]

    def text(self, size):
        return self.take(size + 1)[:-1].decode("utf-8", "replace")

    def read_all(self, signature):
        out = []
        while signature:
            kind, signature = split(signature)
            out.append(self.read(kind))
        return out

    def read(self, kind):
        """One value. A list is a list, and a dictionary a dict."""
        letter = kind[0]
        if letter in NUMBERS:
            return self.number(letter)
        if letter in "so":
            return self.text(self.number("u"))
        if letter == "g":
            return self.text(self.number("y"))
        if letter == "v":
            return self.read(self.text(self.number("y")))
        if letter in "({":
            self.take(-self.at % 8)
            return tuple(self.read_all(kind[1:-1]))
        if letter != "a":
            raise ValueError(f"an unknown type: {letter}")
        size, inner, out = self.number("u"), kind[1:], []
        self.take(-self.at % (8 if inner[0] in "({xtd" else 1))
        end = self.at + size
        while self.at < end:
            out.append(self.read(inner))
        return dict(out) if inner[0] == "{" else out


def _text(text, long="<I"):
    raw = text.encode()
    return struct.pack(long, len(raw)) + raw + b"\0"


def _filled(raw):
    return raw + bytes(-len(raw) % 8)


def question(serial, to, path, interface, member, *texts):
    """A message that calls something. It can only be given texts."""
    body, fields = b"", b""
    for text in texts:
        body += bytes(-len(body) % 4) + _text(text)
    for number, kind, value in ((PATH, "o", path), (INTERFACE, "s", interface), (MEMBER, "s", member),
                                (DESTINATION, "s", to), (SIGNATURE, "g", "s" * len(texts))):
        if value:
            fields = _filled(fields) + bytes([number]) + _text(kind, "B") + _text(value, "B" if kind == "g" else "<I")
    return _filled(struct.pack("<cBBBIII", b"l", CALL, NO_START, 1, len(body), serial, len(fields)) + fields) + body


def answer(buffer):
    """Take the first whole message out of what has come: its kind, its fields, and a Reader for the rest. None if there
    is none yet."""
    if len(buffer) < 16:
        return None
    order = {b"l": "<", b"B": ">"}.get(bytes(buffer[:1]))
    if not order:
        raise ValueError("this is not D-Bus")
    size, _serial, listed = struct.unpack_from(order + "III", buffer, 4)
    head = 16 + listed + -listed % 8
    if head + size > LARGEST:
        raise ValueError("a message is too long")
    if len(buffer) < head + size:
        return None
    raw = bytes(buffer[:head + size])
    del buffer[:head + size]
    return raw[1], dict(Reader(raw[:head], order, 12).read("a(yv)")), Reader(raw[head:], order)


# -- asking BlueZ --------------------------------------------------------------

def system_bus():
    link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        link.connect(next((p for p in PLACES if os.path.exists(p)), PLACES[0]))
    except OSError:
        link.close()
        raise
    return link


class Headphones:
    def __init__(self, connect=system_bus, again=AGAIN, every=EVERY):
        self.connect, self.again, self.every = connect, again, every
        self.on = False                 # whether some are connected, for the screen
        self.said = None                # what the log last said
        self.link, self.buffer, self.serial = None, bytearray(), 0

    def start(self):
        threading.Thread(target=self._run, name="headphones", daemon=True).start()
        return self

    def _run(self):
        while True:
            try:
                with self.connect() as self.link:
                    self._follow()
            except Exception as e:      # whatever is wrong with Bluetooth, the music goes on
                self._note(False, f"cannot be asked, {type(e).__name__}: {e}")
            time.sleep(self.again)

    def _note(self, on, words):
        self.on = on
        if words != self.said:
            self.said = words
            print(f"bluetooth: {time.strftime('%H:%M:%S')} {words}", flush=True)

    def _follow(self):
        self.buffer, self.serial = bytearray(), 0
        self.link.settimeout(10)
        self.link.sendall(b"\0AUTH EXTERNAL " + str(getattr(os, "getuid", int)()).encode().hex().encode() + b"\r\n")
        line = b""
        while not line.endswith(b"\r\n"):
            line += self._more(1)
        if not line.startswith(b"OK"):
            raise OSError("D-Bus does not let this app in")
        self.link.sendall(b"BEGIN\r\n")
        self._call(BUS, "/org/freedesktop/DBus", BUS, "Hello")
        for rule in NEWS:
            self._call(BUS, "/org/freedesktop/DBus", BUS, "AddMatch", rule)
        while True:
            self._look()
            self.link.settimeout(self.every)
            try:
                while self._next()[0] in (RETURN, ERROR):       # sleeps here until there is news
                    pass
            except socket.timeout:
                pass
            self.link.settimeout(10)
            time.sleep(.2)              # a new connection brings several at once

    def _look(self):
        kind, body = self._call(BLUEZ, "/", BUS + ".ObjectManager", "GetManagedObjects")
        if kind == ERROR:
            return self._note(False, "off")
        things = body[0]
        near = [path for path, parts in things.items()
                if parts.get(DEVICE, {}).get("Connected") and for_listening(parts[DEVICE])]
        on = any(WAY in parts and path.startswith(tuple(p + "/" for p in near)) for path, parts in things.items())
        self._note(on, "headphones connected" if on else "connected, but not for sound" if near else "no headphones")

    def _more(self, most=65536):
        data = self.link.recv(most)
        if not data:
            raise OSError("D-Bus is gone")
        return data

    def _next(self):
        while True:
            message = answer(self.buffer)
            if message:
                return message
            self.buffer += self._more()

    def _call(self, *what):
        """Returns the kind of the answer, and the values in it. News that comes before it is no longer needed, as this
        always leads to a new look."""
        self.serial += 1
        self.link.sendall(question(self.serial, *what))
        while True:
            kind, fields, body = self._next()
            if kind in (RETURN, ERROR) and fields.get(REPLY_TO) == self.serial:
                return kind, body.read_all(fields.get(SIGNATURE, ""))
