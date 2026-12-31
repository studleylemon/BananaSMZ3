"""The scenes all over the touch screen as Link gets a sword, one for each of the four, and the silver arrows: his uncle hands him
the first, the second comes out of its stone in the woods, the smiths bring the third, and gold and silver shine behind the
others. data/swords.pack says where the game has its tiles and colours; the pictures are made of the player's own."""
import json
import math
import os
import random
import struct
import zlib

from . import game, icons, ui
from .title import ease

SWORD, SILVER = 0x5E, 0x58              # the items' numbers
LASTS, OPENS = 6.4, .3                  # seconds
GETS = 2.9, 3.0, 3.7, 1.7, 1.9          # until he has it: each of the scenes
WAITS = 600                             # so long the announced one may take until the game hands it over
ROOMS = 0x39, 0x49, 0x56, 0x57, 0x68, 0x8D    # where a hand waits in the ceiling
SHINE, STEPS = (160, 120), 8
FILE = "swords"
HIS = "link", "side", "hold"          # the pictures of Link: players.py makes them of the player's own sprite
UNDER = {"grove": b"\x31\x73\x31\xff"}
_pack = None


def pack():
    global _pack
    if _pack is None:
        with open(os.path.join(ui.HERE, "data", "swords.pack"), "rb") as f:
            _pack = json.loads(zlib.decompress(f.read()))
    return _pack


def pictures(z3):
    """-> {name: picture}: the places and those in them (in a mirror below), and the light behind"""
    from . import foes
    out = {}
    for name, what in pack().items():
        if name in HIS:
            what = dict(what, colors=[struct.unpack_from("<15H", z3, 0xDD308)])     # (the green mail's)
        w, h, px = foes.make(name, z3, None, what=what)
        if h == 320:                                            # (a place: once is enough, and nothing shines through)
            h, px = 160, b"".join(px[i:i + 4] if px[i + 3] else UNDER.get(name, b"\0\0\0\xff") for i in range(0, w * 160 * 4, 4))
        out["sw." + name] = w, h, px
    w, h, px = icons.sheet()                                    # the swords without their numbers
    row = []
    for y in range(16):
        for n in range(1, 5):
            x0, y0 = icons.source("sword%d" % n, True)[:2]
            i = ((y0 + y) * w + x0) * 4
            row.append(px[i:i + 36] + bytes(28) if y > 8 else px[i:i + 64])
    out["sw.swords"] = 64, 16, b"".join(row)
    w, h = SHINE
    px = bytearray()                                            # the dark around him
    for y in range(h):
        for x in range(w):
            far = math.hypot(x - w / 2 + .5, (y - h * .72) * 1.25) / 78
            px += bytes((4, 2, 10, min(238, int(max(0, far - .22) * 11) * 28)))
    out["sw.dark"] = w, h, bytes(px)
    for name, low, high, clear in (("shine", None, (255, 255, 236), True), ("gold", (58, 24, 2), (255, 222, 92), False),
                                   ("silver", (8, 14, 38), (206, 226, 248), False)):
        px, at = bytearray(), []
        for y in range(h):
            for x in range(w):
                a, b = x - w / 2 + .5, y - h * (.5 if clear else .42)
                at.append((math.atan2(b, a) * 12, min(1, math.hypot(a, b) / (59 if clear else 92))))
        for k in range(STEPS):
            turn = 2 * math.pi * k / STEPS
            for a, far in at:
                beam = math.sin(a + turn) > 0
                if clear:
                    v = (1 - far) ** 1.5 * .75 + (.3 * (1 - far) if beam else 0)
                    px += bytes(high) + bytes((min(255, int(v * 20) * 13),))
                else:
                    v = int(((1 - far) ** 1.7 * .8 + (.3 * (1 - far * .5) if beam else .04)) * 24) / 24
                    px += bytes(min(255, round(p + (q - p) * min(1, v))) for p, q in zip(low, high)) + b"\xff"
        out["sw." + name] = w, h * STEPS, bytes(px)
    return out


