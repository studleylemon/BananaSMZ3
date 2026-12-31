"""The flute's bird: once they have chosen where it is to take them, it swoops across the touch screen in half a circle,
large in the middle, and the map turns to where they land while it is in front. Its pictures are read out of the built
game."""
import math
import struct
import time

from . import logic
from .mapmaker import _lz, _rgb
from .ui import H, W

SHEETS, SHEET = (0x00CFC0, 0x00D09F, 0x00D17E), 203     # where the game's packed tiles are: bank, high and low byte
COLORS = 0x1BD218                   # its seven colours
FRAMES = 0, 2, 4                    # its tiles there: the beat of its wings
TILTS = 30, 15, 0, -15, -30         # degrees: down it comes, up it goes
CELL = 50                           # a cell of the picture; a row for each tilt
COMES, STAYS, LONGEST, GOES = .62, .14, .5, .62     # seconds: to the middle, there, there at most while it waits, away
SMALL, LARGE = 7, 21                # how many pixels one of its own is


def _twice(px, n):
    """{(x, y): colour} of n x n at twice the size, its slopes without the steps"""
    out = {}
    for y in range(n):
        for x in range(n):
            p, a, b, c, d = (px.get(q) for q in ((x, y), (x, y - 1), (x + 1, y), (x - 1, y), (x, y + 1)))
            four = (a if c == a != d and a != b else p, b if a == b != c and b != d else p,
                    c if d == c != b and c != a else p, d if b == d != a and d != c else p)
            for i, v in enumerate(four):
                if v:
                    out[2 * x + i % 2, 2 * y + i // 2] = v
    return out


def pictures(f):
    """out of a built ROM -> (w, h, RGBA): a column for each of FRAMES, a row for each of TILTS"""
    def at(addr, n):
        f.seek(logic._at(addr))
        return f.read(n)
    bank, high, low = (at(a + SHEET, 1)[0] for a in SHEETS)
    sheet = _lz(at(bank << 16 | high << 8 | low, 0x800), 0)
    if len(sheet) != 0x600:
        raise ValueError("no bird")
    inks = [None] + [bytes(_rgb(c)) + b"\xff" for c in struct.unpack("<7H", at(COLORS, 14))]
    out = bytearray(CELL * len(FRAMES) * CELL * len(TILTS) * 4)
    for n, first in enumerate(FRAMES):
        px = {}
        for q in range(4):
            t = sheet[(first + q % 2 + q // 2 * 16) * 24:][:24]
            for y in range(8):
                for x in range(8):
                    k = 7 - x
                    v = t[2 * y] >> k & 1 | (t[2 * y + 1] >> k & 1) << 1 | (t[16 + y] >> k & 1) << 2
                    if v:
                        px[q % 2 * 8 + x, q // 2 * 8 + y] = inks[v]
        px = _twice(px, 16)
        for x, y in list(px):               # a dark edge, so it stands out on any map
            for q in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                px.setdefault(q, b"\x0b\x11\x16\xff")
        for row, tilt in enumerate(TILTS):
            c, s, mid = math.cos(math.radians(tilt)), math.sin(math.radians(tilt)), CELL / 2 - .5
            for y in range(CELL):
                i = ((row * CELL + y) * len(FRAMES) + n) * CELL * 4
                out[i:i + CELL * 4] = b"".join([
                    px.get((round((x - mid) * c + (y - mid) * s + 15.5), round((y - mid) * c - (x - mid) * s + 15.5)), bytes(4))
                    for x in range(CELL)])
                if y % 10 == 9:
                    time.sleep(.002)        # (the tunnel may turn meanwhile)
    return CELL * len(FRAMES), CELL * len(TILTS), bytes(out)


def gray(w, h, px):
    """pictures()'s answer -> the one on the map, for where it doesn't come: (w, h, RGBA)"""
    out = bytearray()
    for y in range(2 * CELL, 3 * CELL):
        for i in range(y * w * 4, (y * w + CELL) * 4, 4):
            r, g, b, a = px[i:i + 4]
            v = (r * 3 + g * 6 + b) // 14
            out += bytes((v, v, v, a * 4 // 5))
    return CELL, CELL, bytes(out)


class Swoop:
    """as voyage.Voyage: the page stays as it is until the bird is in front of it"""
    kind = "bird"

    def __init__(self, now, where):
        self.began, self.ends, self.where = now, None, where

    def there(self, where):
        """whether that, where.read()'s answer, is where it took them: no steps of their own"""
        was = self.where
        return where["g"] != "z" or "w" not in where or not was or "w" not in was or \
            abs(where["x"] - was["x"]) + abs(where["y"] - was["y"]) > 6

    def arrive(self, now):
        if self.ends is None:
            self.ends = max(now, self.began + COMES)

    def opens(self, now):
        return now - self.began < COMES + LONGEST and (self.ends is None or now < self.ends)

    def covers(self, now):
        return False

    def way(self, now):
        """how far along it is, 0 to 1"""
        t = now - self.began
        if t < COMES:
            return .47 * (1 - (1 - t / COMES) ** 1.6)
        t = 0 if self.ends is None else max(0, now - self.ends)
        if t < STAYS:
            return .47 + .06 * t / STAYS
        return .53 + .47 * ((t - STAYS) / GOES) ** 1.6

    def draw(self, c, now):
        """-> whether there is more to come"""
        if self.ends is None and now - self.began >= COMES + LONGEST:
            self.ends = now
        at = self.way(now)
        if at >= 1:
            return False
        turn = math.pi * at
        near = math.sin(turn)
        size = SMALL + (LARGE - SMALL) * near ** 1.5
        x, y = W / 2 - math.cos(turn) * W * .72, -90 + near * (H / 2 + 80)
        row = min(len(TILTS) - 1, int(at * len(TILTS)))
        frame = 1 if at < .47 else (0, 1, 2, 1)[int((now - self.began - COMES) / .09) % 4]     # it glides down, and beats
        # its wings on the way up
        wide = round(CELL * size)
        c.image("bird", (frame * CELL, row * CELL, CELL, CELL), round(x - wide / 2), round(y - wide / 2), wide, wide)
        return True
