"""Under the bridge: while Link is with the one who sleeps there, the map gives way to that place, in the shade of the
bridge with the water's light on it. He sleeps by his fire, wakes, and hands over what he has. The map goes and comes back
as the game's own picture does: in blocks that grow, into the dark, and out of it."""
import math

from . import foes, game, icons, ui
from .title import ease
from .where import BLOCKS

SIZES = 15                          # of the blocks
FADE = {k: SIZES * v for k, v in BLOCKS.items()}          # (the way they go, what the picture does) -> seconds
FINEST = 3                          # what the smallest are across, on the panel's 640
PLACE = 216, 112                    # the picture's size: three times that covers the map
HOBO, FIRE = (64, 40), (124, 40)    # where they are on it
GIVES = 3.6                         # seconds he holds it out
LOCATION = 318                      # what he has, among the randomizer's places


class Camp:
    def __init__(self, now):
        self.since = now
        self.there = False                  # the place shows, not the map
        self.fade = None                    # [the way they go, "shuts", "dark" or "opens", since when, what shows in blocks]
        self.does, self.did = None, now     # what he does: bosses.sleeper(); since when
        self.gives = None                   # since when he holds it out
        self.item = None                    # what it is, once they have it: (its number, its name, since when)
        self.over = False

    def step(self, now, under, snap):
        """under: sync.Room.under; snap("map" or "camp") -> that page's map box in blocks, of each size. -> whether the page
        is to be drawn anew"""
        was = self.there, self.over
        if under:
            way, what, more, at = under
            if way:
                f = self.fade
                if what == "shuts" and not (f and f[:2] == [way, what]) and not (f and f[0] == way):
                    self.fade = [way, what, at - more, snap("map" if way == "in" else "camp")]
                elif what != "shuts" and (not f or f[0] != way):    # (only seen as it was dark already)
                    self.fade = [way, "dark", now, None]
                f = self.fade
                if f[1] != "opens":
                    if what == "opens":
                        self.fade = [way, what, at - more, f[3] if f[1] == "dark" and f[3] else self._turned(way, snap)]
                    elif f[1] == "shuts" and (what == "dark" or now - f[2] >= FADE[way, "shuts"]):
                        self.fade = [way, "dark", now, None]
                        self.fade[3] = self._turned(way, snap)
            else:
                if not self.fade or self.fade[0] == "out":
                    self.fade = None
                elif self.fade[1] != "opens":
                    self.fade = [self.fade[0], "opens", now, self.fade[3] or self._turned("in", snap)]
                self.there = True
                self._does(more, now)
        elif not self.fade or self.fade[0] == "in" and self.fade[1] != "opens":
            self.there, self.over = False, True
        elif self.fade[0] == "out" and self.fade[1] == "shuts" and now - self.fade[2] > FADE["out", "shuts"] + 2:
            self.over = True
        elif self.fade[0] == "out" and self.fade[1] == "dark":
            self.fade = ["out", "opens", now, self.fade[3]]
        if self.fade and self.fade[1] == "opens" and now - self.fade[2] >= FADE[self.fade[0], "opens"]:
            self.over = self.fade[0] == "out" or self.over
            self.fade = None
        return was != (self.there, self.over)

    def _turned(self, way, snap):
        self.there = way == "in"
        return snap("camp" if self.there else "map")

    def _does(self, does, now):
        if does != self.does:
            if does >= 2 and self.does in (0, 1):
                self.gives = now
            self.does, self.did = does, now

    def gave(self, item, now):
        """item: its number"""
        self.item = item, game.item_name(item), max(now, self.gives or now)

    def blocks(self, now):
        """-> None: all is as it is; -1: dark; or the size of the blocks"""
        if not self.fade:
            return None
        if self.fade[1] == "dark":
            return -1
        k = (now - self.fade[2]) / BLOCKS[tuple(self.fade[:2])]
        if self.fade[1] == "shuts" and k >= SIZES:
            return -1
        return max(0, min(SIZES - 1, int(k if self.fade[1] == "shuts" else SIZES - 1 - k)))

    def veil(self, c, box, now):
        """the blocks, or the dark, over the map's box. -> whether that is all there is to see"""
        n = self.blocks(now)
        if n is None:
            return False
        if n < 0 or not self.fade[3]:
            c.rect(*box, ui.BLACK)
        else:
            size, across, down, data = self.fade[3][n]
            c.pixels(box[0], box[1], across * size, down * size, across, down, data, True)
        return True

    # -- the place itself

    def draw(self, c, box, now):
        t = now - self.since
        w, h = PLACE
        ox, oy = box[0] + box[2] // 2 - w * 3 // 2, box[1] + (box[3] - h * 3) // 2
        at = lambda x, y: (ox + x * 3, oy + y * 3)
        c.image("camp", (0, int(t * 7) % foes.LIGHTS * h, w, h), ox, oy, w * 3, h * 3)
        awake, given = self.does == 1, self.gives is not None and now - self.gives < GIVES
        up = 1.6 if awake or given else 1                   # the fire flares up
        big = 24 * up * (1 + .06 * math.sin(t * 9))
        x, y = at(*FIRE)
        for i in range(7 if up > 1 else 3):                 # sparks from it
            k = (t * (.5 + i * .07) + i * .37) % 1
            c.rect(round(x + 10 + 9 * math.sin(i * 2.1 + k * 5)), round(y + 6 - k * (70 if up > 1 else 42)), 3, 3,
                   ("#FFE28A", "#F59A3C", "#B8512A")[min(2, int(k * 3))])
        c.image("fire", (int(t * 7.5) % 2 * 8, 0, 8, 8), round(x + 12 - big / 2), round(y + 24 - big), round(big), round(big))
        for i in range(2):                                  # and its smoke
            k = (t * .33 + i / 2) % 1
            s = round(4 + 5 * k)
            c.rect(round(x + 10 + 8 * math.sin(k * 6 + i)), round(y - 14 - k * 80), s, s, ("#8C949C", "#6C757C", "#4C555C")[int(k * 3)])
        pose = 2 if given else 1 if awake and int((now - self.did) * 5) % 4 else 0
        x, y = at(*HOBO)
        if awake and now - self.did < .5:                   # (with a start)
            y -= round(9 * math.sin(math.pi * (now - self.did) / .5))
        c.image("hobo", (pose * 32, 0, 32, 22), x, y, 96, 66)
        if awake:
            self._start(c, x + 34, y - 8, now - self.did)
        elif not given:
            self._snores(c, x + 30, y + 6, t)
        self._gift(c, x + 60, y - 10, now)

    @staticmethod
    def _snores(c, x, y, t):
        for i in range(3):
            k = (t / 3.3 + i / 3) % 1
            s = 2 + round(2.4 * k)                          # (a letter of five by five)
            a, b = round(x + 14 * math.sin(k * 5 + i) + k * 26), round(y - k * 78)
            ink = "#FFFFFF" if k < .6 else "#B9C6D0" if k < .82 else "#6D7C88"
            for dark in (1, 0):
                for bx, by, bw in ((0, 0, 5), (3, 1, 1), (2, 2, 1), (1, 3, 1), (0, 4, 5)):
                    if dark:
                        c.rect(a + bx * s - 2, b + by * s - 2, bw * s + 4, s + 4, "#101820")
                    else:
                        c.rect(a + bx * s, b + by * s, bw * s, s, ink)

    @staticmethod
    def _start(c, x, y, t):
        """the snores pop, and he is wide awake"""
        if t < .35:
            for i in range(8):
                a, far = i * math.pi / 4, 8 + t * 90
                c.rect(round(x + math.cos(a) * far), round(y - 20 + math.sin(a) * far), 5, 5, ui.INK)
        elif t < 1.7:
            up = round(5 * math.sin(min(1, (t - .35) * 5) * math.pi))
            for grow, ink in ((3, "#101820"), (0, ui.GOLD)):
                c.rect(x - 4 - grow, y - 40 - up - grow, 9 + 2 * grow, 22 + 2 * grow, ink)
                c.rect(x - 4 - grow, y - 13 - up - grow, 9 + 2 * grow, 8 + 2 * grow, ink)

    def _gift(self, c, x, y, now):
        if not self.item or now - self.item[2] > GIVES:
            return
        item, name, since = self.item
        t = now - since
        k, away = ease(t / .7), ease((t - GIVES + .45) / .45)
        mx, my = x + (320 - x) * k, y + (190 - y) * k + 4 * math.sin(t * 3)
        big = round((30 + 90 * k) * (1 - away))
        for i in range(16):
            a, far = i * math.pi / 8 + t * .9, (40 + 34 * math.sin(t * 2.3 + i * 1.9)) * (.5 + k) * (1 - away) + 14
            s = 2 + int(2.5 + 2.4 * math.sin(t * 7 + i * 2.6))
            c.rect(round(mx + math.cos(a) * far * 1.4), round(my + math.sin(a) * far), s, s, (ui.GOLD, ui.INK, "#FFF6CF")[i % 3])
        if big > 4:
            icon = game.item_icon(item) or game.map_icon(name)
            c.image("icons", icons.source(icon, True), round(mx - big / 2), round(my - big / 2), big, big)
        if .5 < t < GIVES - .3:
            size = next((n for n in range(30, 14, -2) if ui.width(name, n, 1) <= 560), 15)
            wide = ui.width(name, size, 1)
            c.rect(round(320 - wide / 2) - 14, 268, wide + 28, 46, "#101820", 6)
            c.mid(320, 268, 46, name, size, ui.GOLD, 1, "c")
