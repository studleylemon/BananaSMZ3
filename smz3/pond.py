"""The catfish's pond: while Link is by it the water rises over the lower part of the map, and there he swims. Once a stone
wakes him he does what he does in the game, at the same moment: he leaps out, falls back in, comes up again to speak, dives and
swims away. Then the water goes, too."""
import math
import random
import time

from . import bird
from .title import ease
from .ui import H, W

KIND, AREA = 0xC0, 0x4F             # his number among the game's things, and where he lives
SPOT, NEAR = (229.5, 43.5), (10, 13)        # his place on the Dark World's map; how far off the water comes, and goes
SHEETS = bytes((22, 13, 24, 25))    # the game's tiles for that part of the world, as folk.SHEETS has them
CELL, AIMS = 68, 24                 # the picture: he turned all the way round, a cell each, and below that the mirror's
FACE = 64, 36                       # and his face below
OWN = math.radians(-122)            # where he looks to as the game has him
RISES, STAYS = .8, 2.6              # seconds: the water, and how long he takes to be gone
LEAP = .8                           # and how long he is in the air
UP, SINKS = 160, 15                 # what his clock says as he comes up again, and as he goes
BODY = [(-4, 0, 0x18C, 5, 0, 1), (4, 0, 0x18D, 5, 0, 1), (-4, 8, 0x19C, 5, 0, 1), (4, 8, 0x19D, 5, 0, 1)]
HEAD = [(-8, 0, 0x186, 5, 0, 1), (8, 0, 0x186, 5, 1, 1)]


def picture(tiles, colors):
    """tiles: folk.Tiles; colors: what lies at folk.COLORS -> (w, h, RGBA)"""
    w, h = CELL * AIMS, 2 * CELL + FACE[1]
    out = bytearray(w * h * 4)
    fish = bird._twice({(x + 4, y): c for (x, y), c in tiles.put(BODY, SHEETS, colors).items()}, 24)
    for n in range(AIMS):
        a = 2 * math.pi * n / AIMS
        for flip in (0, 1):                 # (he looks to the left: turned round, he would lie on his back)
            turn = (math.pi - a if flip else a) - OWN
            co, si = math.cos(turn), math.sin(turn)
            for y in range(CELL):
                for x in range(CELL):
                    p, q = x - CELL / 2 + .5, y - CELL / 2 + .5
                    p = -p if flip else p
                    c = fish.get((math.floor(p * co + q * si + 24), math.floor(q * co - p * si + 24)))
                    if c:
                        at = ((flip * CELL + y) * w + n * CELL + x) * 4
                        out[at:at + 4] = c
        time.sleep(.002)                    # (the page goes on meanwhile)
    for (x, y), c in bird._twice({(x + 8, y): c for (x, y), c in tiles.put(HEAD, SHEETS, colors).items()}, 32).items():
        if y < FACE[1]:
            at = ((2 * CELL + y) * w + x) * 4
            out[at:at + 4] = c
    return w, h, bytes(out)


