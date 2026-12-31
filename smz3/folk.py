"""The people of Hyrule on a room's map, as they stand and move in the running game: each frame the game notes which tiles are
to show where; those near one of them are his. The tiles themselves are read out of the game's file. And the fairies' magic,
which goes over the touch screen as one of them heals Link."""
import collections
import math
import random
import struct
import time

from . import bird, logic
from .mapmaker import _lz, _rgb
from .ui import H, W

# the game's numbers for them: the hen, the wise men, the smiths, the ill boy, those who tell something, the brothers, the
# keepers of shops and games, the witch, the bat, the fairies and their pond, the priest, Zelda, the old man, the good bee...
KINDS = frozenset((0x0B, 0x16, 0x1A, 0x1F, 0x28, 0x29, 0x2A, 0x2B, 0x2C, 0x2E, 0x2F, 0x30, 0x31, 0x32, 0x34, 0x35, 0x36, 0x39, 0x3A,
                   0x3C, 0x3D, 0x65, 0x72, 0x73, 0x75, 0x76, 0x78, 0xAB, 0xAD, 0xB2, 0xB5, 0xB6, 0xB7, 0xB9, 0xBB, 0xBC, 0xC8, 0xE3, 0xE9))
FAIRY, QUEEN, POND, HEN = 0xE3, 0xC8, 0x72, 0x0B
SINGLE = FAIRY, HEN                 # one tile is all of her: as two pass each other, both may be taken for the one's
WIDE = QUEEN, POND                  # (they are larger)
# in the work RAM: what shows, in two parts; where all that moves is; how high, and which kind and state; the colours; the
# tiles' sheets; how far the picture is along; where in the first of these Link's own begin
SHOWN = (0x7E0800, 0x200), (0x7E0A00, 0x20)
PLACES, HEIGHTS, KIND, STATE = (0x7E0D00, 0x40), (0x7E0F70, 0x10), (0x7E0E20, 0x10), (0x7E0DD0, 0x10)
COLORS, SHEETS, ALONG, LINK, ROOM = (0x7EC600, 0x100), (0x7EC2FC, 4), (0x7E00E2, 8), (0x7E0352, 2), (0x7E00A0, 2)
PARTS = SHOWN + (PLACES, HEIGHTS, KIND, STATE, COLORS, SHEETS, ALONG, LINK, ROOM)
OWN = 12                            # how many of what shows may be Link's
ALWAYS = (0x73, 8), (0x7D, 8), (0x79, 0), (0x7A, 0)         # the first four sheets: which, and which half of the colours
OUTDOORS = 0x74                     # what is in the second place there, the only one asked for by sheets None
LATER = 0x73, (0x52, 0x53, 0x5A, 0x5B)     # and of the others, by their numbers in SHEETS: in the last place these have the other half
PLAIN = range(0x73, 0x7F)           # those that aren't packed
SHADOWS = 0x6C, 0x38                # the tiles of what lies on the ground beneath one who flies: a picture of its own
SPARKS = 0x80, 0x83, 0xB7, 0xC7     # those of the stars about the great fairy, never twice in the same places: one picture for each kind
KEEPS = 60                          # pictures

TURNS, TURN = (3, 2, 0, 1), 4 / 60  # how the portal's picture is turned, one after the other, and for how long
HEALS = (0x7EF372, 1)               # how much of his hearts is still to fill


class Tiles:
    """the game's tiles, out of its file"""
    def __init__(self, path):
        self.path, self.sheets = path, {}

    def sheet(self, n):
        if n not in self.sheets:
            with open(self.path, "rb") as f:
                def at(addr, k):
                    f.seek(logic._at(addr))
                    return f.read(k)
                bank, high, low = (at(a + n, 1)[0] for a in bird.SHEETS)
                d = at(bank << 16 | high << 8 | low, 0x800)
            self.sheets[n] = d[:0x600] if n in PLAIN else bytes(_lz(d, 0))
        return self.sheets[n]

    def tile(self, t, sheets):
        """number t of the 512 that show -> eight rows of colours, 0 where it is clear"""
        n, half = (OUTDOORS, 8) if sheets is None else ALWAYS[t >> 6] if t < 0x100 else (sheets[t >> 6 & 3] + LATER[0], 8 * (t >= 0x1C0 and sheets[3] in LATER[1]))
        d = self.sheet(n)[(t & 63) * 24:][:24]
        if len(d) < 24:
            raise ValueError("no such tile")
        rows = [[d[2 * y] >> k & 1 | (d[2 * y + 1] >> k & 1) << 1 | (d[16 + y] >> k & 1) << 2 for k in range(7, -1, -1)]
                for y in range(8)]
        return [[v and v + half for v in r] for r in rows]

    def put(self, shown, sheets, colors):
        """[(x, y, tile, colours, turned: 1 across, 2 down, whether it is one of 16)], the first on top -> {(x, y): RGBA}"""
        out, inks = {}, {}
        for x, y, t, p, turned, large in reversed(shown):
            if p not in inks:
                inks[p] = [bytes((*_rgb(c), 255)) for c in struct.unpack_from("<16H", colors, p * 32)]
            n = 1 + large
            for ty in range(n):
                for tx in range(n):
                    rows = self.tile((t & 0x100) | (t + tx + ty * 16) & 0xFF, sheets)
                    a, b = (n - 1 - tx if turned & 1 else tx) * 8, (n - 1 - ty if turned & 2 else ty) * 8
                    for j, r in enumerate(rows):
                        for i, v in enumerate(r):
                            if v:
                                out[x + a + (7 - i if turned & 1 else i), y + b + (7 - j if turned & 2 else j)] = inks[p][v]
        return out


