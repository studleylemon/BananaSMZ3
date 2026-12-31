"""What the combo game keeps in memory: items, checks and the multiworld mailbox.

Offsets into the 32 KB save RAM are written S(...); the rest is work RAM ($7E0000 on).
From tewtal/alttp_sm_combo_randomizer_rom (sram.asm, multiworld.asm, items.asm)."""
import json
import os
import struct
import time

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "data", "game.json"), encoding="utf-8") as _f:
    _d = json.load(_f)
ITEMS = {int(k): v[1] for k, v in _d["items"].items()}
ITEM_KEYS = {int(k): v[0] for k, v in _d["items"].items()}
# id -> (name, region, area, address)
LOCATIONS = {l[0]: (l[1], l[2], l[3], l[5]) for l in _d["locations"]}
AREAS = {}
for _id in sorted(LOCATIONS):
    AREAS.setdefault(LOCATIONS[_id][2], []).append(_id)
AREA_ORDER = ["Crateria", "Brinstar", "Norfair Upper", "Norfair Lower", "Wrecked Ship", "Maridia",
              "Light World", "Death Mountain", "Dark World", "Hyrule Castle", "Castle Tower", "Eastern Palace",
              "Desert Palace", "Tower of Hera", "Dark Palace", "Swamp Palace", "Skull Woods", "Thieves' Town",
              "Ice Palace", "Misery Mire", "Turtle Rock", "Ganon's Tower"]
AREA_ORDER += [a for a in AREAS if a not in AREA_ORDER]

RECV, RECV_RPTR, RECV_WPTR = 0x4000, 0x4600, 0x4602
SENT_RPTR, SENT_WPTR, SEED_DATA, SENT = 0x4680, 0x4682, 0x46A0, 0x4700
RECV_MAX, SENT_MAX = 384, 384
GAME_FLAG, SM_DONE, Z3_DONE = 0x33FE, 0x3402, 0x3506


def item_name(i):
    return ITEMS.get(i, "Item %d" % i)


def index_location(index):
    """The mailbox's item index -> location id, or None"""
    if index < 0:
        return None
    loc = (index - 0x8000) // 8 + 256 if index >= 0x8000 else index // 8
    return loc if loc in LOCATIONS else None


def location_index(loc):
    return (loc - 256) * 8 + 0x8000 if loc >= 256 else loc * 8


# ---- checks ----------------------------------------------------------------
# A Link to the Past locations that aren't chests: ("room", room, bits) in $7EF000,
# ("ow", screen) in $7EF280, ("npc", bits) in $7EF410, ("b", address, bits)
_Z3 = {
    0: ("npc", 0x100), 1: ("ow", 0x03), 2: ("room", 0xEA, 0x400), 3: ("npc", 0x01), 4: ("ow", 0x05),
    14: ("ow", 0x80), 15: ("npc", 0x1000), 16: ("room", 0xE1, 0x200), 17: ("room", 0xE2, 0x200),
    19: ("room", 0x11B, 0x200), 31: ("b", 0xF3C9, 0x02), 33: ("npc", 0x04), 35: ("npc", 0x8000),
    36: ("npc", 0x02), 37: ("ow", 0x81), 40: ("npc", 0x2000), 44: ("npc", 0x10), 45: ("ow", 0x28),
    53: ("room", 0x123, 0x400), 58: ("npc", 0x200), 60: ("ow", 0x3B), 61: ("ow", 0x35), 62: ("b", 0xF3C9, 0x01),
    71: ("ow", 0x4A), 72: ("room", 0x106, 0x400), 75: ("room", 0x127, 0x400), 76: ("npc", 0x400),
    77: ("b", 0xF3C9, 0x10), 78: ("npc", 0x20), 79: ("ow", 0x5B), 82: ("ow", 0x68), 83: ("npc", 0x08),
    88: ("room", 0x11E, 0x400), 99: ("b", 0xF3C6, 0x01), 108: ("room", 0xC8, 0x800), 110: ("room", 0x73, 0x400),
    114: ("room", 0x33, 0x800), 115: ("room", 0x87, 0x400), 120: ("room", 0x07, 0x800), 134: ("room", 0x5A, 0x800),
    144: ("room", 0x06, 0x800), 152: ("room", 0x29, 0x800), 160: ("room", 0xAC, 0x800), 168: ("room", 0xDE, 0x800),
    176: ("room", 0x90, 0x800), 188: ("room", 0xA4, 0x800), 189: ("room", 0x8C, 0x400), 240: ("npc", 0x80),
    241: ("ow", 0x2A), 242: ("room", 0x11B, 0x400), 252: ("ow", 0x30), 253: ("room", 0x126, 0x200)}
