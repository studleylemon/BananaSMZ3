"""Link and Samus as they look in this game, chosen sprites and all, out of the ROM that was built: the player's mark
on the map, standing. make() -> their pictures, a row for each mail or suit."""
import struct
import time

LINK, SAMUS = (18, 26), (40, 50)        # a cell of each picture; Samus's is made smaller, see SMALL
SMALLER = (28, 35)                      # a cell once it is
SMALL = 2 / 3
_HEAD, _BODY = (1, 0), (3, 1)           # Link from the front: (column, row) of 16x16 on his sheet
_END = ((1, 2), 9), ((2, 0), 1)         # and with the Triforce, from behind: these, and how far down
_MAILS, _SUITS = 0x1BD308, (0x9B9400, 0x9B9520, 0x9B9800)
# the statue in the Bowling Alley while it carries Samus: a cell on the zoomed map and on the other, how much smaller it is there;
# its tiles, its colours, and its pictures: it stands, then the eight of its walk, each with how long it shows (in 1/60 s)
STATUE = ((50, 60), .66), ((34, 40), .42)
_STONE, _GRAY, _STANDS = 0xACBE00, (0xAAE31D, 0xAAE33D), 0xAAE8E7
_STRIDES = (0xAAEC49, 8), (0xAAE943, 11), (0xAAE9AE, 8), (0xAAEA1E, 6), (0xAAEA8E, 8), (0xAAEAFE, 11), (0xAAEB69, 8), (0xAAEBD9, 6)
WHITE, CLEAR = b"\xff\xff\xff\xff", bytes(4)


class _Rom:
    def __init__(self, f):
        self.f = f

    def sm(self, a, n):
        self.f.seek((a >> 16 & 0x7F) << 16 | a & 0xFFFF)
        return self.f.read(n)

    def z3(self, a, n):
        self.f.seek(0x400000 + ((a >> 16 & 0x7F) << 16 | a & 0xFFFF))
        return self.f.read(n)

    def word(self, a):
        return struct.unpack("<H", self.sm(a, 2))[0]


class _Own(_Rom):
    """the two games as they are, before any seed: either may be None"""
    def __init__(self, sm, z3):
        self.games = sm, z3

    def sm(self, a, n):
        a = (a >> 16 & 0x7F) * 0x8000 + (a & 0x7FFF)
        return self.games[0][a:a + n]

    def z3(self, a, n):
        a = (a >> 16 & 0x7F) * 0x8000 + (a & 0x7FFF)
        return self.games[1][a:a + n]


def _colors(b):
    five = lambda v: (v & 31) * 255 // 31
    return [None] + [bytes((five(v), five(v >> 5), five(v >> 10), 255)) for v in struct.unpack("<15H", b)]


def _tile(d, at):
    t = d[at:at + 32]
    return [[t[y] >> k & 1 | (t[y + 1] >> k & 1) << 1 | (t[y + 16] >> k & 1) << 2 | (t[y + 17] >> k & 1) << 3
             for k in range(7, -1, -1)] for y in range(0, 16, 2)]


def _link(rom, parts=((_BODY, 9), (_HEAD, 1))):
    """him as {(x, y): colour's number}, in a cell with one pixel to spare all round"""
    sheet = rom.z3(0x108000, 0x7000)

    out = {}
    for (col, row), y0 in parts:
        for ty in (0, 1):
            for tx in (0, 1):
                for y, line in enumerate(_tile(sheet, ((row * 2 + ty) * 16 + col * 2 + tx) * 32)):
                    for x, v in enumerate(line):
                        if v:
                            out[1 + tx * 8 + x, y0 + ty * 8 + y] = v
    return out