def picture(px):
    """{(x, y): RGBA} -> (the left, the top, w, h, RGBA), with a dark edge all round"""
    for x, y in list(px):
        for q in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            px.setdefault(q, b"\x0b\x11\x16\xff")
    x0, y0 = min(x for x, _ in px), min(y for _, y in px)
    w, h = max(x for x, _ in px) + 1 - x0, max(y for _, y in px) + 1 - y0
    return x0, y0, w, h, b"".join([px.get((x0 + x, y0 + y), bytes(4)) for y in range(h) for x in range(w)])


def split(got):
    """what lies at PARTS -> {number of one of KINDS: (its kind, x and y in the room, what shows of it, whether it is on the
    screen)}. What shows goes to whom it is nearest, enemies too: (from his place, as Tiles.put() has it)"""
    shown, size = got[SHOWN[0]], got[SHOWN[1]]
    p, z, kind, state = got[PLACES], got[HEIGHTS], got[KIND], got[STATE]
    cx, _, cy = struct.unpack("<HHH", got[ALONG][:2] + b"\0\0" + got[ALONG][6:8])
    own = struct.unpack("<H", got[LINK])[0] // 4
    there, parts = {}, collections.defaultdict(list)
    for i in range(16):
        if state[i]:
            x, y = p[0x10 + i] | p[0x30 + i] << 8, p[i] | p[0x20 + i] << 8
            there[i] = x, y, (x - cx + 0x8000 & 0xFFFF) - 0x8000, (y - cy + 0x8000 & 0xFFFF) - 0x8000, z[i]
    for n in range(128):
        x, y, t, a = shown[n * 4:n * 4 + 4]
        if own <= n < own + OWN or 0xE8 <= y <= 0xF0:
            continue
        more = size[n >> 2] >> (n & 3) * 2
        x, y, large = x - 256 * (more & 1), y - 256 * (y > 0xF0), more >> 1 & 1
        near = None
        for i, (_, _, sx, sy, up) in there.items():
            half = 4 + 4 * large
            wide = 2 if kind[i] in WIDE else 1
            far = max(abs(x + half - sx - 8) / wide, min(abs(y + half - sy - 8 + up), abs(y + half - sy - 8)) / (1.3 * wide))
            if far <= 20 and (near is None or far < near[0]):
                near = far, i, sx, sy
        if near:
            _, i, sx, sy = near
            parts[i].append((x - sx, y - sy, t | (a & 1) << 8, a >> 1 & 7, a >> 6, large))
    return {i: (kind[i], q[0] & 511, q[1] & 511, tuple(parts[i]), -16 < q[2] < 256 and -16 < q[3] < 224)
            for i, q in there.items() if kind[i] in KINDS}


