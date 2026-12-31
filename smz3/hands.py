"""What a tap on the panel does in the running game: takes an item in Link's hand, puts on or off what Samus has, and calls
the flute's bird. Only what the game's own menus and flute allow, and only when it can take it: what is written then is what
the game itself writes (watched in the running games)."""
import math
import struct
import time

from . import game, logic

BUSY = "The game is busy. Try again in a moment"
NONE = "You don't have it now"
LATER = "Ready in Zelda"
Z3_KEPT, SM_KEPT = 0x3B40, 0x3900   # in the save RAM: Link's things while they play Super Metroid, and Samus's the other way round
WAITS, STEP = 2.5, .05              # seconds a tap waits for the right moment, and how often it looks
ITEM, INVENTORY, SWAPS = 0x7E0202, 0x7EF340, 0x7EF38C       # which one is chosen; what they have; and of what shares a place
BOX = 0x7EC74A, 0x7EC78A            # the item on the top screen: its upper and its lower half
# where each item is in the menu, and what the game goes by when its button is pressed
SLOTS = {"bow": (1, 3), "boomerang": (2, 2), "hookshot": (3, 14), "mushroom": (5, 10), "powder": (5, 10), "firerod": (6, 5),
         "icerod": (7, 6), "bombos": (8, 15), "ether": (9, 16), "quake": (10, 17), "lamp": (11, 9), "hammer": (12, 4),
         "shovel": (13, 8), "flute": (13, 8), "net": (14, 7), "book": (15, 12), "bottle": (16, 11), "somaria": (17, 18),
         "byrna": (18, 13), "cape": (19, 19), "mirror": (20, 20)}
BOTTLE, BOTTLES = 0x0F, 0x1C        # in the inventory: which bottle, and what the four hold
# the four tiles of each one's picture: (place, what is there)
PICTURES = {
    (1, 1): (10426, 10314, 10313, 10443), (1, 2): (10426, 10314, 10313, 10443), (1, 3): (10426, 10427, 9418, 10443),
    (1, 4): (10426, 10427, 9418, 10443), (2, 1): (11448, 11449, 11509, 11465), (2, 2): (9400, 9401, 9461, 9417),
    (3, 1): (9461, 9462, 9408, 9461), (5, 1): (9284, 9285, 9286, 9287), (5, 2): (8251, 8252, 8253, 8254),
    (6, 1): (9392, 9393, 9408, 9409), (7, 1): (11440, 11454, 11456, 11457), (8, 1): (10365, 10366, 59518, 59517),
    (9, 1): (10358, 10359, 59511, 59510), (10, 1): (10342, 10343, 59495, 59494), (11, 1): (9404, 9405, 9420, 9421),
    (12, 1): (8374, 8375, 8390, 8391), (13, 1): (8400, 8401, 8416, 8417), (13, 2): (11476, 11477, 11492, 11493),
    (13, 3): (11476, 11477, 11492, 11493), (14, 1): (15424, 15425, 10306, 15427), (15, 1): (15525, 15526, 15576, 15577),
    (16, 2): (10295, 10296, 11459, 11475), (16, 3): (9426, 25810, 9442, 9235), (16, 4): (15570, 31954, 15586, 15378),
    (16, 5): (11474, 27858, 11490, 11284), (16, 6): (10325, 26709, 11351, 11354), (16, 7): (10295, 10296, 10297, 10298),
    (16, 8): (10295, 10296, 10297, 10261), (17, 1): (9436, 9437, 9452, 9453), (18, 1): (11484, 11485, 11500, 11501),
    (19, 1): (9396, 9397, 9412, 9413), (20, 2): (11362, 11363, 11378, 11379)}
NONE_LEFT = 10426, 10473, 10472, 10443      # (a bow without arrows)
ARROWS = 0x7EF377

# Samus: what her pause screen turns on and off: its bit, among the items or the beams
GEAR = {k: (0, bit) for bit, k in game._SM_ITEMS if k not in ("grapple", "xray")}
GEAR.update({k: (1, bit) for bit, k in game._BEAMS})
WORN, COLORS, QUEUE = 0x7E09A2, 0x7EC000, 0x7E00D0     # hers; the colours; what is to go to the picture's memory next
SUITS = (0x20, 0x9B9800), (1, 0x9B9520), (0, 0x9B9400)      # their colours, the first that she wears
BEAM_TILES, BEAM_COLORS = 0x90C3B1, 0x90C3C9

