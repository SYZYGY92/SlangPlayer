"""Reads titles, artists, albums and pictures from music files.

read(path) returns a dict with any of: title, artist, album, albumartist, track, disc, genre.
picture(path) returns the bytes of the cover, or None. Neither ever raises: a damaged file
simply has no tags.
"""

import base64
import itertools
import re
import struct

BIG = 16 * 1024 * 1024              # nothing larger than this is read
GENRES = (
    "Blues,Classic Rock,Country,Dance,Disco,Funk,Grunge,Hip-Hop,Jazz,Metal,New Age,Oldies,Other,"
    "Pop,R&B,Rap,Reggae,Rock,Techno,Industrial,Alternative,Ska,Death Metal,Pranks,Soundtrack,"
    "Euro-Techno,Ambient,Trip-Hop,Vocal,Jazz+Funk,Fusion,Trance,Classical,Instrumental,Acid,House,"
    "Game,Sound Clip,Gospel,Noise,Alternative Rock,Bass,Soul,Punk,Space,Meditative,"
    "Instrumental Pop,Instrumental Rock,Ethnic,Gothic,Darkwave,Techno-Industrial,Electronic,"
    "Pop-Folk,Eurodance,Dream,Southern Rock,Comedy,Cult,Gangsta,Top 40,Christian Rap,Pop/Funk,"
    "Jungle,Native American,Cabaret,New Wave,Psychedelic,Rave,Showtunes,Trailer,Lo-Fi,Tribal,"
    "Acid Punk,Acid Jazz,Polka,Retro,Musical,Rock & Roll,Hard Rock").split(",")
ID3 = {"TIT2": "title", "TPE1": "artist", "TALB": "album", "TPE2": "albumartist",
       "TRCK": "track", "TPOS": "disc", "TCON": "genre",
       "TT2": "title", "TP1": "artist", "TAL": "album", "TP2": "albumartist",
       "TRK": "track", "TPA": "disc", "TCO": "genre"}
NAMES = {"title": "title", "artist": "artist", "album": "album", "albumartist": "albumartist",
         "album artist": "albumartist", "tracknumber": "track", "track": "track",
         "discnumber": "disc", "disc": "disc", "genre": "genre"}
MP4 = {b"\xa9nam": "title", b"\xa9ART": "artist", b"\xa9alb": "album", b"aART": "albumartist",
       b"\xa9gen": "genre"}
INFO = {b"INAM": "title", b"IART": "artist", b"IPRD": "album", b"IGNR": "genre", b"ITRK": "track",
        b"IPRT": "track"}
ASF = {"WM/AlbumTitle": "album", "WM/AlbumArtist": "albumartist", "WM/TrackNumber": "track", "WM/PartOfSet": "disc",
       "WM/Genre": "genre"}
ASF_FILE, ASF_NAMES, ASF_LIST, ASF_MORE, ASF_LIBRARY = (bytes.fromhex(name) for name in (
    "3026b2758e66cf11a6d900aa0062ce6c", "3326b2758e66cf11a6d900aa0062ce6c", "40a4d0d207e3d21197f000a0c95ea850",
    "b503bf5f2ea9cf118ee300c00c205365", "941c23449894d149a1411d134e457054"))
PICTURE = object()                  # key for a cover among the tags
START = re.compile(rb"\xff\xd8\xff|\x89PNG|RIFF....WEBP", re.S)      # how pictures begin
TAGS = 20                           # ID3 tags read from one file
LOST = 128 * 1024                   # how far behind the last of them another one is looked for


class _Found(dict):
    """Collects tags. The first value of each kind wins; the front cover beats other pictures."""

    def __init__(self, want_picture):
        super().__init__()
        self.want_picture = want_picture
        self.front = False

    def note(self, key, value):
        value = value.replace("\0", " / ").strip(" /\t\r\n") if value else ""
        if key and value and key not in self:
            self[key] = value[:300]

    def picture(self, raw, kind=3):
        if len(raw) >= 16 and (PICTURE not in self or kind == 3 and not self.front):
            begin = START.search(raw, 0, 320)       # some writers put stray bytes in front of it
            self[PICTURE] = raw[begin.start():] if begin else raw
            self.front = kind == 3


def _text(raw):
    """Decode ID3 text, whose first byte names the encoding."""
    if not raw:
        return ""
    kind, raw = raw[0], raw[1:]
    if kind == 1:
        return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-16-le",
                          "replace").replace("\ufeff", "").rstrip("\0")
    if kind == 2:
        return raw.decode("utf-16-be", "replace").rstrip("\0")
    if kind == 3:
        return raw.decode("utf-8", "replace").rstrip("\0")
    return _old_text(raw)