class Folk:
    """path: the game's file; have(name, picture or None): a picture is there, or goes"""
    def __init__(self, path, have):
        self.tiles, self.have = Tiles(path), have
        self.kept, self.n = collections.OrderedDict(), 0        # what shows, its sheets and colours -> its name and box
        self.room, self.rows, self.bad = None, {}, False

    def look(self, emu, room, got=None):
        """at those in this room of the game -> self.rows: {number: (its kind, its pictures' names and boxes, x and y, those
        before, when)}. got: what was read already"""
        if not got or any(p not in got for p in PARTS):
            got = emu.read_all(list(PARTS))
        if struct.unpack("<H", got[ROOM])[0] & 0x1FF != room:
            return
        self.seen(split(got), got[SHEETS], got[COLORS], room, time.monotonic())

    def seen(self, folk, sheets, colors, room, now):
        old, rows = self.rows if room == self.room else {}, {}
        for i, (kind, x, y, shown, near) in folk.items():
            was = old.get(i)
            if was and was[0] != kind:
                was = None
            if shown:                       # (how high she flies over it is no other picture)
                low = [s for s in shown if s[2] in SHADOWS]
                if kind in SINGLE:
                    each = [[s] for s in low + [s for s in shown if s not in low]]
                else:
                    stars = [s for s in shown if s[2] in SPARKS] if kind == QUEEN else []
                    each = [low, [s for s in shown if s not in low and s not in stars]] + [[s] for s in reversed(stars)]
                pics = tuple(filter(None, (self._picture(those, sheets, colors) for those in each if those)))
            else:
                pics = was and not near and was[1]
            if pics:                        # (who is off the screen shows as he was last seen)
                rows[i] = kind, pics, (x, y), was[2] if was and math.dist(was[2], (x, y)) < 24 else (x, y), now
        self.room, self.rows = room, rows

    def _picture(self, shown, sheets, colors):
        """-> its name, and where it goes from his place: left, top, w, h"""
        x0, y0 = min(s[0] for s in shown), min(s[1] for s in shown)
        shown = tuple((s[0] - x0, s[1] - y0) + tuple(s[2:]) for s in shown)
        used = b"".join(colors[p * 32:p * 32 + 32] for p in sorted({s[3] for s in shown}))
        key = shown, bytes(sheets), used
        if key in self.kept:
            self.kept.move_to_end(key)
            name, x, y, w, h = self.kept[key]
            return name, x + x0, y + y0, w, h
        px = self.tiles.put(shown, sheets, colors)
        if not px:
            return None
        x, y, w, h, data = picture(px)
        self.n += 1
        one = self.kept[key] = "folk.%d" % self.n, x, y, w, h
        self.have(one[0], (w, h, data))
        while len(self.kept) > KEEPS:
            self.have(self.kept.popitem(last=False)[1][0], None)
        return one[0], x + x0, y + y0, w, h

    def leave(self):
        self.room, self.rows = None, {}

    def portal(self, emu):
        """the mirror's portal in its four turns, side by side, small and then twice as large below -> (w, h, RGBA)"""
        colors = emu.read_all([COLORS])[COLORS]
        small = [self.tiles.put([(0, 0, 0x4C, 2, turned, 1)], None, colors) for turned in TURNS]
        w, h, out = 4 * 32, 48, bytearray(4 * 32 * 48 * 4)
        for n, px in enumerate(small):
            for y0, side in ((0, 1), (16, 2)):
                for (x, y), c in px.items():
                    for k in range(side * side):
                        at = ((y0 + y * side + k // side) * w + n * 16 * side + x * side + k % side) * 4
                        out[at:at + 4] = c
        return w, h, bytes(out)

    def look_at(self, emu, make):
        """make(the game's tiles, the colours they have now)"""
        return make(self.tiles, emu.read_all([COLORS])[COLORS])

    def fairies(self, emu):
        """what Magic shows, in the colours they have now -> (w, h, RGBA)"""
        got = emu.read_all([COLORS])
        return cast(self.tiles, got[COLORS])


# ---- the magic --------------------------------------------------------------

SMALL, LARGE = 72, 136              # a cell of the fairy, and of the great one; two of each, then the stars
STAR = 34
STARS = (255, 170, 220), (255, 226, 130), (150, 220, 255), (255, 255, 255)
LASTS = 2.6, 4.2                    # seconds, for the fairy and for the great one
QUEENS = 0x39, 0x36                 # her sheets, in the third and the fourth place


def cast(tiles, colors):
    """-> (w, h, RGBA): the great fairy twice, the fairy twice, her stars"""
    w, h = 2 * LARGE + SMALL + STAR, LARGE + 8
    out = bytearray(w * h * 4)

    def lay(px, x0, y0):
        for (x, y), c in px.items():
            if 0 <= x0 + x < w and 0 <= y0 + y < h:
                at = ((y0 + y) * w + x0 + x) * 4
                out[at:at + 4] = c

    def grown(px, n, times):
        for _ in range(times):
            px, n = bird._twice(px, n), n * 2
        for x, y in list(px):
            for q in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                px.setdefault(q, b"\x0b\x11\x16\xff")
        return px
    sheets = bytes((0, 0) + QUEENS)
    for n, t in enumerate((0x18C, 0x18E)):
        px = tiles.put([(4, 0, t, 5, 0, 1), (12, 0, t, 5, 1, 1), (4, 16, t + 32, 5, 0, 1), (12, 16, t + 32, 5, 1, 1)], sheets, colors)
        lay(grown(px, 32, 2), n * LARGE + 4, 4)
    for n, t in enumerate((0xEA, 0xEC)):
        lay(grown(tiles.put([(0, 0, t, 4, 0, 1)], sheets, colors), 16, 2), 2 * LARGE + 4, n * SMALL + 4)
    mid = STAR / 2 - .5
    for n, ink in enumerate(STARS):         # four rays, and a glow about the middle
        for y in range(STAR):
            for x in range(STAR):
                a, b = abs(x - mid) / mid, abs(y - mid) / mid
                v = max(0, 1 - (a ** .5 + b ** .5) ** 2) * 2.6 + max(0, .55 - math.hypot(a, b)) * .9
                if v > .02:
                    white = min(1, max(0, v - .8))
                    lay({(x, y): bytes([round(c + (255 - c) * white) for c in ink] + [round(255 * min(1, v))])},
                        2 * LARGE + SMALL, n * STAR)
    return w, h, bytes(out)


class Magic:
    """as a fairy heals Link: she flies across the touch screen and leaves a trail of stars; the great one shows herself in its
    middle, stars wind about her, and it rains stars"""
    def __init__(self, now, great, seed=None):
        r = random.Random(seed)
        self.since, self.great = now, great
        self.side = r.choice((-1, 1))
        self.high = r.uniform(-30, 30)
        self.rain = [(r.uniform(0, 1), r.uniform(.2, 2.9 if great else 1.6), r.uniform(.5, 1.1), r.randrange(4), r.uniform(10, 30))
                     for _ in range(70 if great else 26)]

    def gone(self, now):
        return now - self.since >= LASTS[self.great]

    def _way(self, t):
        """where the fairy is: in from one side, around in a loop, and out over the top at the other"""
        u = t / 1.7
        x = -60 + (W + 120) * u - math.sin(2 * math.pi * u) * 150
        y = H * (.66 - .5 * u ** 2) + self.high - (1 - math.cos(2 * math.pi * u)) * 75
        return (x if self.side > 0 else W - x), y

    @staticmethod
    def _star(c, x, y, n, size):
        size = round(size)
        if size > 3:
            c.image("fairy", (2 * LARGE + SMALL, n * STAR, STAR, STAR), round(x - size / 2), round(y - size / 2), size, size, True)

    def draw(self, c, now):
        """-> whether there is more to come"""
        t = now - self.since
        if self.gone(now):
            return False
        for x, at, lasts, n, size in self.rain:     # they twinkle as they sink
            u = (t - at) / lasts
            if 0 < u < 1:
                self._star(c, x * W, (x * 7.3 % 1) * H * .8 + 90 * u, n, size * math.sin(math.pi * u) * 1.4)
        if self.great:
            self._queen(c, t)
            return True
        for k in range(int(min(t, 1.75) / .022) + 1):
            age = t - k * .022
            if age < .8:
                x, y = self._way(k * .022)
                a = k * 2.4
                self._star(c, x + math.cos(a) * 30 * age + math.sin(a * 3) * 7, y + math.sin(a) * 24 * age + 80 * age * age,
                           k % 4, (12 + k * 7 % 17) * (1 - age / .8))
        if t < 1.75:
            x, y = self._way(t)
            self._fairy(c, x, y, t, 72)
        return True

    @staticmethod
    def _fairy(c, x, y, t, size):
        c.image("fairy", (2 * LARGE, SMALL * (int(t * 12) % 2), SMALL, SMALL), round(x - size / 2), round(y - size / 2), size, size,
                size != SMALL)

    def _queen(self, c, t):
        last = LASTS[1]
        k = min(1, t / .45, (last - t) / .45)
        k = max(0, k * k * (3 - 2 * k))
        mx, my = W / 2, H / 2 - 24 + 8 * math.sin(t * 2.4)
        for arm in range(3):                # stars wind outwards
            for n in range(14):
                u = (n / 14 + t * .45) % 1
                a = arm * 2.0944 + u * 5 + t * 1.3
                far = 40 + 250 * u
                self._star(c, mx + math.cos(a) * far, my + math.sin(a) * far * .72, (n + arm) % 4, 30 * k * math.sin(math.pi * u) + 1)
        size = round(1.35 * LARGE * k)
        if size > 8:
            c.image("fairy", (LARGE * (int(t * 5) % 2), 4, LARGE, LARGE), round(mx - size / 2), round(my - size / 2), size, size, True)
        for n in range(3):                  # and three of the small ones fly around her
            a = n * 2.0944 - t * 1.9
            self._fairy(c, mx + math.cos(a) * 190 * k, my + math.sin(a) * 110 * k, t + n * .03, max(1, round(58 * k)))
