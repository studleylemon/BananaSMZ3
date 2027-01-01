"""What it takes to get through Super Metroid's rooms, in the words of logic.py: (Normal, Hard) or both in one."""

# a room's parts: its doors by number and its treasures (i and the number), from part to part what it takes, and
# nothing where there is no way. Within a part, and in a room that isn't here, one just walks
_BLAST, _SWIM = "Passages", ("Gravity", "Gravity or HiJump and (SpringJump or Ice)")
_WALL = "BombWalls or SpeedBooster"
_CLIMB = "Gravity and (Fly or SpeedBooster or Grapple)", "Gravity or HiJump and (Ice or SpringJump) and Grapple"
_CHUTE = "Morph and (Fly or SpeedBooster and UsePB)", "SpeedBooster or Morph and (Fly or Grapple)"
_SEA = tuple("Super and (%s)" % k for k in ("Gravity", _CLIMB[1]))
_DIVE = "Gravity and SpaceJump", "Gravity or HiJump"
_SPIKES = "(Grapple or SpaceJump or Varia and Energy >= 2 or Energy >= 3)", "(Varia or Energy >= 1)"
# a climb with nothing to stand on, more than the wall jump or two a route may ask for
_HIGH, _SHEER = "Fly or HiJump", "Fly"
_WORST = "Fly and UsePB", "WorstRoom"
WAYS = {
    # Crateria
    0x91F8: ("0 1 iship | 3 | 2", {"01": "SpeedBooster or Fly", "10": "True", "02": ("(SpeedBooster or Fly) and BombWalls", _WALL),
                             "20": _WALL}),
    0x92B3: ("0 | 1", {"01": ("Gauntlet and Energy >= 1", "Gauntlet"), "10": "BombWalls"}),
    0x92FD: ("0 | 1 2 4 6 | 3 | 5", {"01": _WALL, "10": _WALL, "12": "Morph", "21": "Morph", "13": "Morph", "31": "Morph"}),
    # (the door to the Bowling Alley's path is under the upper floor: a tunnel from there, and no way from the sea)
    0x93FE: ("0 1 5 | 3 i2 | 4 | i1 | i3 | 2", {
        "03": "Morph", "30": "True", "12": "True", "10": "Morph and Super", "14": "Passages and Super", "15": "Morph",
        "51": "Morph", "21": "True", "40": "True"}),
    0x957D: ("0 | 1", {"01": "Morph", "10": "Morph"}),
    0x94FD: ("0 | 1", {"01": _SEA, "10": _SEA}),
    0x95FF: ("0 i4 | 1", {"01": ("SpeedBooster or Grapple or SpaceJump or Gravity and (Ibj or HiJump)", "True"),
                          "10": "True"}),
    0x965B: ("0 i5 | 1", {"01": ("Passages and Energy >= 2", _BLAST), "10": _BLAST}),
    0x96BA: ("0 3 | 1 | 2 | 4", {"02": _BLAST, "20": _BLAST, "10": _BLAST, "30": _BLAST}),
    0x975C: ("0 1 | i6", {"01": "BombWalls", "10": "True"}),
    0x9804: ("0 | i7", {"01": (_BLAST, "Morph"), "10": "True"}),
    0x99BD: ("0 1 2 | 3 | i9 i10", {"12": "True", "20": "Morph", "21": "Fly"}),
    0x99F9: ("0 | 1 | i11", {"12": "UsePB and SpeedBooster and Energy >= 2", "20": "Morph", "10": "SpeedBooster"}),
    0x9A44: ("0 | 1", {"01": "Morph", "10": _BLAST}),
    0x968F: ("0 | 1", {"01": tuple("Super and Ship and " + k for k in _SPIKES), "10": "True"}),
    # Brinstar
    0x9AD9: ("0 1 3 4 5 9 10 | 2 6 | 7 8 i13", {"01": "UsePB", "10": "UsePB", "21": _BLAST}),
    0x9B5B: ("0 | 1 | i14", {"12": "Passages and Super", "02": "Passages and Super", "20": "True", "10": "True"}),
    0x9B9D: ("0 | 1", {"01": _BLAST, "10": _BLAST}),
    0x9BC8: ("0 | 1 i16 | i15", {"01": ("SpeedBooster", "Morph or SpeedBooster"), "10": "True", "02": _BLAST,
                                 "20": "True"}),
    0x9C07: ("0 i17 | i18 | i19", {"01": (_BLAST, "Passages or Morph and ScrewAttack"), "02": "Morph", "10": "True",
                                   "20": "Morph"}),
    0x9CB3: ("0 | 1 | 2", {"01": _WALL, "10": _WALL, "12": "SpeedBooster", "21": "SpeedBooster or Fly"}),
    0x9D19: ("0 1 7 i21 i22 | 3 | 4 | 5 | 6 | 8 | i23 | 2", {
        "01": "Morph", "10": "Morph", "02": _BLAST, "20": _BLAST, "03": "UsePB", "30": "Morph", "04": "UsePB",
        "40": "UsePB", "70": "True", "05": ("False", "Passages and Super"), "50": "Passages and Super", "06": _BLAST, "60": _BLAST}),
    0x9DC7: ("0 | 1", {"10": "True"}),
    0x9E11: ("0 | 1 | i24", {"02": ("UsePB and Super and Energy >= 1", "UsePB and Super"), "21": _BLAST}),
    0x9E52: ("0 i25 | 2 | 1", {"01": "True", "02": _HIGH, "20": "True", "21": "True", "10": (
        "Morph and Wave and (Ice or HiJump or SpaceJump)", "Morph and BlueGate and (Ice or HiJump or SpringJump or Fly)")}),
    0x9E9F: ("0 | 1 2 3 i26 | i27", {"01": "UsePB", "10": "UsePB", "12": "UsePB", "21": "UsePB", "02": _BLAST,
                                     "20": _BLAST}),
    0x9F11: ("0 1 | 2", {"01": "Morph", "10": "Morph"}),
    0x9F64: ("0 | 1 | i28 | i29", {"01": "UsePB", "10": "UsePB", "02": "Morph", "20": "Morph",
                                   "03": ("Fly or HiJump or SpeedBooster or Ice", "True"), "30": "True"}),
    0xA0D2: ("0 | 1 | i33", {"02": "SpeedBooster and (Energy >= 1 or Gravity)", "20": "True"}),
    0xA011: ("0 1 i30 | 2 3", {"01": "True"}),
    0xA130: ("0 | 1", {"01": ("UsePB and Wave and Energy >= 1", "UsePB and (Wave or Super)"), "10": "True"}),
    0xA253: ("0 | 1 | 2 | 3 4", {"10": ("Ice or Fly and UsePB", "Ice or Fly"), "01": "True", "12": "UsePB", "21": "UsePB",
                                 "31": ("Ice or HiJump or SpaceJump", "Ice or SpringJump or HiJump or Fly"),
                                 "13": "True"}),
    0xA293: ("0 | 1", {"10": ("Grapple or SpaceJump", "Grapple or SpaceJump or (Ibj or HiJump and SpeedBooster or "
                                                      "SpringJump) and (Varia and Energy >= 3 or Energy >= 5)"),
                       "01": "True"}),
    0xA2CE: ("0 | i38", {"01": "Morph", "10": "Morph"}),
    0xA322: ("0 1 2 3 5 6 | 4", {"10": "Morph and Super"}),
    0xA37C: ("0 | i39", {"01": "UsePB", "10": "True"}),
    0xA3AE: ("0 i40 | i41", {"01": "UsePB", "10": "True"}),
    0xA408: ("0 1 | 2", {"01": _BLAST, "10": _BLAST}),
    0xA471: ("0 1 | 2", {"01": _BLAST, "10": _BLAST}),
    0xA4DA: ("0 1 | 2 i44", {"01": "UsePB", "10": _BLAST}),
    0xA6A1: ("0 2 3 | 1", {"01": "Super", "10": "Super"}),
    # Norfair
    0xA788: ("0 1 | i49", {"01": "Morph", "10": "Morph"}),
    0xA7B3: ("0 | 1", {"01": ("Super and (Fly or HiJump or SpeedBooster)",
                              "Fly or HiJump or SpeedBooster or SpringJump or Varia and Ice"), "10": "True"}),
    0xA815: ("0 | 1 | 2 | 3", {"21": ("Passages and SpeedBooster", "Morph"), "23": ("UsePB and SpeedBooster", "UsePB"),
                               "01": _BLAST, "02": _BLAST, "12": "True", "13": "UsePB", "32": "UsePB"}),
    0xA8B9: ("0 1 | 2", {"01": "Morph", "10": "Morph"}),
    0xA8F8: ("0 i51 | 1", {"01": "True", "10": ("False", "Varia and SpeedBooster")}),
    0xA923: ("0 | 1 2 3 4", {"01": "SpeedBooster", "10": ("False", "Varia and SpeedBooster and BlueGate and DoorNorfairBoss")}),
    0xA98D: ("0 1 | i52", {"01": ("Energy >= 1 or SpaceJump or Grapple", "True"), "10": "True"}),
    0xA9E5: ("0 | i53", {"01": _BLAST, "10": "True"}),
    0xAA0E: ("0 | 1 | i54", {"20": "Super", "21": "True", "10": "Super and (Fly or Grapple or HiJump and SpeedBooster)", "12": ("Fly or Grapple or HiJump and SpeedBooster",
                                  "Fly or Grapple or HiJump and (SpeedBooster or SpringJump or Varia and Ice)")}),
    0xAA41: ("0 i56 | 1 | i55", {"01": "Morph", "10": "Morph", "02": "Morph", "20": "Morph"}),
    0xAA82: ("0 | 1 | 2 3", {"01": ("Fly or HiJump or Grapple", "True"), "10": "True", "02": "True", "12": "True",
                              "20": "Fly or HiJump or Grapple", "21": "Fly or HiJump or Grapple"}),
    0xAB07: ("0 1 | 2 3", {"01": "True", "10": _SHEER}),
    0xAB3B: ("0 | i58", {"01": "Morph", "10": "Morph"}),
    0xAB64: ("0 | 1", {"01": "Super"}),
    0xAB8F: ("0 | 1 | i59", {"01": (_CHUTE[0], "SpaceJump or Morph or Grapple or HiJump and SpeedBooster"),
                             "02": _CHUTE, "10": "True", "20": "True"}),
    0xAC83: ("0 i63 | 1", {"01": "Morph", "10": "Morph"}),
    0xACB3: ("1 i64 | 0 | 2 3 | 4 | 5 6", {
        "01": ("Fly or Grapple and Morph and (SpeedBooster or Passages) or HiJump or Ice", "Super"), "10": "True", "02": _BLAST, "20": _BLAST, "03": ("Bubble", "True"),
        "30": "True", "04": ("Bubble", "Super"), "40": "True"}),
    0xAD5E: ("0 1 2 3 | 4", {"10": _BLAST}),
    0xADAD: ("0 i67 | 2 | 1", {"01": ("Morph", "Morph or Grapple or HiJump and Varia or SpaceJump"), "10": "True",
                               "02": "True", "12": "True", "20": _HIGH, "21": "Morph and (%s)" % _HIGH}),
    0xAE32: ("0 | 1", {"01": ("Morph and Gravity", "Morph and Varia"), "10": "Morph"}),
    0xAE74: ("0 1 2 | 3", {"01": ("Morph and Wave", "Morph and BlueGate"), "10": ("UsePB and Super", "UsePB")}),
    0xAF14: ("0 | 1", {"01": _DIVE, "10": (_DIVE[0], "SpaceJump")}),
    0xAF72: ("0 | 1 | 2", {"01": ("UsePB and Super", "UsePB and HellRun"), "10": "True", "02": ("Wave", "BlueGate"),
                            "12": ("Wave", "BlueGate"), "20": "True", "21": ("UsePB and Super", "UsePB and HellRun")}),
    0xB106: ("0 | 1", {"01": "SpeedBooster", "10": "SpeedBooster"}),
    0xB1E5: ("0 | 1", {"10": "UsePB and SpaceJump"}),
    0xB283: ("0 | 1 | i70 | i71", {
        "01": "Super or Charge", "02": "True", "03": "BombWalls and (Super or Charge)",
        "12": ("False", "UsePB and SpaceJump and (HiJump or Gravity or (Fly or SpringJump or SpeedBooster) and Super)"),
        "13": "BombWalls and (Super or Charge)", "20": "True", "21": "True", "31": _BLAST}),
    0xB2DA: ("0 | 1", {"01": "Super", "10": ("False", "Super")}),
    0xB3A5: ("0 1 2 | 3 4", {"01": "UsePB", "10": "UsePB"}),
    0xB40A: ("0 | 1 | i73", {"01": ("UsePB and SpaceJump", "Morph and WorstRoom"), "02": (
        "UsePB and SpaceJump and Super", "Morph and WorstRoom and Super"), "10": _BLAST, "12": "Morph and BombWalls", "20": "Morph",
        "21": "Morph and BombWalls"}),
    0xB457: ("0 | 1", {"01": "BombWalls", "10": "BombWalls"}),
    0xB4AD: ("0 1 | 2", {"10": _WORST, "01": "BombWalls"}),
    0xB4E5: ("0 | 1", {"01": "Exit", "10": _SHEER}),
    0xB510: ("0 1 i74 | 2", {"01": _BLAST}),
    0xB55A: ("0 1 | i75", {"01": ("True", _BLAST), "10": "True"}),
    0xB585: ("0 | 1 2 3", {"01": _BLAST, "10": _BLAST}),
    0xB5D5: ("0 | 1 | i76", {"01": "UsePB", "10": "UsePB", "12": "UsePB", "21": "UsePB"}),
    0xB656: ("0 | 1 | i77", {"01": "Morph", "10": "Morph", "12": ("True", "Morph and BombWalls"), "21": "Morph",
                             "02": "Morph and BombWalls"}),
    0xB6C1: ("0 | 1 | 2 i79", {k: "BombWalls and (%s)" % _HIGH if k in ("10", "20") else "BombWalls"
                                   for k in ("01", "10", "02", "20", "12", "21")}),
    # the Wrecked Ship
    0xC98E: ("0 | 1 2 | i129 | i130", {
        # (nothing leads down from the corridor at the top, behind West Ocean's door)
        "12": ("UsePB and SpeedBooster", "UsePB and SpeedBooster and (Varia or Energy >= 2)"), "13": _BLAST,
        "21": "UsePB", "31": _BLAST}),
    0xCAF6: ("0 1 2 4 6 | 3 | 5 | i128", {"01": "Morph", "10": "Morph", "02": "Ship", "20": _BLAST, "03": _BLAST,
                                          "30": _BLAST}),
    0xCC27: ("0 | i132", {"01": ("Ship and (HiJump or SpaceJump or SpeedBooster or Gravity)", "Ship"),
                          "10": "True"}),
    0xCC6F: ("0 1 | 2", {"01": _BLAST, "10": _BLAST}),
    0xCDF1: ("0 | i134", {"01": _BLAST, "10": _BLAST}),
    # Maridia
    0xCEFB: ("0 | 1 2 | 3", {"10": "UsePB", "01": "UsePB", "02": "True", "20": "True"}),
    0xCF80: ("0 1 | 2", {"10": "Super"}),
    0xCFC9: ("0 1 2 | 3 | 4 i137 | i136", {"01": _SWIM, "10": "True", "03": ("SpeedBooster",
                                                                             "Gravity and SpeedBooster"), "30": "True"}),
    0xD017: ("0 1 | 2 3", {"01": _SWIM, "10": "True"}),
    0xD055: ("0 i139 | i138", {"01": ("Fly or SpeedBooster or Grapple",
                                      "Fly or SpeedBooster or Grapple or SpringJump and (Gravity or HiJump)"),
                               "10": "True"}),
    0xD08A: ("0 | 1", {"01": "Super"}),
    0xD0B9: ("1 2 3 | 4 | 0 | 5", {"01": "Morph", "10": "Morph", "02": _CLIMB, "20": "True", "03": _CLIMB, "30": "True"}),
    0xD104: ("0 | 1", {"01": "Morph", "10": "Morph"}),
    0xD16D: ("0 | 1", {"01": "Morph", "10": "Morph"}),
    0xD1A3: ("0 2 | 1", {"01": "Super and Passages and (Gravity or Ice or HiJump and SpringBall)", "10": "True"}),
    0xD1DD: ("0 1 i142 | 2", {}),
    0xD21C: ("0 1 | 2 3", {"01": "Morph", "10": "Morph and (%s)" % _HIGH}),
    0xD2AA: ("0 | i143", {"01": ("ScrewAttack or Plasma",
                                 "Charge and Energy >= 3 or ScrewAttack or Plasma or SpeedBooster"), "10": "True"}),
    0xD387: ("0 | 1", {"01": ("HiJump or Fly", "HiJump or SpringJump or Fly or SpeedBooster"), "10": "True"}),
    0xD461: ("0 1 | 2", {"10": "True"}),
    0xD4C2: ("0 1 | 2", {"10": "True"}),
    0xD48E: ("0 1 | 2", {"01": _BLAST, "10": _BLAST}),
    0xD4EF: ("0 | i144 i145 | 1", {"01": (_BLAST, "Gravity or HiJump and (SpaceJump or SpringJump)"), "02": "True",
                                   "12": "True"}),
    0xD51E: ("0 | i146 | i147 | 1", {"01": ("True", "HiJump or Gravity"),
                                     "02": ("True", "Gravity or HiJump and SpringJump"), "03": "True", "13": "True",
                                     "23": "True"}),
    0xD54D: ("0 | 1", {"01": "True"}),
    0xD57A: ("0 | 1", {"01": "True"}),
    0xD5A7: ("0 | 1 2 3 4 5 | i148 i149", {"01": "UsePB", "10": _BLAST, "12": ("SpeedBooster", "Gravity"), "21": "True"}),
    0xD617: ("0 | 1", {"01": ("SpeedBooster", "Ice or SpeedBooster and Gravity"), "10": "SpeedBooster"}),
    # (over the top from the left half to the right one, and down that: past the door to Shaktool)
    0xD646: ("0 1 | 2 | 3", {
        "01": ("Super and Grapple and (SpaceJump or HiJump)", "Super and Grapple and (Gravity and (Fly or HiJump) or "
                                                              "Ice and HiJump and SpringJump and SpaceJump)"),
        "12": "True"}),
    0xD69A: ("0 | 1", {"10": "True"}),
    0xD6D0: ("0 | i150", {"01": "Morph", "10": "Morph"}),
    0xD72A: ("0 | 1 2", {"01": ("True", "Gravity"), "10": "True"}),
    0xD78F: ("0 | 1 | i151", {"01": ("Gravity and (SpeedBooster and HiJump or Fly)", "Gravity"), "02": "Morph",
                              "20": "Morph", "10": ("Gravity and (HiJump or Fly)", "Gravity")}),
    0xD7E4: ("0 1 2 i152 | 3", {"01": "True", "10": "True"}),
    0xD8C5: ("0 | 1", {"01": "UsePB", "10": "UsePB"}),
    0xD913: ("0 1 3 | 2", {"01": "Morph", "10": "Morph"}),
    0xDA60: ("0 | 1", {"01": "True", "10": ("Gravity and (SpeedBooster and HiJump or Fly)", "Gravity")}),
    0xDA2B: ("0 | 1", {"01": "Morph", "10": "Morph"}),
    0xA66A: ("0 | 1 2", {"01": "Tokens >= TourianTokens", "10": "True"}),
}
# what a hot room takes, and those that let one through with less
HOT = "Varia", "HellRun"
WARM = {r: ("Varia", "Varia or Energy >= %d" % n) for n, rooms in (
    (3, (0xA75D, 0xA865, 0xA8B9, 0xA8F8)), (2, (0xA923, 0xAF72, 0xB139, 0xAFCE, 0xAADE))) for r in rooms}
