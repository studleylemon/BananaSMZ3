"""Where the player is, out of the running game's memory, and which map that is on."""
import functools
import json
import os
import struct

from . import bosses, ending, folk, glass, hands, latch, pond
from .mapmaker import PLACES, mask

SPECIAL = {0x80: (0, 10, 12)}       # the grove of the Master Sword; the others lie by the waterfall
WATERFALL = (0, 247, 37)
FLAGS = 0x7ED828, 0xA8              # Super Metroid's bosses beaten (a byte an area) and, 0x88 on, doors opened
BRIDGE = (0, 181, 178)              # where the hobo sleeps: the right half of the grove's screen
ALLEY, STATUE = 0xC98E, 0xF0FF      # the Bowling Alley, and what sits there: it takes Samus in its hands and carries her down
HOLDS, WALKS = (0xE461, 0xE57B), (0xE4C1, 0xE559)       # where its script is meanwhile (watched in the running game)
OVER, PICK = "Game over", "Choose where to start"
CHOICE = 0x7E1CE8, 1               # which line the arrow is at, there: the house, the Sanctuary, the old man's cave on the mountain
STARTS = (0, 139, 175), (0, 117, 67), (0, 104, 47), (1, 127.5, 102.5)       # those on the worlds, and the Pyramid, where nobody asks
HAND = 0x90                         # the one that comes from the ceiling
GATES = 0x7E068C, 2                 # which doors of the room are open
# the floors that can be bombed: what the first tile of each does, by its room
CRACKED = {int(r): (0x7F2000 + (g[2] + 1) * 64 + g[1] + 1, 1) for r, those in PLACES["gates"].items() for g in those if g[0] == 99}
PORTAL = 0x7E1ABF, 0x31               # where the mirror let him out: x and y in dots, low and high bytes 16 apart; 0: nowhere
LOADS = 5, 6, 8                     # the game's states on the way there
BEGINS = ()                         # read()'s answer while the game brings them into the world, out of its menu or on their way
with open(os.path.join(os.path.dirname(__file__), "data", "doors.json")) as _f:
    DOORS = json.load(_f)               # room -> [x, y, which way, and to: a room or a world, x, y] (tools/bake_doors.py)
ENTRANCES = DOORS.pop("in", [])          # the doors and holes on the worlds: world, x, y, and the room, x, y, their number
_floors = {}                        # dungeon room -> [(place, floor, column, row)]
_caves = {}                         # cave room -> [(place, floor, what places.json has of that)]
_rows, _cells = {}, {}
ALL = (1 << 64) - 1

SCROLLS = 1, 2, 8, 0x10             # what the game does indoors as the picture moves on to the next part of a place
CIRCLE, WIDE, STEP = (0x7E067C, 1), 126, 7   # it closes as Link goes through a door: from WIDE to 0, by STEP each picture
SHAKES = 0x7E011A, 4             # how far the picture is off just now, to the side and down, while the ground rumbles
CAMP = 0x181                        # the number for what lies under the bridge, on the way there
SPECIALS = 0x09, 0x0B               # the game's states out of doors; the second in the woods' grove, at the falls and there
# how long the picture's blocks stay as large as they are, of 16 sizes
BLOCKS = {("in", "shuts"): 4 / 60, ("in", "opens"): 2 / 60, ("out", "shuts"): 3.8 / 60, ("out", "opens"): 4 / 60}
ASKS = (0x7E0010, 0x92), (0x7E010C, 3), (0x7E0998, 2), (0x7E079B, 9), (0x7E0AF6, 6)        # all that read() reads
MORE = (0x7EF3CA, 1), (0x7E0E18, 1), (0x7E078D, 2), bosses.ENEMY, bosses.BEATEN, bosses.SPRITES, \
    (0x7E0200, 1), (0x7EC005, 1), (0x7E045A, 1), (0x7EF34A, 1), glass.BROKEN, CIRCLE, SHAKES, bosses.ACROSS, hands.FROZEN, folk.HEALS, CHOICE, PORTAL, GATES            # and tell(): the Dark World's flag, what an elevator does, the door they go through, the
