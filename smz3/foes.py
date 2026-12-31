"""The bosses of both games on the touch screen while one fights them: the map turns gray and the boss flies about over it.
data/foes.pack says for each what it is made of in the game, tile by tile, and where the colours are: noted from the running
games. The pictures themselves are made on the card, out of the two games."""
import json
import math
import os
import random
import struct
import zlib

from . import ui
from .mapmaker import _lz, _rgb
from .title import ease

FILE = "foes-1."                    # the pictures' files; another number whenever they are made anew
SHEETS = 0x00CFC0, 0x00D09F, 0x00D17E       # where Zelda's packed tiles are: bank, high and low byte
NAMES = {"kraid": "Kraid", "phantoon": "Phantoon", "draygon": "Draygon", "ridley": "Ridley", "mb": "Mother Brain",
         "armos": "the Armos Knights", "lanmo": "the Lanmolas", "moldorm": "Moldorm", "aga1": "Agahnim",
         "helma": "Helmasaur King", "arrghus": "Arrghus", "mothula": "Mothula", "blind": "Blind", "khold": "Kholdstare",
         "vitty": "Vitreous", "trinexx": "Trinexx", "ganon": "Ganon"}
METROID = "kraid", "phantoon", "draygon", "ridley", "mb"
CAMP = "camp", "hobo", "fire"       # (the sleeper under the bridge: camp.py)
FILES = tuple(NAMES) + ("camp", "rays", "heads")
# for the maps of the dungeons, out of the first picture of each: the square with its head (left, top, how large)
HEADS = {"armos": (29, 28, 32), "lanmo": (19, 77, 16), "moldorm": (30, 33, 32), "aga1": (0, 0, 32), "helma": (31, 78, 48),
         "arrghus": (0, 0, 54), "mothula": (0, 4, 64), "blind": (12, 1, 32), "khold": (0, 14, 32), "vitty": (26, 0, 32),
         "trinexx": (56, 96, 32)}
HEAD = 34                           # their size here, with a dark edge
RAYS, STEPS = (160, 120), 8         # behind what they won: its size; how many pictures until it is as it was
LIGHTS = 12                         # and those of the light under the bridge

_recipes = None


def recipes():
    global _recipes
    if _recipes is None:
        with open(os.path.join(ui.HERE, "data", "foes.pack"), "rb") as f:
            _recipes = json.loads(zlib.decompress(f.read()))
    return _recipes


def _unpack(d, i):
    """Super Metroid's packing"""
    out = bytearray()
    while d[i] != 0xFF:
        kind = d[i] >> 5
        if kind == 7:
            kind, n = d[i] >> 2 & 7, ((d[i] & 3) << 8 | d[i + 1]) + 1
            i += 2
        else:
            n = (d[i] & 31) + 1
            i += 1
        if kind == 0:
            out += d[i:i + n]
            i += n
        elif kind == 1:
            out += d[i:i + 1] * n
            i += 1
        elif kind == 2:
            out += (d[i:i + 2] * n)[:n]
            i += 2
        elif kind == 3:
            out += bytes([d[i] + k & 255 for k in range(n)])
            i += 1
        else:
            if kind < 6:
                at = d[i] | d[i + 1] << 8
                i += 2
            else:
                at = len(out) - d[i]
                i += 1
            turn = 255 if kind & 1 else 0
            for k in range(n):
                out.append(out[at + k] ^ turn)
        if len(out) > 0x10000:
            raise ValueError("not packed tiles")
    return bytes(out)


def _planes(d):
    """the 32 bytes of a tile -> 8 rows of colour numbers"""
    return [[d[y] >> k & 1 | (d[y + 1] >> k & 1) << 1 | (d[y + 16] >> k & 1) << 2 | (d[y + 17] >> k & 1) << 3
             for k in range(7, -1, -1)] for y in range(0, 16, 2)]


