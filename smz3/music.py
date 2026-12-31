"""MSU-1 music: the packs in the card's smz3/music, unpacking and deleting them, and lending them to a game.
A pack is a folder of name-NUMBER.pcm files. SMZ3's numbers are Zelda's from 1 and Metroid's from 101; older packs have it the
other way round. Those are read as what they mean, their files stay as they are."""
import glob
import os
import re
import shutil
import struct
import tempfile
import zipfile
import zlib

FOLDER = "music"
ZELDA, METROID = range(1, 60), range(101, 141)
CREDITS = 99
CODE = b"\xad\x02\x20\xc9\x53\x2d"      # how the game looks for the sound chip; seeds before 11.3.2 don't
TABLE = 0x3F60                          # in the save RAM: which tracks there are, noted once for a save
_TRACK = re.compile(r"(.+)-(\d{1,3})\.pcm$", re.I)
_PART = re.compile(r"\..*\.part$")
_WORDS = (".txt", ".md", ".nfo", ".json", ".yml", ".yaml", ".html", ".rtf")       # who made it, mostly
_BESIDE = _WORDS + (".msu", ".jpg", ".jpeg", ".png", ".gif", ".url", ".ini", ".xml", ".bat", ".sh")


class PackError(Exception):
    pass


def turned(files, name):
    """whether these numbers are the other way round: Metroid's from 1, as a pack for Super Metroid alone or for SMZ3 as it
    was once has them. Zelda has 34 tracks (59 with the dungeons'), Metroid 30 (40 with more)"""
    low = max([n for n in files if n < CREDITS], default=0)
    high = max([n - 100 for n in files if n > 100], default=0)
    name = name.lower()
    zelda = re.search(r"zelda|link|lttp|z3|hyrule", name)
    metroid = re.search(r"metroid|samus|zebes|(?<![a-z])sm(?![a-z])", name)
    if low and high:
        return high > 40 or 30 < high <= 34 and (low <= 30 or 34 < low <= 40)
    if low:
        return bool(low <= 40 and metroid and not zelda)
    return high > 40 or bool(high and zelda and not metroid)


class Pack:
    def __init__(self, key, name):
        self.key, self.name = key, name     # key: its folder and its files' name, as the settings keep it
        self.files = {}                     # the number in the file's name -> path
        self.other = False                  # whether Metroid's are from 1
        self.bad = 0                        # files that aren't MSU-1 sound

    @property
    def tracks(self):
        """SMZ3's number -> path"""
        if not self.other:
            return self.files
        return {n if n == CREDITS else n + 100 if n < CREDITS else n - 100: p for n, p in self.files.items() if n != 100}

    @property
    def zelda(self):
        return sum(n in ZELDA for n in self.tracks)

    @property
    def metroid(self):
        return sum(n in METROID for n in self.tracks)

    def says(self):
        z, s = self.zelda, self.metroid
        many = lambda n: "%d track%s" % (n, "" if n == 1 else "s")
        out = "Zelda and Metroid: %d and %s" % (z, many(s)) if z and s else "Only Zelda: " + many(z) if z else \
            "Only Metroid: " + many(s) if s else "No tracks SMZ3 plays"
        return out + (", %d damaged" % self.bad if self.bad else "")


def both(zelda, metroid):
    """the tracks for a game: Zelda's from one pack, Metroid's from another (or the same, or None)"""
    out = {}
    for p, mine in ((metroid, METROID), (zelda, ZELDA)):
        if p:
            out.update({n: path for n, path in p.tracks.items() if n in mine or n == CREDITS})
    return out


def label(key):
    """a pack's name: its folder's, or its files' where it has none"""
    folder, _, stem = key.rpartition("/")
    return folder.split("/")[-1] or stem


def sound(path):
    """whether the console can play it"""
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"MSU1" and os.path.getsize(path) > 8
    except OSError:
        return False