# bosses, how far the map is on which the flute's bird is told where to; whether the room is a dark one, how many torches burn
# there, the lamp; whether the Glass Tunnel is broken; how wide the circle around Link is; how far the ground shakes

# what the save RAM says of the game that runs: Zelda; Super Metroid, reached from Zelda; and started right there
PLAYED = b"\0\0", b"\xff\xff", b"\xff\0"


def ask(emu, flag, tell=None, more=()):
    """read() with one question to the emulator; flag: where the save RAM says which game it is.
    tell: hears it too, before anybody is in sight there, and which of Zelda's worlds is about: tell("z", 1, whether
    they are in the Dark World, or None); tell("s", None, the room they leave by its elevator, or the door they
    are in, as zebes.RIDES has them, or None); before that tell("b", None, whether a boss keeps them waiting);
    tell("f", None, whether the flute's bird is on its way to where they chose); tell("p", None, one of STARTS as they choose it, until they are there); tell("m", None, where on the Light World the mirror's portal is, or None); tell("d", None, (the room, which of its doors are open, whether its floor is bombed)); tell("c", None, the catfish as pond.Pond.step() takes it); tell("w", None, whether the hand from the ceiling has Link); tell("n", None, whether any of folk.KINDS is
    there); tell("h", None, (how much of Link's hearts is still to fill, how many fairies there are, whether the great one is,
    whether he is dying)); tell("y", None, whether it would come if
    it was called now); tell("g", None, glass.look()); and
    tell("i", None, how they leave a place: (the seconds since the circle around Link began to close, None), or (0, the
    room they are on the way to from another one), or None); tell("e", None, bosses.foe()); tell("l", None, bosses.snakes()); tell("t", None, whether a Metroid has Samus); tell("q", None, how far the
    ground shakes: (to the side, down)); tell("u", None, under()). more: what else to read at the same go, for tell("x", None, what
    was read): each question of its own takes the game's next frame"""
    parts = list(emu.sram_parts(flag, 2))
    got = emu.read_all(parts + list(ASKS + MORE) + list(more))
    game = b"".join(got[p] for p in parts)
    if tell and game in PLAYED:
        b, dark, lift = got[ASKS[0]], got[MORE[0]][0], got[MORE[1]][0]
        area = got[ASKS[3]][4]
        if game[0]:
            waits = got[ASKS[2]] == b"\x08\0" and area < 6 and bosses.busy(got[bosses.ENEMY], got[bosses.BEATEN][area])
        else:                           # (in a dungeon, or while somebody speaks there)
            waits = (b[0] == 0x07 or b[0] == 0x0E and b[1] == 2 and got[ASKS[1]][0] == 0x07) and \
                bosses.busy_in_zelda(got[bosses.SPRITES])
        tell("b", None, waits)
        tell("e", None, (bosses.foe(got[bosses.ENEMY], got[bosses.BEATEN][area]) if got[ASKS[2]] == b"\x08\0" and area < 6 else
                         None) if game[0] else bosses.foe_in_zelda(got[bosses.SPRITES]) if b[0] == 0x07 or b[0] == 0x0E and
             got[ASKS[1]][0] == 0x07 else None)
        tell("l", None, bosses.snakes(got[bosses.SPRITES], got[bosses.ACROSS]) if not game[0] and b[0] == 0x07 else None)
        tell("q", None, (0, 0) if game[0] or b[0] not in (0x07, 0x09, 0x0B) else struct.unpack("<2h", got[SHAKES]))
        tell("u", None, None if game[0] else under(b, got[bosses.SPRITES], got[ASKS[1]][0]))
        tell("f", None, not game[0] and b[0] == 0x0E and b[1] == 0x0A and 6 <= got[MORE[6]][0] <= 9)
        kinds = got[bosses.SPRITES][0xA0:0xB0]
        alive = [k for k, s in zip(kinds, got[bosses.SPRITES][0x50:0x60]) if s] if not game[0] and b[0x0B] else []
        if game[0] or b[0] not in LOADS:
            tell("p", None, STARTS[min(got[CHOICE][0], 2)] if not game[0] and b[0] == 0x1B else None)
        elif b[0] == 5 and dark & 0x40:
            tell("p", None, STARTS[3])
        if game[0] or dark & 0x40 or b[0] not in (7, 9, 0x0B) or not b[1]:      # (else it may be about to come or go)
            q = got[PORTAL]
            x, y = q[0] | q[0x10] << 8, q[0x20] | q[0x30] << 8
            tell("m", None, (x / 16 + .5, y / 16 + 1) if x and y and max(x, y) < 0x1000 and not game[0] and not dark & 0x40 and
                 b[0] >= 7 else None)
        if game[0]:
            tell("d", None, None)
        elif b[0] == 7 and not b[1] and b[0x0B]:            # (else a door may be about to open, or they about to leave)
            room = b[0x90] | b[0x91] << 8
            at = CRACKED.get(room)
            tell("d", None, (room, struct.unpack("<H", got[GATES])[0], bool(at) and (got.get(at) or emu.read(*at)) != b"\x62"))
        if more:
            tell("x", None, got)
        things = got[bosses.SPRITES]
        tell("w", None, not game[0] and b[0] == 7 and bool(got[hands.FROZEN][0]) and
             any(things[0xA0 + i] == HAND and things[0x50 + i] and things[i] for i in range(16)))
        tell("c", None, [(i, things[i], things[0x40 + i], things[0x70 + i]) for i in range(16) if things[0x50 + i] and
                         things[0xA0 + i] == pond.KIND] if not game[0] and (b[0] == 9 and not b[1] or b[0] == 0x0E) and not b[0x0B] and
             b[0x7A] == pond.AREA else None)
        tell("n", None, any(k in folk.KINDS for k in alive))
        tell("h", None, None if game[0] else (got[folk.HEALS][0], alive.count(folk.FAIRY), folk.QUEEN in alive, b[0] == 0x12))
        tell("y", None, not game[0] and hands.comes(b, got[hands.FROZEN][0]))
        tell("i", None, None if game[0] else (max(0, WIDE - got[CIRCLE][0]) / STEP / 60, None) if b[0] == 0x0F else
             (0, (b[0x90] | b[0x91] << 8) & 0x1FF) if on_way(b) else None)
        if game[0]:
            state, = struct.unpack("<H", got[ASKS[2]])
            there = state == 8 and struct.unpack_from("<H", got[ASKS[3]])[0] in latch.ROOMS
            if not 0x0C <= state <= 0x12:                       # (nor does it let go for the pause screen)
                tell("t", None, there and latch.holds(emu.read(*latch.ENEMIES)))
            tell("s", None, struct.unpack_from("<H", got[ASKS[3]])[0] if state == 8 and lift == 1 else
                 struct.unpack("<H", got[MORE[2]])[0] if 9 <= state <= 11 else None)
            tell("g", None, glass.look(emu, state, struct.unpack_from("<H", got[ASKS[3]])[0],
                                       struct.unpack("<H", got[MORE[2]])[0], got[ASKS[3]][8] + 0.5 +
                                       struct.unpack_from("<H", got[ASKS[4]], 4)[0] / 256, got[glass.BROKEN][0] & 8))
        else:
            out = b[0] in (0x09, 0x15) and not b[0x0B] and b[0x7A] < 0x80
            tell("g", None, ("", 0, 0))
            tell("t", None, False)
            tell("z", b[0x7A] >> 6 & 1 if out else None, bool(dark & 0x40) if out or b[0] in (0x07, 0x0B) else None)
    if game[0] == ending.CREDITS:
        return None
    at = read(lambda at, n: got[at, n], game == b"\0\0")
    if at and "room" in at and got[MORE[7]][0] and not got[MORE[8]][0] and not got[MORE[9]][0]:
        at["dark"] = True                       # (as the game's own lamp sees it)
    if isinstance(at, dict) and at.get("id") == ALLEY:
        ride = carried(got[bosses.ENEMY])
        if ride:
            at["ride"] = ride
    return at


