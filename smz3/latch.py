"""A Metroid has Samus: for as long as it holds on to her, it sits over the touch screen too. Its dome runs around the edge,
what is in it beats over the page, and its teeth are in the lower edge."""
import math
import struct

from .title import ease
from .ui import H, W

ROOMS = {0xDAE1, 0xDB31, 0xDB7D, 0xDBCD, 0xDCB1}        # where they are: four rooms of Tourian, and that of the great one
ENEMIES = 0x7E0F78, 0x200                   # the room's first eight, 0x40 each; Metroids are always among them
METROID, GREAT = 0xDD7F, 0xEEBF
HOLDS = (0x3A, 2), (0x30, 0xF21B)           # where the word is that says so, and what it says: of these and of the great one
FILE = "metroid"                            # one of foes.FILES
DOMES, SPARKS = 4, 5                        # the recipe's pictures: as many of the dome, of what is in it, and sparks
COMES, GOES, SLIP = .28, .5, .3             # seconds; the last: so long a bomb may shake it off before it bites again
BEAT = .27                                  # as long as one of its pictures is there
RIM, SKIN, CORE = 225, 70, 30               # how much one sees of it; of what is in it the more, the lighter it is


def holds(enemies):
    """whether one of them has her. enemies: what lies at ENEMIES"""
    for at in range(0, len(enemies) - 0x3F, 0x40):
        kind, = struct.unpack_from("<H", enemies, at)
        if kind in (METROID, GREAT):
            where, what = HOLDS[kind == GREAT]
            if struct.unpack_from("<H", enemies, at + where)[0] == what:
                return True
    return False


def pictures(made):
    """made: foes.make()'s answer -> {name: the same pictures, as one sees through them: the beats, then the sparks}"""
    w, h, px = made
    h //= 2
    n = 2 * DOMES + SPARKS
    size = w // n
    out = bytearray((DOMES + SPARKS) * size * h * 4)
    wide = (DOMES + SPARKS) * size
    for k in range(DOMES + SPARKS):
        for y in range(h):
            for x in range(size):
                at = (y * wide + k * size + x) * 4
                if k >= DOMES:
                    i = (y * w + (k + DOMES) * size + x) * 4
                    out[at:at + 4] = px[i:i + 4]
                    continue
                i, j = (y * w + k * size + x) * 4, (y * w + (k + DOMES) * size + x) * 4
                skin, core = px[i:i + 4], px[j:j + 4]
                if skin[3]:                     # (its light edge, and the dark of it)
                    light = skin[1] > 190 or skin[0] > 100
                    a, c = RIM if light else SKIN, skin
                    if core[3] and not light:
                        a, c = CORE + core[0] * 2 // 5, core
                elif core[3]:
                    a, c = (255 if y > h * .68 else CORE + core[0] * 2 // 5), core         # (its teeth)
                else:
                    continue
                out[at:at + 4] = bytes(c[:3]) + bytes((a,))
    return {FILE: (wide, h, bytes(out))}


class Latch:
    def __init__(self, now):
        self.since, self.last, self.left = now, now, None

    def follow(self, has, now):
        """has: whether it still has her"""
        if has:
            self.last = now
            if self.left is not None:           # (it bites again)
                self.since, self.left = now, None
        elif self.left is None and now - self.last > SLIP:
            self.left = now

    def draw(self, c, now, size):
        """size: of one of its pictures -> whether there is more to come"""
        w, h = size
        t, grip = now - self.since, 1.0
        if self.left is not None:               # it lets go, and is off upward
            k = (now - self.left) / GOES
            if k >= 1:
                return False
            big, up = 1 + .25 * k, -k * k * (H * 1.3)
        else:                                   # down on it from above, and it closes
            k = ease(min(1, t / COMES))
            big, up = 1.7 - .7 * k, -(1 - k) * H * .8
            if k >= 1:                          # it sucks: tighter with each beat
                grip = 1 - .018 * (.5 - .5 * math.cos((t - COMES) * 2 * math.pi / (2 * BEAT)))
        # (the dome's own edge runs along the panel's: it is three quarters of the picture wide)
        wide, high = round(W * 1.31 * big * grip), round(H * 1.03 * big * (2 - grip))
        x, y = (W - wide) // 2, round(up) - round(H * .012)
        beat = int(t / BEAT)
        c.image(FILE, (beat % DOMES * w, 0, w, h), x, y, wide, high)
        flash = int(t / .07)
        if self.left is None and t > COMES and flash * 7 % 11 < 6:
            c.image(FILE, ((DOMES + flash % SPARKS) * w, 0, w, h), x, y, wide, high)
        return True