def packs(folder, ways=None):
    """ways: key -> whether Metroid's are from 1, where the player said so. -> (the packs by name, the zips: [(name, size,
    whether it is unpacked)])"""
    out, zips = {}, []
    for base, dirs, files in os.walk(folder):
        inside = os.path.relpath(base, folder)
        inside = "" if inside == "." else inside.replace(os.sep, "/")
        here = {d.lower() for d in dirs}
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__MACOSX"))) if inside.count("/") < 2 else []
        for f in sorted(files):
            if f.startswith("."):           # (a Mac's own, beside each file it copies)
                continue
            if not inside and f.lower().endswith((".zip", ".7z", ".rar")):
                zips.append((f, os.path.getsize(os.path.join(base, f)), clean(os.path.splitext(f)[0]).lower() in here))
            m = _TRACK.match(f)
            if not m or not 0 < int(m.group(2)) < 256:
                continue
            key = inside + "/" + m.group(1)
            p = out.setdefault(key, Pack(key, label(key)))
            path = os.path.join(base, f)
            if sound(path):
                p.files[int(m.group(2))] = path
            else:
                p.bad += 1
    for p in out.values():
        p.other = (ways or {}).get(p.key, turned(p.files, p.key))
    names = [p.name for p in out.values()]
    for p in out.values():
        if names.count(p.name) > 1:         # two in one folder, or two folders of one name
            p.name = p.key.strip("/").replace("/", ", ")
    return sorted(out.values(), key=lambda p: p.name.lower()), zips


# ---- putting them on the card and taking them off --------------------------

def clean(name):
    """a name the card can have"""
    return re.sub(r'[\x00-\x1f\\/:*?"<>|]+', " ", name).strip(" .") or "Pack"


def megabytes(n):
    return "%.1f GB" % (n / 1e9) if n >= 1e9 else "%d MB" % max(1, round(n / 1e6))


def tidy(folder):
    """what an unpacking that was cut off left"""
    for d in os.listdir(folder):
        if _PART.match(d) and os.path.isdir(os.path.join(folder, d)):
            shutil.rmtree(os.path.join(folder, d), ignore_errors=True)


def unpack(folder, name, told=lambda part: None, stop=lambda: False):
    """a zip in the folder -> a folder of its name with the music in it, or a PackError; there is never half a pack.
    told(0 to 1): how far it is. -> False when it was stopped"""
    own = clean(os.path.splitext(name)[0])
    there, part = os.path.join(folder, own), os.path.join(folder, ".%s.part" % own)
    if not name.lower().endswith(".zip"):
        raise PackError("Only zips can be unpacked here. Unpack this one on a computer.")
    if os.path.exists(there):
        raise PackError("There is a folder with this name already.")
    try:
        with zipfile.ZipFile(os.path.join(folder, name)) as z:
            jobs = _wanted(z)
            size = sum(i.file_size for i, _, _ in jobs)
            free = shutil.disk_usage(folder).free
            if size + 50e6 > free:
                raise PackError("This pack needs %s, and the card has %s left." % (megabytes(size), megabytes(free)))
            shutil.rmtree(part, ignore_errors=True)
            done = 0
            for info, inside, f in jobs:
                os.makedirs(os.path.join(part, inside), exist_ok=True)
                with z.open(info) as src, open(os.path.join(part, inside, f), "wb") as out:
                    while True:
                        if stop():
                            return False
                        d = src.read(1 << 20)
                        if not d:
                            break
                        out.write(d)
                        done += len(d)
                        told(done / max(1, size))
                    out.flush()
                    os.fsync(out.fileno())
        if stop():
            return False
        os.rename(part, there)
        return True
    except (zipfile.BadZipFile, zlib.error, EOFError, struct.error):
        raise PackError("This zip is damaged. Copy it to the card again.")
    except (NotImplementedError, RuntimeError, ImportError):        # (packed another way, or with a password)
        raise PackError("This zip can't be opened here. Unpack it on a computer.")
    finally:
        shutil.rmtree(part, ignore_errors=True)