# the flute's bird: where it lands, on the world's map
LANDS = (103.5, 50.5), (204.5, 87.5), (32.0, 123.4), (139.5, 177.4), (243.0, 181.5), (7.5, 250.5), (119.5, 243.8), (239.2, 246.4)
BIRD, SCREEN = 0x27, 0x7E0010
# and the ways into the Dark World, where the ground glows; the last one once Agahnim is beaten
WARPS = (144.5, 23.5), (240.5, 14.5), (197.5, 58.5), (23.5, 86.5), (249.5, 183.5), (10.5, 251.5), (116.5, 197.5), \
    (203.5, 222.5), (128, 134)


def _moment(emu, ready, words, waits=None):
    """waits until ready() -> its answer; raises ValueError(words) if that takes too long"""
    until = time.monotonic() + (WAITS if waits is None else waits)
    while True:
        if not emu.running or emu.paused:
            raise ValueError("Not while the game is paused")
        if time.monotonic() >= emu.quiet_until and emu.find_memory():
            got = ready()
            if got:
                return got
        if time.monotonic() >= until:
            raise ValueError(words)
        time.sleep(STEP)


def _in_zelda(emu):
    return emu.memory().sram(game.GAME_FLAG, 2) == b"\0\0"


def equips(key):
    return key in SLOTS or key in GEAR


def equip(emu, key, held=None, waits=None):
    """-> what became of it, in a word or two; raises ValueError with what is in the way. While they play the other game its
    copy in the save RAM is changed, where the randomizer puts what they find for it; what Link holds isn't there: LATER, and
    _look() in sync.py gives it to him as he is back. held: which one he is to get then; waits: how long for the moment"""
    return _take(emu, key, held, WAITS if waits is None else waits) if key in SLOTS else _wear(emu, key)


def _which(key, own, swaps, arrows, on):
    """-> (which of those that share its place, what to write: [(where in the inventory, value)]). on: it is the one he has"""
    place, _ = SLOTS[key]
    puts, i = [], {1: 0, 2: 1, 3: 2, 13: 12, 16: BOTTLE, 17: 0x10, 18: 0x11, 19: 0x12, 20: 0x13}.get(place, place - 1)
    v = own[i]
    if key == "boomerang" and swaps[0] & 0xC0 == 0xC0 and on:       # (both: a tap takes the other)
        v = 3 - v
    elif key == "bow" and v:            # (silver arrows or not, and whether there are any)
        v = 1 + (arrows > 0) + 2 * ((v > 2) != (swaps[2] & 0xC0 == 0xC0 and on))
    elif key in ("mushroom", "powder"):
        want = 1 if key == "mushroom" else 2
        if v != want and not swaps[0] & (0x20 if want == 1 else 0x10):
            raise ValueError(NONE)
        v = want
    elif key in ("shovel", "flute"):
        flute = v if v > 1 else 3 if swaps[0] & 1 else 2 if swaps[0] & 2 else 0
        v = 1 if key == "shovel" and (v == 1 or swaps[0] & 4) else flute if key == "flute" else 0
    elif key == "bottle":
        full = [n for n in range(4) if own[BOTTLES + n] >= 2]
        if not full:
            raise ValueError(NONE)
        n = next((n for n in full if n > v - 1), full[0]) if on or v - 1 not in full else v - 1
        puts, v = [(BOTTLE, n + 1)], own[BOTTLES + n]
    if not v or (place, v) not in PICTURES:
        raise ValueError(NONE)
    if key != "bottle" and v != own[i]:
        puts.append((i, v))
    return v, puts