class Pond:
    def __init__(self, now, seed=None):
        r = random.Random(seed)
        self.since, self.leaves = now, None         # since when the water rises, and goes
        self.slot = None                            # which of the game's things he is
        self.does, self.did, self.left = 0, now, 0  # what he does, since when, and when his clock is at 0
        self.gone = None                            # since when he swims away
        self.over = False
        self.at, self.aim, self.drawn = (W / 2, 330.0), 0.0, now
        self.side = r.choice((-1, 1))
        self.drops, self.wet = [], None             # [x, y, how fast, since when]; what the last splash was for
        self.plants = [(40 + n * 78 + r.uniform(-22, 22), r.randrange(5, 11), r.uniform(0, 6)) for n in range(8)]
        self.air = [(r.uniform(.03, .97), r.uniform(5, 9), r.uniform(0, 9), r.choice((3, 4, 6))) for _ in range(16)]
        self.stones = [(r.uniform(0, W), r.randrange(14, 46)) for _ in range(9)]

    def step(self, now, near, fish):
        """near: whether Link is; fish: [(which, what it does, its picture, its clock)] of KIND, or None: they are elsewhere"""
        if fish and self.slot is None:
            self.slot = fish[0][0]
        him = next((f for f in fish or () if f[0] == self.slot), None)
        if him and self.gone is None:
            _, does, pic, clock = him
            if self.does == 3 and does != 3 and (clock > 0) == (does not in (1, 2)):    # (a splash has his place already)
                self.gone = now
            else:
                self.left = now + clock / 60
                if does != self.does and does < 4:
                    self.does, self.did = does, now
        elif self.gone is None and self.does == 3 and fish is not None:
            self.gone = now
        if self.leaves is None and (fish is None or self.gone is not None and now - self.gone > STAYS or
                                    not near and self.does == 0 and self.gone is None):
            self.leaves = now
        if self.leaves is not None and now - self.leaves > RISES:
            self.over = True

    # -- where he is

    def _swims(self, t, top, low):
        mid, far = (top + low) / 2 + 12, (low - top) / 2 - 46
        return W / 2 + self.side * 215 * math.sin(t * .8), mid + max(12, far) * math.sin(t * 1.37)

    def _place(self, now, top, low):
        """-> x, y, and whether his face shows instead"""
        t, mx = now - self.since, W / 2
        free = self._swims(t, top, low)
        if self.gone is not None:
            u = (now - self.gone) / (STAYS - .5)
            return mx + self.side * 560 * u ** 1.6, top + 40 + (low - top - 90) * math.sin(min(1, u * 1.5) * math.pi / 2), 0
        clock = (self.left - now) * 60
        if self.does == 0:
            return free + (0,)
        if self.does == 1:                          # to the ground below the stones, and up
            left = max(0, clock / 60)
            deep = mx - self.side * 30, low - 44
            k = ease((1.7 - left) / 1.2)
            x, y = (a + (b - a) * k for a, b in zip(free, deep))
            u = max(0, 1 - left / .42) ** 2
            return x + (mx - x) * u, y + (top - y) * u, 0
        if self.does == 2:
            u = max(0, min(1, (255 - clock) / 60 / LEAP))    # (his clock stands while the game is paused)
            return mx + self.side * 34 * (u - .5) * 2 * min(1, u * 3), top + 4 - (top - 84) * 4 * u * (1 - u), 0
        if clock > UP:                              # he dips under
            u = 1 - (clock - UP) / (255 - UP)
            return mx + self.side * 90 * math.sin(2 * math.pi * u), top + (low - top - 70) * math.sin(math.pi * u) ** .8, 0
        up = min(1, (UP - clock) / 12, max(0, clock / SINKS))
        if clock < SINKS and up < .5:
            return mx, top + 40 - 60 * up, 0
        return mx, top + 26 - 50 * up + 3 * math.sin(now * 4), 1

    # -- the picture

    def level(self, now, box):
        """how high the water stands"""
        k = ease((now - self.since) / RISES)
        if self.leaves is not None:
            k = min(k, 1 - ease((now - self.leaves) / RISES))
        full = box[1] + round(box[3] * .42)
        return box[1] + box[3] + 8 - (box[1] + box[3] + 8 - full) * k, full

    def _splash(self, now, y, what, many):
        if self.wet != what:
            self.wet = what
            for n in range(many):
                a = random.uniform(-1, 1)
                self.drops.append([W / 2 + a * 36, y, a * 130, -random.uniform(120, 330), now, random.choice((4, 5, 6, 8))])

    def draw(self, c, box, now):
        bottom = box[1] + box[3]
        top, full = self.level(now, box)
        c.rect(box[0], round(top), box[2], bottom - round(top), ("#1C8A78", "#04222E"))
        for n in range(4):                          # light from above
            x = 90 + n * 150 + 26 * math.sin(now * .5 + n * 2)
            for k in range(5):
                y = round(top) + 8 + k * 16
                if y + 16 < bottom:
                    c.rect(round(x - k * 9), y, 34 - k * 3, 16, ("#2FA08A", "#2A9683", "#238A7B", "#1C7C72", "#176E69")[k])
        rises = top - full
        for x, s in self.stones:
            c.rect(round(x), round(bottom - s / 2 + rises), s, s, "#16343A", 5)
        for x, n, at in self.plants:
            for k in range(n):
                sway = math.sin(now * 1.6 + at + k * .45) * k * 1.3
                y = round(bottom - (k + 1) * 9 + rises)
                if y > top + 6:
                    c.rect(round(x + sway), y, 8 if k < n - 1 else 5, 10, "#1F7A4A" if k % 2 else "#2B9458")
        for x, long, at, s in self.air:
            k = (now / long + at) % 1
            y = bottom - k * (bottom - top)
            if y > top + 8:
                c.rect(round(box[0] + x * box[2] + 5 * math.sin(k * 20)), round(y), s, s, "#8FE0D0", s // 3)
        x, y, face = self._place(now, full, bottom)
        y += rises
        self._him(c, now, x, y, face, bottom)
        for k in range(0, box[2], 10):              # the waves, in front of him
            a = box[0] + k
            lift = 3 * math.sin(a * .035 + now * 2.6) + 2 * math.sin(a * .081 - now * 1.9)
            wide = min(10, box[2] - k)
            c.rect(a, round(top + lift), wide, 4, "#D8FFF4")
            c.rect(a, round(top + lift) + 4, wide, 5, "#4FC4AC")
        if self.does == 2:
            self._splash(now, top, "out", 26)
            if 255 - (self.left - now) * 60 > (LEAP - .08) * 60:
                self._splash(now, top, "in", 34)
        elif self.does == 3:
            self._splash(now, top, "in", 34) if self.wet == "out" else None
            if (self.left - now) * 60 < UP and self.gone is None:
                self._splash(now, top, "again", 26)
            elif self.gone is not None:
                self._splash(now, top, "away", 22)
        self.drops = [d for d in self.drops if now - d[4] < 1.3]
        for x, y, a, b, since, s in self.drops:
            t = now - since
            y += b * t + 330 * t * t
            if y < top + 4:
                c.rect(round(x + a * t), round(y), s, s, "#C8FFF0" if s < 6 else "#7FE0CC", 1)

    def _him(self, c, now, x, y, face, bottom):
        (px, py), dt = self.at, now - self.drawn
        self.at, self.drawn = (x, y), now
        if face:
            c.image("catfish", (0, 2 * CELL) + FACE, round(x) - FACE[0], round(y) - 4, 2 * FACE[0], 2 * FACE[1])
            return
        if dt > 0 and math.hypot(x - px, y - py) > .3:
            want = math.atan2(y - py, x - px)
            turn = (want - self.aim + math.pi) % (2 * math.pi) - math.pi
            self.aim += turn * min(1, dt * (16 if self.does == 2 else 9))
        wag = math.sin(now * (15 if self.does in (1, 2) or self.gone is not None else 8)) * .2
        n = round((self.aim + wag) / (2 * math.pi) * AIMS) % AIMS
        c.image("catfish", (n * CELL, CELL * (math.cos(self.aim) > 0), CELL, CELL), round(x) - CELL, round(y) - CELL,
                2 * CELL, 2 * CELL)