def under(b, things, before):
    """the bridge with the one who sleeps there. b: ASKS[0], before: what was before a menu -> None: they are elsewhere;
    ("in" or "out": the way they go; "shuts", "dark" or "opens": what the game's picture does; for how many seconds);
    or ("", "", what he does: bosses.sleeper())"""
    word = lambda at: b[at - 0x10] | b[at - 0x0F] << 8
    there = b[0x7A] == 0x80 and word(0x22) & 0x100
    if b[0] in SPECIALS:
        for first, way in ((0x17, "in"), (0x24, "out")):
            step = b[1] - first             # (past its first step the way out is any place's: camp.py knows)
            if not 0 <= step <= 5 or (word(0xA0) != CAMP if way == "in" else not step and not there):
                continue
            size = b[0x85] >> 4             # (of the blocks: up to 15 as it shuts, and down again)
            what = "shuts" if not step else "opens" if step == 5 else "dark"
            return way, what, (size if not step else 15 - size if step == 5 else 0) * BLOCKS.get((way, what), 0)
        if not b[1] and not there and b[0] == 0x0B and b[3] & 0x80:        # (a moment on the way out)
            return "out", "dark", 0
    if (b[0] in SPECIALS or b[0] == 0x0E and before in SPECIALS) and not b[0x0B] and there:
        return "", "", bosses.sleeper(things)
    return None