CHESTS, CHEST_COUNT = 0x41E96C, 168     # the chest table in the built ROM ($01E96C): 3 bytes each, u16 room, item


def chest_checks(table):
    """The chest table of the built ROM -> {location id: ("room", room, bit)}: a chest's bit
    is its place among its room's chests."""
    at, seen = {}, {}
    for i in range(len(table) // 3):
        room, = struct.unpack_from("<H", table, i * 3)
        room &= 0x7FFF
        n = seen.get(room, 0)
        seen[room] = n + 1
        at[0x1E96C + i * 3 + 2] = ("room", room, 0x10 << n)
    out = {}
    for loc, (_, _, _, addr) in LOCATIONS.items():
        if loc >= 256 and loc - 256 not in _Z3 and addr in at:
            out[loc] = at[addr]
    return out


def checks_for(table):
    out = {256 + k: v for k, v in _Z3.items()}
    out.update(chest_checks(table))
    return out


# the walls to blow up on the way to a treasure of Zelda's: ("room", its number, which of its doors) or ("ow", the screen).
# The randomizer's rules take bombs for granted. treasure -> the ways to it, each the walls on it
_HYPE = "ow", 0x74
BOMB = {500: [(("room", 0x10A, 0),)], 282: [(("room", 0x11D, 0),)], 277: [(("room", 0x2F, 0),)],
        506: [(("room", 0x108, 0),)], 275: [(("room", 0x11B, 0),)], 330: [(("ow", 0x58),)],
        319: [(("ow", 0x37),), (("room", 0x120, 0),)], 389: [(("room", 0x1A, 2),)], 344: [(_HYPE,)],
        **{i: [(_HYPE, ("room", 0x11E, 0))] for i in (340, 341, 342, 343)},
        **{i: [(("room", 0xFF, 1),)] for i in (262, 263)},
        **{i: [(("ow", 0x35),)] for i in (307, 308, 309, 310, 507)}}
# and those that the Pegasus Boots break too
DASH = {**{i: [(("room", 0x105, 0),)] for i in (297, 298, 299)},
        **{i: [(("room", 0x11, 0),), (("room", 0x11, 1),)] for i in (348, 349, 350)}}
WALLS = sorted({w for ways in [*BOMB.values(), *DASH.values()] for way in ways for w in way})


def walled(items):
    """the treasures behind a wall that they have nothing to break with just now"""
    have, broken = items["have"], items.get("walls", ())
    if have.get("z3bombs", 1):
        return set()
    shut = BOMB if have.get("boots") else {**BOMB, **DASH}
    return {i for i, ways in shut.items() if not any(all(w in broken for w in way) for way in ways)}


def _z3_done(check, f0, f3c0, f410):
    """f0: $7EF000-$7EF301, f3c0: $7EF3C0-$7EF3CF, f410: $7EF410's word"""
    kind = check[0]
    if kind == "room":
        return bool(struct.unpack_from("<H", f0, check[1] * 2)[0] & check[2])
    if kind == "ow":
        return bool(f0[0x280 + check[1]] & 0x40)
    if kind == "npc":
        return bool(f410 & check[1])
    return bool(f3c0[check[1] - 0xF3C0] & check[2])


# ---- a look at the game ----------------------------------------------------

class Memory:
    """What the tracker and the mailbox need, read in one go.
    ram(address, n) reads $7E/$7F work RAM, sram(offset, n) the save RAM."""
    def __init__(self, ram, sram):
        self.ram, self.sram = ram, sram


def read_mailbox(mem):
    head = mem.sram(RECV_RPTR, 6)
    sent = mem.sram(SENT_RPTR, 4)
    seed = mem.sram(SEED_DATA, 0x50)
    rptr, wptr, sptr = struct.unpack("<HHH", head)
    srptr, swptr = struct.unpack("<HH", sent)
    return {"rptr": rptr, "wptr": wptr, "sptr": sptr, "sent_rptr": srptr, "sent_wptr": swptr,
            "world": struct.unpack_from("<H", seed)[0],
            "seed": seed[0x10:0x30].decode("ascii", "replace").lower(),
            "player": seed[0x30:0x50].decode("ascii", "replace").lower()}


def _bits(word, names):
    return {n: 1 for b, n in names if word & b}


_SM_ITEMS = ((0x1, "varia"), (0x2, "spring"), (0x4, "morph"), (0x8, "screw"), (0x20, "gravity"), (0x100, "hijump"),
             (0x200, "space"), (0x1000, "bombs"), (0x2000, "speed"), (0x4000, "grapple"), (0x8000, "xray"))
_BEAMS = ((0x1, "wave"), (0x2, "ice"), (0x4, "spazer"), (0x8, "plasma"), (0x1000, "charge"))
_BOSSES = ((1, "kraid"), (2, "phantoon"), (4, "draygon"), (8, "ridley"))
DUNGEONS = (("EP", 13), ("DP", 12), ("TH", 5), ("PD", 9), ("SP", 10), ("SW", 7), ("TT", 4), ("IP", 6),
            ("MM", 8), ("TR", 3), ("GT", 2))
CARDS = [ITEMS[i].replace(" Keycard", "") for i in range(0xD0, 0xE0)]


def beaten(mem):
    """-> [Super Metroid, A Link to the Past]: the game marks each as its last boss falls, and a new game clears both"""
    b = mem.sram(SM_DONE, Z3_DONE + 2 - SM_DONE)
    return [struct.unpack_from("<H", b, at - SM_DONE)[0] == 1 for at in (SM_DONE, Z3_DONE)]


PB, PACK = 0x7E09CE, 5          # Super Metroid's Power Bombs: how many there are, and at most; how many each pack of them holds


def add_power_bombs(emu):
    """gives a pack of them to who has used up all they had. -> how many there are now; raises ValueError with what is in
    the way, in words"""
    with emu.lock:
        if time.monotonic() < emu.quiet_until or not emu.find_memory():
            raise ValueError("The game is busy. Try again in a moment")
        mem = emu.memory()
        if mem.sram(GAME_FLAG, 2) == b"\0\0" or mem.ram(0x7E0998, 2) != b"\x08\0":
            raise ValueError("Only while you play Super Metroid, not on its pause screen or in a door")
        have, most = struct.unpack("<2H", mem.ram(PB, 4))
        if have or not most:
            raise ValueError("You still have Power Bombs" if have else "You have to find your first Power Bombs yourself")
        new = struct.pack("<H", min(PACK, most))
        emu.write(PB, new)
        if emu.read(PB, 2) != new:
            raise ValueError("That didn't work. Try again")
        return new[0]


def read_items(mem, checks=None, saved=False):
    """-> {'game': 'z3' or 'sm', 'have': {...}, 'done': set of location ids}, or None at the start-up screens.
    saved: neither game runs, both are read as they were saved"""
    in_z3 = not saved and mem.sram(GAME_FLAG, 2) == b"\0\0"
    if not saved:
        # a new game's save RAM holds anything until the game has made it and put A Link to the Past's mark there, and
        # Super Metroid's work RAM until that has loaded its save (its state $1F)
        state = 8 if in_z3 else struct.unpack("<H", mem.ram(0x7E0998, 2))[0]
        if mem.sram(0x3E1, 2) != b"\xaa\x55" or not 5 <= state <= 0x2C or state == 0x1F:
            return None
    have = {}
    # Super Metroid: live in work RAM while it plays, else its copy in the save RAM
    if in_z3 or saved:
        sm = mem.sram(0x3900, 0x34)
        cards, tokens, markers = struct.unpack("<3H", mem.sram(0x3970, 6))
        locs = mem.sram(0x20C0, 0x20)
    else:
        sm = mem.ram(0x7E09A2, 0x34)
        cards, tokens, markers = struct.unpack("<3H", mem.ram(0x7ED830, 6))
        locs = mem.ram(0x7ED870, 0x20)
    word = lambda at: struct.unpack_from("<H", sm, at)[0]
    have.update(_bits(word(2), _SM_ITEMS))
    have.update(_bits(word(6), _BEAMS))
    have["off"] = sorted({**_bits(word(2) & ~word(0), _SM_ITEMS), **_bits(word(6) & ~word(4), _BEAMS)})    # (not worn)
    have.update(_bits(tokens, _BOSSES))
    have.update(etank=max(0, word(0x22) - 99) // 100, missile=word(0x26), super=word(0x2A), pb=word(0x2E),
                reserve=word(0x32) // 100, cards=cards, markers=[b for bit, b in _BOSSES if markers & bit])
    # A Link to the Past
    if in_z3:
        z = mem.ram(0x7EF340, 0x50)
        f0, f3c0 = mem.ram(0x7EF000, 0x302), mem.ram(0x7EF3C0, 0x10)
        f410, = struct.unpack("<H", mem.ram(0x7EF410, 2))
        # the room Link is in keeps its own ($0402) and hands them over as he leaves (the game's $02B885)
        module = mem.ram(0x7E0010, 0x0C)
        if module[0] == 7 and not module[1] and module[0x0B]:
            room, = struct.unpack("<H", mem.ram(0x7E00A0, 2))
            now, = struct.unpack("<H", mem.ram(0x7E0402, 2))
            if room < 0x140 and mem.ram(0x7E00A0, 2) == struct.pack("<H", room):
                f0 = bytearray(f0)
                doors, = struct.unpack("<H", mem.ram(0x7E0400, 2))      # (and the doors opened there)
                struct.pack_into("<H", f0, room * 2,
                                 struct.unpack_from("<H", f0, room * 2)[0] | now >> 4 | doors & 0xF000)
    else:
        z = mem.sram(0x3B40, 0x50)
        f0, f3c0 = mem.sram(0x0000, 0x302), mem.sram(0x03C0, 0x10)
        f410, = struct.unpack("<H", mem.sram(0x0410, 2))
    b = lambda at: z[at - 0x40]
    swap, bow = b(0x8C), b(0x8E)
    have["bow"] = 2 if bow & 0x40 or b(0x40) >= 3 else 1 if bow & 0x80 or b(0x40) else 0
    have["boomerang"] = (1 if swap & 0x80 or b(0x41) == 1 else 0) | (2 if swap & 0x40 or b(0x41) == 2 else 0)
    have["mushroom"] = 1 if swap & 0x20 or b(0x44) == 1 else 0
    have["powder"] = 1 if swap & 0x10 or b(0x44) == 2 else 0
    have["shovel"] = 1 if swap & 0x04 or b(0x4C) == 1 else 0
    have["flute"] = 1 if swap & 0x03 or b(0x4C) >= 2 else 0
    for name, at in (("hookshot", 0x42), ("firerod", 0x45), ("icerod", 0x46), ("bombos", 0x47), ("ether", 0x48),
                     ("quake", 0x49), ("lamp", 0x4A), ("hammer", 0x4B), ("net", 0x4D), ("book", 0x4E),
                     ("somaria", 0x50), ("byrna", 0x51), ("cape", 0x52), ("boots", 0x55), ("flippers", 0x56),
                     ("pearl", 0x57)):
        have[name] = 1 if b(at) else 0
    have.update(mirror=1 if b(0x53) >= 2 else 0, glove=min(b(0x54), 2), sword=b(0x59) if b(0x59) < 5 else 0,
                shield=min(b(0x5A), 3), mail=min(b(0x5B), 2), bottle=sum(1 for i in range(4) if b(0x5C + i)),
                magic=1 if b(0x7B) else 0, hearts=b(0x6C) // 8, pieces=b(0x6B),
                pendants=bin(b(0x74) & 7).count("1"), crystals=bin(b(0x7A) & 0x7F).count("1"),
                agahnim=int(bool(f0[0x41] & 8) or f3c0[5] >= 3), pendant_bits=b(0x74) & 7, crystal_bits=b(0x7A) & 0x7F)
    have["z3bombs"] = int(bool(b(0x43) or b(0x75)))         # (some, or some on their way)
    bigkeys = b(0x66) | b(0x67) << 8
    have["bigkeys"] = [d for d, bit in DUNGEONS if bigkeys >> bit & 1]
    maps = b(0x68) | b(0x69) << 8
    have["maps"] = [d for d, bit in DUNGEONS if maps >> bit & 1]
    done = {i for i in LOCATIONS if i < 256 and locs[i >> 3] >> (i & 7) & 1}
    done |= {i for i, c in (checks or {}).items() if _z3_done(c, f0, f3c0, f410)}
    # the quarters of each room they have been in: 8 and 4 above, 2 and 1 below
    been = bytes(b & 15 for b in f0[:0x250:2])
    walls = {w for w in WALLS if (f0[w[1] * 2 + 1] & 0x80 >> w[2] if w[0] == "room" else f0[0x280 + w[1]] & 2)}
    return {"game": "z3" if in_z3 else "sm", "have": have, "done": done, "been": been, "walls": walls,
            "out": not word(0x2C) and word(0x2E) > 0}           # (all their Power Bombs are used up)


# the tracker's tiles, eleven a row: what it is called in read_items, the name under it, its icon (or one for each
# level), and the levels' names. None: the number is shown
TRACKER = [
    ("sword", "Sword", ("sword1", "sword2", "sword3", "sword4"),
     ("Fighter Sword", "Master Sword", "Tempered Sword", "Golden Sword")),
    ("shield", "Shield", ("shield1", "shield2", "shield3"), ("Blue Shield", "Red Shield", "Mirror Shield")),
    ("mail", "Mail", ("mail1", "mail2"), ("Blue Mail", "Red Mail")),
    ("bow", "Bow", ("bow", "bow2"), ("Bow", "Bow and Silver Arrows")),
    ("boomerang", "Boomerang", ("boom1", "boom2", "boom3"), ("Blue Boomerang", "Red Boomerang", "Both Boomerangs")),
    ("hookshot", "Hookshot"), ("mushroom", "Mushroom"), ("powder", "Powder"), ("firerod", "Fire Rod"),
    ("icerod", "Ice Rod"), ("bombos", "Bombos"),
    ("ether", "Ether"), ("quake", "Quake"), ("lamp", "Lamp"), ("hammer", "Hammer"), ("shovel", "Shovel"),
    ("flute", "Flute"), ("net", "Bug Net"), ("book", "Book"), ("bottle", "Bottles", "bottle", None),
    ("somaria", "Somaria"), ("byrna", "Byrna"),
    ("cape", "Cape"), ("mirror", "Mirror"), ("boots", "Boots"),
    ("glove", "Gloves", ("glove1", "glove2"), ("Power Glove", "Titan's Mitt")), ("flippers", "Flippers"),
    ("pearl", "Pearl"), ("magic", "Half Magic"), ("hearts", "Hearts", "hearts", None),
    ("pieces", "Pieces", "pieces", None), ("pendants", "Pendants", "pendants", None),
    ("crystals", "Crystals", "crystals", None),
    ("morph", "Morph"), ("bombs", "Bombs"), ("spring", "Spring"), ("screw", "Screw"), ("varia", "Varia"),
    ("gravity", "Gravity"), ("hijump", "Hi-Jump"), ("space", "Space"), ("speed", "Speed"), ("grapple", "Grapple"),
    ("xray", "X-Ray"),
    ("charge", "Charge"), ("ice", "Ice"), ("wave", "Wave"), ("spazer", "Spazer"), ("plasma", "Plasma"),
    ("missile", "Missiles", "missile", None), ("super", "Supers", "super", None), ("pb", "P. Bombs", "pb", None),
    ("etank", "E-Tanks", "etank", None), ("reserve", "Reserves", "reserve", None)]
TRACKER = [t if len(t) == 4 else t + (t[0], ()) for t in TRACKER]
Z3_COUNT = 33               # of these are A Link to the Past's
BOSSES = [("kraid", "Kraid"), ("phantoon", "Phantoon"), ("draygon", "Draygon"), ("ridley", "Ridley")]
# the whole name, for a tap
LONG = {"pieces": "Heart Pieces", "pearl": "Moon Pearl", "somaria": "Cane of Somaria", "byrna": "Cane of Byrna",
        "powder": "Magic Powder", "cape": "Magic Cape", "mirror": "Magic Mirror", "book": "Book of Mudora",
        "boots": "Pegasus Boots", "morph": "Morph Ball", "spring": "Spring Ball", "screw": "Screw Attack",
        "varia": "Varia Suit", "gravity": "Gravity Suit", "hijump": "Hi-Jump Boots", "space": "Space Jump",
        "speed": "Speed Booster", "grapple": "Grapple Beam", "xray": "X-Ray Scope", "charge": "Charge Beam",
        "ice": "Ice Beam", "wave": "Wave Beam", "plasma": "Plasma Beam", "super": "Super Missiles",
        "pb": "Power Bombs", "etank": "Energy Tanks", "reserve": "Reserve Tanks"}


# an item's picture there, by its short name; keys, maps and the like have none
ICONS = {
    "Firerod": "firerod", "Icerod": "icerod", "Hammer": "hammer", "Hookshot": "hookshot", "Bow": "bow",
    "SilverArrows": "bow2", "BlueBoomerang": "boom1", "RedBoomerang": "boom2", "Powder": "powder", "Bombos": "bombos",
    "Ether": "ether", "Quake": "quake", "Lamp": "lamp", "Shovel": "shovel", "Flute": "flute", "Somaria": "somaria",
    "HeartPiece": "pieces", "HeartContainer": "hearts", "HeartContainerRefill": "hearts", "Byrna": "byrna",
    "Cape": "cape", "Mirror": "mirror", "Book": "book", "Flippers": "flippers", "MoonPearl": "pearl", "Bugnet": "net",
    "Mushroom": "mushroom", "Boots": "boots", "HalfMagic": "magic", "ProgressiveSword": "sword2",
    "ProgressiveShield": "shield2", "ProgressiveTunic": "mail1", "ProgressiveGlove": "glove1", "Grapple": "grapple",
    "XRay": "xray", "Varia": "varia", "SpringBall": "spring", "Morph": "morph", "ScrewAttack": "screw",
    "Gravity": "gravity", "HiJump": "hijump", "SpaceJump": "space", "Bombs": "bombs", "SpeedBooster": "speed",
    "Charge": "charge", "Ice": "ice", "Wave": "wave", "Spazer": "spazer", "Plasma": "plasma", "ETank": "etank",
    "ReserveTank": "reserve", "Missile": "missile", "Super": "super", "PowerBomb": "pb"}


_NAMED = {n: i for i, n in ITEMS.items()}


def item_icon(i):
    name = ITEM_KEYS.get(i, "")
    return "bottle" if name.startswith("Bottle") else ICONS.get(name)


def map_icon(name):
    """the picture for the map of an item by its whole name, also of keys and the like, and a question mark for one that has none"""
    i = _NAMED.get(name)
    if item_icon(i):
        return item_icon(i)
    for end, icon in (("Big Key", "bigkey"), ("Keycard", "card"), ("Key", "key"), ("Map", "map"), ("Compass", "compass"),
                      ("Bombs", "ammo"), ("Bomb Capacity", "ammo"), ("Arrow", "arrows"), ("Arrows", "arrows"),
                      ("Arrow Capacity", "arrows"), ("One Rupee", "rupee1"), ("Five Rupees", "rupee5"),
                      ("Rupees", "rupee20")):
        if name.endswith(end):
            return icon
    return "what"


def tile_icon(tile, v):
    return tile[2] if isinstance(tile[2], str) else tile[2][min(max(v, 1), len(tile[2])) - 1]


def tile_name(tile, v):
    """what a tap says: the level in hand, or how many"""
    key, name, _, levels = tile
    if levels and v:
        return levels[min(v, len(levels)) - 1]
    name = LONG.get(key, name)
    return "%s: %d" % (name, v) if levels is None and v else name if v else name + ": Not found"