def _old_text(raw):
    raw = raw.rstrip(b"\0 ")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def _sync(raw):
    return (raw[0] & 127) << 21 | (raw[1] & 127) << 14 | (raw[2] & 127) << 7 | raw[3] & 127


def _genre(value):
    m = re.fullmatch(r"\((\d+)\)|(\d+)", value.strip())
    if m:
        n = int(m[1] or m[2])
        return GENRES[n] if n < len(GENRES) else ""
    return re.sub(r"^\(\d+\)", "", value)


def _id3(f, start, out):
    """Read an ID3v2 tag. Returns the offset after it, or None if there is none here."""
    f.seek(start)
    head = f.read(10)
    if len(head) < 10 or head[:3] != b"ID3":
        return None
    major, flags, size = head[3], head[5], _sync(head[6:])
    if max(head[6:]) > 127:         # written as an ordinary number
        size = int.from_bytes(head[6:], "big")
    if major in (2, 3, 4) and size <= BIG:
        try:
            _frames(f.read(size), major, flags, out)
        except (ValueError, IndexError, struct.error):
            pass                    # damaged, but the next tag may be whole
    return start + 10 + size + (10 if flags & 16 else 0)


def _frame_size(tag, at, major):
    """Some programs write the size the way another version of ID3 wants it."""
    def fits(size):
        after = at + 10 + size
        return after == len(tag) or after < len(tag) and (
            tag[after] == 0 or re.fullmatch(rb"[A-Z0-9]{4}", tag[after:after + 4]) is not None)
    raw = tag[at + 4:at + 8]
    right, other = int.from_bytes(raw, "big"), _sync(raw)
    if major == 4:
        right, other = other, right
    return other if not fits(right) and fits(other) else right


def _frames(tag, major, flags, out):
    if flags & 128 and major < 4:
        tag = tag.replace(b"\xff\x00", b"\xff")
    at = 0
    if flags & 64 and major > 2:
        at = _sync(tag[:4]) if major == 4 else struct.unpack(">I", tag[:4])[0] + 4
    long = 10 if major > 2 else 6
    while at + long <= len(tag) and tag[at]:
        if major == 2:
            name, n, bits = tag[at:at + 3], int.from_bytes(tag[at + 3:at + 6], "big"), 0
        else:
            name, n, bits = tag[at:at + 4], _frame_size(tag, at, major), tag[at + 9]
        body = tag[at + long:at + long + n]
        at += long + n
        if major == 4:
            if bits & 12:           # compressed or encrypted
                continue
            if bits & 1:
                body = body[4:]
            if bits & 2 or flags & 128:
                body = body.replace(b"\xff\x00", b"\xff")
        elif bits & 192:
            continue
        name = name.decode("latin-1")
        if name in ID3:
            value = _text(body)
            out.note(ID3[name], _genre(value) if ID3[name] == "genre" else value)
        elif name in ("APIC", "PIC") and out.want_picture and len(body) > 8:
            try:
                _id3_picture(name, body, out)
            except (ValueError, IndexError):
                pass                # damaged, but the next one may be whole


def _id3_picture(name, body, out):
    i = 4 if name == "PIC" else body.index(b"\0", 1) + 1
    kind, i = body[i], i + 1
    begin = START.search(body, i, i + 2000)     # not every program ends the description before it as it should
    if begin:
        i = begin.start()
    elif body[0] in (1, 2):         # the description ends with two zero bytes, aligned
        while i + 1 < len(body) and body[i:i + 2] != b"\0\0":
            i += 2
        i += 2
    else:
        i = body.index(b"\0", i) + 1
    out.picture(body[i:], kind)


def _lost(f, start, out):
    """Look for a cover in ID3 tags that are not where they belong: a little behind the others, or at the end."""
    f.seek(start)
    for found in itertools.islice(re.finditer(rb"ID3[\2-\4]", f.read(LOST)), TAGS):
        _id3(f, start + found.start(), out)
    size = f.seek(0, 2)
    for back in (10, 138):          # without and with an old tag of 128 bytes behind it
        if size >= back:
            f.seek(size - back)
            foot = f.read(10)
            if foot[:3] == b"3DI":
                _id3(f, max(0, size - back - 10 - _sync(foot[6:])), out)


def _id3v1(f, out):
    f.seek(0, 2)
    if f.tell() < 128:
        return
    f.seek(-128, 2)
    raw = f.read(128)
    if raw[:3] == b"TAG":
        for key, a, b in (("title", 3, 33), ("artist", 33, 63), ("album", 63, 93)):
            out.note(key, _old_text(raw[a:b].split(b"\0")[0]))
        if raw[125] == 0 and raw[126]:
            out.note("track", str(raw[126]))
        if raw[127] < len(GENRES):
            out.note("genre", GENRES[raw[127]])


