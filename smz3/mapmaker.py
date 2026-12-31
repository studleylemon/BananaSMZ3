"""Draws the maps out of the owner's two games and keeps them on the card. A program of its own, so that
neither the panel nor the game waits for it:  python3 -m smz3.mapmaker FOLDER Z3 MEMBER SM MEMBER
It reads room numbers (hex) wanted next from its input, says what is ready on its output, and ends when its
input does.

The two worlds and Super Metroid's areas are decoded here. A dungeon's or a cave's room is drawn by the game's
own code, run by z3cpu: the tables that say how are the game's."""
import base64
import json
import os
import select
import shutil
import struct
import sys
import zlib

from . import icons, rom, ui
from .z3cpu import C, D_, I, M, N, V, X, Z, Cpu

VERSION = "3"               # of the pictures: a folder of its own for each
SIZES = (384, 192, 128, 64)     # a room's pictures: 6, 3, 2 and 1 pixels a tile
WORLD = "world-5"           # the maps' file, and another number whenever something is added to it
OPENED = "chests-1"          # the opened chests' file
GATES, FLOOR = "gates-1", 99  # the opened doors' and walls'; and which of PLACES["gates"] is a floor that can be bombed
MENUS = "menus-3"           # the item screens' file; another number whenever menus.py lays them out anew
with open(os.path.join(ui.HERE, "data", "places.json"), encoding="utf-8") as _f:
    PLACES = json.load(_f)
_masks = None


def mask(room):
    """Which of the room's 64x64 tiles are outside its walls: 512 bytes, a bit each, or None"""
    global _masks
    if _masks is None:
        _masks = zlib.decompress(base64.b64decode(PLACES["masks"]))
    at = room * 512
    return _masks[at:at + 512] if at + 512 <= len(_masks) else None


def is_out(m, x, y):
    return m is not None and m[y * 8 + (x >> 3)] >> (x & 7) & 1


# ---- files -----------------------------------------------------------------

def pack(images):
    """{name: (w, h, RGBA)}"""
    out = [struct.pack("<H", len(images))]
    for n, (w, h, px) in images.items():
        n = n.encode()
        out += [struct.pack("<HHH", len(n), w, h), n, px]
    return zlib.compress(b"".join(out), 3)


def unpack(data):
    d, at, out = zlib.decompress(data), 2, {}
    for _ in range(struct.unpack_from("<H", d)[0]):
        k, w, h = struct.unpack_from("<HHH", d, at)
        n = d[at + 6:at + 6 + k].decode()
        at += 6 + k
        out[n] = w, h, d[at:at + w * h * 4]
        if len(out[n][2]) != w * h * 4:
            raise ValueError("a picture cut short")
        at += w * h * 4
    return out


def folder(store_folder):
    return os.path.join(store_folder, "maps", VERSION)


def _keep(path, images):
    with open(path + ".new", "wb") as f:
        f.write(pack(images))
    os.replace(path + ".new", path)


# ---- the two worlds, the areas, the chests ----------------------------------

def _rgb(c):
    return bytes([(c >> s & 31) << 3 | (c >> s & 31) >> 2 for s in (0, 5, 10)])


def _tile(d, at):
    """a 4-colour-plane tile -> 8 rows of 8 colour numbers"""
    out = []
    for y in range(8):
        a, b, c, e = d[at + 2 * y], d[at + 2 * y + 1], d[at + 16 + 2 * y], d[at + 17 + 2 * y]
        out.append([a >> k & 1 | (b >> k & 1) << 1 | (c >> k & 1) << 2 | (e >> k & 1) << 3 for k in range(7, -1, -1)])
    return out


def world(z3, dark):
    """The game's own world map, 264x264: the world is 256 of it, four pixels in"""
    colors = [_rgb(c) + b"\xff" for c in struct.unpack_from("<128H", z3, 0x55B39 + 256 * dark)]
    m = [bytearray(64) for _ in range(64)]
    for i in range(4096):
        q = i >> 10
        m[(q >> 1) * 32 + (i >> 5 & 31)][(q & 1) * 32 + (i & 31)] = z3[0x54739 + i]
    for i in range(1024 if dark else 0):
        m[16 + (i >> 5)][16 + (i & 31)] = z3[0x55739 + i]
    out = []
    for y in range(124, 388):
        row = m[y >> 3]
        line = b"".join(z3[0xC4000 + t * 64 + (y & 7) * 8:][:8] for t in row)
        out += [colors[v & 127] for v in line[124:388]]
    return 264, 264, b"".join(out)


