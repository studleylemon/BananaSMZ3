"""What else is on Super Metroid's maps: stations, bosses, and the rooms that don't let one out again."""
from .names import ROOMS

# (what, area, x, y on its map, name); a station a warp has taken the place of is not among them
STATIONS = [(k, a, x, y, n) for k, rows in (
    ("ship", ((0, 27, 5, "Your ship: saves and refills all"),)),
    ("save", ((0, 18, 7, "Save"), (1, 15, 5, "Save"), (1, 8, 6, "Save"), (1, 5, 12, "Save"), (1, 49, 19, "Save"),
              (1, 38, 9, "Save"), (2, 12, 12, "Save"), (2, 21, 4, "Save"), (2, 11, 6, "Save"), (2, 16, 9, "Save"),
              (2, 20, 11, "Save"), (2, 36, 13, "Save"), (3, 17, 15, "Save, once Phantoon is beaten"),
              (4, 12, 20, "Save"), (4, 35, 5, "Save"), (4, 19, 12, "Save"), (4, 41, 7, "Save"),
              (5, 21, 13, "Save"), (5, 16, 18, "Save"))),
    ("map", ((1, 5, 5, "Map station"), (3, 13, 20, "Map station, once Phantoon is beaten"),
             (4, 17, 18, "Map station"))),
    ("energy", ((1, 9, 13, "Energy refill"), (1, 32, 19, "Energy refill"), (2, 20, 10, "Energy refill"),
                (4, 42, 7, "Energy refill"))),
    ("missile", ((1, 5, 8, "Missile refill"),)),
    ("both", ((1, 54, 19, "Energy and missile refill"), (5, 11, 17, "Energy and missile refill"))),
) for a, x, y, n in rows]
# the two ends of each elevator between two maps: area, x, y of its arrow, the name the other end gives it, and
# where the other's has room: 1 right of the arrow, 0 under it, -1 over it
LIFTS = (((0, 6, 12, "Crateria", 1), (1, 9, 0, "Green Brinstar", 1)),
         ((0, 23, 21, "Crateria", 1), (1, 26, 8, "Blue Brinstar", -1)),
         ((0, 34, 11, "Crateria", 1), (1, 37, 4, "Red Brinstar", 1)),
         ((0, 17, 13, "Crateria", 0), (5, 20, 9, "Tourian", 1)),
         ((0, 52, 14, "Crateria", 1), (4, 34, 1, "Maridia", 1)),
         ((1, 41, 22, "Brinstar", 1), (2, 10, 1, "Norfair", 1)))
# the same of the doors between two maps, by the tunnel under Maridia and over it. Their names stand: 2 left of it, 3 above
# it and on to the right
HALLS = (((1, 37, 19, "Red Brinstar", 0), (4, 10, 19, "Maridia", 0)),
         ((1, 41, 19, "Brinstar", -1), (4, 12, 19, "Maridia", 1)),
         ((1, 39, 8, "Red Brinstar", 1), (4, 12, 8, "Maridia", 2)),
         # the Wrecked Ship's: its entrance, the attic, both of the bowling alley's, the Gravity Suit's and the far side's.
         # (no name: just the arrow; those side by side share one. 9.5: beside the item there)
         ((0, 45, 5, "", 1), (3, 12, 15, "", 2)),
         ((0, 45, 1, "", 1), (3, 12, 11, "Wrecked Ship", 2)),
         ((0, 45, 2, "", 1), (3, 12, 12, "", 2)),
         ((0, 43, 3, "Crateria", 1), (3, 10, 13, "", 2)),
         ((0, 43, 4, "", 1), (3, 9.5, 14, "", 2)),
         ((0, 49, 5, "Crateria", 3), (3, 21, 15, "Wrecked Ship", 1)))
LEFT = {1, 8}                           # those whose first end leads to the left
ONE_WAY = {(6, 1), (7, 0)}              # and the ends whose door doesn't open from there
# the elevators as rides: the room they leave, the one they come to, which way, and what is there
RIDES = {k: v for a, b, up, down in (
    (0x9938, 0x9AD9, "Crateria", "Green Brinstar"), (0x97B5, 0x9E9F, "Crateria", "Blue Brinstar"),
    (0x962A, 0xA322, "Crateria", "Red Brinstar"), (0xA66A, 0xDAAE, "Crateria", "Tourian"),
    (0x94CC, 0xD30B, "Crateria", "Maridia"), (0xA6A1, 0xA7DE, "Brinstar", "Norfair"),
    (0xAF3F, 0xB236, "Norfair", "Lower Norfair")) for k, v in ((a, (b, "down", down)), (b, (a, "up", up)))}