def make(name, z3, sm, most=None):
    """out of the two games as they are -> (w, h, RGBA): the pictures of one side by side; below them, as in a mirror.
    most: only so many of them"""
    what, zelda = recipes()[name], name not in METROID
    place = lambda a: (a >> 16 & 0x7F) << 15 | a & 0x7FFF
    rom = z3 if zelda else sm
    if zelda:
        sheets = [_lz(z3, place(int.from_bytes(bytes(z3[place(a) + n] for a in SHEETS), "big"))) for n in what["packs"]]
    else:
        sheets = [_unpack(sm, place(a)) for a in what["packs"]]
    inks = []
    for c in what["colors"]:
        if zelda:                           # (two halves, and the one between them never shows)
            half = [list(struct.unpack_from("<7H", rom, place(a))) if isinstance(a, int) else a for a in c]
            c = half[0] + [0] + half[1]
        elif isinstance(c, int):
            c = struct.unpack_from("<15H", rom, place(c))
        inks.append([None] + [_rgb(v) + b"\xff" for v in c])
    frames = what["frames"][:most]
    tiles, (w, h), n = {}, what["size"], len(frames)
    rows = [bytearray(w * n * 4) for _ in range(h)]

    def tile(src, t, turn, ink):
        if src < 0:
            px = _planes(rom[place(t):place(t) + 32])
        elif zelda:
            d = sheets[src][t * 24:t * 24 + 24]
            px = _planes(bytes(d[:16]) + b"".join(bytes((v, 0)) for v in d[16:]))
            if turn & 4:
                px = [[v and v | 8 for v in row] for row in px]
        else:
            px = _planes(sheets[src][t * 32:t * 32 + 32])
        px = px[::-1] if turn & 2 else px
        return [[inks[ink][v] for v in (row[::-1] if turn & 1 else row)] for row in px]
    for k, f in enumerate(frames):
        for i in range(0, len(f), 6):
            x, y, key = f[i], f[i + 1], tuple(f[i + 2:i + 6])
            px = tiles.get(key)
            if px is None:
                px = tiles[key] = tile(*key)
            for b, row in enumerate(px):
                if 0 <= y + b < h:
                    out, at = rows[y + b], (k * w + x) * 4
                    for a, v in enumerate(row):
                        if v and 0 <= x + a < w:
                            out[at + a * 4:at + a * 4 + 4] = v
    other = []
    for row in rows:
        px = memoryview(row).cast("I")
        other += [struct.pack("<%dI" % w, *px[k * w:k * w + w].tolist()[::-1]) for k in range(n)]
    return w * n, h * 2, b"".join(rows) + b"".join(other)