def _ape(f, out):
    """APEv2 tags sit at the end of .ape, .wv and some .mp3 files."""
    f.seek(0, 2)
    size = f.tell()
    for back in (32, 160):
        if size < back:
            return
        f.seek(size - back)
        foot = f.read(32)
        if foot[:8] == b"APETAGEX":
            break
    else:
        return
    long, count = struct.unpack("<II", foot[12:20])
    if not 32 <= long <= min(BIG, size - back + 32):
        return
    f.seek(size - back + 32 - long)
    raw, at = f.read(long - 32), 0
    for _ in range(min(count, 200)):
        if at + 8 > len(raw):
            return
        n, flags = struct.unpack("<II", raw[at:at + 8])
        stop = raw.index(b"\0", at + 8)
        key, body = raw[at + 8:stop].decode("latin-1").lower(), raw[stop + 1:stop + 1 + n]
        at = stop + 1 + n
        if flags >> 1 & 3 == 0:
            out.note(NAMES.get(key), body.decode("utf-8", "replace"))
        elif key.startswith("cover art") and out.want_picture:
            out.picture(body[body.index(b"\0") + 1:], 3 if "front" in key else 0)


def _flac_picture(raw, out):
    kind, n = struct.unpack(">II", raw[:8])
    at = 8 + n
    at += 4 + struct.unpack(">I", raw[at:at + 4])[0] + 16
    n = struct.unpack(">I", raw[at:at + 4])[0]
    out.picture(raw[at + 4:at + 4 + n], kind)


def _comments(raw, out):
    """Vorbis comments, used by FLAC, Ogg and Opus."""
    at = 4 + struct.unpack("<I", raw[:4])[0]
    count = struct.unpack("<I", raw[at:at + 4])[0]
    at += 4
    for _ in range(min(count, 2000)):
        if at + 4 > len(raw):
            return
        n = struct.unpack("<I", raw[at:at + 4])[0]
        key, _eq, value = raw[at + 4:at + 4 + n].partition(b"=")
        at += 4 + n
        key = key.decode("latin-1").lower()
        if key in ("metadata_block_picture", "coverart"):
            if out.want_picture:
                try:
                    raw_picture = base64.b64decode(value)
                    if key == "coverart":       # the picture alone, from older programs
                        out.picture(raw_picture, 0)
                    else:
                        _flac_picture(raw_picture, out)
                except (ValueError, IndexError, struct.error):
                    pass            # the other comments may still be good
        else:
            out.note(NAMES.get(key), value.decode("utf-8", "replace"))


def _flac(f, start, out):
    f.seek(start + 4)
    for _ in range(200):
        head = f.read(4)
        if len(head) < 4:
            return
        kind, size = head[0] & 127, int.from_bytes(head[1:], "big")
        if kind == 4:
            _comments(f.read(size), out)
        elif kind == 6 and out.want_picture:
            _flac_picture(f.read(size), out)
        else:
            f.seek(size, 1)
        if head[0] & 128:
            return


def _ogg(f, out):
    """The tags are the second packet, which may be spread over many pages."""
    f.seek(0)
    packets, part, total = 0, [], 0
    while total < BIG:
        head = f.read(27)
        if len(head) < 27 or head[:4] != b"OggS":
            return
        lengths = f.read(head[26])
        body, at = f.read(sum(lengths)), 0
        total += len(body) + 27
        for n in lengths:
            part.append(body[at:at + n])
            at += n
            if n < 255:             # the packet is complete
                raw, part = b"".join(part), []
                packets += 1
                if raw[:7] == b"\x03vorbis":
                    return _comments(raw[7:], out)
                if raw[:8] == b"OpusTags":
                    return _comments(raw[8:], out)
                if packets > 1 and raw[:1] and raw[0] & 127 == 4:       # FLAC inside Ogg
                    return _comments(raw[4:], out)
                if packets > 4:
                    return


def _boxes(f, start, end):
    """Yield (name, start, end) for each MP4 box."""
    while start + 8 <= end:
        f.seek(start)
        size, name = struct.unpack(">I4s", f.read(8))
        inside = start + 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            inside += 8
        elif size == 0:
            size = end - start
        if size < inside - start:
            return
        yield name, inside, min(end, start + size)
        start += size