WARM.update({r: "Varia" for r in (
    0xB1E5, 0xB236, 0xB283, 0xB2DA, 0xB32E, 0xB37A, 0xB3A5, 0xB40A, 0xB457, 0xB482, 0xB4AD, 0xB4E5, 0xB510, 0xB55A,
    0xB585, 0xB5D5, 0xB62B, 0xB656, 0xB698)})
WARM[0xB6C1] = "Varia", "Varia or LowerPortal"
WET = {r: _SWIM for r in (0xCFC9, 0xD017, 0xD0B9, 0xD08A, 0xD21C, 0xD252, 0xD461, 0xD4C2, 0xD1A3)}
# the four places a warp comes out at, by their numbers in mapview.WARPS, and what it takes to be there from Zelda's
# side
ENDS = {0x9994: "True", 0xB0B4: "UpperPortal", 0xD845: "MaridiaPortal", 0xB305: "LowerPortal"}
# doors that open once a boss is dead: room -> what beating it takes, the flag's place and its name
KRAID = "Get(48)", (1, 1), "Kraid"
PHANTOON = "Enter('WreckedShip') and Ship", (3, 1), "Phantoon"
DRAYGON = "Get(154)", (4, 1), "Draygon"
AFTER = {0xA471: KRAID, 0xCA52: PHANTOON, 0xCAF6: PHANTOON, 0xD340: DRAYGON, 0xD5EC: DRAYGON, 0xD913: DRAYGON}
# Phantoon's room, the rooms whose treasures aren't there while it lives, and the one treasure that is all the same
LAIR, THERE = (0xCD13, "0"), (0xCAF6, "i128")
DEAD = {0xC98E, 0xCAAE, 0xCAF6, 0xCC27, 0xCDA8, 0xCDF1, 0xCE40, 0xCE8A, 0xCCCB}     # (nor its stations on)
# rooms where one can be near a door and still not have got to it, over the water or past the wall of blocks: room ->
# (that door, the point one is still by, and where one has got there: from x, y to x, y, in squares, the first's middle at 0)
SHORT = {0x95FF: ("1", "0", 1.1, -1, 2, .15), 0x91F8: ("2", "0", -1, 1.5, 1.5, 2.6)}
# rooms where the nearest door can be one beyond a floor or a wall: room -> (a point one walks to from there, from x, y
# to x, y in squares, the first's middle at 0). Each holds only places from where the nearest one can't be got to
ABOVE = {0x9E52: (("0", -.5, .3, 2.4, 1.2),), 0xADAD: (("1", -.5, .4, 3.2, 1.6),), 0xD0B9: (("3", 4.3, .5, 5.7, 1.4),),
    0x93FE: (("3", -1, -1, 1.38, 1.85), ("3", 1.38, -1, 4.7, 1.7), ("3", 4.7, -1, 5.5, 1.85), ("3", 5.5, -1, 8, .9),
                  ("0", .75, 2.17, 8, 4.9), ("0", -1, 2.7, .75, 4.9), ("0", 1.9, 4.9, 8, 9)),
    0x96BA: (("3", .62, 4.51, 1.38, 7.56),),
    0x99BD: (("i9", -.12, .14, .12, .56), ("0", -.12, 1.2, .12, 2.56)),
    0x9AD9: (("6", -.38, 6.14, .38, 6.56),),
    0x9B9D: (("1", .44, -.36, 1.5, -.12),),
    0x9BC8: (("i15", .31, .89, .5, 1.25),),
    0x9D19: (("i21", 1.62, 2.51, 3.38, 2.88), ("i21", 1.69, 2.51, 3.38, 3.25), ("7", 1.75, 2.51, 2.5, 5.56),
             ("i21", 1.75, 2.51, 3.38, 3.56), ("i21", 1.62, 3.26, 2.5, 3.81), ("i22", 1.62, 4.08, 2.5, 5.56),
             ("i23", 2.25, 5.89, 2.44, 6.56), ("6", .5, 6.83, 1.62, 7.19), ("6", .5, 6.89, 1.88, 7.19)),
    0x9E11: (("i24", 0, .26, .06, .56), ("1", -.38, 1.14, .5, 1.31)),
    0x9E9F: (("i27", 2.5, 1.64, 2.69, 2.25),),
    0xA011: (("3", -.06, .39, .12, .56), ("3", .5, .64, 2.5, 1.38)),
    0xA0D2: (("0", .62, -.3, 2.5, 0),),
    0xA253: (("4", -.25, 6.08, -.06, 7.56), ("1", -.06, 5.51, .38, 6.44),
             ("3", -.38, 6.39, .44, 7.56)),
    0xA37C: (("i39", -.31, .14, 1.31, .56),),
    0xA408: (("2", .06, -.36, .5, -.06), ("1", .5, .26, 1.38, .56)),
    0xA471: (("2", -.06, 1.01, .5, 1.12),),
    0xA4DA: (("1", 1.5, -.3, 2.19, .25),),
    0xA6A1: (("1", .5, -.3, 1.5, .81),),
    0xA815: (("3", 1.5, 2.26, 3.38, 3.31),),
    0xA923: (("0", 5.5, 1.14, 10, 2.31),),
    0xAA41: (("1", .5, .08, 1.44, .31),),
    0xACB3: (("2", -.25, 2.14, .31, 2.56),),
    0xB283: (("1", .88, .08, 1.38, .56), ("1", -.38, .14, .5, 1.12), ("1", .19, .08, 1.38, .56)),
    0xB3A5: (("3", -.06, 1.14, .06, 1.56),),
    0xB40A: (("0", 2.5, .83, 3.38, 2.56),),
    0xB4AD: (("2", -.38, 3.2, .38, 3.56),),
    0xB5D5: (("0", .81, .2, 1.19, .56),),
    0xB656: (("1", .62, 1.51, 1.06, 2.12), ("1", .88, 1.51, 1.5, 2.31),
             ("1", .62, 2.14, 1.5, 2.31)),
    0xB6C1: (("1", -.38, .14, .38, .56), ("1", -.38, 1.51, .38, 1.62)),
    0xC98E: (("0", 3.5, -.36, 4.56, .12), ("0", 3.5, -.36, 4.88, -.06), ("2", 1.5, .64, 4.38, 1.56),
             ("i130", 1.62, 1.64, 2.5, 2.38), ("i130", .62, 2.2, 1.94, 2.38)),
    0xCAF6: (("i128", 2.5, 4.7, 3.44, 5.31),),
    0xCDF1: (("0", 1.5, -.36, 2.31, .31),),
    0xCEFB: (("0", -.31, .51, .38, .81), ("3", -.31, 1.14, .25, 1.56)),
    0xCFC9: (("3", -.25, 1.51, .75, 2.81), ("3", .44, 2.7, 1.25, 4.56), ("3", -.25, 1.51, .38, 5.56),
             ("3", -.25, 2.83, 1.25, 4.56), ("3", -.25, 2.83, .5, 5.56)),
    0xD1DD: (("i142", 1.5, -.24, 3.38, .56), ("i142", 2.38, -.24, 3.38, 1.44)),
    0xD48E: (("2", -.38, .51, .38, .81),),
    0xD5A7: (("2", 2.62, -.3, 3.38, -.06), ("2", 2.5, -.3, 3.88, .56), ("0", -.38, -.05, -.12, .38),
             ("0", -.06, .01, .06, .56), ("4", 4.94, .08, 5.06, .56), ("1", .62, .51, 2.38, 1.56)),
    0xD646: (("3", .81, 2.08, 1.31, 2.56),),
    0xD69A: (("0", -.19, 1.08, .31, 1.56),),
    0xD78F: (("1", -.5, .7, .5, 2.5),), 0xDA60: (("1", -.5, .5, 1.5, 1.5),)}