def _wanted(z):
    """-> [(what is in the zip, the folder it goes to, its name there)]: the music, and the words with it"""
    files = []
    for i in z.infolist():
        *way, f = i.filename.replace("\\", "/").split("/")
        if f and not f.startswith(".") and "__MACOSX" not in way:
            files.append((i, [w for w in way if w not in ("", ".", "..")], f))
    homes = []
    for _, way, f in files:
        if _TRACK.match(f) and way not in homes:
            homes.append(way)
    if not homes:
        if any(f.lower().endswith((".zip", ".7z", ".rar")) for _, _, f in files):
            raise PackError("There are more zips in this one. Unpack it on a computer and copy those to the card.")
        raise PackError("There is no MSU-1 music in this zip.")
    same = 0                                    # what all of them lie in
    while len(homes) > 1 and all(len(h) > same and h[same] == homes[0][same] for h in homes):
        same += 1
    out, seen = [], set()
    for i, way, f in files:
        low = f.lower()
        if not (_TRACK.match(f) and way in homes or low.endswith(".msu") and way in homes or
                low.endswith(_WORDS) and i.file_size < 1 << 20):
            continue
        inside = clean(" - ".join(way[same:])) if len(homes) > 1 and way in homes and way[same:] else ""
        f = clean(f)
        if (inside.lower(), f.lower()) not in seen:
            seen.add((inside.lower(), f.lower()))
            out.append((i, inside, f))
    if len(out) > 3000:
        raise PackError("There are too many files in this zip.")
    return out


def _own(folder, pack):
    """the files that are this pack's, and the folder they are in"""
    inside, _, stem = pack.key.rpartition("/")
    base, stem = os.path.join(folder, *inside.split("/")), stem.lower()
    out = []
    for f in os.listdir(base):
        m = _TRACK.match(f)
        if m and m.group(1).lower() == stem or f.lower() == stem + ".msu":
            out.append(os.path.join(base, f))
    return out, base


def size(folder, pack):
    return sum(os.path.getsize(p) for p in _own(folder, pack)[0])


def delete(folder, pack):
    """the pack's files, and its folder when only what belongs to packs is left in it"""
    files, base = _own(folder, pack)
    for p in files:
        os.unlink(p)
    while os.path.realpath(base) != os.path.realpath(folder):
        left = os.listdir(base)
        if any(os.path.isdir(os.path.join(base, f)) or not f.startswith(".") and not f.lower().endswith(_BESIDE) for f in left) \
                or any(f.lower().endswith(".msu") for f in left):
            return
        for f in left:
            os.unlink(os.path.join(base, f))
        os.rmdir(base)
        base = os.path.dirname(base)


# ---- lending them to a game ------------------------------------------------

def table(tracks):
    """the game's own note of the tracks there are: a bit each, Zelda's 1-64, then Metroid's from 101"""
    out = bytearray(32)
    for n in tracks:
        if 1 <= n <= 64:
            out[n - 1 >> 3] |= 1 << (n - 1 & 7)
        elif 101 <= n <= 142:
            out[16 + (n - 101 >> 3)] |= 1 << (n - 101 & 7)
    return bytes(out)


def spot():
    return os.path.join(tempfile.gettempdir(), "smz3ds-music")


def clear():
    for d in glob.glob(glob.escape(spot()) + "*"):
        shutil.rmtree(d, ignore_errors=True)        # (links go, what they lead to stays)


def knows(rom):
    """whether this seed can play packs"""
    with open(rom, "rb") as f:
        return CODE in f.read()


def lend(rom, tracks):
    """-> the ROM to start: a copy in memory with the tracks beside it under its name. The emulator goes by names,
    and so do the saves: this way neither the card's pack nor the saves are touched. It takes what follows the last dot off
    a name twice, though, and SMZ3-V11.3.2-1-Me.sfc has more of them: the tracks are there under both names."""
    clear()
    try:
        os.makedirs(spot())
        folder = spot()
    except FileExistsError:                         # (what was there didn't go)
        folder = tempfile.mkdtemp(prefix=os.path.basename(spot()) + "-")
    stem = os.path.join(folder, os.path.splitext(os.path.basename(rom))[0])
    shutil.copyfile(rom, stem + ".sfc")
    for name in {stem, os.path.splitext(stem)[0]}:
        with open(name + ".msu", "wb"):
            pass
        for n, path in tracks.items():
            os.symlink(os.path.abspath(path), "%s-%d.pcm" % (name, n))
    return stem + ".sfc"