def _mp4(f, out):
    f.seek(0, 2)
    span = (0, f.tell())
    for wanted in (b"moov", b"udta", b"meta", b"ilst"):
        span = next(((a, b) for n, a, b in _boxes(f, *span) if n == wanted), None)
        if not span:
            return
        if wanted == b"meta":
            span = (span[0] + 4, span[1])
    for name, a, b in _boxes(f, *span):
        if b - a > BIG or name == b"covr" and not out.want_picture:
            continue
        for inner, c, d in _boxes(f, a, b):
            if inner != b"data":
                continue
            f.seek(c + 8)
            raw = f.read(d - c - 8)
            if name in MP4:
                out.note(MP4[name], raw.decode("utf-8", "replace"))
            elif name in (b"trkn", b"disk") and len(raw) >= 4:
                out.note("track" if name == b"trkn" else "disc", str(raw[3]) if raw[3] else "")
            elif name == b"gnre" and len(raw) >= 2 and 0 < raw[1] <= len(GENRES):
                out.note("genre", GENRES[raw[1] - 1])
            elif name == b"covr":
                out.picture(raw)
            break


def _riff(f, out, order):
    """WAV and AIFF: a row of chunks, one of which may hold the tags."""
    f.seek(0, 2)
    size, at = f.tell(), 12
    while at + 8 <= size:
        f.seek(at)
        name, n = struct.unpack(order + "4sI", f.read(8))
        if name in (b"id3 ", b"ID3 "):
            _id3(f, at + 8, out)
        elif name == b"LIST" and n < BIG:
            raw, i = f.read(n), 4
            while raw[:4] == b"INFO" and i + 8 <= len(raw):
                key, m = struct.unpack("<4sI", raw[i:i + 8])
                out.note(INFO.get(key), _old_text(raw[i + 8:i + 8 + m].split(b"\0")[0]))
                i += 8 + m + (m & 1)
        at += 8 + n + (n & 1)


def _asf(f, start, end, out, inner=False):
    """WMA: a row of objects, each of which begins with what it is and its size."""
    while start + 24 <= end:
        f.seek(start)
        name, size = f.read(16), int.from_bytes(f.read(8), "little")
        if size < 24:
            return
        if name == ASF_MORE and not inner:
            _asf(f, start + 46, min(end, start + size), out, True)
        elif name in (ASF_NAMES, ASF_LIST, ASF_LIBRARY) and size <= BIG:
            try:
                _asf_values(name, f.read(size - 24), out)
            except (ValueError, IndexError, struct.error):
                pass                # damaged, but the next one may be whole
        start += size


def _asf_values(name, raw, out):
    def words(raw):
        return raw.decode("utf-16-le", "replace").split("\0")[0]
    if name == ASF_NAMES:
        title, artist = struct.unpack("<HH", raw[:4])
        out.note("title", words(raw[10:10 + title]))
        out.note("artist", words(raw[10 + title:10 + title + artist]))
        return
    at = 2
    for _ in range(struct.unpack("<H", raw[:2])[0]):
        if name == ASF_LIST:
            n = struct.unpack("<H", raw[at:at + 2])[0]
            key, at = words(raw[at + 2:at + 2 + n]), at + 2 + n
            kind, size = struct.unpack("<HH", raw[at:at + 4])
            at += 4
        else:
            _language, _stream, n, kind, size = struct.unpack("<HHHHI", raw[at:at + 12])
            key, at = words(raw[at + 12:at + 12 + n]), at + 12 + n
        value, at = raw[at:at + size], at + size
        if key == "WM/Picture" and out.want_picture and len(value) > 9:
            out.picture(value[-struct.unpack("<I", value[1:5])[0]:], value[0])
        elif key in ASF:
            out.note(ASF[key], words(value) if kind == 0 else str(int.from_bytes(value[:4], "little")))


def _parse(path, want_picture):
    out = _Found(want_picture)
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            if head[:4] == b"OggS":
                _ogg(f, out)
            elif head[4:8] == b"ftyp":
                _mp4(f, out)
            elif head[:4] in (b"RIFF", b"RF64"):
                _riff(f, out, "<")
            elif head[:4] == b"FORM":
                _riff(f, out, ">")
            elif head == ASF_FILE[:12]:
                f.seek(16)
                _asf(f, 30, int.from_bytes(f.read(8), "little"), out)
            else:
                # Some editors, such as AIMP, leave the old tag in place and add theirs behind it.
                start = 0
                for _ in range(TAGS):
                    end = _id3(f, start, out)
                    if end is None:
                        break
                    start = end
                f.seek(start)
                if f.read(4) == b"fLaC":
                    _flac(f, start, out)
                else:
                    _ape(f, out)
                    _id3v1(f, out)
                if want_picture and PICTURE not in out:
                    _lost(f, start, out)
    except (OSError, ValueError, IndexError, struct.error, OverflowError, MemoryError):
        pass                        # keep whatever was read before the damage
    return out


def read(path):
    return {k: v for k, v in _parse(path, False).items() if k is not PICTURE}


def picture(path):
    return _parse(path, True).get(PICTURE)