def heads(z3):
    """HEADS side by side, and gray below for those who are beaten: (w, h, RGBA)"""
    n, rows = HEAD - 2, [bytearray() for _ in range(HEAD * 2)]
    for name, (left, top, size) in HEADS.items():
        w, h, px = make(name, z3, None, 1)
        h //= 2

        def spot(x, y):                 # (as much as it covers of each of the square's own)
            x0, x1, y0, y1 = (v * size // n for v in (x, x + 1, y, y + 1))
            all_ = [(a, b) for b in range(y0, max(y1, y0 + 1)) for a in range(x0, max(x1, x0 + 1))]
            got = [px[i:i + 3] for i in (((b + top) * w + a + left) * 4 for a, b in all_
                                         if 0 <= a + left < w and 0 <= b + top < h) if px[i + 3]]
            return tuple(sum(c[k] for c in got) // len(got) for k in range(3)) if len(got) * 2 >= len(all_) else None
        cell = {(x, y): spot(x, y) for y in range(n) for x in range(n)}
        for y in range(HEAD):
            for x in range(HEAD):
                p = cell.get((x - 1, y - 1))
                edge = any(cell.get((x - 1 + a, y - 1 + b)) for a in (-1, 0, 1) for b in (-1, 0, 1))
                v = p and (p[0] * 19 + p[1] * 37 + p[2] * 7) // 100
                for row, c in ((rows[y], p), (rows[HEAD + y], p and (v, v, v))):
                    row += bytes(c) + b"\xff" if c else b"\x0b\x11\x16\xff" if edge else b"\0\0\0\0"
    return HEAD * len(HEADS), HEAD * 2, b"".join(rows)


def rays():
    """-> {"rays.z", "rays.s": the light that turns behind what they won, its pictures one below the other}"""
    (w, h), out = RAYS, {}
    at = []
    for y in range(h):
        for x in range(w):
            a, b = x - w / 2 + .5, (y - h * .42)
            far = math.hypot(a, b) / 92
            at.append((math.atan2(b, a) * 14, min(1, far)))
    for name, low, high in (("z", (10, 34, 20), (232, 196, 84)), ("s", (26, 12, 48), (120, 206, 232))):
        ramp = [bytes(round(p + (q - p) * i / 47) for p, q in zip(low, high)) + b"\xff" for i in range(48)]
        px = []
        for k in range(STEPS):
            turn = 2 * math.pi * k / STEPS
            for a, far in at:
                v = (1 - far) ** 1.6 * .75 + (.22 * (1 - far * .6) if math.sin(a + turn) > 0 else 0)
                px.append(ramp[min(47, int(v * 48))])
        out["rays." + name] = w, h * STEPS, b"".join(px)
    return out


def camp(z3):
    """the sleeper's place under the bridge as it looks from there: in the shade, with the water's light on it and the
    fire's -> {name: picture}"""
    w, h, px = make("camp", z3, None)
    h //= 2
    base = [px[i:i + 4] for i in range(0, w * h * 4, 4)]
    grass = bytes((72, 152, 72))
    edge = bytes((40, 96, 40))
    for a, b in ((24, 48), (152, 64), (72, 80), (120, 80)):         # (a row of grass that the game makes elsewhere)
        for y in range(8):
            for x in range(a, a + 16):
                rim = 4 + (x // 2 % 3 == 1)
                if not base[(b + y) * w + x][3]:
                    base[(b + y) * w + x] = (grass if y < rim else edge if y < rim + 2 else base[(b + 8) * w + x][:3]) + b"\xff"
    base = [p[:3] if p[3] else grass for p in base]
    fire, out = (128, 44), []
    water = [p[2] > p[0] + 50 and p[2] > p[1] for p in base]
    glow = [max(0, 1 - math.hypot(i % w - fire[0], (i // w - fire[1]) * 1.25) / 74) ** 1.4 for i in range(w * h)]
    for k in range(LIGHTS):
        t = 2 * math.pi * k / LIGHTS
        flick = 1 + .07 * math.sin(t * 3) + .05 * math.sin(t * 5 + 1)
        down = [1.7 * math.sin(y * .13 + t) + t for y in range(h)]
        across = [1.3 * math.sin(x * .11 - t) - t for x in range(w)]
        i = 0
        for y in range(h):
            for x in range(w):
                r, g, b = base[i]
                warm = min(1, glow[i] * flick)
                v = abs(math.sin(x * .21 + down[y]) + math.sin(y * .33 + across[x]))
                v = int((1 - v / .3) * 3 + 1) / 3 * (1 if water[i] else .3 * (1 - warm)) if v < .3 else 0
                out.append(bytes((min(255, int(r * (.40 + warm * .78) + 70 * v)), min(255, int(g * (.47 + warm * .54) + 105 * v)),
                                  min(255, int(b * (.66 + warm * .12) + 120 * v)), 255)))
                i += 1
    return {"camp": (w, h * LIGHTS, b"".join(out)), "hobo": make("hobo", z3, None), "fire": make("fire", z3, None)}


def pictures(name, z3, sm):
    """what the file of that name holds"""
    return {"heads": heads(z3)} if name == "heads" else rays() if name == "rays" else camp(z3) if name == "camp" else {"foe." + name: make(name, z3, sm)}


# ---- the fight ---------------------------------------------------------------

LOOKS = {"kraid": -1, "draygon": 1, "ridley": 1, "mb": 1}       # the way they look; the others to all sides, or to us
STAND = "kraid", "mb"               # on the ground: these don't fly
ALONE = "aga1", "ganon"             # nothing is left behind by these
BACK = "armos", "lanmo", "helma", "trinexx", "khold", "mb"      # their pictures run to the end and back
# seconds that the red pulse goes on, as it comes and as it falls, watched in the running games: half of it is the pulse's own
WAKES = {"kraid": 15.5, "phantoon": 13.3, "draygon": 24.6, "ridley": 5.5, "mb": 13.3, "armos": 4.3, "lanmo": 4.3, "aga1": 1.2,
         "blind": 11.2, "khold": 2.4, "mothula": 2.2, "trinexx": 2.2, "ganon": 5.7}
FALLS = {"kraid": 6, "phantoon": 17.2, "draygon": 10.9, "ridley": 8.5, "armos": .8, "lanmo": 3.9, "helma": 10.1,
         "vitty": 4.7, "khold": 5.7, "trinexx": 9.7}
SOON, FALL = .5, 4.3                # those without one; the others' fall
GRAYS, GRAY = 8, (52, 57, 61)       # the shades that take the map's colours away
COMES, GOES, FLEES = .9, 1.3, .7    # seconds: the map grays; it comes back as the boss goes down, or as they have left
RATE = 8                            # pictures of a boss a second


def begins(foe, now):
    """whether it is time for the boss to come out. foe: sync.Room.foe"""
    name, does, since, _ = foe
    return does != "falls" and now - since >= (WAKES.get(name, 2 * SOON) / 2 if does else SOON)


def ends(foe, now):
    return foe[1] == "falls" and now - foe[2] >= FALLS.get(foe[0], FALL) / 2


def gray():
    """-> the picture of the shades, one below the other: (w, h, RGBA)"""
    return 160, 120 * GRAYS, b"".join(bytes((*GRAY, 205 * (i + 1) // GRAYS)) * (160 * 120) for i in range(GRAYS))


class Fight:
    """a boss that goes about over the map"""
    def __init__(self, name, now, seed=None):
        self.name, self.since, self.over, self.fell = name, now, None, False
        self.still = False                  # the page beneath has the gray on it, and nothing there moves
        self.rand = random.Random(seed)
        self.size, self.n = recipes()[name]["size"], len(recipes()[name]["frames"])
        self.base = min(3, 205 / self.size[1], 330 / self.size[0])
        self.way = LOOKS.get(name, -1)
        self.at = None
        self.keys = []                      # where it goes: (when, x and y from the middle, -1 to 1 at the edges, how large)
        self.side = self.rand.choice((-1, 1))
        self._more(now)

    def leave(self, now, fell):
        if self.over is None:
            self.over, self.fell = now, fell

    def gone(self, now):
        return self.over is not None and now - self.over >= (GOES if self.fell else FLEES)

    def settled(self, now):
        """the map beneath is as gray as it gets"""
        return self.over is None and now - self.since >= COMES

    def _more(self, now):
        """the next turns: in from a side, about the map, and out again"""
        r, t = self.rand, self.keys[-1][0] if self.keys else now
        s, out = self.side, 2.3
        if self.name in STAND:                          # (up from below, along the edge, and down again)
            x = s * r.uniform(.2, .6)
            self.keys += [(t, x, 1, 1), (t + 1.6, x, 0, 1)]
            t += 1.6
            for _ in range(r.randint(2, 4)):
                x = max(-.75, min(.75, x + r.choice((-1, 1)) * r.uniform(.4, 1)))
                big = r.choice((1, 1, 1.1, 1.25))
                t += r.uniform(1.8, 2.8)
                self.keys += [(t, x, 0, big), (t + r.uniform(.3, 1), x, 0, big)]
                t = self.keys[-1][0]
            self.keys.append((t + 1.3, x, 1, 1))
            self.side = -s
            return
        big = r.choice((1, 1, .55, 1.5))                # (from afar, or close by)
        self.keys.append((t, s * out, r.uniform(-.6, .6), big))
        t += 1.5
        for k in range(r.randint(3, 6)):
            x, y = r.uniform(-.7, .7), r.uniform(-.55, .55)
            big = r.choice((.6, .85, 1, 1, 1.25, 2.1))
            if big > 2:                                 # (right up to the glass, and back)
                x, y = x * .3, y * .3
            self.keys.append((t, x, y, big))
            t += r.uniform(.9, 2)
        self.side = r.choice((-1, 1))
        self.keys.append((t + .2, -self.side * out if r.random() < .5 else self.side * out, r.uniform(-.8, .8), big if big < 2 else 1))
        self.side = -1 if self.keys[-1][1] < 0 else 1
        if r.random() < .6:                             # (it comes back on the other one)
            self.side = -self.side

    def _place(self, now):
        while self.keys[-1][0] <= now:
            self._more(now)
        while len(self.keys) > 1 and self.keys[1][0] <= now:
            self.keys.pop(0)
        a, b = self.keys[0], self.keys[1] if len(self.keys) > 1 else self.keys[0]
        k = ease((now - a[0]) / max(.01, b[0] - a[0]))
        if a[0] == b[0] or abs(a[1]) > 2 and abs(b[1]) > 2:
            k = 1
        x, y, s = (p + (q - p) * k for p, q in zip(a[1:], b[1:]))
        return x, y, s, b[1] - a[1]

    def shade(self, c, box, now):
        """the gray over the map"""
        k = min(1, (now - self.since) / COMES) if self.over is None else \
            1 - (now - self.over) / (GOES if self.fell else FLEES)
        i = math.ceil(max(0, min(1, k)) * GRAYS) - 1
        x, y, w, h = box
        for b in range(y, y + h, 120) if i >= 0 else ():
            for a in range(x, x + w, 160):
                c.image("gray", (0, 120 * i, 160, 120), a, b, 160, 120)

    def draw(self, c, box, now):
        """in the clip that holds: box, the map's"""
        t = now - self.since
        if self.over is None or not self.at:
            x, y, s, moves = self._place(now)
            look = LOOKS.get(self.name)
            if look and abs(moves) > .15:
                self.way = 1 if moves > 0 else -1
            self.at = x, y, s
        x, y, s = self.at
        flip = self.way != LOOKS.get(self.name, self.way)
        n = int(t * RATE)
        n = n % self.n if self.name not in BACK or self.n < 3 else (lambda k: min(k, 2 * self.n - 2 - k))(n % (2 * self.n - 2))
        gone = 0
        if self.over is not None:
            u = now - self.over
            gone = min(1, u / (GOES if self.fell else FLEES))
            if self.fell:                               # (it shudders, blinks, and is no more)
                x += .03 * math.sin(u * 60) * (1 - gone)
                if int(u * 20) % 2:
                    return
        w, h = self.size
        k = self.base * s * (1 if self.name in STAND else 1 - ease(gone) * .9)
        wide, tall = round(w * k), round(h * k)
        mx, my = box[0] + box[2] / 2, box[1] + box[3] / 2
        if self.name in STAND:
            low = max(y, ease(gone))
            left = mx + x * (box[2] - wide * .6) / 2 - wide / 2
            top = box[1] + box[3] - tall * (1 - low) + (0 if self.name == "kraid" else -4 * (1 - low))
        else:
            left = mx + x * (box[2] / 2 - 40 if abs(x) <= 1 else box[2] / 2) - wide / 2 + (x > 2) * wide / 2 - (x < -2) * wide / 2
            top = my + y * (box[3] / 2 - 30) - tall / 2 + 7 * math.sin(t * 2.6)
        if wide < 4 or tall < 4 or left >= box[0] + box[2] or left + wide <= box[0] or top >= box[1] + box[3] or top + tall <= box[1]:
            return
        c.image("foe." + self.name, (n * w, h if flip else 0, w, h), round(left), round(top), wide, tall)


# ---- what they won -----------------------------------------------------------

LASTS, OPENS = 5.5, .35
_SPARKS = [(i * 2.39996, 170 + i * 53 % 200, 5 + i * 7 % 8, i % 3) for i in range(34)]
_CRYSTAL = {2: 1, 0x10: 2, 0x40: 3, 0x20: 4, 4: 5, 1: 6, 8: 7}


def prize(kind, bit):
    """-> (what it is called, prizes.py's cells for it), or None"""
    if kind == 0 and bit in (1, 2, 4):
        return {4: ("Green Pendant", (0,)), 1: ("Red Pendant", (1,)), 2: ("Blue Pendant", (2,))}[bit]
    if kind == 0x40 and bit in _CRYSTAL:
        red = bit in (1, 4)
        return ("Red" if red else "Blue") + " Crystal %d" % _CRYSTAL[bit], (3 + red,)
    if kind == 0x80 and bit in (1, 2, 4, 8):
        n = bit.bit_length() - 1
        return METROID[n].title() + "'s Token", (12 + n,)
    return None


class Feat:
    """all over the panel: whom they beat, and what they got for it"""
    def __init__(self, now, foe=None, won=None, metroid=False):
        """foe: one of NAMES; won: prize()'s answer. The one that is shown large: the boss of Zebes, or Hyrule's prize"""
        self.since, self.foe, self.won, self.metroid, self.shut = now, foe, won, metroid, None
        self.large = foe if foe and (metroid or not won) else None

    def close(self, now):
        """touched"""
        if self.shut is None and now - self.since > .6:
            self.shut = now

    def covers(self, now):
        return self.shut is None and now - self.since < LASTS

    def draw(self, c, now, cells, table):
        """cells: prizes.py's pictures are there; table: the letters of the game -> whether there is more to come"""
        from . import fanfare, mapmaker
        t = now - self.since
        shut = self.shut if self.shut is not None else self.since + LASTS
        if now >= shut + OPENS:
            return False
        k = min(ease(t / OPENS), 1 - ease((now - shut) / OPENS))
        half = round(ui.H / 2 * k)
        if half < 1:
            return True
        c.clip(0, ui.H // 2 - half, ui.W, 2 * half)
        which = "s" if self.metroid else "z"
        c.th = ui.METROID if self.metroid else ui.ZELDA
        c.image("rays." + which, (0, int(t * 12) % STEPS * RAYS[1], *RAYS), 0, 0, ui.W, ui.H)
        far = 1 - (1 - min(1, max(0, t - .25) / 1.4)) ** 3
        for angle, reach, size, n in _SPARKS:
            left = size * (1 - (t - .25) / 1.7)
            if left >= 1 and t > .25:
                x, y = 320 + math.cos(angle) * far * reach * 1.5, 185 + math.sin(angle) * far * reach
                c.rect(round(x - left / 2), round(y - left / 2), round(left), round(left), (ui.GOLD, c.th.lit, ui.INK)[n])
        pop = ease((t - .2) / .45)
        pop = pop * (1 + .25 * math.sin(math.pi * min(1, max(0, t - .2) / .6)))
        bob = 5 * math.sin(t * 2.4)
        if self.large:
            w, h = recipes()[self.large]["size"]
            n = len(recipes()[self.large]["frames"])
            s = min(4, 270 / h, 420 / w) * pop
            i = int(t * RATE) % n if self.large not in BACK or n < 3 else min(int(t * RATE) % (2 * n - 2), 2 * n - 2 - int(t * RATE) % (2 * n - 2))
            if s * h >= 4:
                y = 300 - h * s if self.large in STAND else 168 + bob - h * s / 2
                c.image("foe." + self.large, (i * w, 0, w, h), round(320 - w * s / 2), round(y), round(w * s), round(h * s))
        elif self.won and cells:
            self._cell(c, 320, 168 + bob, 2 * round(108 * pop), self.won[1])
        c.rect(0, 318, ui.W, 162, ui.BLACK)
        c.rect(0, 318, ui.W, 4, ui.GOLD)
        c.rect(0, 322, ui.W, 158, c.th.panel)
        head, name = ("You beat", NAMES[self.large]) if self.large else ("You got the", self.won[0])
        name = name[0].upper() + name[1:]
        c.menu(320, 334, head, c.th.tint, "c")
        self._name(c, fanfare, mapmaker, name, which, table)
        if self.large and self.won:
            text = "You got the " + self.won[0]
            wide = ui.width(text, 18, 1)
            if cells:
                self._cell(c, 320 - wide / 2 - 8, 446, 44, self.won[1])
            c.mid(320 + 20, 430, 32, text, 18, ui.INK, 1, "c")
        elif self.foe and not self.large:
            c.mid(320, 430, 32, "You beat " + NAMES[self.foe], 18, ui.INK, 1, "c")
        c.unclip()
        return True

    @staticmethod
    def _cell(c, x, y, big, cells):
        if big >= 2:
            c.image("prizes", (cells[0] * 18, 0, 18, 18), round(x - big / 2), round(y - big / 2), big, big)

    @staticmethod
    def _name(c, fanfare, mapmaker, name, which, table):
        own = fanfare._own(name, which, table, 590)
        if not own:
            size = next((n for n in range(44, 18, -2) if ui.width(name, n, 1) <= 600), 18)
            return c.mid(320, 360, 62, name, size, ui.INK, 1, "c")
        k, lines = own
        tall = mapmaker.CELL[which][1] * k
        for n, s in enumerate(lines):
            x, y = round(320 - k * fanfare._wide(s, table) / 2), 391 + round((n - len(lines) / 2) * tall)
            for ch in s:
                if ch == " ":
                    x += 5 * k
                    continue
                at, w = table[ch]
                c.image("map.text." + which, (at, 0, w, tall // k), x, y, w * k, tall)
                x += (w - 1) * k
