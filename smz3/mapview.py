"""The live map of the Map tab: the two worlds, Super Metroid's areas, the dungeons and caves, what is still
to be found in them, and the player. Atlas has the pictures (mapmaker.py makes them), MapView what is shown."""
import collections
import functools
import math
import os
import queue
import struct
import subprocess
import sys
import threading
import time

from . import bird, ending, foes, folk, game, hands, icons, keyring, logic, mapmaker, menus, names, players, prizes, rest, route, ui, where, zebes
from .mapmaker import MARKS, PLACES
from .ui import BG, BLACK, DIM, GOLD, INK, PANEL, RAISED

DARK = "#05080D"                                # behind the Metroid maps; the Zelda ones lie on the screen's own
AREAS = ("Crateria", "Brinstar", "Norfair", "Wrecked Ship", "Maridia", "Tourian")
BOUNDS = ((5, 0, 58, 22), (4, 0, 58, 22), (1, 1, 38, 19), (9, 9, 23, 21), (8, 0, 44, 22), (11, 9, 22, 22))
SHOWS = (("Unopened", "All chests", "No chests", "Reachable", "Opened"),
         ("Not found", "All items", "No items", "Reachable", "Obtained"))
CAN, OPEN = 3, 4                                # of these: what the player can get now; what they have
NOW, SOON = "#3DF0FF", "#FF9A3D"                # its colours: now, and once a boss is beaten
STONE = "#A79F93", ("#4C4741", "#2F2B27")       # a door's edge and inside while that filter is on, in the Dark World
# whose an item is, by the player's number
OTHERS = ("#FF8FC8", "#7FD8FF", "#FFC04D", "#9BE86A", "#C9A2FF", "#FF8A6B", "#5FE0C0", "#F2F27A")
DUNGEONS = ("Hyrule Castle", "Castle Tower", "Eastern Palace", "Desert Palace", "Tower of Hera", "Palace of Darkness",
            "Swamp Palace", "Skull Woods", "Thieves' Town", "Ice Palace", "Misery Mire", "Turtle Rock",
            "Ganon's Tower")
CODES = {n: d for d, n, _ in keyring.LIGHT + keyring.DARKER if d != "CT"}       # those with a map to find
OWN = ("bigkeys", "bigkey", "Big Key"), ("maps", "map", "Map"), ("compasses", "compass", "Compass")
# the clouds around the two worlds; nothing else there has these colours
CLOUDS = {bytes.fromhex(c + "ff") for c in ("efefff", "dee7f7", "d6deef", "ced6e7", "bdcede",
                                            "e7d6d6", "decec6", "d6c6bd", "cebdb5", "c6b5a5")}
# where one game leads into the other: (in A Link to the Past, world, x, y), (in Super Metroid, area, x, y). From the
# table in the combined ROM; samus.link/information names the same four
WARPS = ((("Fortune Teller at Lake Hylia", 0, 166, 205), ("Crateria Map Room", 0, 23, 8)),
         (("Back of Old Man Cave", 0, 137, 41), ("Norfair Map Room", 2, 9, 5)),
         (("Dark World Ice Rod Cave, right", 1, 234, 197), ("Maridia Missile Refill", 4, 38, 9)),
         (("Misery Mire, right shed", 1, 28, 205), ("Golden Torizo Energy Refill", 2, 21, 16)))
WARP_ROOMS = 0x9994, 0xB0B4, 0xD845, 0xB305     # where those are in Super Metroid
BEFORE = 0x92FD, 0xA7DE, 0xD913, 0xB6C1         # the rooms before them: their doors are the warps
# so nobody ever gets to these squares: area, from x on, y, how many, and whether the warp is at their right
BEYOND = (0, 20, 8, 4, True), (2, 9, 5, 1, False), (4, 38, 9, 1, True), (2, 21, 16, 1, True)
HOUSES = {"Blind's Hideout", "Sick Kid", "Kakariko Tavern", "Potion Shop", "Sahasrahla's Hut", "Chest Game",
          "C-Shaped House", "Brewery", "Library", "Link's House", "Chicken House", "Mire Shed", "Floodgate Chest"}
JUMPS = {"z": 8, "in": 14, "s": 2.5}            # further than this at once: a door or a warp, not a walk
CLOSE = 2, 5                # how many pixels one of a zoomed world's is: at first, and as close as it goes
WHOLE = 2200000             # pixels of a zoomed map up to which all of it is drawn at once: then it slides without a stop
RIM = 16                    # around a place indoors: half a button on a door, and a little
EDGE = 40                   # around it, for the marks there
MORE = 128                  # pixels of a zoomed map that are drawn beyond each side, for it to slide
KEEP = 24 << 20             # bytes of pictures kept in memory


def ids_of(area):
    return [i for q in PLACES["s"] if q[0] == area for i in q[4]]


# who waits in the dungeons: place -> (floor, one of foes.HEADS, where; or what they leave there: one of game.LOCATIONS)
LAIRS = {"Eastern Palace": ((1, "armos", 364),), "Desert Palace": ((2, "lanmo", 370),), "Tower of Hera": ((5, "moldorm", 376),),
         "Castle Tower": ((5, "aga1", (143.5, 107.5)),), "Palace of Darkness": ((0, "helma", 390),),
         "Swamp Palace": ((1, "arrghus", 400),), "Skull Woods": ((0, "mothula", 408),), "Thieves' Town": ((1, "blind", 416),),
         "Ice Palace": ((0, "khold", 424),), "Misery Mire": ((1, "vitty", 432),), "Turtle Rock": ((0, "trinexx", 444),),
         "Ganon's Tower": ((0, "armos", (175.5, 173.5)), (4, "lanmo", (143.5, 175.5)), (6, "moldorm", (208, 157)),
                           (7, "aga1", (143.5, 107.5)))}
_BEATEN = {"Castle Tower": "agahnim", "Ganon's Tower": "ganon2"}


def ids_in(place):
    return [i for f in where.floors(place) for q in f["i"] for i in q[3]]


class Atlas:
    """The map maker, and the pictures it made"""
    def __init__(self, app):
        self.app = app
        self.folder = mapmaker.folder(app.store.folder)
        self.proc = None
        self.ready = self.world = self.menus = self.ending = self.opened = False
        self.gates = None                   # where each opened door lies in their picture
        self.foes = False               # the files of foes.py's pictures are there
        self.kin = collections.OrderedDict()        # those that are loaded: file -> its pictures' names, None until then
        self.letters = {}               # each game's own: mapmaker.spread()'s, for the fanfare
        self.error = ""
        self.asked, self.bad = set(), set()
        self.loading = set()
        self.kept = collections.OrderedDict()       # name -> its size in memory
        self.areas, self.drawn = {}, None           # Metroid's, for area(); what its picture shows
        self.jobs = queue.Queue()
        self.started = 0

    def start(self):
        roms = self.app.store.roms
        if self.proc or self.started >= 3 or "z3" not in roms or "sm" not in roms:
            return
        self.started += 1
        args = [str(x or "") for k in ("z3", "sm") for x in (list(roms[k]) + [""])[:2]]
        root = os.path.dirname(ui.HERE)
        try:
            self.proc = subprocess.Popen(
                [sys.executable, "-m", "smz3.mapmaker", self.folder] + args, cwd=root, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE)
        except OSError as e:
            self.error = str(e)
            return
        threading.Thread(target=self._listen, args=(self.proc,), daemon=True).start()
        if self.started == 1:
            threading.Thread(target=self._load, daemon=True).start()

    def _listen(self, proc):
        for line in iter(proc.stdout.readline, b""):
            word = line.split()
            if word[:1] == [b"world"]:
                self.ready, self.error = True, ""
                if not self.world:
                    self.jobs.put(None)
            elif word[:1] == [b"menus"] and not self.menus:
                self.jobs.put("menus")
            elif word[:1] == [b"ending"] and not self.ending:
                self.jobs.put("ending")
            elif word[:1] == [b"gates"] and not self.gates:
                self.jobs.put("gates")
            elif word[:1] == [b"opened"] and not self.opened:
                self.jobs.put("opened")
            elif word[:1] == [b"foes"]:
                self.foes = True
            elif word[:1] == [b"failed"] and len(word) > 1:
                self.bad.add(int(word[1], 16))
            self.app.changed()
        proc.wait()
        proc.stdout.close()
        try:
            proc.stdin.close()
        except OSError:
            pass
        self.app.post(lambda: self._ended(proc))

    def _ended(self, proc):
        if self.proc is proc:           # (not stopped by us: a file it couldn't read or write, say)
            self.proc = None
            self.asked.clear()
            self.start()
            if not self.proc:
                self.error = "The maps can't be drawn"

    def stop(self):
        proc, self.proc = self.proc, None
        self.jobs.put(0)
        if proc:
            proc.terminate()

    def want(self, room):
        """this one next"""
        if self.proc and room not in self.asked and room not in self.bad:
            self.asked.add(room)
            try:
                self.proc.stdin.write(b"%x\n" % room)
                self.proc.stdin.flush()
            except (OSError, ValueError):
                pass

    def room(self, room, size, cave=None):
        """The name of a room's picture, or None while it isn't there. cave: only these tiles of it"""
        name = "m%x.%d" % (room, size) + (".%d.%d" % min(cave) if cave else "")
        if name in self.kept:
            self.kept.move_to_end(name)
            return name
        if name not in self.loading:
            path = mapmaker.room_file(self.folder, room, size == mapmaker.SIZES[0])
            if os.path.exists(path):
                self.loading.add(name)
                self.jobs.put((name, path, size, cave))
            else:
                self.start()
                self.want(room)
        return None

    def _load(self):
        while True:
            job = self.jobs.get()
            if job == 0:
                return
            try:
                if job is None:
                    d = mapmaker.unpack(self._read(os.path.join(self.folder, mapmaker.WORLD)))
                    for n in ("z0", "z1"):
                        d[n] = d[n][:2] + (cloudless(d[n][2]),)
                    for n in range(6):
                        px = d["s%d" % n][2]
                        self.areas[n] = px, seen(px), striped(px, n)
                    self.app.post(lambda d=d: self._world(d))
                    continue
                if job == "menus":
                    d = mapmaker.unpack(self._read(os.path.join(self.folder, mapmaker.MENUS)))
                    d["off"] = menus.gray(d["s"])
                    self.app.post(lambda d=d: self._menus(d))
                    continue
                if job == "ending":
                    d = mapmaker.unpack(self._read(os.path.join(self.folder, ending.FILE)))
                    self.app.post(lambda d=d: self._ending(d))
                    continue
                if job == "gates":
                    d = mapmaker.unpack(self._read(os.path.join(self.folder, mapmaker.GATES)))
                    self.app.post(lambda d=d: self._gates(d))
                    continue
                if job == "opened":
                    d = mapmaker.unpack(self._read(os.path.join(self.folder, mapmaker.OPENED)))
                    self.app.post(lambda d=d: self._opened(d))
                    continue
                if job[0] == "foe":
                    d = mapmaker.unpack(self._read(os.path.join(self.folder, foes.FILE + job[1])))
                    self.app.post(lambda n=job[1], d=d: self._foe(n, d))
                    continue
                name, path, size, cave = job
                w, h, px = mapmaker.unpack(self._read(path))[str(size)]
                if cave:
                    px = only(px, size, cave)
                self.app.post(lambda n=name, w=w, h=h, px=px: self._have(n, w, h, px))
            except Exception:           # a file cut short: made again the next time
                self.app.post(lambda j=job: self._broken(j))

    def foe(self, file):
        """whether the pictures of one of foes.FILES are there; asks for them"""
        if self.kin.get(file):
            self.kin.move_to_end(file)
            return True
        if self.foes and file not in self.kin:
            self.kin[file] = None
            self.jobs.put(("foe", file))
        return False

    def _foe(self, file, d):
        for n, p in d.items():
            self.app.backend.image(n, *p)
        self.kin[file] = tuple(d)
        self.app.dirty = self.app.dirty or file == "heads"
        self.kin.move_to_end(file)
        for old in [f for f in self.kin if f in foes.NAMES][:-2]:       # (one, and the one before)
            for n in self.kin.pop(old) or ():
                self.app.backend.drop(n)

    def _broken(self, job):
        if job and job[0] == "foe":     # (it stays without)
            return
        try:
            path = job[1] if isinstance(job, tuple) else os.path.join(
                self.folder, {"menus": mapmaker.MENUS, "ending": ending.FILE, "opened": mapmaker.OPENED,
                              "gates": mapmaker.GATES}.get(job, mapmaker.WORLD))
            os.unlink(path)
        except OSError:
            pass
        if isinstance(job, tuple):
            self.asked.clear()
            self.loading.discard(job[0])
        elif self.proc:
            self.proc.terminate()       # (it only makes these as it starts)

    @staticmethod
    def _read(path):
        with open(path, "rb") as f:
            return f.read()

    def _world(self, d):
        for n, p in d.items():
            self.app.backend.image("map." + n, *p, bottom=True)
            if n.startswith("text."):
                self.letters[n[5:]] = mapmaker.spread(n[5:], p)
        self.world, self.drawn = True, None

    def area(self, n, walked, yellow, red):
        """an area's picture with the squares they have been in and those that would hold them, as one: scaled each by
        itself, they came to lie a pixel off. walked: where.runs(); yellow: squares; red: boxes. -> its name"""
        if n not in self.areas:
            return "map.s%d" % n
        what = n, tuple(walked), tuple(yellow), tuple(red)
        if self.drawn != what:
            px, pink, stripes = self.areas[n]
            out = bytearray(px)
            for boxes, of, low in ((((x, y, k, 1) for x, y, k in walked), pink, 0),
                                   (((x, y, 1, 1) for x, y in yellow), stripes, len(px)), (red, stripes, 0)):
                for x, y, w, h in boxes:
                    for at in range((y * 4096 + x * 8) * 4, ((y + h) * 4096 + x * 8) * 4, 2048):
                        out[at:at + w * 32] = of[low + at:low + at + w * 32]
            self.app.backend.image("map.area", 512, 256, bytes(out), bottom=True)
            self.drawn = what
        return "map.area"

    def _menus(self, d):
        for n in ("z", "s", "bits"):
            self.app.backend.image("menu." + n, *d[n], bottom=True)
        self.app.backend.image("menu.off", *d["off"], bottom=True)
        self.menus = True

    def _ending(self, d):
        for n in ("room", "dark", "triforce"):
            self.app.backend.image("end." + n, *d[n], bottom=True)
        self.ending = True

    def _gates(self, d):
        for n in mapmaker.SIZES:
            self.app.backend.image("map.gates.%d" % n, *d[str(n)], bottom=True)
        self.gates = mapmaker.gates()[0]
        self.app.dirty = True

    def _opened(self, d):
        for n in mapmaker.SIZES:
            self.app.backend.image("map.open.%d" % n, *d[str(n)], bottom=True)
        self.opened = self.app.dirty = True

    def _have(self, name, w, h, px):
        self.app.backend.image(name, w, h, px, bottom=True)
        self.loading.discard(name)
        self.kept[name] = len(px)
        while sum(self.kept.values()) > KEEP:
            self.app.backend.drop(self.kept.popitem(last=False)[0])


