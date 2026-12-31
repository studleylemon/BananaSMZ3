"""The fanfare on the touch screen when an item comes or goes: a banner across it with the item, sparks flying."""
import math

from . import game, icons, mapmaker, ui
from .ui import BLACK, GOLD, INK, METROID, W, ZELDA

LASTS, MIDDLE, HALF = 4.4, 224, 62      # seconds; the banner's middle and half its height
OPENS = .3                              # and until the banner is open, or closed
MANY = 3                                # with more than these still to tell, the status line alone does
_SPARKS = [(i * 2.39996, 150 + i * 53 % 230, 6 + i * 7 % 9, i % 3) for i in range(42)]     # angle, reach, size, colour


def _out(t):
    """0 to 1, fast at first"""
    return 1 - (1 - min(1, max(0, t))) ** 3


def _ease(t):
    """0 to 1, slow at both ends"""
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def moves(t):
    """whether all of the banner is on its way: nothing else is to hold it up then"""
    return t < OPENS + .25 or LASTS - OPENS - .05 < t < LASTS


def _size(name, room):
    return next((n for n in range(44, 18, -2) if ui.width(name, n, 1) <= room), 18)


def _wide(s, table):
    """in the game's own letters, which share the dark line between them"""
    return sum(5 if ch == " " else table[ch][1] - 1 for ch in s) + 1


def _own(name, which, table, room):
    """how the name is written in the game's own letters -> (how many times their size, its lines), or None if it can't be"""
    if which == "s":
        name = name.upper()             # (it has capitals only)
    if not table or any(ch != " " and ch not in table for ch in name):
        return None
    words, tall = name.split(" "), mapmaker.CELL[which][1]
    for k in (4, 3, 2):
        for n in range(len(words), 0, -1):      # in one line, or two, the first as long as it can be
            lines = [" ".join(w) for w in (words[:n], words[n:]) if w]
            if len(lines) * k * tall <= 60 and all(k * _wide(s, table) <= room for s in lines):
                return k, lines
    return None


def draw(c, news, t, marks, letters={}):
    """t: seconds since it began; marks: the maps' little pictures are there; letters: and each game's own, which: table
    -> whether there is more to come"""
    if t >= LASTS:
        return False
    metroid = news.item >= 0xB0
    c.th = METROID if metroid else ZELDA
    lit, name = c.th.lit, game.item_name(news.item)
    if t < 0.6 and t % 0.3 < 0.18:              # the edge of the screen flashes twice
        for x, y, w, h in ((0, 0, W, 10), (0, ui.H - 10, W, 10), (0, 10, 10, ui.H - 20), (W - 10, 10, 10, ui.H - 20)):
            c.rect(x, y, w, h, GOLD)
    for angle, reach, size, k in _SPARKS:       # from behind the banner
        far, left = _out(t / 1.3) * reach, size * (1 - t / 1.5)
        if left >= 1:
            x, y = W / 2 + math.cos(angle) * far * 1.5, MIDDLE + math.sin(angle) * far
            if 0 < x < W and 0 < y < ui.H:
                c.rect(round(x - left / 2), round(y - left / 2), round(left), round(left), (GOLD, lit, INK)[k])
    half = round(HALF * min(_ease(t / OPENS), _ease((LASTS - t) / OPENS)))
    c.rect(0, MIDDLE - half - 7, W, 2 * half + 14, BLACK)
    c.rect(0, MIDDLE - half - 4, W, 2 * half + 8, GOLD)
    c.rect(0, MIDDLE - half, W, 2 * half, c.th.panel)
    for i in range(-1, 9):                      # lights that run along both edges, one way above, the other below
        x = i * 80 + t * 220 % 80
        for x, y in ((x, MIDDLE - half - 4), (W - x - 34, MIDDLE + half)):
            a, b = max(0, x), min(W, x + 34)
            c.rect(round(a), y, round(b - a), 4, INK)
    if half < HALF - 8:
        return True
    icon, late = game.item_icon(news.item), 1 - _out((t - OPENS * .8) / 0.4)
    big = 2 * round(40 * (1 + 0.35 * (1 - _ease((t - OPENS * .8) / 0.4))))      # (even, so that its middle stays put)
    y = MIDDLE - big // 2
    if icon:
        c.image("icons", icons.source(icon, True), 78 - big // 2, y, big, big)
    elif marks:
        n = mapmaker.MARKS
        c.image("map.marks", (2 * n if metroid else 0, 0, n, n), 78 - big // 2, y, big, big)
    head, size = ui.fit(news.head, 16, 1, W - 160), _size(name, W - 160)
    c.menu(140, MIDDLE - 42, head, c.th.tint, "l", W - 156)
    which = "s" if metroid else "z"
    table = letters.get(which)
    own = _own(name, which, table, W - 160)
    if own:
        k, lines = own
        tall = mapmaker.CELL[which][1] * k
        slide = late * (W - 146 - k * max(_wide(s, table) for s in lines))
        for n, s in enumerate(lines):
            x, y = round(140 - k + slide), MIDDLE + 14 + round((n - len(lines) / 2) * tall)
            for ch in s:
                if ch == " ":
                    x += 5 * k
                    continue
                at, w = table[ch]
                c.image("map.text." + which, (at, 0, w, tall // k), x, y, w * k, tall)
                x += (w - 1) * k
        return True
    slide = late * (W - 146 - ui.width(name, size, 1))              # (in from the right)
    c.mid(140 + slide, MIDDLE - 16, 54, name, size, INK, 1, "l", W - 156)
    return True