def _pose(rom, pose, frame):
    """one picture of Samus, the way the game puts it together -> {(x, y): colour's number}, about her middle"""
    vram = {}
    e = rom.sm(0x920000 | rom.word(0x92D94E + 2 * pose) + 4 * frame, 4)
    for table, group, n, base in ((0x92D91E, e[0], e[1], 0), (0x92D938, e[2], e[3], 8)):
        if group == 0xFF:
            continue
        d = rom.sm(0x920000 | rom.word(table + 2 * group) + 7 * n, 7)
        one, two = struct.unpack_from("<2H", d, 3)
        data = rom.sm(d[0] | d[1] << 8 | d[2] << 16, one + two)
        for i in range(one // 32):
            vram[base + i] = data, i * 32
        for i in range(two // 32):
            vram[16 + base + i] = data, one + i * 32
    out = {}
    for table in (0x929263, 0x92945D):
        at = rom.word(0x92808D + 2 * (rom.word(table + 2 * pose) + frame))
        if not at:
            continue
        n = rom.word(0x920000 | at)
        d = rom.sm(0x920000 | at + 2, n * 5)
        for k in reversed(range(n)):
            x, y, a = struct.unpack_from("<HbH", d, k * 5)
            size, x, flip, over = 1 + (x >> 15), (x & 511) - (x & 256) * 2, a >> 14 & 1, a >> 15
            for ty in range(size):
                for tx in range(size):
                    t = (a & 511) + (size - 1 - ty if over else ty) * 16 + (size - 1 - tx if flip else tx)
                    if t in vram:
                        for j, line in enumerate(_tile(*vram[t])):
                            for i, v in enumerate(line):
                                if v:
                                    out[x + tx * 8 + (7 - i if flip else i), y + ty * 8 + (7 - j if over else j)] = v
    return out


def _smaller(px, k):
    """{(x, y): RGBA} at another size, each new pixel the mean of what it covers"""
    out, n = {}, 3
    xs, ys = [p[0] for p in px], [p[1] for p in px]
    for y in range(int(min(ys) * k) - 1, int(max(ys) * k) + 2):
        for x in range(int(min(xs) * k) - 1, int(max(xs) * k) + 2):
            got = [px.get((int((x + (i + .5) / n) // k), int((y + (j + .5) / n) // k)))
                   for j in range(n) for i in range(n)]
            got = [c for c in got if c]
            if len(got) * 2 > n * n:
                out[x, y] = bytes(sum(c[q] for c in got) // len(got) for q in range(3)) + b"\xff"
    return out


def _soft(px, w, h, k):
    """{(x, y): RGBA}, which starts at 0, 0, as a picture of w x h, k times the size, with soft edges"""
    out, n = bytearray(w * h * 4), 3
    steps = [(i + .5) / n for i in range(n)]
    for y in range(h):
        for x in range(w):
            got = [c for c in (px.get((int((x + i) / k), int((y + j) / k))) for j in steps for i in steps) if c]
            if got:
                at = (y * w + x) * 4
                out[at:at + 4] = bytes([sum(c[q] for c in got) // len(got) for q in range(3)] + [255 * len(got) // (n * n)])
    return bytes(out)


# the little ones of the title screen, out of the two games. Link: his head and his bodies in a step's four pictures, a 1
# where one is turned round; Samus: her pose and its pictures. In their sheets a row for each of these, then the same turned
LITTLE, BIT, BITS = (.75, .62), ((14, 20), (32, 32)), (4, 10)       # (how much smaller; a cell; cells in a row)
KEPT = "title-1.pack"                                               # both, on the card: another number when they change
_WALKS = ((1, 0), ((3, 1, 0), (4, 1, 0), (3, 1, 0), (4, 1, 1))), ((2, 0), ((1, 2, 0), (0, 2, 0), (1, 2, 0), (0, 2, 1))), \
    ((0, 0), ((0, 1, 0), (1, 1, 0), (0, 1, 0), (2, 1, 0)))          # down, up, to the right
_MOVES = (1, (0,)), (9, range(10)), (0x19, range(1, 9))             # stands, runs, spins


def little(sm, z3, built=None, only=None):
    """-> {name: (w, h, RGBA)}: t.link and t.samus, of each game that is there; the lower half is them in white.
    built: a seed's ROM (open), which has both games in it, in place of the two; only: one of the names"""
    rom, out = _Rom(built) if built else _Own(sm, z3), {}
    for name, game, make, size, wide in (("t.link", z3, _walks, BIT[0], BITS[0]), ("t.samus", sm, _moves, BIT[1], BITS[1])):
        if not game and not built or only and name != only:
            continue
        try:
            rows = make(rom)
        except (ValueError, IndexError, struct.error):
            continue
        (w, h), k = size, LITTLE[name == "t.samus"]
        sheet = bytearray(w * h * 4 * wide * 2 * len(rows))
        for r, row in enumerate(rows):
            for n, px in enumerate(row):
                pic = _soft(px, w, h, k)
                time.sleep(.004)                                    # (the title moves meanwhile)
                for y in range(h):
                    line = pic[y * w * 4:(y + 1) * w * 4]
                    turned = b"".join(line[x:x + 4] for x in range(w * 4 - 4, -1, -4))
                    for at, d in ((r, line), (r + len(rows), turned)):
                        i = ((at * h + y) * wide + n) * w * 4
                        sheet[i:i + w * 4] = d
        light = bytearray(b"\xff") * len(sheet)                         # and all of it once more as light, beneath
        light[3::4] = sheet[3::4]
        out[name] = w * wide, h * 4 * len(rows), bytes(sheet + light)
    return out


def _walks(rom):
    ink, rows = _colors(rom.z3(_MAILS, 30)), []
    for head, bodies in _WALKS:
        row = []
        for n, (col, line, turned) in enumerate(bodies):
            body = _link(rom, (((col, line), 9),))
            if turned:
                body = {(17 - x, y): v for (x, y), v in body.items()}
            body.update(_link(rom, ((head, 1 + n % 2),)))           # (the head goes up and down)
            row.append({p: ink[v] for p, v in body.items()})
        rows.append(row)
    return rows


def _moves(rom):
    ink = _colors(rom.sm(_SUITS[0] + 2, 30))
    w, h = (round(v / LITTLE[1]) for v in BIT[1])
    rows = [[{(x + w // 2, y + (24 if pose != 0x19 else h // 2 + 3)): ink[v] for (x, y), v in _pose(rom, pose, n).items()}
             for n in frames] for pose, frames in _MOVES]
    if not all(all(row) for row in rows):
        raise ValueError("no pictures of Samus")
    return rows


def _sheet(rows, w, h, line=True):
    """pictures {(x, y): RGBA}, each with a white line around it, so that it stands out on any map"""
    out = []
    for px in rows:
        lines = [[CLEAR] * w for _ in range(h)]
        edge = {(x + i, y + j) for x, y in px for i, j in ((0, 1), (1, 0), (0, -1), (-1, 0))}
        for spots in (dict.fromkeys(edge if line else (), WHITE), px):
            for (x, y), c in spots.items():
                if 0 <= x < w and 0 <= y < h:
                    lines[y][x] = c
        out += [b"".join(line) for line in lines]
    return w, h * len(rows), b"".join(out)


def _statue(rom, at):
    """one picture of it, as the game puts it together -> {(x, y): RGBA}, about its middle"""
    tiles, inks = rom.sm(_STONE, 0x1200), [_colors(rom.sm(a + 2, 30)) for a in _GRAY]
    n, out = rom.word(at), {}
    if not 0 < n < 40:
        raise ValueError("no pictures of the statue")
    d = rom.sm(at + 2, n * 5)
    for k in reversed(range(n)):
        x, y, a = struct.unpack_from("<HbH", d, k * 5)
        size, x, flip, over, ink = 1 + (x >> 15), (x & 511) - (x & 256) * 2, a >> 14 & 1, a >> 15, inks[(a >> 9 & 7) == 2]
        for ty in range(size):
            for tx in range(size):
                t = (a & 511) - 256 + (size - 1 - ty if over else ty) * 16 + (size - 1 - tx if flip else tx)
                if 0 <= t < 0x90:
                    for j, line in enumerate(_tile(tiles, t * 32)):
                        for i, v in enumerate(line):
                            if v:
                                out[x + tx * 8 + (7 - i if flip else i), y + ty * 8 + (7 - j if over else j)] = ink[v]
    return out


def stride(now):
    """the row of its picture as it walks"""
    t = now * 60 % sum(n for _, n in _STRIDES)
    for row, (_, n) in enumerate(_STRIDES, 1):
        t -= n
        if t < 0:
            break
    return row


def statue(path):
    """-> {name: (w, h, RGBA)}: me.c and, smaller, me.c-; a row for each picture. Nothing if the ROM isn't as expected"""
    out = {}
    try:
        with open(path, "rb") as f:
            rom = _Rom(f)
            all_ = [_statue(rom, at) for at in (_STANDS,) + tuple(at for at, _ in _STRIDES)]
        for name, ((w, h), k) in zip(("me.c", "me.c-"), STATUE):
            rows = []
            for px in all_:
                rows.append({(x + w // 2 + round(6 * k), y + h // 2 + round(2 * k)): c for (x, y), c in _smaller(px, k).items()})
                time.sleep(.004)                                    # (the map goes on meanwhile)
            out[name] = _sheet(rows, w, h)
    except (ValueError, IndexError, struct.error):
        return {}
    return out


def make(path):
    """-> {name: (w, h, RGBA)}: me.z, me.s and, smaller, me.s-, me.end for the last scene, _figures() and statue(); nothing if the ROM isn't as expected"""
    try:
        return dict(_make(path), **statue(path))
    except (ValueError, IndexError, struct.error):
        return {}


def _figures(rom):
    """him as swords.py's scenes show him -> {name: (w, h, RGBA)}: me.link, me.side, me.hold; beneath each other a mail's,
    with its mirror, for each of the three"""
    from . import foes, swords
    sheet, out = bytes(0x80000) + rom.z3(0x108000, 0x7000), {}
    inks = [struct.unpack("<15H", rom.z3(_MAILS + 30 * i, 30)) for i in range(3)]
    for name in swords.HIS:
        all_ = [foes.make(name, sheet, None, what=dict(swords.pack()[name], colors=[ink])) for ink in inks]
        out["me." + name] = all_[0][0], sum(p[1] for p in all_), b"".join(p[2] for p in all_)
    return out


def _make(path):
    with open(path, "rb") as f:
        rom = _Rom(f)
        link, end = _link(rom), _link(rom, _END)
        mails = [_colors(rom.z3(_MAILS + 30 * i, 30)) for i in range(3)]
        figures = _figures(rom)
        samus = [_pose(rom, 0, 0)] + [_pose(rom, 0x9B, 0)] * 2      # (in the first suit, and with the wider shoulders)
        suits = [_colors(rom.sm(a + 2, 30)) for a in _SUITS]
    if not link or not all(samus):
        raise ValueError("no pictures of the players")
    end = [{(x - 1, y): ink[v] for (x, y), v in end.items()} for ink in mails]
    link = [{p: ink[v] for p, v in link.items()} for ink in mails]
    samus = [{p: ink[v] for p, v in s.items()} for s, ink in zip(samus, suits)]
    w, h = SAMUS
    move = lambda px, x, y: {(a + x, b + y): c for (a, b), c in px.items()}
    a, b = SMALLER
    return {**figures, "me.end": _sheet(end, 16, 26, False), "me.z": _sheet(link, *LINK),
            "me.s": _sheet([move(p, w // 2, 18) for p in samus], w, h),
            "me.s-": _sheet([move(_smaller(p, SMALL), a // 2, 13) for p in samus], a, b)}