def carried(enemy):
    """whether the statue has Samus, who can't move until it lets go: 2 while it walks, 1 while it stands, or 0. enemy: what
    lies at bosses.ENEMY"""
    kind, step = (struct.unpack_from("<H", enemy, at)[0] for at in (0, bosses.PICTURE))
    return 0 if kind != STATUE or not HOLDS[0] <= step <= HOLDS[1] else 2 if WALKS[0] <= step <= WALKS[1] else 1


def on_way(b):
    """whether they are between two rooms: the number is the next one's already, while Link's place, which counts on
    through all rooms, is still in the last. b: ASKS[0]"""
    word = lambda at: b[at - 0x10] | b[at - 0x0F] << 8
    return b[0] == 0x07 and b[0x0B] and b[1] and (word(0x20) >> 9) * 16 + (word(0x22) >> 9) != word(0xA0) & 0x1FF


def leads(room):
    """-> (place, floor) of a room as find() has it, whatever tile they come to; floor None: one of several caves"""
    if not _floors:
        _index()
    return _floors[room][0][:2] if room in _floors else ({q[0] for q in _caves.get(room, ())}, None)


def read(ram, in_z3):
    """(ask() adds "dark" where they see nothing: a dark room, no lamp and no torch lit)
    -> {"g": "z", "w": 0 or 1, "x", "y"} on a world's map (0..256), {"g": "z", "room", "door", "x", "y"}
    indoors (tiles of its 64x64; the door they came in by), {"g": "s", "a": area, "id": room, "x", "y"} on an area's map
    (cells; ask() adds "ride", as carried() has it); OVER or PICK on those two screens; None: no game is being
    played; BEGINS; False: nothing to go by just now (a menu, a door, a text box)"""
    if in_z3:
        b = ram(0x7E0010, 0x92)
        word = lambda at: b[at - 0x10] | b[at - 0x0F] << 8
        module, x, y = b[0], word(0x22), word(0x20)
        menu = module == 0x0E           # or a text box; what is under it is kept beside
        if menu:
            module = ram(0x7E010C, 3)[0]
        elif module == 0x10:            # the circle opens around him: he is there
            module = 0x07 if b[0x0B] else 0x09
        if module == 0x07 and b[0x0B]:
            room = word(0xA0) & 0x1FF
            if not menu and on_way(b):      # (through a door, over stairs or down a hole)
                return False
            door = ram(0x7E010C, 3)[2]
            at = {"g": "z", "room": room, "door": door, "x": (x & 511) / 8 + 1, "y": (y & 511) / 8 + 1.5}
            if not menu and b[1] in SCROLLS:
                at["moves"] = True          # (the game walks him through a door, or up a few steps)
            return at
        if module in (0x09, 0x0B) and not b[0x0B]:
            area = b[0x7A]
            if area > 0x82:             # what lies over an area is being loaded, as the flute's bird comes down
                return False
            if area >= 0x80:
                w, x, y = BRIDGE if area == 0x80 and (x & 511) >= 256 else SPECIAL.get(area, WATERFALL)
                return {"g": "z", "w": w, "x": x, "y": y}
            return {"g": "z", "w": area >> 6 & 1, "x": min(x / 16 + 0.5, 256), "y": min(y / 16 + 0.75, 256)}
        if module == 0x12 or b[0] == 0x1B:
            return OVER if module == 0x12 else PICK
        if b[0] in (6, 8):
            return BEGINS
        return None if module < 5 and not menu else False       # (5: they may still choose where)
    state, = struct.unpack("<H", ram(0x7E0998, 2))
    if state == 5 or 0x13 <= state <= 0x1A:             # the map with the save stations; from the death on
        return PICK if state == 5 else OVER
    if state != 8 and not 0x0C <= state <= 0x12:        # playing, or its pause screen
        return None if state < 5 else BEGINS if state in (6, 7, 0x1F) else False
    room, _, area, _, rx, _, ry = struct.unpack("<HH5B", ram(0x7E079B, 9))
    x, _, y = struct.unpack("<3H", ram(0x7E0AF6, 6))
    if area > 5 or x > 0x1000 or y > 0x1000:
        return False
    return {"g": "s", "a": area, "id": room, "x": rx + x / 256 - 0.5, "y": ry + 1 + y / 256 - 0.5}