SHUT = {(0xC98E, 1), (0x93FE, 5), (0x9AD9, 6), (0x96BA, 1), (0x96BA, 4)}       # doors that never open from this side
# where enemies that drop Power Bombs (2 in 100 or more), and come back, can be shot without running out of anything:
# room -> its parts, as in WAYS -> what that takes, and what it takes for those that come out of a pipe without end.
# From the game's own tables: who is where, what each drops and what hurts it
FOES = {
    0x92B3: {1: ("True",)}, 0x92FD: {0: ("True",), 1: ("True",), 2: ("True",), 3: ("True",)}, 0x93AA: {0: ("True",)},
    0x93FE: {0: ("True", "True"), 1: ("True", "True"), 2: ("True", "True")}, 0x9461: {0: ("True",)},
    0x948C: {0: ("True",)}, 0x94FD: {0: ("True",), 1: ("True",)}, 0x957D: {0: ("True",), 1: ("True",)},
    0x965B: {1: ("True", "True")}, 0x9804: {0: ("True",), 1: ("True",)}, 0x98E2: {0: ("True",)},
    0x990D: {0: ("True",)}, 0x9969: {0: ("(Morph and Bombs) or Plasma or ScrewAttack",)},
    0x99BD: {0: ("(Morph and Bombs) or Charge or Ice or Plasma or ScrewAttack or Wave",)},
    0x99F9: {1: ("(Morph and Bombs)",)}, 0x9B5B: {0: ("True", "True"), 1: ("True", "True"), 2: ("True", "True")},
    0x9B9D: {1: ("True",)}, 0x9BC8: {0: ("True", "True"), 1: ("True", "True"), 2: ("True", "True")},
    0x9C5E: {0: ("True",)}, 0x9CB3: {0: ("True",), 1: ("(Morph and Bombs) or ScrewAttack",)},
    0x9D19: {0: ("True", "True"), 1: ("True", "True"), 3: ("True", "True")}, 0x9D9C: {0: ("True",)},
    0x9DC7: {1: ("Charge or Ice or Plasma or Wave",)}, 0x9E11: {0: ("True",)},
    0x9E52: {0: ("True", "True"), 1: ("True", "True")}, 0x9E9F: {0: ("True",)},
    0x9F64: {0: ("True",), 2: ("True",), 3: ("True",)}, 0x9FE5: {0: ("(Morph and Bombs) or ScrewAttack",)},
    0xA011: {1: ("True", "True")}, 0xA0A4: {0: ("True", "True")}, 0xA0D2: {0: ("True",)},
    0xA130: {0: ("True",), 1: ("True",)}, 0xA253: {0: ("True", "True"), 1: ("True", "True"), 3: ("True", "True")},
    0xA293: {0: ("True",), 1: ("True",)}, 0xA2F7: {0: ("True", "True")}, 0xA322: {0: ("True",), 1: ("True",)},
    0xA37C: {0: ("True",)}, 0xA3AE: {0: ("(Morph and Bombs)",)}, 0xA3DD: {0: ("True",)},
    0xA4B1: {0: ("(Morph and Bombs) or ScrewAttack",)}, 0xA4DA: {0: ("True",)},
    0xA521: {0: ("(Morph and Bombs) or Charge or Ice or Plasma or ScrewAttack or Wave",)},
    0xA56B: {0: ("True", "True")}, 0xA75D: {0: ("ScrewAttack",)}, 0xA788: {0: ("True",), 1: ("True",)},
    0xA7B3: {0: ("True",), 1: ("True",)}, 0xA815: {3: ("True",)}, 0xA865: {0: ("(Morph and Bombs)",)},
    0xA923: {0: ("True",)}, 0xAA0E: {0: ("True",), 1: ("True",), 2: ("True",)},
    0xAA82: {0: ("True", "True"), 1: ("True", "True"), 2: ("True", "True")}, 0xAB07: {0: ("True",), 1: ("True",)},
    0xAB3B: {0: ("True", "True"), 1: ("True", "True")}, 0xAB64: {0: ("True", "True"), 1: ("True", "True")},
    0xAC5A: {0: ("(Morph and Bombs) or Charge or Plasma or ScrewAttack",)}, 0xAC83: {0: ("True",), 1: ("True",)},
    0xACB3: {0: ("True",), 1: ("True",), 3: ("True",), 4: ("True",)}, 0xACF0: {0: ("True",)}, 0xAD5E: {0: ("True",)},
    0xAE07: {0: ("ScrewAttack",)}, 0xAE74: {0: ("True",), 1: ("True",)}, 0xAEB4: {0: ("True",)},
    0xAF14: {0: ("ScrewAttack",), 1: ("ScrewAttack",)},
    0xAF72: {0: ("True", "True"), 1: ("True", "True"), 2: ("True", "True")}, 0xAFCE: {0: ("True", "True")},
    0xB051: {0: ("True", "True")}, 0xB07A: {0: ("True", "True")}, 0xB106: {0: ("(Morph and Bombs) or ScrewAttack",)},
    0xB139: {0: ("(Morph and Bombs) or Charge or Ice or Plasma or ScrewAttack or Wave",)}, 0xB1E5: {0: ("True",)},
    0xB37A: {0: ("True", "True")}, 0xB3A5: {0: ("(Morph and Bombs) or Charge or ScrewAttack",), 1: ("True",)},
    0xB40A: {0: ("True",), 2: ("True",)}, 0xB482: {0: ("True", "True")},
    0xB4AD: {0: ("ScrewAttack",), 1: ("(Morph and Bombs) or Charge or ScrewAttack",)},
    0xB585: {1: ("Charge or Ice or Plasma or ScrewAttack",)},
    0xB656: {0: ("Charge or Ice or Plasma or ScrewAttack",), 1: ("Charge or Ice or Plasma or ScrewAttack",)},
    0xB6EE: {0: ("True",)}, 0xCA52: {0: ("True",)}, 0xCAF6: {0: ("True",), 1: ("True",)}, 0xCC6F: {0: ("True",)},
    0xCD5C: {0: ("(Morph and Bombs) or Charge or Plasma or ScrewAttack",)},
    0xCDF1: {0: ("(Morph and Bombs) or Charge or Plasma or ScrewAttack",)},
    0xCF80: {0: ("True", "True"), 1: ("True", "True")}, 0xCFC9: {0: ("True",), 1: ("True",), 2: ("True",)},
    0xD08A: {0: ("True",), 1: ("True",)}, 0xD0B9: {0: ("True",), 1: ("True",), 2: ("True",), 3: ("True",)},
    0xD104: {0: ("True", "True"), 1: ("True", "True")}, 0xD13B: {0: ("True", "True")},
    0xD16D: {0: ("Charge or Plasma or ScrewAttack",), 1: ("Charge or Plasma or ScrewAttack",)},
    0xD1A3: {0: ("True",), 1: ("True",)}, 0xD1DD: {0: ("True",)}, 0xD21C: {0: ("True",), 1: ("True",)},
    0xD252: {0: ("True",)}, 0xD27E: {0: ("True",)}, 0xD2D9: {0: ("True",)},
    0xD30B: {0: ("Charge or Plasma or ScrewAttack",)}, 0xD340: {0: ("True",)}, 0xD387: {0: ("True",), 1: ("True",)},
    0xD408: {0: ("True",)}, 0xD433: {0: ("True",)}, 0xD461: {0: ("True",)}, 0xD4C2: {0: ("True",)},
    0xD54D: {1: ("(Morph and Bombs) or Charge or Plasma or ScrewAttack",)},
    0xD57A: {1: ("(Morph and Bombs) or Charge or Plasma or ScrewAttack",)}, 0xD5A7: {1: ("True",), 2: ("True",)},
    0xD5EC: {0: ("True",)}, 0xD617: {0: ("True",), 1: ("True",)},
    0xD646: {0: ("True",), 1: ("True",), 2: ("True",)}, 0xD69A: {0: ("True",)}, 0xD6FD: {0: ("True",)},
    0xD72A: {0: ("True",), 1: ("True",)}, 0xD7E4: {0: ("True",), 1: ("True",)},
    0xD86E: {0: ("(Morph and Bombs) or Charge or Plasma or ScrewAttack",)},
    0xD898: {0: ("(Morph and Bombs) or Charge or Plasma or ScrewAttack",)}, 0xD8C5: {0: ("True",), 1: ("True",)},
    0xD913: {0: ("True",), 1: ("True",)},
}