def area(sm, n):
    """One of Super Metroid's area maps, 512x256: a room's cell is 8 pixels"""
    lo = lambda a: (a >> 16 & 0x7F) << 15 | a & 0x7FFF
    colors = [b"\0\0\0\0"] + [_rgb(c) + b"\xff" for c in struct.unpack_from("<15H", sm, lo(0xB6F000) + 66)]
    # (the pink of a room walked through, in the panel's own purple)
    colors = [bytes((58, 38, 84, 255)) if c[3] and c[0] > 180 and c[1] < 100 and c[2] > 90 else c for c in colors]
    p = lo(0x82964A) + n * 3
    cells = struct.unpack_from("<2048H", sm, lo(sm[p] | sm[p + 1] << 8 | sm[p + 2] << 16))
    kept, rows = {}, []
    for cy in range(32):
        line = [cells[cy * 32 + x % 32 + (x >> 5) * 1024] for x in range(64)]
        for w in line:
            if w not in kept:
                t = _tile(sm, lo(0xB68000) + (w & 1023) * 32)
                t = t[::-1] if w >> 15 else t
                kept[w] = [b"".join(colors[v] for v in (r[::-1] if w >> 14 & 1 else r)) for r in t]
        rows += [b"".join(kept[w][y] for w in line) for y in range(8)]
    return 512, 256, b"".join(rows)


SIGNS = {"save": (0, 8), "map": (8, 8), "energy": (16, 8), "missile": (24, 8), "ship": (32, 16)}      # x, width


def signs(sm):
    """what Super Metroid's own map marks its stations and the ship with, side by side"""
    at, out = (0xB6 & 0x7F) << 15, [[] for _ in range(8)]
    for n, tile in enumerate((0x8D, 0x8E, 0x8C, 0x8B, 0x8F, 0x8F)):
        shades, flip = 15 if n else 10, n == 5          # (the ship is one half, twice)
        colors = [b"\0\0\0\0"] + [_rgb(c) + b"\xff" for c in struct.unpack_from("<15H", sm, at + 0x7002 + shades * 32)]
        for y, r in enumerate(_tile(sm, at + 0x4000 + tile * 32)):
            out[y] += [colors[v] for v in (r[::-1] if flip else r)]
    return 48, 8, b"".join(b"".join(r) for r in out)