@functools.lru_cache(512)
def _spot(room, x, y):
    return where.find({"room": room, "x": x, "y": y})


def cloudless(px):
    """a world's picture with the clouds clear"""
    return b"".join(bytes(4) if px[i:i + 4] in CLOUDS else px[i:i + 4] for i in range(0, len(px), 4))


def seen(px):
    """an area's picture as the squares they have been in are coloured: pink, as in the game. The lines stay as they are"""
    # (no such bytes but a pixel's own: how clear one is, is 0 or 255)
    return px.replace(bytes((58, 38, 84, 255)), bytes((200, 48, 124, 255)))


def striped(px, area):
    """the rooms of an area that can hold one, in stripes of red, and in yellow beneath them, 256 lower, all that can
    hold who runs out of Power Bombs; the rest is clear"""
    out, fill = bytearray(len(px) * 2), bytes((58, 38, 84, 255))
    red = [q[1:] for q, *_ in zebes.TRAPS.values() if q[0] == area]
    yellow = [(x, y, n, 1) for r, q in route.ROOMS.items() if q["a"] == area for x, y, n in route.cells(r)]
    for boxes, low, colors in ((red, 0, (b"\xf0\x30\x20\xff", b"\x70\x10\x14\xff")),
                               (yellow, len(px), (b"\xf0\xc4\x20\xff", b"\x6c\x50\x10\xff"))):
        for x, y, w, h in boxes:
            for j in range(y * 8, (y + h) * 8):
                for i in range(x * 8, (x + w) * 8):
                    at = (j * 512 + i) * 4
                    p = px[at:at + 4]
                    out[low + at:low + at + 4] = colors[(i + j) // 3 % 2] if p == fill else p
    return bytes(out)


def only(px, size, tiles):
    """a room's picture with everything but these tiles clear"""
    n, out = size // 64, bytearray(len(px))
    for y in range(64):
        x = 0
        while x < 64:
            if (x, y) not in tiles:
                x += 1
                continue
            a = x
            while x < 64 and (x, y) in tiles:
                x += 1
            for j in range(y * n, y * n + n):
                k = j * size * 4
                out[k + a * n * 4:k + x * n * 4] = px[k + a * n * 4:k + x * n * 4]
    return bytes(out)


def _points(area, cells, at):
    """a way through these squares of an area's map, on the screen: the points of each"""
    return [[tuple(map(round, at(*q[:2]))) + q[2:] for q in all_] for all_ in route.course(area, cells)]


def _runs(points):
    """a line through these as straight pieces along the map's rows and columns, and down its slopes (route.course())"""
    out = []
    for p, q in zip(points, points[1:]):
        (x0, y0), (x1, y1) = p[:2], q[:2]
        slants = p[2:] and q[2:] and x0 != x1 and y0 != y1
        for a, b in (((x0, y0), (x1, y1)),) if slants else (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1))):
            if slants:
                out.append((a, b))
                continue
            if a == b:
                continue
            if out and out[-1][1] == a and (out[-1][0][0] == b[0] or out[-1][0][1] == b[1]) and \
                    (b[0] - a[0]) * (a[0] - out[-1][0][0]) + (b[1] - a[1]) * (a[1] - out[-1][0][1]) > 0:
                out[-1] = out[-1][0], b
            else:
                out.append((a, b))
    return out


def station(s):
    """what the way to one of zebes.STATIONS leads to, in the place of a treasure's ids: ((room, point),)"""
    if not _rooms:
        _rooms.update({(q["a"], q["x"], q["y"]): ((r, "0"),) for r, q in route.ROOMS.items() if q["w"] * q["h"] == 1})
    return ((route.SHIP, "iship"),) if s[0] == "ship" else _rooms[s[1:4]]


def _box(op):
    """what one of a Canvas's ops covers: (left, top, right, bottom), or None"""
    if op[0] in "rg":
        x, y, w, h = op[1:5]
    elif op[0] == "i":
        x, y, w, h = op[6:10]
    elif op[0] == "t":
        x, y, w, h = op[1], op[2], ui.width(op[3], op[4], op[5]), op[4] * 1.4
    else:
        return None
    return x, y, x + w, y + h


def _stroke(c, a, b, grow, color):
    """one of those pieces"""
    (x0, y0), (x1, y1) = sorted((a, b))
    if y0 == y1 or x0 == x1:
        c.rect(x0 - grow, min(y0, y1) - grow, x1 - x0 + grow * 2, abs(y1 - y0) + grow * 2, color, grow)
        return
    for x, y in (a, b):
        c.rect(x - grow, y - grow, grow * 2, grow * 2, color, grow)
    for x in range(x0, x1, 2):                      # (upright slices: there are no slanted ones)
        y = round(y0 + (y1 - y0) * (x + 1 - x0) / (x1 - x0))
        c.rect(x, y - grow, min(3, x1 - x), grow * 2, color)


def _dots(points, far=13):
    """places evenly along such a line"""
    out, left = [], 0
    for (x0, y0), (x1, y1) in _runs(points):
        long = math.hypot(x1 - x0, y1 - y0)
        while left <= long:
            out.append((round(x0 + (x1 - x0) * left / long), round(y0 + (y1 - y0) * left / long)))
            left += far
        left -= long
    return out


HOLES = range(0x76, 0x82)              # of the ways in from outside, by their numbers: one falls into these
DUSKS = 12                              # shades over the map as they go in somewhere or out
NIGHT, STEPS = "#000001", 3             # the dark around the circle, and how high its steps are
ROOM_LIT = 2.5          # seconds a room that was tapped is outlined, and named on the status line
LIT = "#6BFF5A"         # the line around it: neither the way's gold nor any color of the map
# seconds: until the old map is gone, as long as the game's circle takes; for the new one's pictures at most; until it is
# all there; and what no way through a door takes
DUSK, WAITS, DAWN, LOST = .3, .6, .3, 4
_rooms = {}
LANDED = "landed"                       # what is chosen after stairs were tapped: the spot they lead to
_entries = {}
WAYS = {"up": "stairs_up", "down": "stairs_down", "hole": "pit", "warp": "warptile", "out": "door", "door": "door"}

def entries():
    """a mark on a world that leads in somewhere -> the door it stands on: (its number in where.ENTRANCES, where.find()'s
    answer for the room behind it, (world, x, y))"""
    if not _entries:
        for z in PLACES["z"]:
            if z[5]:
                n = min((n for n, w in enumerate(where.ENTRANCES) if w[0] == z[0]), default=None,
                        key=lambda n: abs(where.ENTRANCES[n][1] - 1 - z[1]) + abs(where.ENTRANCES[n][2] - 1 - z[2]))
                if n is not None:
                    w = where.ENTRANCES[n]
                    _entries[z[3]] = n, where.find({"room": w[3], "x": w[4], "y": w[5]}), tuple(w[:3])
    return _entries


def night(c, x, top, w, h, mx, my, r):
    """the dark in that box, but for a circle"""
    first, last = max(top, math.floor(my - r)), min(top + h, math.ceil(my + r))         # the rows it touches
    c.rect(x, top, w, first - top, NIGHT)
    c.rect(x, last, w, top + h - last, NIGHT)
    for y in range(first, last, STEPS):
        high, half = min(STEPS, last - y), math.sqrt(max(0, r * r - (y + STEPS / 2 - my) ** 2))
        a, b = max(x, round(mx - half)), min(x + w, round(mx + half))
        c.rect(x, y, a - x, high, NIGHT)
        c.rect(b, y, x + w - b, high, NIGHT)