class Scene:
    """as foes.Feat, in its place"""
    metroid = foe = None

    def __init__(self, now, kind, head, own=None):
        """own: which row of players.py's pictures of Link it takes, or None: the game's plain ones. kind: 1 to 4 a sword, 5 the silver arrows; head: what stands above its name"""
        self.since, self.kind, self.head, self.shut, self.own = now, kind, head, None, own
        self.name = "Silver Arrows" if kind == 5 else game.TRACKER[0][3][kind - 1]
        r = random.Random(kind)
        self.gets = GETS[kind - 1]
        self.bits = [(r.uniform(0, 640), r.uniform(0, 1), r.uniform(.5, 1.3), r.choice((3, 4, 5, 7)), r.uniform(0, 6)) for _ in range(46)]
        self.shots = [(r.uniform(20, 360), r.uniform(0, 1.5), r.choice((-1, 1)), r.choice((3, 4, 5))) for _ in range(15)]

    def close(self, now):
        """touched"""
        if self.shut is None and now - self.since > .6:
            self.shut = now

    def covers(self, now):
        return self.shut is None and now - self.since < LASTS

    def draw(self, c, now, cells, table):
        """-> whether there is more to come"""
        t = now - self.since
        shut = self.shut if self.shut is not None else self.since + LASTS
        if now >= shut + OPENS:
            return False
        k = min(ease(t / OPENS), 1 - ease((now - shut) / OPENS))
        half = round(ui.H / 2 * k)
        if half < 1:
            return True
        c.clip(0, ui.H // 2 - half, ui.W, 2 * half)
        c.th = ui.ZELDA
        (self._uncle, self._stone, self._smiths, self._gold, self._silver)[self.kind - 1](c, t, t - self.gets)
        self._band(c, t - self.gets, table)
        c.unclip()
        return True

    # -- what they are made of

    @staticmethod
    def _place(c, name, x, y, s):
        """the part of a place that begins there, as large as the panel"""
        w, h = min(214 - x, -(-ui.W // s)), min(160 - y, -(-ui.H // s))
        c.image("sw." + name, (x, y, w, h), 0, 0, w * s, h * s)

    def _one(self, c, name, i, x, y, s, turned=False):
        """x, y: the middle of their feet"""
        w, h = pack()[name]["size"]
        own = self.own is not None and name in HIS
        c.image(("me." if own else "sw.") + name, (i * w, h * (turned + (2 * self.own if own else 0)), w, h), round(x - w * s / 2), round(y - h * s), w * s, h * s)

    @staticmethod
    def _icon(c, name, x, y, big):
        big = round(big)
        if big > 3:
            sheet, at = ("sw.swords", (16 * int(name[5]) - 16, 0, 16, 16)) if name[:5] == "sword" else ("icons", icons.source(name, True))
            c.image(sheet, at, round(x - big / 2), round(y - big / 2), big, big)

    @staticmethod
    def _light(c, name, t):
        c.image("sw." + name, (0, int(t * 11) % STEPS * SHINE[1], *SHINE), 0, 0, ui.W, ui.H)

    @staticmethod
    def _shine(c, x, y, t, k=1.):
        """light around that place, k: how far it has opened"""
        w = round(960 * k)
        if w > 8:
            c.image("sw.shine", (0, int(t * 11) % STEPS * SHINE[1], *SHINE), round(x - w / 2), round(y - w * .375), w, round(w * .75))

    @staticmethod
    def _burst(c, x, y, t, colors=(ui.GOLD, ui.INK, "#FFF1A8"), far=260):
        if not 0 < t < 1.5:
            return
        out = 1 - (1 - min(1, t / 1.3)) ** 3
        for i in range(30):
            a, reach, size = i * 2.39996, far * (.45 + i * 53 % 60 / 100), (5 + i * 7 % 7) * (1 - t / 1.5)
            if size >= 1:
                c.rect(round(x + math.cos(a) * out * reach * 1.3 - size / 2), round(y + math.sin(a) * out * reach - size / 2),
                       round(size), round(size), colors[i % 3])

    @staticmethod
    def _twinkle(c, x, y, t, s=4, ink=ui.INK):
        """a star that comes and goes; t: 0 to 1"""
        n = round(4 * math.sin(math.pi * min(1, max(0, t))))
        if n > 0:
            c.rect(round(x - s / 2 - n * s), round(y - s / 2), (2 * n + 1) * s, s, ink)
            c.rect(round(x - s / 2), round(y - s / 2 - n * s), s, (2 * n + 1) * s, ink)

    def _held(self, c, x, y, u, icon, s=4):
        """he holds it up. u: since he has it"""
        lift = ease(u / .25)
        self._shine(c, x + 4 * s, y - 24 * s - 34, u, .4 + .6 * lift)
        self._one(c, "hold", 0, x, y, s)
        self._icon(c, icon, x + 4 * s, y - 24 * s - 22 - 14 * lift + 3 * math.sin(u * 3), 80 + 22 * math.sin(math.pi * min(1, u / .4)))
        for i in range(3):
            self._twinkle(c, x + (52, -38, 34)[i], y - 24 * s - (66, 40, 6)[i], (u * .9 + i / 3) % 1)
        self._burst(c, x, y - 24 * s - 30, u)

    def _band(self, c, u, table):
        """what it is called"""
        from . import fanfare, foes, mapmaker
        up = round(112 * ease((u + .1) / .35))
        if up < 1:
            return
        y = ui.H - up
        c.rect(0, y - 8, ui.W, up + 8, ui.BLACK)
        c.rect(0, y - 4, ui.W, 4, ui.GOLD)
        c.rect(0, y, ui.W, up, c.th.panel)
        if up == 112:
            size = ui.fit(self.head, 16, 1, 600)
            c.menu(320, 378, size, c.th.tint, "c")
            foes.Feat._name(c, fanfare, mapmaker, self.name, "z", table, 432)

    # -- the scenes. t: since it began; u: since he has it

    def _uncle(self, c, t, u):
        s = 4
        self._place(c, "passage", 27, 24, s)
        for i, (x, y) in enumerate(((288, 16), (672, 16))):      # the lamps flicker
            c.rect(x - 4, y + 2 * (int(t * 9 + i) % 2), 8, 6, "#FFF3B0")
        ux, uy, lx, ly = 320, 246, 412, 268
        self._one(c, "uncle", 0, ux, uy + (int(t * 1.6) % 2 if u < 0 else 0), s)
        if u >= 0:
            return self._held(c, lx, ly, u, "sword1", s)
        k = min(1, max(0, (t - .3) / 1.4))
        self._one(c, "side", int(t * 13) % 8 if 0 < k < 1 else 8, 690 + (lx - 690) * k, ly, s)
        v = (t - 1.9) / 1
        if v > 0:                                               # he gives it to him
            k = ease(v)
            self._icon(c, "sword1", ux + 8 + (lx + 8 - ux) * k, uy - 60 - 70 * math.sin(math.pi * k * .75) - 8 * k, 24 + 56 * min(1, v * 3))
            self._twinkle(c, ux + 30 + 70 * k, uy - 120, v)

    def _stone(self, c, t, u):
        s = 3
        self._place(c, "grove", 0, 0, s)
        x, y, foot = 319, 225, 318
        for i, (fx, at, speed, size, turn) in enumerate(self.bits[:22]):     # leaves fall, and what glows in the woods rises
            k = (at + t * speed * .16) % 1
            if i % 2:
                c.rect(round(fx + 26 * math.sin(turn + k * 7)), round(k * 400), size + 2, 3, ("#7FD069", "#CDE86B")[i // 2 % 2])
            elif math.sin(turn + t * 3) > -.3:
                c.rect(round(fx + 14 * math.sin(turn + t)), round(400 - k * 400), size, size, "#F6FFC4", 1)
        for i, (gx, gy, side, begins) in enumerate(((78, 352, -1, .2), (566, 346, 1, .7), (120, 398, -1, 1.3), (520, 66, 1, 1.0))):
            k = min(1, max(0, (t - begins) / 1.5))              # squirrels come hopping, and stay to watch
            hop = abs(math.sin(k * 5 * math.pi)) * 22 if k < 1 else abs(math.sin((t + i * .3) * 5)) * 7 * (u > 0)
            sx = gx + side * 150 * (1 - k)
            c.rect(round(sx - 18), gy - 4, 36, 6, "#3B7F3C", 2)
            self._one(c, "squirrel", int(k < 1 and hop > 6), sx, gy - hop, s, side > 0)
        if u >= 0:
            self._held(c, x, foot, u, "sword2", s)
        else:
            shake = 0 if t < 1.3 else (-2, 2, 0)[int(t * 24) % 3] * min(1, t - 1.1)
            up = ease((t - 2.3) / .7) * 62
            if t > 2.2:
                self._shine(c, x, y - 40, t, .4 * ease((t - 2.2) / .6))
            self._one(c, "blade", 0, x + (shake if t < 2.3 else 0), y - up, s)
            if 1.3 < t < 2.5:
                for i in range(6):
                    k = (t * 2.4 + i / 6) % 1
                    c.rect(round(x + (i - 2.5) * 16 * (.4 + k)), round(y - 6 - 34 * math.sin(math.pi * k)), 4, 4, ("#FFFFFF", "#BFE9FF")[i % 2])
            k = min(1, max(0, t - .3))
            self._one(c, "link", 1 + int(t * 13) % 7 if 0 < k < 1 else 0, x + (shake / 2 if t < 2.3 else 0), foot + 110 * (1 - k), s)
        for i, (at, high, way, speed) in enumerate(((.3, 60, 1, 150), (1.0, 120, -1, 170), (1.7, 34, -1, 140), (2.9, 90, 1, 190), (3.1, 150, -1, 180), (3.3, 40, 1, 160))):
            fly = (t - at) * speed
            if -40 < fly < 760:                                 # and birds fly by, more as it is free
                self._one(c, "bird", int(t * 9 + i) % 2, fly - 40 if way > 0 else 680 - fly, high + 24 + 14 * math.sin(t * 3 + i), s, way > 0)
        for i in range(3):                                      # butterflies
            bx, by = (150, 480, 330)[i] + 60 * math.sin(t * .9 + i * 2), (300, 270, 60)[i] + 30 * math.sin(t * 1.7 + i)
            wide = 3 + round(5 * abs(math.sin(t * 11 + i)))
            ink = ("#FFD24A", "#FF9AC8", "#8CC8FF")[i]
            c.rect(round(bx - wide), round(by), wide, 8, ink, 1)
            c.rect(round(bx + 3), round(by), wide, 8, ink, 1)
            c.rect(round(bx), round(by) - 1, 3, 10, "#2A2030")

    def _smiths(self, c, t, u):
        s = 4
        self._place(c, "smithy", 0, 26, s)
        at = lambda x, y: (x * s, (y - 26) * s)
        works, (ax, ay) = t < 2.1, at(75, 74)
        for i, (name, x, first) in enumerate((("smith", 31, 0), ("other", 74, 48))):
            f = (t * 60 + 60 + first) % 96
            pose = 0 if f < 8 or 40 <= f < 48 else 3 if f < 40 else 1 if f < 56 else 2
            px, py = at(x + 22, 84)
            if works or not i:
                self._one(c, name, pose if works else 0, px, py, s)
            if works and 8 <= f < 26:                           # it rings, and sparks fly
                k = (f - 8) / 18
                for n in range(12):
                    a = math.pi * (n + .5) / 12
                    c.rect(round(ax + math.cos(a) * 110 * k), round(ay - 12 - math.sin(a) * 80 * k + 60 * k * k), 6 - int(4 * k), 6 - int(4 * k),
                           ("#FFFFFF", "#FFD45A", "#FF8A2A")[n % 3])
        lx, ly, hx, hy = 490, 336, 88 * s, 58 * s
        k = ease((t - 2.5) / .8)                                # the one on the right brings it
        bx, by = hx + (420 - hx) * k, hy + (328 - hy) * k
        if not works:
            step = abs(math.sin(t * 12)) * 5 if 0 < k < 1 else 0
            self._one(c, "bare", 0, bx, by - step, s, True)
        if u >= 0:
            return self._held(c, lx, ly, u, "sword3", s)
        w = min(1, max(0, (t - .4) / 1.1))
        self._one(c, "link" if w < 1 else "side", 1 + int(t * 13) % 7 if 0 < w < 1 else 8 if w == 1 else 0, lx, ly + 150 * (1 - w), s)
        if works:
            if int(t * 10) % 2:
                self._light_spot(c, ax, ay)
            self._icon(c, "sword3", ax, ay - 8, 64)
        else:
            v, g = ease((t - 2.1) / .4), ease((t - 3.3) / .4)
            x, y = ax + (bx - 18 - ax) * v, ay - 8 + (by - 118 - ay) * v
            self._icon(c, "sword3", x + (lx + 16 - x) * g, y + (ly - 122 - y) * g - 40 * math.sin(math.pi * g), 64 + 16 * g)

    @staticmethod
    def _light_spot(c, x, y):
        for w, h, ink in ((104, 26, "#FF8A2A"), (84, 18, "#FFD45A")):
            c.rect(round(x - w / 2), round(y - h / 2), w, h, ink, 5)

    @staticmethod
    def _three(c, x, y, side, ink, edge):
        """a triangle; x, y: its top"""
        n = 18
        for i in range(n):
            w, a, b = side * (i + 1) / n, round(y + side * .87 * i / n), round(y + side * .87 * (i + 1) / n)
            c.rect(round(x - w / 2) - 3, a, round(w) + 6, b - a + (3 if i == n - 1 else 0), edge)
            c.rect(round(x - w / 2), a, round(w), b - a, ink)

    def _gold(self, c, t, u):
        self._light(c, "gold", t)
        k = ease((t - .2) / 1.2)
        side, top = 132, 34
        for i, (x, y, a) in enumerate(((320, top, -90), (320 - side / 2, top + side * .87, 150), (320 + side / 2, top + side * .87, 30))):
            far, glow = 420 * (1 - k), .5 + .5 * math.sin(t * 5 - i * 2)     # the three come together behind it
            self._three(c, x + math.cos(math.radians(a)) * far, y + math.sin(math.radians(a)) * far, side,
                        "#FFE27A" if glow > .6 else "#F2B93A" if glow > .25 else "#E0A22C", "#7A4408")
        for fx, at, speed, size, turn in self.bits:             # gold rains
            v = (at + t * speed * .45) % 1
            c.rect(round(fx + 10 * math.sin(turn + t * 2)), round(v * 400), size, size, ("#FFF4B8", ui.GOLD, "#FFC83C")[size % 3])
        for i in range(3):                                      # rings of light
            v = (u - i * .5) / 1.1
            if 0 < v < 1:
                for n in range(28):
                    a = n * math.pi / 14 + i
                    s = round(12 * (1 - v)) + 2
                    c.rect(round(320 + math.cos(a) * 400 * v), round(170 + math.sin(a) * 300 * v), s, s, "#FFF4B8")
        self._comes(c, t, u, "sword4", 176, 190)
        self._burst(c, 320, 180, u, far=340)

    def _comes(self, c, t, u, icon, y, big):
        """it comes down from above and floats there"""
        k = min(1, max(0, (t - self.gets + .6) / .6))
        if k <= 0:
            return
        size = big * (1 + .22 * math.sin(math.pi * min(1, max(0, u) / .4)))
        self._icon(c, icon, 320, y - 340 * (1 - k * k) + 6 * math.sin(max(0, u) * 2.4), size)
        for i in range(5):
            self._twinkle(c, 320 + (58, -62, 20, -24, 76)[i], y + (-66, 48, -16, 12, 30)[i], (max(0, u) * .8 + i * .37) % 1.4, 5)

    def _silver(self, c, t, u):
        self._light(c, "silver", t * .7)
        for fx, at, speed, size, turn in self.bits:             # it glitters
            v = (at + t * speed * .5) % 1
            self._twinkle(c, fx, turn / 6 * 360, v * 1.6, 2 + size % 2, "#E8F2FF")
        for y, at, way, s in self.shots:                        # arrows fly from both sides
            v = (t - at) / .55
            for again in (0, 1):
                w = v - again * 4.4 - (.8 if again else 0)
                if 0 < w < 1.25:
                    self._arrow(c, -140 + 800 * w if way > 0 else 780 - 800 * w, y, way, s)
        self._comes(c, t, u, "bow2", 180, 176)
        self._burst(c, 320, 180, u, ("#FFFFFF", "#BFD6F2", "#7FA6D8"), 340)

    @staticmethod
    def _arrow(c, x, y, way, s):
        """x: its point"""
        put = lambda a, b, w, h, ink: c.rect(round(x - way * a - (w if way > 0 else 0)), round(y + b), w, h, ink)
        for n in range(5):                                      # what it leaves behind it
            put(26 * s + n * 7 * s, -s / 2 * (1 - n / 6), 7 * s, max(1, round(s * (1 - n / 6))), ("#DCEBFF", "#A9C6EA", "#7A9BC8", "#4E6C9A", "#31486E")[n])
        put(5 * s, -s / 2, 20 * s, s, "#B98A52")
        for n in range(3):
            put(n * 2 * s, -(n + .5) * s, 2 * s, round((2 * n + 1) * s), "#FFFFFF" if n < 2 else "#C6D8EE")
        for b in (-1.5, .5):
            put(20 * s, b * s, 6 * s, s, "#EAF3FF")


class Grab(Scene):
    """the hand comes from the ceiling and takes Link, right as it does in the game; and where he came in, he falls out. All of
    it in the map's place, beneath what can be touched there"""
    LASTS, S = 4.75, 4                      # (how large a pixel is)
    FLOOR = 27, 57, 160, 32                 # a piece of the vault's bare floor, which goes on and on
    DOOR = 27, 76, 160                      # and where he comes in: left, top, how wide

    def __init__(self, now, own=None):
        self.since, self.own = now, own

    def over(self, now):
        return now >= self.since + self.LASTS + OPENS

    def draw(self, c, box, now):
        t, s, (left, top, wide, tall) = now - self.since, self.S, box
        k = min(ease((t + .05) / .15), 1 - ease((t - self.LASTS) / OPENS))
        half = round(tall / 2 * k)
        if half < 1:
            return
        c.clip(left, top + tall // 2 - half, wide, 2 * half)
        (self._takes if t < 2.95 else self._drops)(c, box, t, s)
        c.clip(*box)

    @staticmethod
    def _shut(c, box, k):
        """dark, from above and below"""
        left, top, wide, tall = box
        h = round(tall / 2 * k)
        c.rect(left, top, wide, h, "#000000")
        c.rect(left, top + tall - h, wide, h, "#000000")

    def _takes(self, c, box, t, s):
        left, top, wide, tall = box
        x, foot = left + wide // 2, top + tall // 2 + 74
        jolt = (-5, 4, -3, 2)[int(t * 30) % 4] if .42 < t < .68 else 0
        fx, fy, fw, fh = self.FLOOR
        for y in range(top - 12, top + tall + 12, fh * s):
            c.image("sw.vault", (fx, fy, fw, fh), jolt, y - jolt, fw * s, fh * s)
        c.image("sw.dark", (0, 0, *SHINE), left - 60, foot - round(.72 * 480), wide + 120, 720)
        down, up = min(1, t / .42) ** 2, max(0, min(1, (t - 1.05) / .75)) ** 2
        broad = 50 + 110 * down * (1 - up)
        for k, ink in ((1, "#1C2417"), (.7, "#0B0F0A")):        # its shadow
            c.rect(round(x - broad * k / 2), round(foot - 11 * k), round(broad * k), round(20 * k), ink, 6)
        shut = t >= .42
        wriggle = 5 * math.sin(t * 34) if .6 < t < 1.8 else 0
        if t < 2:
            self._one(c, "hold" if shut else "link", 1 if shut else 0, x + wriggle, foot - 420 * up, s)
            self._one(c, "hand", int(shut), x + wriggle / 2, foot + 20 - 440 * (1 - down) - 420 * up, 7)
            return
        k = min(1, (t - 2) / .55) ** 2                          # now it reaches out of there
        size = 90 + 2700 * k
        c.image("sw.hand", (24 * (k > .3), 0, 24, 24), round(x - size / 2), round(top + tall / 2 - size * .55), round(size), round(size))
        self._shut(c, box, min(1, max(0, (t - 2.45) / .4)))     # and it is dark in there

    def _drops(self, c, box, t, s):
        left, top, wide, tall = box
        u, x, foot = t - 2.95, 320, top + 206
        dx, dy, dw = self.DOOR
        c.image("sw.vault", (dx, dy, dw, 160 - dy), 0, top, dw * s, (160 - dy) * s)
        fall = min(1, max(0, u - .15) / .85) ** 2
        broad = 24 + 50 * fall
        c.rect(round(x - broad / 2), foot - 8, round(broad), 14, "#141420", 5)
        name, i, flip = (("link", 0, 0), ("side", 8, 0), ("hold", 1, 0), ("side", 8, 1), ("hold", 1, 0))[int(u * 14) % 4 if fall < 1 else 4]
        self._one(c, name, i, x, foot - 330 * (1 - fall) - (10 * math.sin(math.pi * min(1, (u - 1) / .2)) if u > 1 else 0), s, flip)
        v = (u - 1) / .5
        if 0 < v < 1:                                           # dust
            for n in range(10):
                side = 1 if n % 2 else -1
                size = round((14 - n // 2) * (1 - v))
                c.rect(round(x + side * (30 + (30 + n * 12) * v)), round(foot - 6 - n * 5 * v), size, size, ("#C8C0D8", "#8E88A8")[n // 2 % 2], 2)
        self._shut(c, box, 1 - ease(u / .3))                    # out of the dark again