class Tuner:
    """Keeps the game's note of the tracks right. The game makes it once for a save, so after another pack was chosen, or
    a state from before was loaded, it would be silent where a track is gone and leave out what is new."""
    def __init__(self, tracks):
        self.want, self.seen = table(tracks), None

    def look(self, emu):
        now = emu.read_sram(TABLE, 32)
        if now != self.want and now == self.seen:       # (twice the same: the game isn't at it just now)
            emu.write_sram(TABLE, self.want)
            now = None
        self.seen = now


# ---- states from before the music ------------------------------------------
# The emulator won't load a state made without the sound chip once a pack gives the game one: its block is missing at the
# end. An idle one is put there; the state as it was is kept beside, in "before music".

CHIP = {14: b"MSU:000099:" + bytes.fromhex(        # by the emulator's version of its states
    "0000000a00000000000000000000000000000000000000ffffffff0000000000010000000000000000000000000000000000000000000000000000"
    "00000000000000000000000000000000000000b6db6d620000000000000000000000000000000001")}


def _unzip(d):
    """RetroArch's own packing of a file, or the file as it is"""
    if d[:6] != b"#RZIPv":
        return d
    if d[6:8] != b"\x01#":
        raise ValueError("packed another way")
    size, at, out = struct.unpack_from("<Q", d, 12)[0], 20, []
    while at + 4 <= len(d):
        n = struct.unpack_from("<I", d, at)[0]
        out.append(zlib.decompress(d[at + 4:at + 4 + n]))
        at += 4 + n
    out = b"".join(out)
    if len(out) != size:
        raise ValueError("cut short")
    return out


def _blocks(core):
    """the names of the emulator's blocks, and where they end"""
    if core[:9] != b"#!s9xsnp:" or core[13:14] != b"\n":
        raise ValueError("another emulator's")
    at, out = 14, []
    while at < len(core):
        head = core[at:at + 11]
        if len(head) < 11 or head[3:4] != b":":
            if not core[at:].strip(b"\0"):
                break
            raise ValueError("blocks")
        n = struct.unpack(">I", head[6:10])[0] if head[4:5] == b"-" else int(head[4:10])
        out.append(head[:3])
        at += 11 + n
    if at > len(core):
        raise ValueError("cut short")
    return out, at


def with_chip(d):
    """a state file -> the same with the sound chip's block, or None when it has one"""
    d = _unzip(d)
    if d[:8] != b"RASTATE\x01":
        raise ValueError("another kind of state")
    at, out, core = 8, [d[:8]], False
    while at + 8 <= len(d):
        name, n = d[at:at + 4], struct.unpack_from("<I", d, at + 4)[0]
        body = d[at + 8:at + 8 + n]
        if len(body) != n:
            raise ValueError("cut short")
        if name == b"MEM ":
            names, end = _blocks(body)
            if b"MSU" in names:
                return None
            body, core = body[:end] + CHIP[int(body[9:13])], True
        out.append(name + struct.pack("<I", len(body)) + body + bytes(-len(body) % 8))
        at += 8 + (n + 7 & ~7)
        if name == b"END ":
            break
    if not core:
        raise ValueError("no game in it")
    return b"".join(out)


def ready_states(folder, stem):
    """gives this game's states the chip's block where they lack it -> how many couldn't get it"""
    base, bad = os.path.join(folder, "states"), 0
    keep = os.path.join(base, "before music")
    for end in [".state"] + [".state%d" % n for n in range(1, 10)] + [".state.auto"]:
        path = os.path.join(base, stem + end)
        try:
            with open(path, "rb") as f:
                d = f.read()
        except OSError:
            continue
        try:
            new = with_chip(d)
        except (ValueError, KeyError, struct.error, zlib.error) as e:
            print("music:", stem + end, e)
            bad += 1
            continue
        if new is None:
            continue
        when = os.path.getmtime(path)
        os.makedirs(keep, exist_ok=True)
        shutil.copy2(path, os.path.join(keep, stem + end))
        with open(path + ".new", "wb") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        os.utime(path + ".new", (when, when))
        os.replace(path + ".new", path)
    return bad