class MapView:
    def __init__(self, app, room):
        self.app, self.room = app, room
        # until the player is seen: the game they were in last, and Super Metroid in a new one, which starts there
        self.view, self.world, self.area = room.g.get("side", "z" if room.g.get("played") else "s"), 0, 0
        self.inside, self.floor = None, 0           # a place of where.floors, and which of them
        self.follow = True
        self.cam = None                             # what is in the middle, once dragged there
        self.loads = 0                              # states loaded, when last looked at
        self.stood_in = None                        # the number of the room that was in, indoors
        self.stood = None                           # me(), when last looked at
        self.was = None                             # the map the player was on
        self.near = False                           # the zoom in a place, all of it at first; that of the other maps is the setting's
        self.middle, self.per = (0, 0), (1, 1)
        try:
            self.close = min(CLOSE[1], max(CLOSE[0], float(app.settings["map_close"])))
        except (TypeError, ValueError):
            self.close = CLOSE[0]
        self.begun, self.starting = None, False     # room.starts, when last looked at; the map is around that
        self.held = False                           # it is drawn around the player
        self.done = set()
        self.items = lambda: None                   # what lies where, while the eye is open: id -> (item, whose)
        self.box_x, self.box_w = 12, 616              # the box the maps are in
        self.choosing = False                       # what the map shows is being chosen
        self.picking, self.group = False, 0         # the list of places is open, and which of them
        self.treasure = lambda ids, name: ""        # what is there, if the player wants to know
        self.chosen = None                          # the mark last tapped: its ids, or a warp's name
        self.marked = []
        self.dusk = None                            # they go in or out: since when the old map darkens
        self.unseen = rest.Rest()                    # that it is too dark to see, as it comes and goes
        self.lit = False                            # a light went on where they are
        self.was_dark = None                        # where they could not see when it last looked
        self.dawn = None                            # and the new one clears: since when, and when that was first drawn
        self.came = None                            # when they were seen on the next map
        self.round = True                           # in a circle, as the game has it at doors; or in a shade, as at stairs
        self.around = None                          # where they are on the panel
        self.layer = None                           # the canvas with the shade for it
        self.box_y, self.box_h = 224, 264
        self.entered = None                         # the place they went into, and by which door: (world, x, y)
        self.landed = None                          # where stairs led that were tapped: place, floor, x, y
        self.ways = None, []                        # which floor, and its where.ways
        self.target = None                          # a place chosen there: (world, x, y, name)
        self.going = None                           # the treasure the way is shown to: its ids
        self.way = None, [], None                   # what that was worked out for; its route.Legs, what is missing
        self.paths = None, None, None, None         # the state and doors, the route.Route for them; from where, the way
        self.legs_done = 0
        self.last = None                            # the game they are in, whether Super Metroid, and the last room there
        self.led = None                             # _led() as the page has it
        self.limits = 0, 0                          # how far the map goes, once it was drawn
        self.shown_of = None                        # a treasure the spoiler log led to: its ids, whose world
        self.told = None                            # what that was, for spot's words: (name, ids, sm)
        self.trail = collections.deque(maxlen=16)   # where the player was seen: [time, me()]
        self.late, self.now, self.gap = 0.1, 0, 0.08        # how long ago the picture is of; now; the time between two
        self.at = None                              # where they are drawn
        self.drawn = None                           # what the zoomed map was drawn around: (which, x, y)
        self.grown = None                           # while it is brought closer: Canvas.grown
        self.off = 0, 0                             # how far it has slid since, on the panel
        self.square = None                          # a place on the panel -> the square of Super Metroid's map there
        self.room_lit = None, 0                     # the room tapped last, and until when it is outlined
        self.strolls = None, []                     # what is kept of an area walked, and that in rows

    # -- the player ------------------------------------------------------

    def me(self):
        """-> which map the player is on, and where on it: (("z", world) | ("in", place, floor) | ("s", area),
        x, y), or None"""
        p = self.room.where
        if not p:
            return None
        if p["g"] == "s":
            return ("s", p["a"]), p["x"], p["y"]
        if "room" in p:
            if where.between(p) and self.stood and self.stood_in == p["room"]:
                return self.stood               # (in a door: not in the next cave yet)
            place, floor, x, y = where.find(p)
            return ("in", place, floor), x, y
        return ("z", p["w"]), p["x"], p["y"]

    def glide(self):
        """me() a moment ago, in between the places where the game was asked: that is a smooth walk however unevenly
        the answers come. The moment is a little longer than the time from one to the next"""
        if self.dusk is not None:
            return self.at                          # (they stay at the door they went through)
        me, now, trail = self.me(), self.app.now, self.trail
        if not me:
            trail.clear()
            self.at = None
            return None
        last = trail[-1] if trail else None
        seen = self.room.where_at or now
        if last and me != last[1]:
            (key, x0, y0), (new, x, y) = last[1], me
            if key != new or max(abs(x - x0), abs(y - y0)) > JUMPS[key[0]]:
                trail.clear()                       # there at once
            elif seen - last[0] > 0.25:
                last[0] = seen - self.gap           # (they stood there, or the map didn't show)
            seen = max(seen, last[0] + 0.001)
        if not trail or me != trail[-1][1]:
            trail.append([seen, me])
        elif seen > last[0]:
            if len(trail) > 1 and trail[-2][1] == me:
                last[0] = seen
            else:
                trail.append([seen, me])
        if last and 0 < seen - last[0] < 0.25:
            self.gap = max(seen - last[0], self.gap * 0.98)
        step = min(0.1, now - self.now) * 0.2       # (a change of it is a change of pace: a slight one)
        self.late += max(-step, min(step, min(0.2, self.gap + 0.03) - self.late))
        self.now, then = now, now - self.late
        while len(trail) > 1 and trail[1][0] <= then:
            trail.popleft()
        t0, (key, x, y) = trail[0]
        if len(trail) > 1 and then > t0:
            t1, (_, x1, y1) = trail[1]
            k = (then - t0) / (t1 - t0)
            x, y = x + (x1 - x) * k, y + (y1 - y) * k
        self.at = key, x, y
        return self.at

    @property
    def dark(self):
        """the place they are in, while they can't see there: in a race the map doesn't help them"""
        p = self.room.where
        return where.find(p)[0] if self.room.race and p and p.get("dark") else None

    def outdoors(self):
        """where to stand on the world's map while indoors: the way in, or the place itself"""
        p = self.room.where
        if not p or p["g"] == "s":
            return None
        p = self.room.outdoors or p
        if "w" in p:
            return p["w"], p["x"], p["y"]
        name = where.find(p)[0]
        return next(((w, x, y) for w, x, y, _, _, n in PLACES["z"] if n == name), None)

    def track(self):
        """back to the player, and on with them"""
        self.follow, self.cam, self.picking, self.chosen = True, None, False, None
        self._go()

    def _go(self):
        if self.starting:
            self.view, self.inside, self.target, self.dusk, self.dawn = "z", None, None, None, None
            self.world, self.cam = self.begun[0], list(self.begun[1:])
            return
        me = self.me()
        if not me:
            return
        kind, self.target = me[0][0], None
        self.view = "s" if kind == "s" else "z"
        self.inside = None
        if kind == "s":
            self.area = me[0][1]
        elif kind == "z":
            self.world = me[0][1]
        else:
            self.inside, self.floor = me[0][1:]

    def look(self):
        """the player of the panel looks elsewhere"""
        self.follow, self.cam, self.target, self.dusk, self.dawn = False, None, None, None, None
        if self.app.note_text == "Following you":
            self.app.note_text = ""

    def update(self):
        """-> whether the map now shows something else"""
        me, was = self.me(), (self.view, self.world, self.area, self.inside, self.floor, self.was_dark)
        self.was_dark = self.dark
        if self.going and (all(i in self.done for i in self.going) or self._at(self.going)):
            self.going, self.app.dirty = None, True     # (they have it, or are there)
        if self._through():
            self.going, self.app.dirty = None, True     # (it was the warp the way led to)
        starts = self.room.starts if self.app.game_up else None
        if starts != self.begun:            # where they are about to begin: the map is there before them
            self.begun, self.starting, self.app.dirty = starts, bool(starts), True
            if self.follow or starts:
                self.track()
        here, emu = me and me[0][:2], self.room.emu
        loaded = emu is not None and emu.loads != self.loads
        if loaded:                          # they are somewhere else, maybe on the same map
            self.loads = emu.loads
            self.trail.clear()
            self.track()
        shuts = self.room.shuts
        if shuts and not loaded and self.dusk is None and self.view == "z" and self._shown() and \
                time.monotonic() - shuts[0] < LOST and self._leaves(shuts[1]):
            self._goes(shuts[0], shuts[1] is None)  # (the game says so before they are anywhere else)
        p = self.room.where
        moves = p and p.get("moves") and not loaded
        gap = p and "room" in p and not loaded and where.between(p)
        if moves and gap and self.dusk is None and self.view == "z" and self.follow and self._shown() and \
                self.stood and self.stood_in == p["room"]:
            self._goes(time.monotonic(), False)     # (one shade, however many doors there are in a row)
        if self.dusk is not None and not loaded and (shuts or moves or gap) and time.monotonic() - self.dusk < LOST:
            return False
        door = here and self.was and here != self.was and "s" not in (here[0], self.was[0]) and "in" in (here[0], self.was[0])
        stairs = here == self.was and self.follow and self.stood and me[0][0] == "in" and me[0] != self.stood[0] if here else False
        if (door or stairs) and not loaded:
            if self._passes(me, door and "z" in (here[0], self.was[0])):
                return False
            self.dusk, self.dawn = None, self.dusk and [time.monotonic(), None]
        elif self.dusk is not None and (here or loaded):
            self.dusk, self.dawn = None, None if loaded else [time.monotonic(), None]       # (back at once)
            self.app.dirty = True
        if here and here != self.was:       # somewhere new: the map goes there too
            self.dawn = self.dawn if door else None
            if not self.was or self.was[0] != "in":
                self.near = False                   # (all of a place at first, and on from one to the next as it was)
            if here[0] == "in" and self.was and self.was[0] == "z" and self.outdoors():
                self.entered = here[1], self.outdoors()
            self.was, self.follow, self.cam, self.chosen = here, True, None, None
        if self.follow:
            self._go()
        if was[5] and not self.dark and was[3] == self.inside and self.dusk is None and not loaded and self._shown():
            self.dawn, self.round, self.lit = [time.monotonic(), None], True, True     # the map opens around them
        old, self.stood = self.stood, me
        self.stood_in = p.get("room") if p else None
        on = False
        if self.going and me != old:                # (the line itself moves by itself: _line())
            told, self.led = self.led, self._led()
            on = told != self.led
        return on or was != (self.view, self.world, self.area, self.inside, self.floor, self.dark) or \
            (old and old[0]) != (me and me[0]) or loaded

    # -- what is tapped ----------------------------------------------------

    def open(self, place, by=None):
        """by: the mark on a world it is opened by; then where its door leads shows first, though the treasure may lie in
        another room"""
        me, way = self.me(), entries().get(by)
        floor = PLACES["start"].get(place, 0)
        if way and not (me and me[0][:2] == ("in", place)):
            place, floor = way[1][:2]
            self.entered = place, way[2]
        self.look()
        self.chosen = None
        self.view, self.inside, self.picking, self.near = "z", place, False, False
        self.floor = me[0][2] if me and me[0][:2] == ("in", place) else floor

    def game(self, view):
        if view == self.view == "z":
            self.inside = None
        self.view, self.picking, self.chosen, self.choosing = view, False, None, False
        self.look()

    def pick_area(self, i):
        self.area, self.chosen, self.picking = i, None, False
        self.look()

    def leave(self):
        o, me, place = self.outdoors(), self.me(), self.inside
        self.inside, self.picking, self.chosen = None, False, None
        self.look()
        ways = entries()
        those = [z for z in PLACES["z"] if z[5] and (z[5] == place or z[3] in ways and ways[z[3]][1][0] == place)]
        door = self.entered[1] if self.entered and self.entered[0] == place else None
        z = next((z for z in those if z[3] in ways and ways[z[3]][2] == door), those[0] if those else None)
        if z and not (me and me[0][:2] == ("in", place)):
            self.show(z)
            self.app.note(z[3])            # (where it is that was looked into)
        elif o:
            self.world = o[0]

    # -- the list of places ------------------------------------------------

    def turn_places(self):
        self.picking, self.choosing = not self.picking, False
        if self.picking:
            self.pick_group(self.group_here())
        self.app.dirty = True

    def group_here(self):
        """the list the player is in: a dungeon's, or their world's; where the game doesn't tell, what the map shows"""
        me, out = self.me(), self.outdoors()
        if (me[0][1] if me and me[0][0] == "in" else None if out else self.inside) in DUNGEONS:
            return 2
        return out[0] if out else self.world if self.zoom or self.inside is not None else self.group

    def show(self, z):
        """a place on the world's map"""
        self.look()
        self.view, self.inside, self.picking, self.chosen = "z", None, False, None
        self.world, self.target = z[0], tuple(z[:4])
        self.cam = [z[1], z[2]]

    def whole(self):
        """the world's map: of the one they are in, or are in a place of"""
        self.look()
        self.inside, self.picking, o = None, False, self.outdoors()
        if o and o[0] != self.world:
            self.world, self.cam, self.chosen = o[0], None, None

    @staticmethod
    def places(group):
        """what to choose from: the dungeons, or what else a world has -> [(name, ids, place's row or None)]"""
        if group == 2:
            return [(n, ids_in(n), None) for n in DUNGEONS]
        out = [(z[3], z[4], z) for z in PLACES["z"] if z[0] == group and z[5] not in DUNGEONS]
        return sorted(out, key=lambda p: p[0])

    def _places(self, c, top, h):
        c.frame(12, top, 616, h)
        down = c.pressed == "world"             # back to the map, not one of the lists beside it: an arrow and an outline
        ink = BLACK if down else INK
        c.plate(20, top + 7, 126, 34, INK if down else c.th.back_low, INK if down else c.th.lit)
        c.glyph("left_s", 24, top + 7, 24, 34, ink)
        c.mid(50, top + 7, 34, "World map", 15, ink, 1, "l", 92)
        c.hit("world", 20, top + 7, 126, 34, self.whole)
        c.ring("world", 20, top + 7, 126, 34)
        c.rect(154, top + 11, 2, 26, c.th.line)
        for i, n in enumerate(("Light World", "Dark World", "Dungeons")):
            k, x = "group:%d" % i, 164 + i * 154
            c.chip(k, x, top + 7, 148, 34, n, i == self.group, 15)
            c.hit(k, x, top + 7, 148, 34, lambda i=i: self.pick_group(i))
        all_, me = self.places(self.group), self.me()
        here = me[0][1] if me and me[0][0] == "in" else None
        show = self.show_now == CAN and self.room.reach

        def draw(i, x, y, w):
            for n, (name, ids, z) in enumerate(all_[i * 3:i * 3 + 3]):
                wide = w / 3
                k, bx = "place:" + name, x + n * wide
                left, can = sum(1 for q in ids if q not in self.done), self.can(ids) if show else 0
                down = c.pressed == k
                at = name == here
                c.plate(bx, y, wide - 5, 38, INK if down else c.th.raised if left else c.th.panel,
                        INK if down else GOLD if at else None)
                ink = BLACK if down else INK if left else DIM
                t = "Done" if not left else "%d reachable" % can if show else "%d left" % left
                bold, room = int(bool(left)), wide - 32 - ui.width(t, 12)
                size = next((n for n in (14, 13) if ui.width(name, n, bold) <= room), 12)
                lines = [name] if size > 12 else ui.wrap(name, 12, bold, room)[:2]      # (a long one in two lines)
                for n, line in enumerate(lines):
                    c.mid(bx + 10, y + 4 + n * 15 if lines[1:] else y, 15 if lines[1:] else 38, line, size, ink, bold, "l", room)
                c.mid(bx + wide - 14, y, 38, t, 12, ink if down else NOW if can else DIM if show or not left else GOLD, 0, "r")
                c.hit(k, bx, y, wide - 5, 38, lambda n=name, z=z: self.choose(n, z))
                c.ring(k, bx, y, wide - 5, 38)
        self.app.screen.list(c, "places", top + 47, h - 55, (len(all_) + 2) // 3, 42, draw, 20, 604)

    def _areas(self, c, top, h):
        """Super Metroid's areas, and what is left in each"""
        c.frame(12, top, 616, h)
        me, show = self.me(), self.show_now == CAN and self.room.reach
        for i, name in enumerate(AREAS):
            k, x, y = "area:%d" % i, 24 + i % 2 * 299, top + 12 + i // 2 * 81
            n, left, can = len(ids_of(i)), self.left_of(i), self.can(ids_of(i)) if show else 0
            down, here = c.pressed == k, me and me[0] == ("s", i)
            c.plate(x, y, 293, 75, INK if down else c.th.raised if left else c.th.panel,
                    INK if down else GOLD if here else c.th.lit if i == self.area else None)
            ink = BLACK if down else INK if left else DIM
            c.mid(x + 16, y + 9, 28, name, 18, ink, 1)
            c.mid(x + 16, y + 38, 24, "%d reachable" % can if show and left else "%d left" % left if left else
                  "All found" if n else "No items here", 15,
                  ink if down else NOW if can else DIM if show or not left else GOLD)
            if n:
                c.mid(x + 277, y + 38, 24, "%d of %d found" % (n - left, n), 14, ink if down else DIM, 0, "r")
            if here:
                c.mid(x + 277, y + 9, 28, "You are here", 14, ink if down else GOLD, 1, "r")
            c.hit(k, x, y, 293, 75, lambda i=i: self.pick_area(i))
            c.ring(k, x, y, 293, 75)

    def pick_group(self, i):
        self.group = i
        self.app.scroll["places"] = 0

    def choose(self, name, z):
        """a place to go into opens, another shows on its world's map"""
        if z and not z[5]:
            self.show(z)
            self.app.note(z[3])
        else:
            self.open(z[5] if z else name, z[3] if z else name)

    # -- the way to a treasure ---------------------------------------------

    def wanted(self):
        """the ids of the treasure the Route button is for now: the one tapped, else the one the way is shown to; in a
        race there is none"""
        if self.room.race:
            return None
        ids = self.place(self.chosen) or self.chosen
        if self.shown_of and self.shown_of == (ids, self.shown_of[1]) and self.shown_of[1] != (self.room.world or 0):
            return self.going                       # (it lies in someone else's world)
        if isinstance(ids, tuple) and self.room.player and route.home(ids[0]) and \
                any(i not in self.done for i in ids) and not self._at(ids):
            return ids
        return self.going

    def place(self, chosen):
        """what the way to a warp leads to, chosen by its name at either end: as ids, like a station's; or None"""
        n = self._warp(chosen)
        return None if n is None else ((WARP_ROOMS[n], "0"),)

    def _warp(self, chosen):
        return next((n for n, w in enumerate(WARPS) if chosen in (w[0][0], w[1][0])), None)

    def _through(self):
        """whether they just went through the warp the way leads to, from either side"""
        p, last = self.room.where, self.last
        if not p:
            return False
        sm = p["g"] == "s"
        self.last = sm, p.get("id") if sm else last and last[1]
        ids, emu = self.going, self.room.emu
        if emu is not None and emu.loads != self.loads:     # (a state was loaded: nobody walked)
            return False
        return bool(ids and last and last[0] != sm and isinstance(ids[0], tuple) and ids[0][0] in WARP_ROOMS and
                    self.last[1] == BEFORE[WARP_ROOMS.index(ids[0][0])])

    def _at(self, ids):
        """whether they are at that station or warp"""
        p, (room, point) = self.room.where, ids[0] if isinstance(ids[0], tuple) else (None, "")
        if not room or not p or p["g"] != "s" or p.get("id") != room:
            return False
        return point != "iship" or (round(p["x"]), round(p["y"])) == (27, 5)

    def turn_route(self):
        ids = self.wanted()
        self.going, self.way, self.legs_done = None if ids == self.going else ids, (None, [], None), 0
        self.app.note_text, self.app.dirty = "", True

    def trip(self):
        """-> (the route.Legs still ahead, what is missing where they stop)"""
        p, state, flags = self.room.where, self.room.player, self.room.g.get("flags", "")
        if not p or not state or self.room.resting:
            return self.way[1:]                     # (as it was: between two rooms, say)
        room, here = (p["id"], (round(p["x"]), round(p["y"]))) if p["g"] == "s" else (0, None)     # (its square)
        falls, point, part = False, None, None
        if room in route.ROOMS:
            at = p["x"] - route.ROOMS[room]["x"], p["y"] - route.ROOMS[room]["y"]
            falls, point = route.falls_short(room, *at), route.above(room, *at)
            part = route.part_at(room, *at)
        for_ = room, here, falls, point, part, state.key, flags, self.going
        if for_ == self.way[0]:
            return self.way[1:]
        if self.paths[0] != (state.key, flags):
            self.paths = (state.key, flags), route.Route(state, bytes.fromhex(flags)), None, None
        key, r, start, way = self.paths
        square, starts = None, {route.ZELDA: 0}
        if room:
            if room not in route.ROOMS:
                return self.way[1:]
            square = here[0] - route.ROOMS[room]["x"], here[1] - route.ROOMS[room]["y"]
            starts = r.start(room, square, falls, point)
        if start != (self.going, starts):           # (anew from each square: another way may be better from there)
            to = next((i for i in self.going if i not in self.done), self.going[0])
            start, way = (self.going, starts), r.plan(starts, route.home(to))
            self.paths = key, r, start, way
        legs, lack = route.legs(r, way, room, square, part) if way else ([], None)
        before = self.way[1]
        if len(legs) == len(before) - 1:
            self.legs_done += 1
        elif len(legs) != len(before):
            self.legs_done = 0
        self.way = for_, legs, lack
        return legs, lack

    def _led(self):
        """what the page has of the way: the words for it, and where on the maps it ends"""
        words = self.directions()
        return words, [(leg.area, leg.cells[-1:], leg.to) for leg in self.way[1]]

    def directions(self):
        """the way's next step, for the status line"""
        legs, lack = self.trip()
        if not legs:
            return "No way there on foot from here"
        needs = "Needs " + (lack or "") if lack != "" else "No way through there yet"
        leg = legs[0]
        if leg.stop is not None:
            return needs
        if len(legs) == 1:
            first = self.paths[1].first if self.paths[1] else ""
            return ("Beat %s first, then: " % first if first else "") + self.named(self.going)
        if not leg.to:
            step = "warp %d to Zelda's worlds" % (WARP_ROOMS.index(leg.room) + 1)
        elif leg.area is None:
            step = "warp %d to %s" % (WARP_ROOMS.index(leg.to) + 1, AREAS[legs[1].area])
        else:
            lift = self._lift(leg, legs[1])
            step = ("%s to %s" % ("down" if leg.area < legs[1].area else "up", lift[3]) if lift else
                    "on to " + AREAS[legs[1].area])
        n = self.legs_done
        if lack is None and self.paths[1].first:
            step += "\nBeat %s first" % self.paths[1].first
        return "%d of %d: %s" % (n + 1, n + len(legs), step) + ("\n%s later on" % needs if lack is not None else "")

    def named(self, ids):
        if isinstance(ids[0], tuple):
            if ids[0][0] in WARP_ROOMS:
                n = WARP_ROOMS.index(ids[0][0])
                return "Warp %d: %s" % (n + 1, WARPS[n][1][0])
            boss = next((name for name, door in zebes.LAIRS.items() if door == ids[0]), None)
            if boss:
                return boss.title()
            name = next((s[4] for s in zebes.STATIONS if station(s) == ids), "")
            return {"Save": "Save station"}.get(name.split(",")[0], name.split(",")[0].split(":")[0])
        return next((q[3] for q in PLACES["s"] if tuple(q[4]) == tuple(ids)), "")

    def _lift(self, leg, to):
        """the far end of the elevator between two Legs, if that is how one gets on"""
        ends = [(abs(e[i][1] - leg.cells[-1][0]) + abs(e[i][2] - leg.cells[-1][1]), e[1 - i])
                for e in zebes.LIFTS for i in (0, 1)
                if leg.cells and (e[i][0], e[1 - i][0]) == (leg.area, to.area)]
        return min(ends)[1] if ends and min(ends)[0] < 5 else None

    def _line(self, at, above):
        """-> draws the way, for Canvas.on_top(): so the map beneath stays as it is while they walk, and only slides.
        above: the ops of what lies on the map over the line, once they are there"""
        made = [None, ()]

        def draw(o):
            legs = self.trip()[0]
            if made[0] is not legs:
                c = ui.Canvas()
                self._way(c, at)
                boxes = [(min(p[0] for p in run) - 6, min(p[1] for p in run) - 6, max(p[0] for p in run) + 6,
                          max(p[1] for p in run) + 6) for leg in legs if leg.area == self.area
                         for run in _runs(sum(_points(leg.area, leg.cells, at), []))]
                for op in above:                    # (with all that lies on what is drawn again)
                    box = _box(op)
                    if box and any(box[0] < x1 and x0 < box[2] and box[1] < y1 and y0 < box[3] for x0, y0, x1, y1 in boxes):
                        c.ops.append(op)
                        if box not in boxes:
                            boxes.append(box)
                self._way_stops(c, at)
                made[:] = legs, c.ops
            o.ops += made[1]
        return draw

    def _way(self, c, at):
        """the way over this area's map: a line as far as one gets, dots from there on"""
        for leg in self.trip()[0]:
            if leg.area != self.area or not leg.cells:
                continue
            points = _points(leg.area, leg.cells, at)
            cut = len(points) - 1 if leg.stop is None else leg.stop
            free, rest = sum(points[:cut + 1], []), points[cut][-1:] + sum(points[cut + 1:], [])
            if not leg.free:
                free, rest = [], sum(points, [])
            if leg.at and leg.free:                 # (solid right up to it)
                there = tuple(map(round, at(*leg.at)))
                free, rest = free + [there], [there] + rest[1:]
            for grow, color in ((6, BLACK), (4, GOLD)):
                for x, y in _dots(rest):
                    c.rect(x - grow, y - grow, grow * 2, grow * 2, color, grow)
            for grow, color in ((4, BLACK), (2, GOLD)):
                for a, b in _runs(free):
                    _stroke(c, a, b, grow, color)

    def _way_stops(self, c, at):
        """where one gets no further"""
        for leg in self.trip()[0]:
            if leg.area == self.area and leg.cells and leg.stop is not None:
                x, y = map(round, at(*(leg.at or route.middle(leg.area, *leg.cells[leg.mark]))))
                c.rect(x - 8, y - 8, 16, 16, BLACK, 8)
                c.rect(x - 6, y - 6, 12, 12, "#F03020", 6)
                c.rect(x - 4, y - 1, 8, 3, INK)

    def _way_ends(self, c, at):
        """where the way leaves this area's map or ends"""
        first = True
        for leg in self.trip()[0]:
            if leg.area != self.area or not leg.cells:
                continue
            if first and (leg.to is not None or self.chosen != self.going):
                x, y = at(*route.middle(leg.area, *leg.cells[-1]))
                if self._seen(c, x, y, 18):
                    self._corners(c, x, y, 13, led=True)
            first = False

    def _corners(self, c, x, y, r, high=None, led=False):
        """four that close in and out about a place; r: how far aside, and up and down where high doesn't say; led: the way
        leads there, in the line's gold, else it is what was tapped last"""
        x, y = round(x), round(y)

        def draw(c):
            more = 1.5 + 1.5 * math.sin(self.app.now * 7)
            far, up = round(r + more), round((high or r) + more)
            for grow, color in ((1, BLACK), (0, GOLD if led else INK)):
                for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                    for w, hh in ((10, 3), (3, 10)):
                        a = x + sx * far - (w if sx > 0 else 0)
                        b = y + sy * up - (hh if sy > 0 else 0)
                        c.rect(a - grow, b - grow, w + grow * 2, hh + grow * 2, color)
            self.app.animate(0.05)
        c.on_top(draw)

    def locate(self, i, world):
        """zooms in on a treasure, by its location's id, and marks it; world: whose it is -> whether it is on a map"""
        for q in PLACES["s"]:
            if i in q[4]:
                self.game("s")
                self.pick_area(q[0])
                at, ids = q[1:3], q[4]
                break
        else:
            at = next(((place, n, q) for place, fl in PLACES["places"].items() for n, f in enumerate(fl)
                       for q in f["i"] if i in q[3]), None)
            if at:
                place, n, q = at
                self.open(place)
                self.floor, at, ids = n, q[:2], q[3]
            else:
                z = next((z for z in PLACES["z"] if i in z[4]), None)
                if not z:
                    return False
                self.show(z)
                self.target, at, ids = None, z[1:3], z[4]
        self.set_zoom(True)
        self.cam, self.chosen, self.told = list(at), tuple(ids), None
        self.shown_of = self.chosen, world
        return True

    def pick_floor(self, n):
        self.floor = n
        self.look()

    def spot(self, name, ids, place, sm):
        if place:
            self.open(place, name)
        one = len(ids) == 1 or not place
        self.target, self.chosen = None, tuple(ids) if one else None
        self.app.dirty = True
        self.told, self.shown_of = (name, ids, sm) if one else None, None
        if not self.say() and not place:
            self.app.note(self.count(name, ids, sm))

    def let_go(self):
        """a tap beside everything: nothing is chosen any more; a room of Super Metroid's tells its name"""
        at, room = self.app.tapped, None
        if self.view == "s" and not self.picking and self.square and at:
            room = route.room_at(self.area, *self.square(*at))
        self.room_lit = room, time.monotonic() + ROOM_LIT
        if room:
            self.tell(names.ROOMS[room], ROOM_LIT)
        elif self.chosen is not None:
            self.chosen = self.target = self.told = self.shown_of = None
            self.app.note_text, self.app.dirty = "", True

    def tell(self, text, seconds=4):
        """what a mark that is no treasure is; the treasure tapped before it is let go"""
        self.chosen = self.target = self.told = self.shown_of = None
        self.app.note(text, seconds)

    def secret(self):
        """what the treasure tapped last is, where the player wants to know, or nothing"""
        name, ids, _ = self.told or ("", (), 0)
        tell = self.told_of(ids) if ids and self.chosen == tuple(ids) else ()
        return self.treasure(tell, name if len(tell) == len(ids) else game.LOCATIONS[tell[0]][0]) if tell else ""

    def words(self):
        """what is chosen, for the status line as long as it is"""
        n = self._warp(self.chosen)
        if n is not None:
            return "Warp %d: %s" % (n + 1, self.chosen)
        if self.chosen and isinstance(self.chosen[0], tuple):
            return self.named(self.chosen)
        if self.told and self.chosen == tuple(self.told[1]):
            return self.secret() or self.count(*self.told)
        if self.shown_of and self.shown_of == (self.chosen, self.room.world or 0):      # (a hint or the log led there)
            return self.named(self.chosen) or game.LOCATIONS[self.chosen[0]][0]
        return ""

    def stop_at(self, name, ids):
        """a station was tapped"""
        self.tell(name)
        self.chosen = ids

    def say(self):
        """tells what the treasure tapped last is, where the player wants to know -> whether it did"""
        what = self.secret()
        if what:
            self.app.note(what, 5)
        return bool(what)

    def turned(self):
        """the eye opened or shut: what the status line tells of the treasure tapped last changes with it"""
        if not self.told or self.chosen != tuple(self.told[1]):
            if not isinstance(self.chosen, str):
                self.app.note_text = ""
        elif not self.say():
            self.app.note(self.count(*self.told))

    def count(self, name, ids, sm):
        left, n = len([i for i in ids if i not in self.done]), len(ids)
        if left and self.show_now == CAN and self.room.reach:
            can = self.can(ids)
            if can:
                return name + (": %d of the %d left reachable now" % (can, left) if left > 1 else ": reachable now")
            soon = any(i in self.room.reach[1] for i in ids)
            return name + (": reachable once you beat a boss" if soon else ": not reachable yet")
        return name + (": %d of %d %s" % (n - left, n, "found" if sm else "opened") if n > 1 else
                       ": " + ("not " if left else "") + ("found" if sm else "opened"))

    def warp(self, n, side):
        """from this end of a warp to the other"""
        name, page, x, y = WARPS[n][1 - side]
        self.look()
        self.picking, self.inside, self.chosen, self.cam = False, None, name, [x, y]
        if side:
            self.view, self.world = "z", page
        else:
            self.view, self.area = "s", page
        self.app.note("Warp %d: %s\nIts other end: %s" % (n + 1, name, WARPS[n][side][0]), 5)

    def turn_world(self):
        """the same place in the other world"""
        cam = list(self.middle)
        self.look()
        self.world, self.cam, self.chosen = 1 - self.world, cam, None

    def into(self, world, at):
        """zooms in on a world, where it was tapped. at: a place on it -> on the panel"""
        cam, (x0, y0), (x1, y1) = [128, 128], at(0, 0), at(1, 1)
        if self.app.tapped:
            x, y = self.app.tapped
            cam = [min(256, max(0, (x - x0) / (x1 - x0))), min(256, max(0, (y - y0) / (y1 - y0)))]
        self.look()
        self.world, self.cam, self.chosen = world, cam, None
        self.set_zoom(True)

    def _drag(self):
        start = self.middle

        def move(dx, dy):
            if not self.zoom:
                return
            if self.follow:
                self.look()
                self.app.dirty = True
            w, h = self.limits
            self.cam = [min(w, max(0, start[0] - dx / self.per[0])), min(h, max(0, start[1] - dy / self.per[1]))]
        return move

    def _pinch(self, x, y, far):
        """two fingers on a world: what lies between them stays there, unless the map follows the player"""
        if self.view != "z" or self.inside is not None or not self.zoom:
            return lambda *_: None
        a, b, was = self.box_x + self.box_w / 2, self.box_y, self.close
        spot = self.middle[0] + (x - a) / self.per[0], self.middle[1] + (y - b) / self.per[1]

        def move(x, y, now):
            self.set_close(was * now / far, True)
            if self.held and self.follow:
                return
            if self.follow:
                self.look()
                self.app.dirty = True
            self.cam = [min(m, max(0, s - d / self.close)) for m, s, d in zip(self.limits, spot, (x - a, y - b))]
        return move

    def looked_at(self):
        """the map that shows, while it is another than the one the player is on -> as names.here() has it, or None"""
        me = self.me()
        if self.follow or self.picking or not self.app.atlas.world:
            return None
        if self.view == "s":
            return None if me and me[0] == ("s", self.area) else (AREAS[self.area], "Zebes")
        if self.inside is not None:
            label = where.floors(self.inside)[self.floor]["l"]
            return None if me and me[0] == ("in", self.inside, self.floor) else (names.title(self.inside), label)
        if not self.zoom or me and me[0] == ("z", self.world):
            return None                             # (both worlds show, and the player on one of them)
        return ("Light World", "Dark World")[self.world], "Hyrule"

    def set_close(self, k, going=False):
        """going: with more to come. Then the map only grows as it is, and is drawn anew once it stays"""
        self.close = min(CLOSE[1], max(CLOSE[0], k))
        if going and self.app.canvas.tops:
            self.app.over_due = 0
        else:
            self.app.dirty = True

    def keep_close(self):
        k = round(self.close, 2)
        if self.app.settings["map_close"] != k:
            self.app.set("map_close", k)

    @property
    def zoom(self):
        if self.starting and self.follow and self.view == "z" and self.inside is None:
            return True
        return self.near if self.view == "z" and self.inside is not None else self.app.settings["map_zoom"]

    def set_zoom(self, on):
        self.starting = False
        if self.view != "z" or self.inside is None:
            self.app.set("map_zoom", on)
        else:
            self.near = on
            self.app.dirty = True

    # -- drawing -----------------------------------------------------------

    def left(self, world=None):
        return sum(1 for z in PLACES["z"] if world in (None, z[0]) for i in z[4] if i not in self.done)

    def left_of(self, area):
        return sum(1 for i in ids_of(area) if i not in self.done)

    def left_in(self, place):
        return sum(1 for i in ids_in(place) if i not in self.done)

    def draw(self, c, top, h, wide=False, later=False):
        """wide: from edge to edge; later: controls() is called for what one can touch on it"""
        self.bar, self.later = None, later
        self.box_x, self.box_w = (0, ui.W) if wide else (12, 616)
        if self.picking:
            return (self._places if self.view == "z" else self._areas)(c, top, h)
        a = self.app.atlas
        if not a.world:
            a.start()
            if self.view == "s":
                c.rect(self.box_x, top, self.box_w, h, DARK)
            c.text(320, top + h / 2 - 12, a.error or "Drawing the maps from your games", 17, DIM, 0, "c")
            return
        self.box_y, self.box_h, self.around = top + h / 2, h, None
        c.pan(self.box_x, top, self.box_w, h, self._drag, self._pinch)
        self.off, self.grown = (0, 0), None
        if self.view == "s":
            self._metroid(c, top, h)
        elif self.inside is not None:
            self._indoors(c, top, h)
            if not later:
                self.controls(c, top)
        else:
            self._worlds(c, top, h)
        if self.view == "z" or self.dawn:
            self.layer = c
            c.clip(self.box_x, top, self.box_w, h)
            c.on_top(lambda c: self._clears(c, top, h))
            c.unclip()
        dark = self.view == "z" and self.inside is not None and self.dark == self.inside
        self.unseen.turn(("Too dark to see", c.th.tint, "The map comes back with a light", False) if dark else None,
                        dark or self.lit)
        self.lit = False
        if self.unseen.shows(self.app.now):
            c.on_top(lambda c: self.unseen.draw(c, self.app.now, None, self.box_x + self.box_w / 2, round(top + h / 2) - 22) and
                     self.app.animate(rush=True))

    def controls(self, c, top):
        """the towers over a place's map"""
        if self.view == "z" and self.inside is not None and not self.picking and self.app.atlas.world:
            if self.bar:
                self.bar(c)
            self._owns(c, top)

    def _passes(self, me, door):
        """they went through a door, or took the stairs: the old map goes first, in a circle that closes around them as in
        the game, or, from room to room, in a shade; it stays gone until the next one has its pictures -> whether it is still to stay"""
        now = time.monotonic()
        if self.dusk is None:
            if not self._shown():
                return False
            self._goes(now, door)
        self.came = self.came or now
        return now - self.dusk < DUSK or now - self.came < DUSK + WAITS and not self._ready(me[0])

    def _leaves(self, room):
        """whether another map comes, with the room they are on the way to"""
        if room is None or not self.stood or self.stood[0][0] != "in":
            return room is None
        place, floor = where.leads(room)
        return self.stood[0][1:] != (place, floor) if floor is not None else self.stood[0][1] not in place

    def _shown(self):
        return self.app.canvas is self.layer and self.app.shows(self)

    def _goes(self, since, door):
        self.dusk, self.came, self.dawn, self.round, self.app.over_due = since, None, None, door, time.monotonic()

    def _ready(self, key):
        """whether all is there to draw that map with, as it shows at first; it is asked for"""
        if key[0] != "in":
            return True
        f = where.floors(key[1])[key[2]]
        size, cave = self._fit(key[1], f, len(where.floors(key[1])) > 1, self.box_h, False)[4:]
        atlas = self.app.atlas
        return all([atlas.room(r[2], size, cave) or r[2] in atlas.bad or atlas.error for r in f["r"]])

    def hushed(self):
        """whether the page is to wait: the map darkens or clears"""
        if self.app.canvas is not self.layer:
            return False
        now = time.monotonic()
        if self.dusk is not None:
            return now - self.dusk < LOST + 1
        return bool(self.dawn and self.dawn[1] is not None and now - self.dawn[1] < DAWN)

    def _clears(self, c, top, h):
        """as they go through a door: the old map goes, the new one comes"""
        now = self.app.now
        if self.dusk is not None:
            k = 1 - max(0, now - self.dusk) / DUSK
        elif not self.dawn:
            return
        else:
            if self.dawn[1] is None:
                self.dawn[1] = now
            k = (now - self.dawn[1]) / DAWN
            if k >= 1 or now - self.dawn[0] > 1.5:  # (another page showed meanwhile)
                self.dawn = None
                return
        k = min(1, max(0, k))                       # how much of the map there is
        self.app.animate(rush=True)
        x, w = self.box_x, self.box_w
        if not self.round:
            i = math.ceil((1 - k) * DUSKS) - 1
            for b in range(top, top + math.ceil(h), 120) if i >= 0 else ():  # (each in its own size: SDL has its quick way)
                for a in range(x, x + w, 160):
                    c.image("dusk", (0, 120 * i, 160, 120), a, b, 160, 120)
            return
        mx, my = self.around or (x + w / 2, top + h / 2)
        mx, my = min(x + w, max(x, mx)), min(top + h, max(top, my))
        r = k * math.hypot(max(mx - x, x + w - mx), max(my - top, top + h - my))
        night(c, x, top, w, h, mx, my, r)

    def _map(self, c, key, own, middle, per, limits, box, paint, all_):
        """a zoomed map in its box, with the player always in the middle; or what it was dragged to, or its own middle.
        paint(canvas, x, y) draws it around a place -> at(x, y), a place on it -> on the panel; all_: where the map lies,
        (left, top, right, bottom)"""
        self.per, self.limits, at = (per, per), limits, []
        dragged = self.cam and (self.starting or not self.follow)
        follows = self.held = bool(own and not dragged)
        eye = tuple(self.cam if dragged else own[1:] if own else middle)
        size = [round((b - a) * per) + 2 * EDGE for a, b in zip(all_, all_[2:])]
        whole = size[0] * size[1] <= WHOLE
        close, cx, cy = self.close, box[0] + box[2] / 2, box[1] + box[3] / 2
        far = lambda p: max(abs(p[0] - self.drawn[1]), abs(p[1] - self.drawn[2])) * per
        if whole:
            self.drawn = (key, (all_[0] + all_[2]) / 2, (all_[1] + all_[3]) / 2)
        elif not self.drawn or self.drawn[0] != key or far(eye) > self.box_w:
            self.drawn = (key,) + eye
        elif far(eye) > MORE - 24:              # drawn anew, with more of it on the side they are going to
            lead = MORE * 0.6 / per
            self.drawn = (key,) + tuple(e + max(-lead, min(lead, e - d)) for e, d in zip(eye, self.drawn[1:]))

        def slide(_):
            p = self.glide() if follows else None
            self.middle = tuple(self.cam or eye) if dragged else p[1:] if p and p[0] == own[0] else eye
            k = self.close / close if key[0] == "z" else 1
            self.per = per * k, per * k
            self.off = tuple((a - b) * per * k for a, b in zip(self.drawn[1:], self.middle))
            c.shift = tuple(map(round, self.off))
            c.short = not whole and far(self.middle) > MORE - 16
            c.grown = None if k == 1 else (k, cx * (1 - k) + self.off[0], cy * (1 - k) + self.off[1])
            self.grown = c.grown
        c.clip(*box)
        c.on_top(slide)
        c.sheet(*box, (round(cx - size[0] / 2), round(cy - size[1] / 2)) + tuple(size) if whole else MORE, lambda s: at.append(paint(s, *self.drawn[1:])))
        return at[0]

    def _marks(self, c, spots, sm=False, big=False):
        """spots: (x on the panel, y, name, ids, place)"""
        self.marked = []                # those that show
        at = None
        show = self.show_now
        now, soon = self.room.reach or ((), ())
        eye = bool(self.items())        # (then the places with many come last: their numbers lie over the items)
        rows = [(all(i in self.done for i in s[3]), s) for s in spots]
        for closed, (x, y, name, ids, place) in sorted(rows, key=lambda r: (not r[0], eye and len(r[1][3]) > 2, r[1][1])):
            led = self.shown_of and self.shown_of[0] == tuple(ids) == self.chosen       # (it shows in any case)
            closed = closed and not (led and self.shown_of[1] != (self.room.world or 0))
            if led:
                pass
            elif show == 2 or closed and show in (0, CAN) or show == OPEN and not any(i in self.done for i in ids):
                continue
            x, y = round(x), round(y)
            if not self._seen(c, x, y, 18):
                continue
            self.marked.append((x, y, name))
            start = len(c.ops)
            told = self.told_of(ids)
            if len(ids) > 2 and show != OPEN:       # (of many, those taken don't count)
                told = [i for i in told if i not in self.done]
            if led:                     # (it is there in any case; in another's world lies something else)
                told = ids if self.shown_of[1] == (self.room.world or 0) else ()
            secret = self._items(told, ids)
            left, color, dim = sum(1 for i in ids if i not in self.done), GOLD, closed
            if show == CAN and not led: # what they can get stands out, in a colour of its own
                can = self.can(ids)
                color = NOW if can else SOON if any(i in soon for i in ids) else None
                left, dim = can, not color
                if color:
                    r, q = (13, 11) if big else (11, 11) if sm else (9, 8)
                    c.rect(x - r - 1, y - q - 1, r * 2 + 2, q * 2 + 2, BLACK, 4)
                    c.rect(x - r, y - q, r * 2, q * 2, color, 4)
            if eye and show == OPEN:
                left = len(told)
            if secret:                  # the eye is open
                self._item(c, x, y, secret, big, color if show == CAN and not led else None)
            elif dim and not closed and not (place and big):      # something is there, but not for them yet
                c.rect(x - 5, y - 5, 10, 10, BLACK, 3)
                c.rect(x - 3, y - 3, 6, 6, "#9AA4AE", 2)
            elif place:                 # one goes in there
                kind = "dungeon" if place in DUNGEONS else "house" if place in HOUSES else "cave"
                s = ui.glyph("%s%d%d" % (kind, not big, dim))
                c.image("glyphs", s, x - s[2] // 2, y - s[3] // 2, s[2], s[3])
            else:
                n = (2 if sm else 0 if big else 4) + (1 if closed else 0)
                c.image("map.marks", (n * MARKS, 0, MARKS, MARKS), x - 9, y - 9, MARKS, MARKS)
            if eye and not big and left and len(ids) > 2 and not secret and not (dim and not closed):
                t = str(left)           # (on the small map only with the eye open, where the others show what they have)
                w = len(t) * 6 + 5
                c.rect(x + 10 - w, y, w, 11, BLACK, 3)
                c.mid(x + 10 - w / 2, y, 11, t, 10, color, 1, "c")
            if big and left and (place or len(ids) > 1) and not secret:
                t, far = str(left), 3 if place else 0
                w = len(t) * 8 + 7
                c.rect(x + 13 + far - w, y - 2 + far, w, 15, BG, 3)
                c.mid(x + 13 + far - w / 2, y - 3 + far, 15, t, 12, color, 1, "c")
            r = 28 if big and len(secret) > 1 else 20 if len(secret) > 1 else 15
            c.hit("m:" + name, x - r, y - 15, r * 2, 30,
                  lambda n=name, i=ids, p=place: self.spot(n, i, p, sm), near=True)
            c.pin(x, y, start)
            if self.chosen == tuple(ids):
                at = x, y, 11
                if len(secret) > 1:     # about both of them, and what is around those they can get
                    lit = 3 if show == CAN else 0
                    at = x, y, (29 if big else 21) + lit, (16 if big else 12) + lit
        if at:
            self._corners(c, *at, led=self.chosen == self.going)

    def told_of(self, ids):
        """those of a mark's treasures the open eye tells of: the ones the map is set to show"""
        show, now = self.show_now, self.room.reach[0] if self.room.reach else ()
        return [i for i in ids if show == 1 or (i in self.done if show == OPEN else i not in self.done and
                                                (show != CAN or i in now))]

    def _items(self, ids, every):
        """with the eye open, what lies at a mark: [(icon, whose if not theirs, whether it is taken)]; nothing where that
        would be more than two, or it isn't known yet. ids: those to tell of; every: all that is at the mark; no icon: the
        other of two, still out of reach"""
        there = self.items() if len(ids) <= 2 else None
        if not there or not ids or not self.app.sheet("icons"):
            return []
        own, out = self.room.world or 0, []
        for i in every:
            if i not in ids:
                if len(every) == 2 and self.show_now == CAN and i not in self.done:
                    out.append((None, None, False))
                continue
            name, whose = there.get(i, ("", own))
            out.append((game.map_icon(name), whose if self.room.multiworld and whose != own else None, i in self.done))
        return out

    def _item(self, c, x, y, secret, big, lit):
        """lit: the colour around what they can get now, where the map shows that"""
        size = 24 if big else 16
        for n, (icon, whose, taken) in enumerate(secret):
            a = x - size // 2 + (n * 2 - 1) * (size // 2 + 1) * (len(secret) > 1)
            b = y - size // 2
            if not icon:
                c.rect(a + size // 2 - 5, y - 5, 10, 10, BLACK, 3)
                c.rect(a + size // 2 - 3, y - 3, 6, 6, "#9AA4AE", 2)
                continue
            if lit and not taken:
                c.rect(a - 4, b - 4, size + 8, size + 8, BLACK, 4)
                c.rect(a - 3, b - 3, size + 6, size + 6, lit, 4)
            c.rect(a - 1, b - 1, size + 2, size + 2, BLACK, 3)
            c.image("icons", icons.source(icon, not taken, True), a, b, size, size, size != 16)
            if whose is not None:       # another player's: the first letter of their name, in their colour
                w, h = (13, 14) if big else (10, 11)
                left, top = a + size - w // 2 - 1, b - h // 2 + 1
                c.rect(left - 1, top - 1, w + 2, h + 2, BLACK, 3)
                c.rect(left, top, w, h, DIM if taken else OTHERS[whose % len(OTHERS)], 2)
                c.mid(left + w / 2, top, h, (self.room.name(whose).strip() or "?")[0].upper(), 11 if big else 9, BLACK, 1, "c")

    @property
    def show_now(self):
        """which of SHOWS the map goes by; in a race what they can reach stays theirs to find out"""
        show = self.app.settings["map_show"]
        return 0 if show == CAN and self.room.race else show

    def can(self, ids):
        """how many of these they can get now"""
        now = self.room.reach[0] if self.room.reach else ()
        return sum(1 for i in ids if i in now and i not in self.done)

    def shown(self):
        """the treasures on the map that shows"""
        if self.view == "s":
            return ids_of(self.area)
        if self.inside is not None:
            return ids_in(self.inside)
        one = self.zoom and not self.picking        # (of the two worlds)
        return [i for z in PLACES["z"] if not one or z[0] == self.world for i in z[4]]

    def turn_shows(self):
        self.choosing, self.picking = not self.choosing, False
        self.app.dirty = True

    def set_show(self, n):
        self.choosing = False
        self.app.set("map_show", n)
        self.turned()                               # (the eye tells of what shows only)

    @staticmethod
    def _seen(c, x, y, r):
        """whether some of a mark there shows; r: half its size"""
        a, b, w, h = c.clip_box
        return a - r < x < a + w + r and b - r < y < b + h + r

    def _warps(self, c, side, page, at):
        """the ways into the other game on this world's or area's map; the two ends of one have the same number"""
        for n, w in enumerate(WARPS):
            name, on, x, y = w[side]
            if on != page:
                continue
            x, y = map(round, at(x, y))
            if not self._seen(c, x, y, 15):
                continue
            s, start = ui.glyph("warp_z" if side else "warp_s"), len(c.ops)
            c.image("glyphs", s, x - 15, y - 15, 30, 30)
            c.mid(x, y - 10, 20, str(n + 1), 14, INK, 1, "c")
            c.pin(x, y, start)
            c.hit("warp:%d" % n, x - 17, y - 17, 34, 34, lambda n=n: self.warp(n, side), near=True)
            led = self.going and (self.going == ((WARP_ROOMS[n], "0"),) or not side and any(
                leg.area is None and leg.to == WARP_ROOMS[n] for leg in self.trip()[0]))
            if self.chosen == name or led:
                self._corners(c, x, y, 17, led=bool(led))

    def _ways_on(self, c, world, at):
        """small, on the Light World: where the ground leads into the Dark World, and where the flute's bird lands, once it
        comes"""
        have, app = (self.room.items or {}).get("have"), self.app
        if world:
            return
        size = 18 if self.zoom else 13
        state = None if self.room.race else self.room.player
        for n, (x, y) in enumerate(hands.WARPS):
            there = not state or logic.warps(state, n)
            x, y = map(round, at(x, y))
            if self._seen(c, x, y, size):
                start = len(c.ops)
                c.image("vortex", (0, 0 if there else 36, 36, 36), x - size // 2, y - size // 2, size, size, True)
                c.pin(x, y, start)
                c.hit("vortex:%d" % n, x - 10, y - 10, 20, 20, 
                      lambda t="Warp to the Dark World" + ("" if there else ": not reachable yet"): self.tell(t), near=True)
        self._portal(c, at)
        if not hands.flies(have) or self.room.race or not app.game_up or not app.backend.has_image("bird"):
            return
        size = 40 if self.zoom else 30
        comes = app.bird_comes(self.room)       # (gray where it doesn't: in the menu, indoors, in the other game...)
        name, src = ("bird", (0, 2 * bird.CELL, bird.CELL, bird.CELL)) if comes else ("bird.gray", (0, 0, bird.CELL, bird.CELL))
        for n, (x, y) in enumerate(hands.LANDS):
            x, y = map(round, at(x, y))
            if self._seen(c, x, y, size // 2):
                start = len(c.ops)
                c.image(name, src, x - size // 2, y - size // 2, size, size, True)
                c.pin(x, y, start)
                c.hit("land:%d" % n, x - 14, y - 14, 28, 28, lambda n=n: app.fly(n), near=True)

    def _portal(self, c, at):
        """what the mirror leaves where it let them out: it turns as in the game"""
        portal, app = self.room.portal, self.app
        if not portal or not app.game_up or not app.backend.has_image("portal"):
            return
        side, x, y = 32 if self.zoom else 16, *map(round, at(*portal))
        if self._seen(c, x, y, side // 2):
            c.hit("portal", x - 12, y - 12, 24, 24, lambda: self.tell("The mirror's portal: back to the Dark World"), near=True)

    def _portal_turns(self, c, at):
        portal, app, side = self.room.portal, self.app, 32 if self.zoom else 16
        if not portal or not app.game_up or not app.backend.has_image("portal"):
            return

        def draw(c):
            k, dx, dy = self.grown or (1,) + tuple(self.off)
            x, y = at(*portal)
            n = int(app.now / folk.TURN) % 4
            c.image("portal", (n * side, 16 * (side > 16), side, side), round(x * k + dx) - side // 2, round(y * k + dy) - side // 2,
                    side, side)
            app.animate()
        c.on_top(draw)

    def _me(self, c, at, me, key=None):
        """the player: Link or Samus in what they wear, in rings that spread. at: a place on the map -> on the panel;
        key: the map this is, if they are on it and go about there"""
        sm, zoom, app = self.view == "s", self.zoom, self.app
        have = (self.room.items or {}).get("have", {})
        if sm:
            name, (w, h), k = ("me.s", players.SAMUS, 1) if zoom else ("me.s-", players.SMALLER, 1)
            row = 2 if have.get("gravity") else 1 if have.get("varia") else 0
        else:
            name, (w, h), k, row = "me.z", players.LINK, 2 if zoom else 1, min(2, have.get("mail", 0))

        def draw(c):
            p = self.glide() if key else me
            if self.room.resting or not p or key and p[0] != key:
                return
            k, dx, dy = self.grown or (1,) + tuple(self.off)
            x, y = at(*p[-2:])
            x, y = round(x * k + dx), round(y * k + dy)
            s = ui.glyph("ring%d" % (int(app.now * 30 + 0.5) % ui.RINGS) if app.players else
                         "me%d" % (int(app.now / 0.3) % ui.PHASES))
            self.around = x, y
            big = s[2] * (3 if zoom and app.players else 2) // 2
            c.image("glyphs", s, x - big // 2, y - big // 2, big, big)
            app.animate()
            ride = sm and key and (self.room.where or {}).get("ride")
            if app.players and ride and app.backend.has_image("me.c"):      # the statue has her: it is what goes about
                (cw, ch), _ = players.STATUE[not zoom]
                line = players.stride(app.now) if ride == 2 else 0
                c.image("me.c" if zoom else "me.c-", (0, line * ch, cw, ch), x - cw // 2, y - ch // 2, cw, ch)
            elif app.players:                   # (they come with the game)
                c.image(name, (0, row * h, w, h), x - w * k // 2, y - h * k // 2, w * k, h * k)
        c.on_top(draw)

    def _worlds(self, c, top, h):
        me = self.glide()
        walks = me and me[0][0] == "z"
        own = me[0][1:] + me[1:] if walks else self.outdoors()
        for i, k in enumerate([self.world] if self.zoom else [0, 1]):
            x, w, s = (self.box_x, self.box_w, self.close) if self.zoom else (i * 321, 319, 319 / 264) if self.box_w > 616 else \
                (12 + i * 310, 306, 1)
            here = own and own[0] == k

            def paint(c, mx=128, my=128, k=k, s=s, x=x, w=w):
                ox, oy = round(x + w / 2 - (mx + 4) * s), round(top + h / 2 - (my + 4) * s)
                c.image("map.z%d" % k, (0, 0, 264, 264), ox, oy, round(264 * s), round(264 * s))
                at = lambda x, y: (ox + (x + 4) * s, oy + (y + 4) * s)
                if not self.zoom:
                    self._ways_on(c, k, at)
                first, c.pins = len(c.ops), [] if self.zoom else None
                self._marks(c, [at(z[1], z[2]) + tuple(z[3:]) for z in PLACES["z"] if z[0] == k], big=self.zoom)
                if self.zoom:                   # (beneath the marks, though those say where they go)
                    marks, pins = c.ops[first:], c.pins
                    del c.ops[first:]
                    c.pins = []
                    self._entrances(c, k, at, s)
                    self._ways_on(c, k, at)
                    c.ops += marks
                    c.pins += pins
                self._prizes(c, [at(z[1], z[2]) + (z[3], prizes.PLACES[z[3]]) for z in PLACES["z"]
                                 if z[0] == k and z[3] in prizes.PLACES], at(260, 0)[0])
                self._warps(c, 0, k, at)
                if self.target and self.target[0] == k:         # (its name is in the status line, not over the map)
                    self._corners(c, *at(*self.target[1:3]), 15)
                return at
            if self.zoom:
                at = self._map(c, ("z", k), here and (me if walks else own), (128, 128), s, (256, 256), (x, top, w, h),
                               paint, (-4, -4, 260, 260))
            else:
                c.clip(x, top, w, h)
                n = len(c.hits)
                at = paint(c)
                c.hits.insert(n, {"key": "into:%d" % k, "box": (x, top, w, h), "hold": None, "clip": None, "near": False,
                                  "fn": lambda k=k, at=at: self.into(k, at)})       # (under all that lies on it)
                c.ring("into:%d" % k, x, top, w, h)
            if k == 0:
                self._portal_turns(c, at)
            if here:
                self._me(c, at, me if walks else own, ("z", k) if walks else None)
            c.unclip()

    def _walked(self):
        """the squares of this area they have been in, in rows"""
        now = (self.room.g.get("walked") or [""] * 6)[self.area]
        if self.strolls[0] != now:
            self.strolls = now, where.runs(bytes.fromhex(now)) if now else []
        return self.strolls[1]

    def _traps(self):
        have = (self.room.items or {}).get("have")
        if have is None or not self.app.settings["traps"] or self.room.race:
            return []
        return zebes.traps(have, bytes.fromhex(self.room.g.get("flags", "")), self.area)

    def _shorts(self, traps):
        """the places of this area that hold who runs out of Power Bombs, as route.short() has them; not those in red"""
        if not self.app.settings["traps"] or self.room.race:
            return []
        red = {t[0] for t in traps}
        return [t for t in self.app.shorts(self.room) if t[1][0] == self.area and t[0] not in red]

    def _warning(self, c, at, room, box, words, color="#F03020", ink=INK):
        """the sign over a room that would hold them; a tap tells what it takes"""
        x, y, w = box[:3]
        warps = [(i, j) for _, (_, on, i, j) in WARPS if on == self.area]
        far = lambda i: min([4] + [math.hypot(i - p, y - 1 - q) for p, q in warps])     # clear of their numbers
        x = max(range(x, x + w), key=lambda i: (far(i), -abs(i - x - (w - 1) / 2)))
        x, y = map(round, at(x, y - 0.5))
        r = 11 if self.zoom else 8
        y -= r - 2
        if self._seen(c, x, y, r):
            c.rect(x - r - 1, y - r - 1, r * 2 + 2, r * 2 + 2, BLACK, 4)
            c.rect(x - r, y - r, r * 2, r * 2, color, 4)
            c.mid(x, y - r, r * 2, "!", r + 7, ink, 1, "c")
            c.hit("trap:%x:%d" % (room, box[1]), x - 15, y - 15, 30, 30, lambda: self.tell(
                words, 6), near=True)

    def _stations(self, c, at):
        """where to save, to fill up and to see a map, as the game's own map marks them, and the four bosses: gray
        once beaten"""
        k = 3 if self.zoom else 2
        self.app.sheet("icons")
        for n, (kind, area, x, y, name) in enumerate(zebes.STATIONS):
            if area != self.area:
                continue
            ids = station(zebes.STATIONS[n])
            x, y = map(round, at(x, y))
            if not self._seen(c, x, y, k * 10):
                continue
            if kind == "map":           # the machine that stands there
                big, high, small, half = mapmaker.STATION
                w, tall = (big, high) if self.zoom else (small, half)
                c.image("map.station", (0 if self.zoom else big, 0, w, tall), x - w // 2, y - tall // 2, w, tall)
            for sign, by in () if kind == "map" else (("energy", -3), ("missile", 3)) if kind == "both" else ((kind, 0),):
                left, w = mapmaker.SIGNS[sign]
                c.image("map.signs", (left, 0, w, 8), x + (by - w // 2) * k, y - 4 * k, w * k, 8 * k)
            c.hit("station:%d" % n, x - 14, y - 14, 28, 28, lambda name=name, ids=ids: self.stop_at(name, ids), near=True)
            if self.chosen == ids:
                self._corners(c, x, y, 14 if self.zoom else 11, led=ids == self.going)
        flags, r = bytes.fromhex(self.room.g.get("flags", "")), 16 if self.zoom else 11
        for name, area, x, y in zebes.BOSSES:
            if area == self.area:
                x, y = map(round, at(x - 0.5 * (name in ("kraid", "draygon")), y - 0.5 * (name != "phantoon")))
                dead = bool(flags and flags[area] & 1)
                if self._seen(c, x, y, r):
                    c.image("icons", icons.source(name, not dead), x - r, y - r, r * 2, r * 2, True)
                    ids = (zebes.LAIRS[name],)
                    c.hit("boss:" + name, x - 15, y - 15, 30, 30, lambda name=name, dead=dead, ids=ids: self.tell(
                        name.title() + ", beaten") if dead else self.stop_at(name.title(), ids), near=True)
                    if self.chosen == ids:
                        self._corners(c, x, y, r + 3, led=ids == self.going)

        self._prizes(c, [at(x - 0.5 * (name in ("kraid", "draygon")), y - 0.5 * (name != "phantoon")) + (name.title(), region)
                         for region, name in prizes.ZEBES.items() for boss, area, x, y in zebes.BOSSES
                         if boss == name and area == self.area])

    def _prizes(self, c, spots, right=None):
        """what the bosses still have, flashing by their dungeons and under those of Zebes, as on the games' own maps.
        spots: (x on the panel, y, name, region); right: where a world's map ends"""
        app, have, size = self.app, (self.room.items or {}).get("have"), prizes.SIZE * (1 + self.zoom)
        rows = []
        for x, y, name, region in spots:
            what = prizes.waiting(self.room.rules, have, region)
            if not what:
                continue
            far = 9 + size // 2 + 4 * self.zoom
            if right and region == "MiseryMire":                # (a warp is beside it)
                y += far
            elif right:                     # beside the dungeon's mark, on the side where the map has room
                x += far if x + far + size // 2 <= right else -far
            else:
                y += (16 if self.zoom else 11) + size // 2
            x, y = round(x), round(y)
            if self._seen(c, x, y, size // 2):
                rows.append((x - size // 2, y - size // 2, what[1]))
                c.hit("prize:" + region, x - 15, y - 15, 30, 30, lambda s="%s: %s" % (name, what[0]): self.tell(s),
                      near=True)

        def draw(c):
            turn = int(app.now / prizes.BEAT)
            for x, y, cells in rows:
                n = cells[turn % 2]
                if n is not None:
                    c.image("prizes", (n * prizes.SIZE, 0, prizes.SIZE, prizes.SIZE), x, y, size, size)
            app.animate((turn + 1) * prizes.BEAT - app.now)
        if rows:
            c.on_top(draw)

    def ride(self, n, end):
        """to the map at that end of an elevator, and there to its arrow"""
        area, x, y = (zebes.LIFTS + zebes.HALLS)[n][end][:3]
        self.pick_area(area)
        self.cam, self.chosen = [x, y], "lift:%d" % n

    def _lifts(self, c, at):
        """where the elevators and tunnels to other maps go; a tap on the arrow or the name goes there"""
        k, r = (2, 13) if self.zoom else (1, 8)
        for n, ends in enumerate(zebes.LIFTS + zebes.HALLS):
            hall = n >= len(zebes.LIFTS)
            for end, (area, x, y, _, side) in enumerate(ends):
                if area != self.area:
                    continue
                x, y = map(round, at(x, y))
                name = ends[1 - end][3].upper()
                w, high = len(name) * 8 * k + 7 * k, 12 * k
                left = x - r - w if side == 2 else x + r if side == 1 else x + r - w if side == 0 else x - r
                top = y - high // 2 + {0: r + high // 2 + 1, 3: -r - high // 2 - 1, -1: -r - high // 2 - 1}.get(side, 0)
                if not self._seen(c, x, y, w + r):
                    continue
                go = lambda n=n, end=end: self.ride(n, 1 - end)
                lit = self.chosen == "lift:%d" % n
                if (area, end, n) == (1, 1, 0):     # the one the game's own map has no arrow for: another's
                    big = 24 if self.zoom else 11
                    c.image("map.s1", (26 * 8, 8 * 8, 8, 8), x - big // 2, y - big // 2, big, big)
                if hall:                            # which way it leads
                    right = (end == 0) != (n - len(zebes.LIFTS) in zebes.LEFT)
                    shut = (n - len(zebes.LIFTS), end) in zebes.ONE_WAY
                    for grow, color in ((1, BLACK), (0, "#8C8894" if shut else "#F01818")):
                        for i in range(4 * k):
                            tall = (4 * k - i) * 2 + 2 * grow
                            c.rect(x + (i * k if right else -i * k) - grow,
                                   y - tall // 2, k + 2 * grow, tall, color)
                c.hit("lift:%d.%d" % (n, end), x - 14, y - 14, 28, 28, go, near=True)
                if not name:
                    continue
                c.rect(left - 1, top - 1, w + 2, high + 2, BLACK)       # (as the game's own maps name them)
                c.rect(left, top, w, high, GOLD if lit else "#A5FFFF")
                c.rect(left + k, top + k, w - 2 * k, high - 2 * k, "#3A2654")
                for i, ch in enumerate(name):
                    if ch != " ":
                        c.image("map.letters", ((ord(ch) - 65) * 8, 0, 8, 8), left + (4 + i * 8) * k, top + 3 * k,
                                8 * k, 8 * k)
                c.hit("lift:%d.%d-" % (n, end), left, top + high // 2 - 14, w, 28, go, near=True)

    def _beyond(self, c, ox, oy, s):
        """what lies behind the door that is a warp: in the ring's colour, with arrows on to it, as there is nothing to
        explore"""
        for area, x, y, n, right in BEYOND:
            if area != self.area:
                continue
            at = lambda x, y: (round(ox + x * s), round(oy + y * s))
            for x0, x1 in ((x, x + n - 1), (x + n - 1, x + n)) if n > 1 else ((x, x + 1),):     # (the last is a room of its own)
                (a, b), (d, e) = at(x0 * 8 + 1, y * 8 + 1), at(x1 * 8 - 1, y * 8 + 7)
                c.rect(a, b, d - a, e - b, "#14532D")
            k = max(1, round(s * .7))
            for i in range(n - 1):
                a, b = map(round, at(x * 8 + (i + .5) * 8, y * 8 + 4))
                for j in range(3):
                    c.rect(a + (j if right else -j) * k, b - (3 - j) * k + k // 2, k, (3 - j) * 2 * k - k, "#5BE07A")

    def _outline(self, c, at, s):
        """around the room tapped last, for as long as its name shows"""
        room, until = self.room_lit
        if not room or route.ROOMS[room]["a"] != self.area or self.app.note_text != names.ROOMS[room]:
            return
        r, on, ops = route.ROOMS[room], route.shape(room), ui.Canvas()
        ox, oy = at(r["x"] - .5, r["y"] - .5)
        edge = lambda n, o: round(o + n * 8 * s)
        thick = 4 if self.zoom else 3
        for grow, color in ((1, BLACK), (0, LIT)):
            g = thick + grow
            for x, y in sorted(on):
                a, b, d, e = edge(x, ox), edge(y, oy), edge(x + 1, ox), edge(y + 1, oy)
                more = lambda i, j: 0 if (x + i, y + j) in on else g        # (on around a corner, but not into the room)
                for dx, dy, x0, y0, x1, y1 in (
                        (-1, 0, a - g, b - more(-1, -1), a, e + more(-1, 1)), (1, 0, d, b - more(1, -1), d + g, e + more(1, 1)),
                        (0, -1, a - more(-1, -1), b - g, d + more(1, -1), b), (0, 1, a - more(-1, 1), e, d + more(1, 1), e + g)):
                    if (x + dx, y + dy) not in on:
                        ops.rect(x0, y0, x1 - x0, y1 - y0, color)
        ops = ops.ops

        def draw(o):
            if self.app.now < until and self.app.note_text == names.ROOMS[room]:
                o.ops += ops
        c.on_top(draw)

    def _metroid(self, c, top, h):
        me = self.glide()
        own = me if me and me[0] == ("s", self.area) else None
        x0, y0, x1, y1 = BOUNDS[self.area]
        box = self.box_x, top, self.box_w, h
        s = 3 if self.zoom else math.floor(min((self.box_w - 8 * (self.box_w > 616)) / ((x1 - x0 + 1) * 8), h / ((y1 - y0 + 1) * 8), 2.5) * 8) / 8
        middle = (x0 + x1) / 2, (y0 + y1) / 2
        c.rect(*box, DARK)

        def paint(c, mx, my):
            if self.zoom:
                c.rect(*c.clip_box, DARK)           # (then it covers all of its place: quicker to lay down)
            ox, oy = round(320 - (mx + 0.5) * 8 * s), round(top + h / 2 - (my + 0.5) * 8 * s)
            traps = self._traps()
            shorts = self._shorts(traps)
            held = sorted((x, y) for a, x, y in set().union(*[t[2] for t in shorts]) if a == self.area)
            c.image(self.app.atlas.area(self.area, self._walked(), held, [t[2] for t in traps]), (0, 0, 512, 256),
                    ox, oy, 512 * s, 256 * s)
            self._beyond(c, ox, oy, s)
            at = lambda x, y: (ox + (x * 8 + 4) * s, oy + (y * 8 + 4) * s)
            above, start = [], len(c.ops)
            if self.going:
                c.on_top(self._line(at, above))
            self._stations(c, at)
            self._lifts(c, at)
            self._marks(c, [at(q[1], q[2]) + (q[3], q[4], None) for q in PLACES["s"] if q[0] == self.area], True,
                        self.zoom)
            self._warps(c, 1, self.area, at)
            if self.going:
                self._way_ends(c, at)
            for room, (_, x, y), _ in shorts:
                self._warning(c, at, room, (x, y, 1), "Bring Power Bombs, Bombs won't get you out" if
                              self.room.player["Bombs"] else "Bring enough Power Bombs to get out", "#F0C420", BLACK)
            for room, _, box, words in traps:
                self._warning(c, at, room, box, "Bring " + words)
            above += c.ops[start:]
            self._outline(c, at, s)
            return at
        if self.zoom:
            side, right = {3: (7, 7), 4: (7, 1), 5: (1, 7)}.get(self.area, (1, 1))     # (room for the names of the doors there)
            at = self._map(c, ("s", self.area), own, middle, 8 * s, (64, 32), box, paint,
                           (x0 - side, y0 - 1, x1 + right, y1 + 1))
        else:
            c.clip(*box)
            at = paint(c, *middle)
        ox, oy = at(-.5, -.5)
        self.square = lambda x, y: (math.floor((x - self.off[0] - ox) / (8 * s)), math.floor((y - self.off[1] - oy) / (8 * s)))
        if own:
            self._me(c, at, own, own[0])
        c.unclip()

    def _ways(self, c, f, at):
        """the stairs, holes, warps and ways out of a floor: tapped, the map goes where they lead"""
        here, key = (self.inside, self.floor), (self.inside, self.floor, self.app.atlas.world is not None)
        if self.ways[0] != key:
            self.ways = key, where.ways(f)
            self.above = [next((ty - 64 * gy - g[2] for gx, gy, r in f["r"] for g in mapmaker.PLACES["gates"].get(str(r), ())
                                if g[1] - 2 <= tx - 64 * gx <= g[1] + g[3] + 2 and 0 <= ty - 64 * gy - g[2] <= min(6, g[4])), None)
                          for tx, ty, *_ in self.ways[1]]
        lit = self.landed if self.landed and self.landed[:2] == here and self.chosen == LANDED else None
        for n, (tx, ty, kind, to) in enumerate(self.ways[1]):
            x, y = map(round, at(tx, ty))
            if not self._seen(c, x, y, 24):
                continue
            if self.zoom and self.above[n] is not None:     # (it would hide what opens there)
                y = round(at(tx, ty - self.above[n])[1]) - 15
            t = "Out" if kind == "out" else where.floors(to[0])[to[1]]["l"] if to[:2] != here else ""
            w, k = 24 + (ui.menu_width(t.upper()) + 4 if t else 0), "way:%d" % n
            if not self.zoom:                       # (all of it shows: these too, at the very edge)
                left, top, wide, high = c.clip_box
                x, y = max(left + w / 2, min(left + wide - w / 2, x)), max(top + 13, min(top + high - 13, y))
            a, b = round(x - w / 2), round(y) - 12
            self._tag(c, k, a, b, w, 24)
            if lit and abs(tx - lit[2]) + abs(ty - lit[3]) < 9:
                lit = None                          # (that is the very door)
                self._corners(c, a + w / 2, b + 12, w / 2 + 5, 17)
            if self.app.sheet("icons"):
                c.image("icons", icons.source(WAYS[kind], True), a + 4, b + 4, 16, 16)
            if t:
                c.menu(a + 22, b + 3, t, "k" if c.pressed == k else c.th.tint)
            c.hit(k, a - 5, y - 16, w + 10, 32, lambda kind=kind, to=to: self.go_way(kind, to), near=True)
        if lit:
            x, y = map(round, at(*lit[2:]))
            self._corners(c, x, y, 24, 16)

    def _tag(self, c, key, x, y, w, h):
        """a small button on a map, in the game's colours"""
        c.rect(x - 1, y - 1, w + 2, h + 2, BLACK, 5)
        # (the Dark World's own colour is all but the one of what they can get)
        edge, inside = STONE if c.th is ui.DARK and self.show_now == CAN else (c.th.edge, c.th.raised)
        c.rect(x, y, w, h, edge, 4)
        c.rect(x + 2, y + 2, w - 4, h - 4, INK if c.pressed == key else inside, 3)

    def _entrances(self, c, k, at, s):
        """the doors and holes on a world, but for those with a mark that leads in there; beside it where they are close"""
        ways = entries()
        own = {ways[name][0] for _, _, name in self.marked if name in ways}
        for n, (world, wx, wy, room, x, y, e) in enumerate(where.ENTRANCES):
            a, b = map(round, at(wx, wy))
            if world != k or n in own or not self._seen(c, a, b, 12):
                continue
            to = where.find({"room": room, "x": x, "y": y})
            px, py = next(((px, py) for px, py, name in self.marked if name in ways and (       # (of the same place)
                ways[name][1][0] == to[0] or where.ENTRANCES[ways[name][0]][3] == room)), (-99, -99))
            dx, dy = a - px, b - py
            far = max(abs(dx), abs(dy))
            if far < 8:                             # (under it: closer in they part)
                continue
            if far < 22:
                a, b = (px + (22 if dx > 0 else -22), b) if abs(dx) > abs(dy) else (a, py + (22 if dy > 0 else -22))
            key, start = "in:%d" % n, len(c.ops)
            self._tag(c, key, a - 10, b - 10, 20, 20)
            if self.app.sheet("icons"):
                c.image("icons", icons.source("pit" if e in HOLES else "door", True), a - 8, b - 8, 16, 16)
            c.pin(a, b, start)
            c.hit(key, a - 15, b - 15, 30, 30, lambda to=to, door=(world, wx, wy): self.go_way(
                "in", to, door), near=True)

    def go_way(self, kind, to, door=None):
        """down the stairs, or in or out of a door; door: the one they go in by, on its world"""
        name = names.title
        if kind == "out":
            if self.inside is None:         # (the map went out by itself while the finger was down)
                return
            many, me = where.doors(to), self.me()
            if len(many) > 1:               # (by the one they came in by)
                door = self.outdoors() if self.follow and me and me[0][:2] == ("in", self.inside) else \
                    self.entered[1] if self.entered and self.entered[0] == self.inside else None
                if not door:
                    self.app.note("Several doors lead here, in different places", 4)
                    return
                to = min(many, key=lambda q: (q[0] != door[0], abs(q[1] - door[1]) + abs(q[2] - door[2])))
            self.show(to + ("Way out of " + name(self.inside),))
            self.app.note(self.target[3])
            return
        place, floor, x, y = to
        if door:
            self.entered, self.near = (place, door), False
        label = where.floors(place)[floor]["l"]
        self.look()
        self.inside, self.floor, self.cam, self.chosen, self.landed = place, floor, [x, y], LANDED, (place, floor, x, y)
        self.app.note("%s %s" % (name(place), label) if label else name(place))

    def _fit(self, place, f, bar, h, zoom):
        """how a floor lies in the box, beside the bar with the floors -> (left, width, pixels a room and a tile, the
        size of the pictures it takes, the tiles of a cave)"""
        x = max(4, self.box_x) + 60 if bar and not zoom else self.box_x
        w = self.box_x + self.box_w - x - (56 if place in CODES and not zoom else 0)     # (_owns() has its place there)
        fit = min((w - 8) / f["b"][2], (h - 8) / f["b"][3])
        # a small place fills the box too, but for a rim that the buttons on its doors need
        fill = max(min(fit, 8), min((w - 2 * RIM) / f["b"][2], (h - 2 * RIM) / f["b"][3]))
        side = math.floor(64 * (max(6, fit * 1.6) if zoom else fill))
        size = next((n for n in reversed(mapmaker.SIZES) if n >= side), mapmaker.SIZES[0])
        return x, w, side, side / 64, size, where.cells(f) if "c" in f else None

    def _indoors(self, c, top, h):
        if self.dark == self.inside:
            return                                  # (draw() says so)
        floors = where.floors(self.inside)
        self.floor = min(self.floor, len(floors) - 1)
        f, me = floors[self.floor], self.glide()
        own = me if me and me[0] == ("in", self.inside, self.floor) else None
        bar, edge = len(floors) > 1, max(4, self.box_x)
        x, w = self._fit(self.inside, f, bar, h, self.zoom)[:2]
        bx, by, bw, bh = f["b"]
        _, _, side, t, size, cave = self._fit(self.inside, f, bar, h, self.zoom)
        middle, missing = (bx + bw / 2, by + bh / 2), []

        def paint(c, mx, my):
            ox, oy = round(x + w / 2 - mx * t), round(top + h / 2 - my * t)
            near = sorted(f["r"], key=lambda r: abs(ox + r[0] * side + side / 2 - x - w / 2) +
                          abs(oy + r[1] * side + side / 2 - top - h / 2), reverse=True)
            for gx, gy, r in near:          # (the one in the middle is asked for last: it is made first)
                rx, ry = ox + gx * side, oy + gy * side
                if not self._seen(c, rx + side / 2, ry + side / 2, side / 2):
                    continue
                name = self.app.atlas.room(r, size, cave)
                if name:
                    c.image(name, (0, 0, size, size), rx, ry, side, side, size != side)
                elif x - side < rx < x + w and top - side < ry < top + h:
                    missing.append(r in self.app.atlas.bad or bool(self.app.atlas.error))
                if name:
                    self._gates(c, f, r, rx, ry, side, size)
                    self._opened(c, f, r, rx, ry, side, size)
            at = lambda a, b: (ox + a * t, oy + b * t)
            self._ways(c, f, at)
            self._marks(c, [at(i[0], i[1]) + (i[2], i[3], None) for i in f["i"]], big=True)
            self._lairs(c, f, at, t)
            return at
        if self.zoom:
            at = self._map(c, ("in", self.inside, self.floor), own, middle, t, (bx + bw, by + bh),
                           (x, top, w, h), paint, (bx, by, bx + bw, by + bh))
        else:
            c.clip(x, top, w, h)
            at = paint(c, *middle)
        if own and t > 2.5:                         # (else the rooms are too small for them)
            self._folk(c, f, at)
        if own:
            self._me(c, at, own, own[0])
        if missing:
            s = "This place can't be drawn" if all(missing) else "Drawing this place"
            tw = ui.width(s, 15, 0) + 24

            def say(c):
                c.rect(x + (w - tw) / 2, top + h - 34, tw, 26, PANEL, 4)
                c.mid(x + w / 2, top + h - 34, 26, s, 15, DIM, 0, "c")
            c.on_top(say)
        c.unclip()
        if bar:
            each = min(40, (h - 8) // len(floors))
            low = top + h - 4

            def tower(c):
                for i in range(len(floors)):
                    c.hit("floor:%d" % i, edge, low - (i + 1) * each, 56, each, lambda i=i: self.pick_floor(i))
                c.on_top(lambda c: self._floors(c, floors, edge, low, each))
            self.bar = tower

    def _folk(self, c, f, at):
        """who else is in the player's room, as they stand there in the game just now"""
        room, app, k = self.room, self.app, 2 if self.zoom else 1       # (as large as Link)
        here = self.inside, self.floor

        def draw(c):
            folk = room.people
            if not folk or not folk.rows or room.resting:
                return
            r, now = folk.room, time.monotonic()
            g, left, top = self.grown or (1,) + tuple(self.off)         # (the map slides beneath them)
            for kind, pics, (x, y), (ox, oy), since in sorted(folk.rows.values(), key=lambda q: q[2][1]):
                u = min(1, (now - since) / .075)            # (he walks on from where he was)
                px, py = ox + (x - ox) * u, oy + (y - oy) * u
                spot = _spot(r, x // 8 + 1, y // 8 + 1)
                if spot[:2] != here:
                    continue
                a, b = at(spot[2] + px / 8 - x // 8, spot[3] + py / 8 - y // 8)
                a, b = a * g + left, b * g + top
                for name, dx, dy, w, h in pics:
                    if app.backend.has_image(name):
                        c.image(name, (0, 0, w, h), round(a + (dx - 8) * k * g), round(b + (dy - 8) * k * g), round(w * k * g), round(h * k * g))
            app.animate()
        c.on_top(draw)

    def _gates(self, c, f, room, rx, ry, side, size):
        """the room's doors, walls and floors that are open. rx, ry: where the room is on the panel, side: how large; size: its
        picture's"""
        sheet, n = self.app.atlas.gates, size // 64
        for g in mapmaker.PLACES["gates"].get(str(room), ()) if sheet else ():
            which, x, y, w, h, twin = g
            if not (self.is_open(room, which) or twin and self.is_open(*twin)) or (room, which) not in sheet:
                continue
            px, py = sheet[room, which]
            if "c" in f:                        # (only this cave's side of it)
                own = [q for q in where.cells(f) if x <= q[0] < x + w and y <= q[1] < y + h]
                if not own:
                    continue
                left, top = min(q[0] for q in own), min(q[1] for q in own)
                w, h = max(q[0] for q in own) + 1 - left, max(q[1] for q in own) + 1 - top
                px, py, x, y = px + left - x, py + top - y, left, top
            a, b = round(rx + x * side / 64), round(ry + y * side / 64)
            c.image("map.gates.%d" % size, (px * n, py * n, w * n, h * n), a, b, round(rx + (x + w) * side / 64) - a,
                    round(ry + (y + h) * side / 64) - b, size != side)

    def is_open(self, room, which):
        """whether that one of PLACES["gates"] is: as the game has it now where they are, else as it was saved"""
        r = self.app.room
        now = r.gates if r else None
        if now and now[0] == room:
            if which < 8:
                return bool(now[1] >> 15 - which & 1)
            if which == mapmaker.FLOOR:
                return now[2]
        elif which == mapmaker.FLOOR:           # (the game mends it as they leave)
            return False
        saved = (r.items or {}).get("rooms", b"") if r else b""
        bit = 15 - which if which < 8 else which - 8
        return room * 2 + 1 < len(saved) and (which < 4 or which >= 8) and bool(struct.unpack_from("<H", saved, room * 2)[0] >> bit & 1)

    def _opened(self, c, f, room, rx, ry, side, size):
        """the room's chests that they have opened, as they stand there then. rx, ry: where the room is on the panel, side:
        how large; size: its picture's"""
        if not self.app.atlas.opened:
            return
        n = size // 64
        for i in (i for spot in f["i"] for i in spot[3] if i in self.done):
            r, x, y, large, row = PLACES["open"]["at"].get(str(i), (None,) * 5)
            if r != room:
                continue
            w = 4 if large else 2
            a, b = round(rx + x * side / 64), round(ry + y * side / 64)
            c.image("map.open.%d" % size, (2 * n * large, row * 2 * n, w * n, 2 * n), a, b, round(rx + (x + w) * side / 64) - a,
                    round(ry + (y + 2) * side / 64) - b, size != side)

    def _lairs(self, c, f, at, t):
        """the bosses of a floor, each beside the chest it leaves, where that shows: gray once beaten.
        t: pixels a tile"""
        size = foes.HEAD if t > 1.7 else 26         # (the rooms are small there)
        app, have = self.app, (self.room.items or {}).get("have") or {}
        for floor, name, spot in LAIRS.get(self.inside, ()):
            if floor != self.floor or not app.atlas.foe("heads"):
                continue
            chest = isinstance(spot, int) and next(i for i in f["i"] if spot in i[3])
            x, y = map(round, at(*(chest[:2] if chest else spot)))
            if chest and any(m[2] == chest[2] for m in self.marked):
                x += (size // 2 + 13) * (1 if name == "moldorm" else -1)      # (his has a hole on the other side)
            # (those of old are there again whenever one comes back)
            dead = spot in self.done if chest else name == "aga1" and bool(have.get(_BEATEN[self.inside]))
            r = size // 2
            if not self._seen(c, x, y, r):
                continue
            c.image("heads", (list(foes.HEADS).index(name) * foes.HEAD, foes.HEAD * dead, foes.HEAD, foes.HEAD), x - r, y - r,
                    size, size, size != foes.HEAD)
            who = foes.NAMES[name][0].upper() + foes.NAMES[name][1:]
            c.hit("lair:" + name, x - 15, y - 15, 30, 30, lambda who=who, dead=dead: self.tell(
                who + (", beaten" if dead else "")), near=True)

    def _owned(self):
        """what they have of this dungeon's own: [(icon, its name, whether they have it)]"""
        d, have = CODES.get(self.inside), (self.room.items or {}).get("have")
        if not d or have is None:
            return []
        return [(icon, name, d in have.get(k, ())) for k, icon, name in OWN if d != "HC" or k == "maps"]

    def _owns(self, c, top):
        """its big key, map and compass, where the world has its sun: a tower like the one with the floors"""
        got, x, y = self._owned(), self.box_x + self.box_w - 52, top + 7
        if got:
            self.app.sheet("icons")

        def draw(c):
            c.rect(x - 2, y - 2, 50, 40 * len(got) + 10, BLACK, 8)
            c.plate(x, y, 46, 40 * len(got) + 6, c.th.raised, c.th.edge)
            for i, (icon, _, on) in enumerate(got):
                b = y + 3 + i * 40
                if c.pressed == "own:" + icon:
                    c.rect(x + 3, b + 1, 40, 38, INK, 4)
                elif i:
                    c.rect(x + 7, b, 32, 1, c.th.edge)
                c.image("icons", icons.source(icon, on), x + 7, b + 4, 32, 32)
        if got:
            c.on_top(draw)
        for i, (icon, name, on) in enumerate(got):
            c.hit("own:" + icon, x, y + 3 + i * 40, 46, 40,
                  lambda s=name + (": Found" if on else ": Not found"): self.app.note(s))

    def _floors(self, c, floors, x, low, each):
        """a tower with a place's floors, over the map: that one goes on beneath it"""
        tall = each * len(floors)
        c.rect(x - 2, low - tall - 5, 60, tall + 10, BLACK, 8)
        c.plate(x, low - tall - 3, 56, tall + 6, c.th.raised, c.th.edge)
        for i, g in enumerate(floors):
            y, k = low - (i + 1) * each, "floor:%d" % i
            inside = [n for q in g["i"] for n in q[3]]
            left = any(n not in self.done for n in inside)
            fill = INK if c.pressed == k else c.th.lit if i == self.floor else None
            if fill:
                c.rect(x + 3, y + 1, 50, each - 2, fill, 4)
            elif i and i - 1 != self.floor:
                c.rect(x + 8, y + each, 40, 1, c.th.edge)
            c.mid(x + (22 if left else 28), y, each, g["l"], 12 if len(g["l"]) > 3 else 14, BLACK if fill else INK,
                  int(i == self.floor), "c")
            if left:
                can = self.show_now == CAN and self.can(inside)
                c.rect(x + 41, y + each / 2 - 3, 7, 7, BLACK if fill else NOW if can else GOLD, 2)