def walked(emu, flag, every):
    """the squares of Super Metroid's map they have been in, by the game's own count: {area: 256 bytes}, a bit for each,
    of the area they are in, or of all six; "flags": those at FLAGS. None while the game doesn't have them at hand"""
    ask_for = [(0x7E0998, 2), (0x7E079F, 1), (0x7E07F7, 256), FLAGS] + \
        [(0x7ECD52 + i * 512, 512) for i in range(3 * every)]
    parts = list(emu.sram_parts(flag, 2))
    got = emu.read_all(parts + ask_for)
    state, area = got[ask_for[0]][0], got[ask_for[1]][0]
    if b"".join(got[p] for p in parts) == b"\0\0" or got[ask_for[0]][1] or area > 5 or \
            state != 8 and not 0x0C <= state <= 0x12:
        return None
    rest = b"".join(got[p] for p in ask_for[4:])
    out = {i: rest[i * 256:][:256] for i in range(6 * every)}
    out[area], out["flags"] = got[ask_for[2]], got[FLAGS]
    return out


def runs(seen):
    """walked()'s bytes for one area -> [(x, y, how many squares in a row)]"""
    out = []
    for y in range(32):
        row = "".join(format(b, "08b") for half in (0, 128) for b in seen[half + y * 4:half + y * 4 + 4])
        x = row.find("1")
        while x >= 0:
            end = row.find("0", x)
            end = 64 if end < 0 else end
            out.append((x, y, end - x))
            x = row.find("1", end)
    return out


def _open(room):
    """the rows of a room's tiles that are inside its walls, a bit each, or None; and its caves as far as they are known"""
    if room not in _rows:
        m = mask(room)
        _rows[room] = m and [~int.from_bytes(m[y * 8:y * 8 + 8], "little") & ALL for y in range(64)], []
    return _rows[room]


def _runs(row):
    """the ones of a number that stand side by side, each lot by itself"""
    out = []
    while row:
        low = row & -row
        run = row & ~(row + low)
        out.append(run)
        row ^= run
    return out


def _cave(room, x, y):
    """the cave of the room that this tile is in: [its rows of bits, its tiles once part() wants them], or None"""
    rows, known = _open(room)
    if not rows:
        return None
    at = next(((a, b) for d in (0, 1, 2) for b in range(max(0, y - d), min(63, y + d) + 1)
               for a in range(max(0, x - d), min(63, x + d) + 1) if rows[b] >> a & 1), None)
    if at is None:
        return None
    for one in known:
        if one[0][at[1]] >> at[0] & 1:
            return one
    left = [_runs(row) for row in rows]                     # (from wall to wall: tile by tile it took seconds for all)
    first = next(q for q in left[at[1]] if q >> at[0] & 1)
    left[at[1]].remove(first)
    bits, todo = [0] * 64, [(at[1], first)]
    while todo:
        b, run = todo.pop()
        bits[b] |= run
        wide = run | run << 1 | run >> 1                    # (corner to corner counts too)
        for c in (b - 1, b + 1):
            if 0 <= c < 64:
                near = [q for q in left[c] if q & wide]
                if near:
                    left[c] = [q for q in left[c] if not q & wide]
                    todo += [(c, q) for q in near]
    known.append([bits, None])
    return known[-1]