def _take(emu, key, held, waits):
    place, button = SLOTS[key]
    if not _in_zelda(emu):
        def there():
            return emu.read(0x7E0998, 2) in (b"\x08\0", b"\x0f\0")        # (not on the way to the other game)
        _moment(emu, there, BUSY, waits)
        kept = emu.read_sram(Z3_KEPT, 0x50)
        _, puts = _which(key, kept[:0x20], kept[SWAPS - INVENTORY:][:3], kept[ARROWS - INVENTORY], bool(held) and SLOTS[held][0] == place)
        if puts:
            emu.write_all([(next(emu.sram_parts(Z3_KEPT + i, 1))[0], bytes((v,))) for i, v in puts])
        return LATER

    def ready():
        got = emu.read_all([(SCREEN, 2), (0x7E003A, 1), (0x7E005D, 1), (0x7E0301, 1), (0x7E02E4, 1), (ITEM, 1),
                            (INVENTORY, 0x20), (SWAPS, 3), (ARROWS, 1)])
        b, y, does, holds, still, at, own, swaps, arrows = got.values()
        # (Link stands or walks, and nothing is in his hand just now)
        return (at[0], own, swaps, arrows[0]) if b[0] in (7, 9, 0x0B) and not b[1] and not y[0] & 0x40 and \
            not does[0] | holds[0] | still[0] else None
    at, own, swaps, arrows = _moment(emu, ready, "Link has his hands full. Try again", waits)
    v, puts = _which(key, own, swaps, arrows, at == place and not held)
    puts = [(INVENTORY + i, bytes((v_,))) for i, v_ in puts]
    four = PICTURES[place, v] if key != "bow" or arrows else NONE_LEFT
    puts += [(ITEM, bytes((place,))), (0x7E0303, bytes((button,))), (BOX[0], struct.pack("<2H", *four[:2])),
             (BOX[1], struct.pack("<2H", *four[2:])), (0x7E0016, b"\1")]
    emu.write_all(puts)
    if emu.read(ITEM, 1)[0] != place:
        raise ValueError("That didn't work. Try again")
    return "In your hand"


def _wear(emu, key):
    kind, bit = GEAR[key]
    away = _in_zelda(emu)

    def ready():
        if away:                        # (Link is about, not on his way over)
            return emu.read(SCREEN, 1)[0] in (7, 9, 0x0B, 0x0E) and (emu.read_sram(SM_KEPT, 8), b"")
        got = emu.read_all([(0x7E0998, 2), (0x7E0795, 4), (0x7E0A1F, 1), (0x7E0A78, 2), (0x7E0CD0, 2), (0x7E0E18, 2),
                            (WORN, 8), (QUEUE, 0xE0), (0x7E0330, 2)])
        state, door, does, frozen, charge, lift, worn, queue, n = got.values()
        n, = struct.unpack("<H", n)
        return (worn, queue[:n]) if state == b"\x08\0" and not any(door + frozen + charge + lift) and does[0] in (0, 5) and \
            n < 0xC0 else None
    worn, queue = _moment(emu, ready, "Stand still for that")
    items, own, beams, have = struct.unpack("<4H", worn)
    if not (have if kind else own) & bit:
        raise ValueError(NONE)
    puts = []
    if kind:
        beams ^= bit
        if beams & bit and bit in (4, 8):           # (Spazer or Plasma, never both)
            beams &= ~(12 ^ bit)
    if away:                            # (she gets her colours as she comes back)
        word, new = beams if kind else items ^ bit, SM_KEPT + 4 * kind
        emu.write_all([(next(emu.sram_parts(new, 2))[0], struct.pack("<H", word))])
        if emu.read_sram(new, 2) != struct.pack("<H", word):
            raise ValueError("That didn't work. Try again")
        return "Turned on" if word & bit else "Turned off"
    if kind:
        with open(emu.rom, "rb") as f:
            at = lambda a, n: (f.seek(logic._at(a)), f.read(n))[1]
            n = (beams & 0xFFF) * 2
            tiles, colors = (struct.unpack("<H", at(t + n, 2))[0] for t in (BEAM_TILES, BEAM_COLORS))
            puts = [(COLORS + 0x1C0, at(0x900000 | colors, 32)),
                    (QUEUE, queue + struct.pack("<HHBHH", 0x100, tiles, 0x9A, 0x6300, 0)),     # (behind what the game had there)
                    (0x7E0330, struct.pack("<H", len(queue) + 7))]
        word = WORN + 4, beams
    else:
        items ^= bit
        if bit in (1, 0x20):
            with open(emu.rom, "rb") as f:
                f.seek(logic._at(next(a for b, a in SUITS if not b or items & b)))
                puts = [(COLORS + 0x180, f.read(32))]
        word = WORN, items
    emu.write_all([(word[0], struct.pack("<H", word[1]))] + puts)
    if struct.unpack("<H", emu.read(word[0], 2))[0] != word[1]:
        raise ValueError("That didn't work. Try again")
    return "Turned on" if word[1] & bit else "Turned off"