def station(sm):
    """the machine in the map stations with its green screen, large and at half the size, with a dark line around: out
    of the room that has it, whose blocks lie in the ROM packed"""
    table, tiles, colors, level = (icons.unpack(sm, at) for at in (0x21227B, 0x20060B, 0x213C9C, 0x2703C3))
    colors = [tuple(_rgb(c)) for c in struct.unpack_from("<128H", colors)]
    px = [[None] * 64 for _ in range(48)]
    for by in range(3):                             # its blocks, of which the first 256 are every room's
        for bx in range(4):
            v, = struct.unpack_from("<H", level, 2 + ((9 + by) * 16 + 3 + bx) * 2)
            if v & 1023 in (0xFF, 0x14A, 0x147):    # nothing there; its foot
                continue
            for q in range(4):
                t, = struct.unpack_from("<H", table, ((v & 1023) - 256) * 8 + (q ^ (v >> 10 & 3)) * 2)
                if (t & 1023) * 32 >= len(tiles):       # (a clear one)
                    continue
                rows = _tile(tiles, (t & 1023) * 32)
                rows = rows[::-1] if (t >> 15) ^ (v >> 11 & 1) else rows
                for y, r in enumerate(rows):
                    for x, c in enumerate(r[::-1] if (t >> 14 ^ v >> 10) & 1 else r):
                        if c:
                            px[by * 16 + q // 2 * 8 + y][bx * 16 + q % 2 * 8 + x] = colors[(t >> 10 & 7) * 16 + c]
    half = [[None] * 32 for _ in range(24)]
    for y in range(24):
        for x in range(32):
            four = [p for p in (px[y * 2 + a][x * 2 + b] for a in (0, 1) for b in (0, 1)) if p]
            if len(four) > 1:
                half[y][x] = tuple(sum(c) // len(four) for c in zip(*four))
    w, h, out = STATION[0] + STATION[2], STATION[1], bytearray()
    for y in range(h):
        for pic, wide, left in ((px, STATION[0], 9), (half, STATION[2], 4)):
            there = lambda x, y: 0 <= y < len(pic) and 0 <= x < len(pic[0]) and pic[y][x]
            for x in range(wide):
                a, b = x - 1 + left, y - 1
                p = there(a, b)
                edge = any(there(a + i, b + j) for i in (-1, 0, 1) for j in (-1, 0, 1))
                out += bytes(p) + b"\xff" if p else b"\x0b\x11\x16\xff" if edge else b"\0\0\0\0"
    return w, h, bytes(out)


def letters(sm):
    """the capitals Super Metroid writes its areas' names with, side by side, 8x8 each"""
    at, rows = ((0x9A & 0x7F) << 15) + 0x3200 + 0xE0 * 16, []
    for y in range(8):
        for n in range(26):
            a, b = sm[at + n * 16 + y * 2:][:2]
            rows += [b"\0\0\0\0" if (a & b) >> x & 1 else b"\xe8\xf8\xf8\xff" for x in range(7, -1, -1)]
    return 26 * 8, 8, b"".join(rows)


Z_TEXT = {ch: r * 16 + n for r, line in enumerate(("ABCDEFGHIJKLMNOP", "QRSTUVWXYZ -.,", "abcdefghijklmnop", "qrstuvwxyz  !?'", "0123456789",
          "   +")) for n, ch in enumerate(line) if ch != " "}         # A Link to the Past's letters: 16 in a row of its tiles
S_TEXT = dict({chr(65 + n): 0xE0 + n for n in range(26)}, **{ch: n for n, ch in enumerate("1234567890")})
S_TEXT.update({"-": 0xCF, ".": 0xFA, ",": 0xFB, "'": 0xFD, "?": 0xFE, "!": 0xFF})       # and Super Metroid's
CELL = {"z": (10, 18), "s": (10, 10)}       # of each in the picture, with the dark line around it


def text(which, data, at):
    """the letters a game tells of its items with, white with a dark line around, side by side in the order of the table"""
    table, (w, h) = {"z": Z_TEXT, "s": S_TEXT}[which], CELL[which]
    cells = []
    for n in table.values():
        lit = set()
        for y in range(h - 2):
            tile = n // 16 * 32 + n % 16 + y // 8 * 16 if which == "z" else n
            a, b = data[at + tile * 16 + y % 8 * 2:][:2]
            a, b = (b, a) if which == "s" and n < 10 else (a, b)        # (its digits have the two colours swapped)
            lit |= {(x, y) for x in range(8) if (a & ~b) >> 7 - x & 1}
        left = min((x for x, _ in lit), default=0)          # (each begins at its cell's left)
        cells.append({(x - left, y) for x, y in lit})
    near = [(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
    out = b"".join(b"\xff\xff\xff\xff" if (x - 1, y - 1) in c else b"\x06\x0a\x0c\xff"
                   if any((x - 1 + i, y - 1 + j) in c for i, j in near) else b"\0\0\0\0"
                   for y in range(h) for c in cells for x in range(w))
    return w * len(cells), h, out


def spread(which, picture):
    """{letter: (its place in text()'s picture, how wide it is with its line)}"""
    (cw, _), (w, h, px) = CELL[which], picture
    return {ch: (n * cw, max((x + 1 for x in range(cw) if any(px[(y * w + n * cw + x) * 4 + 3] for y in range(h))), default=0))
            for n, ch in enumerate({"z": Z_TEXT, "s": S_TEXT}[which])}


def z_text():
    """A Link to the Past's letters in English: the Japanese game lacks them, samus.link's patch brings them"""
    with open(os.path.join(ui.HERE, "data", "zsm.ips.gz"), "rb") as f:
        whole = bytearray(0x600000)
        rom.apply_ips(whole, rom.gunzip(f.read()))
    return text("z", whole, 0x532000)


def _lz(d, i):
    """A Link to the Past's packing, as its tile sheets use it"""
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
            at = d[i] | d[i + 1] << 8
            i += 2
            for k in range(n):
                out.append(out[at + k])
        if len(out) > 0x10000:
            raise ValueError("not packed tiles")
    return out


_MINI = ((".gRRggRRg.", "gRRRggRRRg", "gRrrggrrRg", "gggGWWGggg", "gRRgWkgRRg", "gRRRggRRRg", "gRRRRRRRRg",
          "gggggggggg"),
         (".gggggggg.", "gkkkkkkkkg", "gkkkkkkkkg", "gkkkkkkkkg", "gggggggggg", "gdddggdddg", "gdddddddig",
          "gdddddddig", "gggggggggg"))
_INKS = {"g": (240, 184, 40), "G": (255, 224, 120), "R": (208, 56, 48), "r": (144, 32, 40), "W": (255, 248, 220),
         "k": (16, 16, 24), "d": (120, 96, 80), "i": (120, 96, 80)}
STATION = 48, 34, 26, 18    # the map machine: its width and height, and at half the size, beside it
MARKS = 18                  # the marks' size, side by side: chest, opened, item, taken, small chest, opened


def _dim(px, k):
    def gray(p):
        v = int((p[0] * .3 + p[1] * .59 + p[2] * .11) * k + 22)
        return v, int(v * 1.06), int(v * 1.14)
    return [[p and gray(p) for p in r] for r in px]


def marks(z3, sm):
    """What stands on the maps: A Link to the Past's chest, Super Metroid's item sphere"""
    at = z3[0x4FC0 + 15] << 16 | z3[0x509F + 15] << 8 | z3[0x517E + 15]
    sheet = _lz(z3, (at >> 16 & 0x7F) << 15 | at & 0x7FFF)
    colors = [None] + [tuple(_rgb(c)) for c in struct.unpack_from("<7H", z3, 0xDD734 + 4 * 30)]

    def chest(n):
        out = []
        for t in (n, n + 16):
            for y in range(8):
                a, b, c = sheet[t * 24 + 2 * y], sheet[t * 24 + 2 * y + 1], sheet[t * 24 + 16 + y]
                r = [colors[a >> k & 1 | (b >> k & 1) << 1 | (c >> k & 1) << 2] for k in range(7, -1, -1)]
                out.append(r + r[::-1])
        return out
    tiles, blocks = icons.unpack(sm, icons.TILES), icons.unpack(sm, icons.BLOCKS)
    shades = struct.unpack("<16H", bytes.fromhex(icons._INFO["palettes"]["0"])[:32])

    def orb(n):
        px = [[None] * 16 for _ in range(16)]
        for q, w in enumerate(struct.unpack_from("<4H", blocks, n * 8)):
            for y, r in enumerate(_tile(tiles, ((w & 1023) - 0x280) * 32)):
                for x, v in enumerate(r):
                    if v:
                        px[q // 2 * 8 + y][q % 2 * 8 + x] = tuple(_rgb(shades[v]))
        return px

    def small(rows):
        px = [[None] * 16 for _ in range(16)]
        for y, r in enumerate(rows):
            for x, k in enumerate(r):
                px[y + 3][x + 3] = _INKS.get(k)
        return px
    parts = [chest(0x21), _dim(chest(0x22), .62), orb(116), _dim(orb(114), .9), small(_MINI[0]),
             _dim(small(_MINI[1]), .75)]
    rows = [b""] * MARKS
    for px in parts:            # one dark pixel all round, so it stands out on any map
        there = lambda x, y: 0 <= x < 16 and 0 <= y < 16 and px[y][x]
        for y in range(MARKS):
            for x in range(MARKS):
                p = there(x - 1, y - 1)
                edge = any(there(x - 1 + a, y - 1 + b) for a in (-1, 0, 1) for b in (-1, 0, 1))
                rows[y] += bytes(p) + b"\xff" if p else b"\x0b\x11\x16\xff" if edge else b"\0\0\0\0"
    return MARKS * len(parts), MARKS, b"".join(rows)


# ---- rooms -----------------------------------------------------------------

_FOUR = ((0, 3, 1, 1), (1, 2, 2, 2), (2, 1, 3, 3))      # four pixels made three: from, how much, from, how much
_SIX = [(b + i, p, b + j, q) for b in (0, 4) for i, p, j, q in _FOUR]


class Rooms:
    LOAD, TILES, COLORS, UNPACK, FLOOR = 0x01873A, 0x00E1DB, 0x1BEE74, 0x00E7DE, 0x018A44
    DOORS = 0x1AC8F, 0x1B0F3, 0x1B181     # where it looks which doors are open
    MOVING, SETS = 0x00D377, 0x1002E     # water and the like: their tiles are loaded apart; which ones, by $0AA1

    def __init__(self, z3):
        self.z3 = z3
        self.vram = {}          # a tile set in the video memory, by the numbers of its two parts

    def load(self, room, main, doors=None, flags=0):
        """The game's own routine lays the room's tiles out in $7E2000 (above) and $7E4000. doors: which are open, as $068C has
        them; flags: what the save says of the room"""
        c = Cpu(self.z3)
        w = c.w
        struct.pack_into("<H", w, 0xF000 + room * 2, flags)
        if doors is not None:
            def opens(c):
                struct.pack_into("<H", c.w, 0x68C, doors)
                struct.pack_into("<H", c.w, 0x400, doors & 0xF000)
                return False
            for at in self.DOORS:
                c.hooks[at] = opens
        w[0xF940:0xFE00] = b"\xff" * (0xFE00 - 0xF940)          # no torches or blocks moved so far
        x, y = (room & 15) * 512, (room >> 4) * 512
        for at, v in ((0xA0, room), (0x110, room * 3), (0x48E, room), (0xE2, x), (0xE0, x), (0xE8, y), (0xE6, y),
                      (0x22, x + 0x78), (0x20, y + 0x78)):
            struct.pack_into("<H", w, at, v)
        w[0x1B], w[0xAA1] = 1, main
        c.db, c.p, c.hooks[self.FLOOR] = 0, M | X | I, _floor_fast
        c.call(self.LOAD)
        return c

    def _tiles(self, c, main):
        key = main, c.w[0xAA2]
        if key not in self.vram:
            g = Cpu(self.z3)
            g.w[:] = c.w
            g.db = 0
            g.hooks[self.UNPACK] = _unpack_fast
            g.call(self.TILES, 9000000)
            g.db, g.p, g.y = 0, M | X | I, self.z3[self.SETS + main]
            g.call(self.MOVING, 9000000)
            g.vram[0x7600:0x7A00] = g.w[0xA680:0xAA80]
            self.vram[key] = g.vram
        return self.vram[key]

    def draw(self, room, main):
        """-> {384: RGBA, 192: ..., 128: ..., 64: ...}, transparent outside the walls"""
        cells, small = self.painter(self.load(room, main), room, main)
        rows = [[], [], [], []]
        for y in range(64):
            line = [small(x, y) or cells for x in range(64)]
            for k, n in enumerate((6, 3, 2, 1)):
                rows[k] += [b"".join([s[k][j] for s in line]) for j in range(n)]
        return {n: b"".join(r) for n, r in zip(SIZES, rows)}

    def painter(self, c, room, main):
        """c: load() -> a clear tile's pictures, and small(x, y): a tile's, or None outside the walls"""
        w, vram, out = c.w, self._tiles(c, main), mask(room)
        c.p, c.db = M | X | I, 0x1B
        c.call(self.COLORS)
        colors = [tuple(_rgb(v)) for v in struct.unpack_from("<256H", w, 0xC300)]
        up, low = struct.unpack_from("<4096H", w, 0x2000), struct.unpack_from("<4096H", w, 0x4000)
        tiles, cells = {}, {}

        def tile(t):
            """64 colours, None where it is clear"""
            if t not in tiles:
                at, q = 0x4000 + (t & 1023) * 32 & 0xFFFF, (t >> 10 & 7) * 16
                rows = _tile(vram, at) if at <= 0xFFE0 else [[0] * 8] * 8
                rows = rows[::-1] if t >> 15 else rows
                tiles[t] = [colors[q + v] if v else None for r in rows for v in (r[::-1] if t >> 14 & 1 else r)]
            return tiles[t]

        def small(x, y):
            if is_out(out, x, y):
                return None
            key = up[y * 64 + x], low[y * 64 + x]
            if key not in cells:
                cells[key] = _small([a or b or (0, 0, 0) for a, b in zip(tile(key[0]), tile(key[1]))])
            return cells[key]
        return [[bytes(n * 4)] * n for n in (6, 3, 2, 1)], small


def gates():
    """where the picture of each of PLACES["gates"] lies in gates_open()'s, 64 tiles wide -> {(room, which): (x, y)}, how high"""
    at, x, y, high = {}, 0, 0, 0
    every = [(g[4], int(r), g[0], g[3]) for r, those in PLACES["gates"].items() for g in those]
    for h, r, which, w in sorted(every):
        if x + w > 64:
            x, y, high = 0, y + high, 0
        at[r, which] = x, y
        x, high = x + w, h
    return at, y + high


def gates_open(z3):
    """the doors, walls and floors of the rooms as they are once opened, clear where nothing changes -> as opened()"""
    rooms, (at, high) = Rooms(z3), gates()
    sheet = {n: bytearray(high * n * n // 64 * 4) for n in SIZES}
    first = lambda c: (struct.unpack_from("<4096H", c.w, 0x2000), struct.unpack_from("<4096H", c.w, 0x4000))
    attic = next((int(r), g) for r, those in PLACES["gates"].items() for g in those if (g[0], g[3], g[4]) == (16, 4, 4))
    hole = [t[0] for t in (first(rooms.load(attic[0], PLACES["main"][attic[0]], flags=1 << 8)),)][0]
    for r, those in PLACES["gates"].items():
        r = int(r)
        main = PLACES["main"][r]
        was = first(rooms.load(r, main))
        c = rooms.load(r, main, 0xFFFF, sum(1 << g[0] - 8 for g in those if 8 <= g[0] < FLOOR))
        for g in those:
            if g[0] == FLOOR:                   # (every such hole is the same one)
                for k in range(16):
                    t = hole[(attic[1][2] + k // 4) * 64 + attic[1][1] + k % 4]
                    struct.pack_into("<H", c.w, 0x2000 + ((g[2] + k // 4) * 64 + g[1] + k % 4) * 2, t)
        now, (_, small) = first(c), rooms.painter(c, r, main)
        for which, x, y, w, h, _ in those:
            a, b = at[r, which]
            for i in range(w * h):
                p, q = x + i % w, y + i // w
                n = q * 64 + p
                s = small(p, q) if (was[0][n], was[1][n]) != (now[0][n], now[1][n]) else None
                for k, size in enumerate(SIZES if s else ()):
                    t = size // 64
                    for j in range(t):
                        to = (((b + i // w) * t + j) * size + (a + i % w) * t) * 4
                        sheet[size][to:to + t * 4] = s[k][j]
    return {str(n): (n, high * n // 64, bytes(px)) for n, px in sheet.items()}


def opened(z3):
    """the chests as they are once opened, for the rooms' maps: PLACES["open"] has where each of them is and which row is
    in its colours. A small one and a large one beside it, of 2 and 4 by 2 tiles -> a picture for each of SIZES"""
    rooms, rows, vram = Rooms(z3), [[], [], [], []], None
    for room in PLACES["open"]["rooms"]:
        main = PLACES["main"][room]
        c = rooms.load(room, main)
        vram = vram or rooms._tiles(c, main)       # (theirs are the same everywhere)
        c.p, c.db = M | X | I, 0x1B
        c.call(rooms.COLORS)
        colors = [tuple(_rgb(v)) for v in struct.unpack_from("<16H", c.w, 0xC300 + 6 * 32)]
        for y in (0, 1):
            cells = []
            for t, turned in ((0x1E2, 0), (0x1E2, 1), (0x106, 0), (0x107, 0), (0x107, 1), (0x106, 1)):
                cells.append(_small([colors[v] for r in _tile(vram, 0x4000 + (t + y * 16) * 32) for v in r[::-1 if turned else 1]]))
            for k, n in enumerate((6, 3, 2, 1)):
                rows[k] += [b"".join([s[k][j] for s in cells]) for j in range(n)]
    return {str(n): (n // 64 * 6, len(r), b"".join(r)) for n, r in zip(SIZES, rows)}


def _small(px):
    """a tile's 64 colours -> its 6x6, 3x3, 2x2 and 1x1 pictures, as rows of RGBA"""
    six = []
    wide = [[tuple([p * u + q * v for u, v in zip(px[y + a], px[y + b])]) for a, p, b, q in _SIX]
            for y in range(0, 64, 8)]
    for a, p, b, q in _SIX:
        six.append([tuple([(p * u + q * v) // 16 for u, v in zip(s, t)]) for s, t in zip(wide[a], wide[b])])
    out = [[b"".join([bytes(p) + b"\xff" for p in r]) for r in six]]
    for n in (2, 3, 6):
        out.append([b"".join([bytes([sum([six[y + j][x + i][k] for j in range(n) for i in range(n)]) // (n * n)
                                     for k in (0, 1, 2)]) + b"\xff" for x in range(0, 6, n)]) for y in range(0, 6, n)])
    return out


def _unpack_fast(c):
    """in place of the game's own unpacking, most of what it does here: $C8 from, $00 to, then return"""
    w = c.w
    a = w[0xC8] | w[0xC9] << 8 | w[0xCA] << 16
    d = _lz(c.rom, (a >> 16 & 0x7F) << 15 | a & 0x7FFF)
    at = (w[0] | w[1] << 8 | w[2] << 16) & 0x1FFFF
    w[at:at + len(d)] = d
    c.setp(c.p | X)
    c.pc = c.pull2() + 1 & 0xFFFF
    return True


def _floor_fast(c):
    """in place of the game's own loop that lays the floor ($018A44), most of what it does in load(): eight tiles for each
    of two rows, as often as A says"""
    w, x = c.w, 0x9B52 + c.x
    if c.p & (M | X | D_) or c.d or not 0 < c.a < 0x1000 or x > 0xFFF0:
        return False                                    # (the slow way is always right)
    at = [w[n] | w[n + 1] << 8 | w[n + 2] << 16 for n in range(0xBF, 0xD7, 3)]
    if any(not 0x7E0000 <= a <= 0x7FFFFF - 0x10102 for a in at) or c.y + c.a * 8 + 0x200 > 0xFFFF:
        return False
    pairs = [struct.pack("<H", c.r16(c.db << 16 | x + n * 2)) for n in range(8)]
    for y in range(c.y, c.y + c.a * 8, 8):
        for a, pair in zip(at, pairs):
            a = a + y & 0x1FFFF
            w[a:a + 2] = w[a + 0x100:a + 0x102] = pair
    last = c.y + c.a * 8 + 0x1F8                        # what the subtraction at its end leaves of the flags
    c.y = c.a = c.y + c.a * 8
    w[0x0A:0x0C] = w[4:6] = b"\0\0"
    c.p = c.p & ~(N | C | V) | Z | (V if last & ~c.a & 0x8000 else 0)
    c.pc = c.pull2() + 1 & 0xFFFF
    return True


def room_file(where, room, big):
    return os.path.join(where, "%03x.%s" % (room, "big" if big else "small"))


def make_room(rooms, where, room, main):
    px = rooms.draw(room, main)
    _keep(room_file(where, room, False), {str(n): (n, n, px[n]) for n in SIZES[1:]})
    _keep(room_file(where, room, True), {str(SIZES[0]): (SIZES[0], SIZES[0], px[SIZES[0]])})


def order():
    """every room of a place with something to find, the dungeons first"""
    out = []
    for p in PLACES["places"].values():
        for f in p:
            out += [r for _, _, r in f["r"] if r not in out]
    return out


def main(where, z3_path, z3_member, sm_path, sm_member):
    try:
        os.nice(15)
    except OSError:
        pass
    os.makedirs(where, exist_ok=True)
    home, now = os.path.split(where)
    if os.path.basename(home) == "maps":
        for n in os.listdir(home):          # the pictures of versions before
            if n.isdigit() and int(n) < int(now):
                shutil.rmtree(os.path.join(home, n), ignore_errors=True)
    z3 = rom.read_game(z3_path, z3_member or None)[1]
    say = lambda *a: print(*a, flush=True)
    path = os.path.join(where, WORLD)
    for n in os.listdir(where):
        if n == "world" or n.startswith("world-") and n != WORLD:
            os.unlink(os.path.join(where, n))       # (the one before)
    if not os.path.exists(path):
        sm = rom.read_game(sm_path, sm_member or None)[1]
        d = {"z%d" % k: world(z3, k) for k in (0, 1)}
        d.update({"s%d" % n: area(sm, n) for n in range(6)})
        d["marks"], d["signs"], d["letters"] = marks(z3, sm), signs(sm), letters(sm)
        d["station"] = station(sm)
        d["text.z"], d["text.s"] = z_text(), text("s", sm, 0xD3200)
        _keep(path, d)
    say("world")
    path = os.path.join(where, MENUS)
    try:
        for n in os.listdir(where):
            if n.startswith("menus") and n != MENUS:
                os.unlink(os.path.join(where, n))
        if not os.path.exists(path):
            from . import menus
            _keep(path, menus.make(z3, rom.read_game(sm_path, sm_member or None)[1]))
        say("menus")
    except (OSError, RuntimeError, IndexError, ValueError, KeyError, struct.error) as e:
        say("no menus", e)
    from . import ending
    path = os.path.join(where, ending.FILE)
    try:
        if not os.path.exists(path):
            _keep(path, ending.make(z3))
        say("ending")
    except (OSError, RuntimeError, IndexError, ValueError, KeyError, struct.error) as e:
        say("no ending", e)
    path = os.path.join(where, OPENED)
    try:
        if not os.path.exists(path):
            _keep(path, opened(z3))
        say("opened")
    except (OSError, RuntimeError, IndexError, ValueError, KeyError, struct.error) as e:
        say("no opened", e)
    from . import foes
    try:
        for n in os.listdir(where):
            if n.startswith("foes-") and not n.startswith(foes.FILE):
                os.unlink(os.path.join(where, n))
        sm = None
        for n in foes.FILES:
            path = os.path.join(where, foes.FILE + n)
            if not os.path.exists(path):
                sm = sm or rom.read_game(sm_path, sm_member or None)[1]
                _keep(path, foes.pictures(n, z3, sm))
        say("foes")
    except (OSError, RuntimeError, IndexError, ValueError, KeyError, struct.error) as e:
        say("no foes", e)
    rooms, todo, first, buf = Rooms(z3), order(), [], b""
    gated = False                               # (the opened doors come last: they take as long as many rooms)
    failed = set()
    while True:
        idle = not first and not todo
        while select.select([0], [], [], None if idle and gated else 0)[0]:
            d = os.read(0, 4096)
            if not d:
                return
            *lines, buf = (buf + d).split(b"\n")
            for l in lines:
                r = int(l, 16)
                if r in first:
                    first.remove(r)
                first.insert(0, r)
            idle = not first and not todo
        if idle:
            gated, path = True, os.path.join(where, GATES)
            try:
                if not os.path.exists(path):
                    _keep(path, gates_open(z3))
                say("gates")
            except (OSError, RuntimeError, IndexError, ValueError, KeyError, struct.error, StopIteration) as e:
                say("no gates", e)
            continue
        news = bool(first)                      # (nobody waits for what was there before: that isn't told of)
        r = first.pop(0) if first else todo.pop(0)
        if r in failed or not 0 <= r < len(PLACES["main"]):
            say("failed", "%x" % r)
            continue
        if not all(os.path.exists(room_file(where, r, b)) for b in (0, 1)):
            news = True
            try:
                make_room(rooms, where, r, PLACES["main"][r])
            except (RuntimeError, IndexError, ValueError, struct.error) as e:
                failed.add(r)
                say("failed", "%x" % r, e)
                continue
        if news:
            say("room", "%x" % r)


if __name__ == "__main__":
    main(*sys.argv[1:])
