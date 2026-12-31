"""What stands over the map while there is nobody on it, "Game over" and the like: how it comes and how it goes."""
from . import ui
from .title import ease, leap, mix
from .ui import DIM

SHADES = 32                                     # of the veil: row 0 from nothing to dark, row 1 by way of red
DARK, RED = (12, 15, 18, 205), (190, 22, 30, 150)
FALL, ALL, HINT, OUT = .42, .3, .3, .3          # seconds: a letter's way, until the last sets out, the line below, all of it away
GLOWS = {"r": "#E8483C", "g": "#F0C545", "z": "#74C765", "v": "#2CC0BC"}


def veil():
    """-> the picture of its shades: width, height, RGBA"""
    def shade(red, u):
        a, b, k = ((0, 0, 0, 0), RED, u / .3) if red and u < .3 else (RED, DARK, (u - .3) / .7) if red else ((*DARK[:3], 0), DARK, u)
        a = (*b[:3], 0) if not a[3] else a
        return bytes(round(p + (q - p) * k) for p, q in zip(a, b))
    return SHADES, 2, b"".join(shade(y, x / (SHADES - 1)) for y in (0, 1) for x in range(SHADES))


class Rest:
    def __init__(self):
        self.what = self.old = None             # what it says, and what it said: (text, tint, the line below, with a veil)
        self.since = 0.0                        # since when; None: from the next picture on

    def turn(self, what, fresh):
        """what: as above, or None for nothing. fresh: that is so only now, and they see it"""
        if what != self.what:
            self.old, self.what, self.since = self.what if fresh else None, what, None if fresh else 0.0

    def shows(self, now):
        """whether there is anything to draw"""
        return bool(self.what or self.old and (self.since is None or now - self.since < OUT))

    def draw(self, c, now, box, mid, y):
        """box: what the veil covers; mid, y: the middle of the words, and their top -> whether it still moves"""
        if self.since is None:
            self.since = now
        t = now - self.since
        if self.old:
            if t < OUT:
                self._leaves(c, t / OUT, box, mid, y)
                return True
        if not self.what:
            self.old = None
            return False
        text, tint, below, veiled = self.what
        t -= OUT if self.old else 0
        width = ui.menu_width(text.upper())
        there, each = FALL + ALL, ALL / len(text)
        if veiled:
            u = 1 if self.old and self.old[3] else min(1, t / (there if tint == "r" else FALL))
            self._veil(c, u, tint == "r", box)
        if t >= there:
            c.menu(mid, y, text, tint, "c")
        else:
            x, n = mid - width / 2, 0
            for ch in text.upper():
                w = ui.menu_width(ch)
                u = (t - n * each) / FALL
                if ch != " " and u > 0:         # Game over falls into place, the others rise
                    c.menu(x, y + round((-34 if tint == "r" else 22) * (1 - leap(u))), ch, tint)
                x, n = x + w, n + 1
        self._line(c, mid, y + 23, width * ease((t - .1) / there), tint)
        u = (t - there) / HINT
        if below and u > 0:
            c.text(mid, y + 28, below, 14, mix("#%02X%02X%02X" % DARK[:3], DIM, min(1, u)), 0, "c")
        return u < 1

    def _leaves(self, c, u, box, mid, y):
        """the words close onto their line, that one onto its middle, and the map comes back"""
        text, tint, below, veiled = self.old
        if veiled:
            self._veil(c, 1 if self.what and self.what[3] else 1 - ease(u), False, box)
        k = max(0, 1 - u * 1.8)
        if k:
            had = c.clip_box
            c.clip(mid - 200, y + 23 - 25 * k, 400, 25 * k)
            c.menu(mid, y + round(25 * (1 - k)), text, tint, "c")
            c.unclip()
            if had:
                c.clip(*had)
        self._line(c, mid, y + 23, ui.menu_width(text.upper()) * (1 - ease(u * 1.3 - .3)), tint)

    @staticmethod
    def _line(c, mid, y, w, tint):
        if w >= 2:
            c.rect(round(mid - w / 2), y, round(w), 2, GLOWS[tint])

    @staticmethod
    def _veil(c, u, red, box):
        n = round(max(0, min(1, u)) * (SHADES - 1))
        if n:
            c.image("veil", (n, int(red), 1, 1), *box)