def vortex():
    """-> the little sign for a way into the Dark World, and below it that for one out of reach: (w, h, RGBA)"""
    n, out = 36, []
    for y in range(n):
        for x in range(n):
            a, b = x - n / 2 + .5, y - n / 2 + .5
            far = math.hypot(a, b)
            v = math.sin(2 * math.atan2(b, a) + far * .62)
            ink = (238, 226, 255) if far < 3 or v > .55 else (164, 112, 255) if v > -.35 else (74, 34, 150)
            out.append(bytes((*(ink if far < 14.5 else (11, 17, 22)), round(255 * min(1, max(0, n / 2 - far))))))
    for r, g, b, a in out[:]:
        v = (r * 3 + g * 6 + b) // 14
        out.append(bytes((v, v, v, a * 4 // 5)))
    return n, 2 * n, b"".join(out)


# ---- the bird ----------------------------------------------------------------

AWAY = "The bird only comes outdoors in the Light World"
MISSED = "The bird missed you. Try again"
NOT_NOW = "The bird can't come right now"
FROZEN = 0x7E02E4, 1                # whether Link is held still


def comes(b, frozen):
    """whether the bird would come if it was called now. b: what lies at SCREEN; frozen: at FROZEN. As the picture moves on
    to the next part of the world it would, a moment later"""
    return b[0] == 9 and b[1] <= 8 and not b[0x0B] and not b[0x7A] & 0xC0 and not frozen


def flies(have):
    """whether the flute calls the bird: it is theirs, and the bird is out of its statue"""
    return bool(have and have.get("bird"))


def fly(emu, n):
    """the bird fetches Link and takes him to the n-th of LANDS; until he is on his way. raises ValueError with what is in
    the way"""
    if not _in_zelda(emu):
        raise ValueError(AWAY)

    def ready():
        got = emu.read_all([(SCREEN, 0xE0), (0x7E0C4A, 10), (0x7E0301, 1), (0x7E02E4, 1), (INVENTORY + 12, 1), (SWAPS, 1)])
        b, near, holds, still, flute, swaps = got.values()
        if b[0] not in (9, 0x0E, 0x0F) or b[0x0B] or b[0x7A] & 0xC0:        # (as the flute itself asks)
            raise ValueError(AWAY)
        if flute[0] != 3 and not swaps[0] & 1:
            raise ValueError("You need the flute, and its bird")
        free = b[0] == 9 and not b[1] and not b[0x4D] and not holds[0] | still[0] and BIRD not in near and not near[4]
        return b if free else None
    b = _moment(emu, ready, "Link has his hands full. Try again")
    word = lambda a: b[a - 0x10] | b[a - 0x0F] << 8
    x, y = (word(0xE2) - 16) & 0xFFFF, (word(0x20) - 8) & 0xFFFF
    # as the game has it when the flute is played: from the left edge, at Link's height
    emu.write_all([(0x7E0000 | a + 4, bytes((v,))) for a, v in (
        (0xBFA, y & 255), (0xC0E, y >> 8), (0xC04, x & 255), (0xC18, x >> 8), (0xC22, 0), (0xC2C, 0x38), (0xC36, 0), (0xC40, 0),
        (0xC54, 0), (0xC5E, 0), (0xC68, 0x78), (0xC72, 0), (0xC7C, b[0xDE]), (0xC86, 0x30), (0xC90, 0x1C),
        (0x29E, 0), (0x294, 0), (0x385, 0), (0x39F, 3), (0x3B1, 1), (0xC4A, BIRD))] + [(0x7E012E, b"\x13")])
    until, chosen = time.monotonic() + 14, False
    while time.monotonic() < until:
        time.sleep(.03)
        if emu.paused or not emu.running:
            until += .03
            continue
        got = emu.read_all([(SCREEN, 2), (0x7E0200, 1), (0x7E0C4A, 5)])
        (m, s), (at,), near = got.values()
        if (m, s) == (0x0E, 0x0A):
            if at == 5 and not chosen:              # (the map is there: it waits for the button)
                emu.write_all([(0x7E1AF0, bytes((n,))), (0x7E0200, b"\6")])
                chosen = True
            elif at > 6 or chosen and at == 6:
                return
        elif not chosen and m == 9 and near[4] != BIRD:
            break
        elif m not in (9, 0x0E):
            break
    raise ValueError(MISSED)