# and those doors, by where the game keeps what it knows of each
RIDES.update({0x911A: (0xCF54, "right", "Maridia"), 0xA36C: (0xA408, "left", "Red Brinstar"),
              0xA384: (0xA6A1, "right", "Brinstar"), 0x922E: (0xCF80, "left", "Maridia"),
              0x90C6: (0xD104, "right", "Maridia"), 0xA480: (0xA322, "left", "Red Brinstar")})
# their rooms, each with the door that is the way in
LAIRS = {"kraid": (0xA59F, "0"), "phantoon": (0xCD13, "0"), "draygon": (0xDA60, "0"), "ridley": (0xB32E, "1")}
BOSSES = (("kraid", 1, 56, 20), ("phantoon", 3, 19, 20), ("draygon", 4, 40, 11), ("ridley", 2, 23, 18))

_blast = lambda h: h("morph") and (h("bombs") or h("pb"))
_hurt = lambda h: h("missile") or h("super") or h("charge")
_BLAST, _HURT = "Morph Ball, and Bombs or Power Bombs", "Missiles, Supers or Charge Beam"
_never = lambda h: False
# up out of Draygon's room, and from the bottom of the one before it
_fly = lambda h: h("space") or h("morph") and h("bombs")
# room: (area, x, y, w, h), what lets one out again in words (or asked of h, what of it is missing), and asked of
# h(item); the doors that, once opened, stay open; the bit that its boss is beaten (area, bit); and when there is no way in that far, so no danger
TRAPS = {
    0x9B9D: ((1, 6, 5, 3, 1), _BLAST, _blast, (0x25,), None, _never),
    0x9BC8: ((1, 10, 4, 3, 2), _BLAST, _blast, (), None, _never),
    0xA2CE: ((1, 23, 16, 2, 1), "Bombs or Power Bombs", _blast, (), None, lambda h: not h("morph")),
    0xAA41: ((2, 8, 6, 2, 2), _BLAST, _blast, (), None, _never),
    0xA9E5: ((2, 7, 7, 1, 1), _BLAST, _blast, (), None, lambda h: not h("morph")),
    0xD2AA: ((4, 27, 1, 2, 3), "Screw Attack or Plasma Beam", lambda h: h("screw") or h("plasma"), (0x91,), None,
             _never),
    0xB6C1: ((2, 20, 15, 1, 3), "Bombs, Power Bombs or Screw Attack", lambda h: _blast(h) or h("screw"), (), None,
             _never),
    0xB62B: ((2, 30, 17, 3, 1), "Missiles, Supers or Plasma Beam",
             lambda h: h("missile") or h("super") or h("plasma") or h("charge") and h("wave"), (0x60,), None, _never),
    0xB283: ((2, 18, 16, 2, 2), "Supers or Charge Beam", lambda h: h("super") or h("charge"), (0x59,), (2, 4), _never),
    0xA59F: ((1, 55, 19, 2, 2), _HURT, _hurt, (), (1, 1), _never),
    0xCD13: ((3, 19, 20, 1, 1), _HURT, _hurt, (), (3, 1), _never),
    0xA98D: ((2, 12, 11, 8, 1), _HURT, _hurt, (), (2, 2), _never),
    0xD95E: ((4, 24, 9, 2, 1), _HURT, _hurt, (), (4, 2), _never),
    0xB32E: ((2, 23, 17, 1, 2), _HURT, _hurt, (), (2, 1), _never),
    0xDA60: ((4, 39, 10, 2, 2), lambda h: "Gravity, and Space Jump or Bombs" if not h("gravity") else
             _HURT if not _hurt(h) else "Space Jump, Bombs, or Hi-Jump and Speed",
             lambda h: h("gravity") and _hurt(h) and (_fly(h) or h("hijump") and h("speed")), (), None, _never),
    0xD78F: ((4, 41, 9, 1, 2), lambda h: "Gravity, and Space Jump or Bombs" if not h("gravity") else
             "Space Jump, Bombs or Hi-Jump",
             lambda h: h("gravity") and (_fly(h) or h("hijump")), (), None, _never),
}


def traps(have, flags, area):
    """the rooms of this area that would hold who has these items: [(room, its name, (x, y, w, h), what it takes)].
    flags: the bytes at where.FLAGS, or nothing where they aren't known"""
    h = lambda k: have.get(k, 0)
    out = []
    for r, (box, words, safe, doors, boss, shut) in TRAPS.items():
        if box[0] != area or safe(h) or shut(h):
            continue
        if flags and (boss and flags[boss[0]] & boss[1] or any(flags[0x88 + (d >> 3)] >> (d & 7) & 1 for d in doors)):
            continue
        out.append((r, ROOMS[r], box[1:], words(h) if callable(words) else words))
    return out