def part(room, x, y):
    """The cave of the room that this tile is in: a set of (x, y), or None for the whole room"""
    one = _cave(room, x, y)
    if one and one[1] is None:
        one[1] = frozenset((a, b) for b, row in enumerate(one[0]) if row for a in range(64) if row >> a & 1)
    return one and one[1]


def _first(one):
    """min() of a cave's tiles"""
    every = functools.reduce(int.__or__, one[0])
    x = (every & -every).bit_length() - 1
    return x, next(y for y, row in enumerate(one[0]) if row >> x & 1)


def cells(floor):
    """a cave's own tiles in its room"""
    k = floor["r"][0][2], tuple(map(tuple, floor["c"]))
    if k not in _cells:
        _cells[k] = frozenset().union(*[part(k[0], x, y) or () for x, y in floor["c"]])
    return _cells[k]


def _index():
    for name, floors in PLACES["places"].items():
        for n, f in enumerate(floors):
            for gx, gy, r in f["r"]:
                if "c" in f:
                    _caves.setdefault(r, []).append((name, n, f))
                else:
                    _floors.setdefault(r, []).append((name, n, gx, gy))


def box(tiles):
    x0, y0 = min(x for x, _ in tiles), min(y for _, y in tiles)
    return [x0, y0, max(x for x, _ in tiles) + 1 - x0, max(y for _, y in tiles) + 1 - y0]


def find(pos):
    """indoors -> (place, floor's number, x, y in the floor's tiles). A room with nothing to find in it, a shop
    say, has the place (room, tile x, tile y); floor() makes its map"""
    if not _floors:
        _index()
    r, x, y = pos["room"], pos["x"], pos["y"]
    if r in _floors:
        name, n, gx, gy = _floors[r][0]
        return name, n, gx * 64 + x, gy * 64 + y
    p = _cave(r, int(x), int(y))
    for name, n, f in _caves.get(r, ()):
        if p and any(_cave(r, *q) is p for q in f["c"]):
            return name, n, x, y
    a = _first(p) if p else (0, 0)
    return (r, a[0], a[1]), 0, x, y


def between(pos):
    """whether that is in no cave of its room: in the wall, on the way through a door from one to the next"""
    if not _floors:
        _index()
    return pos["room"] not in _floors and not _cave(pos["room"], int(pos["x"]), int(pos["y"]))


def ways(floor):
    """the stairs, holes, warps and ways out on one of a place's floors: [(x, y there, "up", "down", "hole", "warp",
    "door" or "out", where to)]: find()'s answer, or (world, x, y) outside"""
    out = []
    for gx, gy, r in floor["r"]:
        for x, y, kind, *to in DOORS.get(str(r), ()):
            if "c" in floor and not any(_cave(r, int(x), int(y)) is _cave(r, *q) for q in floor["c"]):
                continue                            # (another cave of the same room)
            out.append((gx * 64 + x, gy * 64 + y, kind,
                        tuple(to) if kind == "out" else find({"room": to[0], "x": to[1], "y": to[2]})))
    return out


def doors(to):
    """a door on a world, as ways() has it -> all that lead into the same cave there: [(world, x, y)]. The game has one
    room for all fairy caves that look alike, and for the Dark World's shops"""
    same = {(r, x, y) for w, a, b, r, x, y, _ in ENTRANCES if (w, a, b) == tuple(to)}
    return sorted({(w, a, b) for w, a, b, r, x, y, _ in ENTRANCES if (r, x, y) in same}) or [tuple(to)]


def floors(place):
    """a place's floors, as in places.json"""
    if isinstance(place, tuple):
        r, x, y = place
        p = part(r, x, y)
        return [{"l": "", "r": [[0, 0, r]], "b": box(p) if p else [0, 0, 64, 64], "i": [], "c": [[x, y]]}]
    return PLACES["places"][place]
