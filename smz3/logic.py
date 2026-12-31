"""Which treasures the player can get with what they have: the rules samus.link places the items by.

A port of the randomizer's own (tewtal/SMZ3Randomizer, Randomizer.SMZ3/Regions, MIT, (c) 2020 Thomas Backmark),
with its names. A rule is an expression over what the player has; a pair is (Normal, Hard) Super Metroid logic."""
import struct

from . import game
from .mapmaker import PLACES

# ---- the rules -------------------------------------------------------------

WORDS = {
    # what items do
    "LiftLight": "Glove", "LiftHeavy": "Mitt",
    "Torches": "Firerod or Lamp",
    "Magic": "(2 if HalfMagic else 1) * (2 if Bottle else 1)",
    "KillMany": "Sword or Hammer or Bow or Firerod or Somaria or Byrna and Magic >= 2",
    "Ibj": "Morph and Bombs",
    "Fly": "SpaceJump or Ibj",
    "UsePB": "Morph and PowerBomb",
    "Passages": "Morph and (Bombs or PowerBomb)",
    "BombWalls": "Passages or ScrewAttack",
    "SpringJump": "Morph and SpringBall",
    "HellRun": "Varia or Energy >= 5",
    "RedDoors": "Missile or Super",
    "BlueGate": "Missile or Super or Wave",
    # from one game into the other
    "UpperPortal": "Flute or LiftLight and Lamp",
    "LowerPortal": "Flute and LiftHeavy",
    "MaridiaPortal": ("MoonPearl and Flippers and Gravity and Morph and "
                      "(Prize('Agahnim') or Hammer and LiftLight or LiftHeavy)",
                      "MoonPearl and Flippers and (SpringJump or HiJump or Gravity) and Morph and "
                      "(Prize('Agahnim') or Hammer and LiftLight or LiftHeavy)"),
    "MountainPortal": "(BombWalls or SpeedBooster) and Super and Morph",
    "DarkWorldPortal": ("CardMaridiaL1 and CardMaridiaL2 and UsePB and Super and Gravity and SpeedBooster",
                        "CardMaridiaL1 and CardMaridiaL2 and UsePB and Super and (Charge or Super and Missile) and "
                        "(Gravity or HiJump and Ice and Grapple) and (Ice or Gravity and SpeedBooster)"),
    "MirePortal": ("(CardNorfairL2 or SpeedBooster and Wave) and Varia and Super and Gravity and SpaceJump and UsePB",
                   "(CardNorfairL2 or SpeedBooster) and Varia and Super and "
                   "(Fly or HiJump or SpeedBooster or SpringJump or Ice) and (Gravity or HiJump) and UsePB"),
    # doors that are keycard doors with Keysanity
    "DoorCrateriaL1": "CardCrateriaL1 if Keysanity else UsePB",
    "DoorCrateriaL2": "CardCrateriaL2 if Keysanity else UsePB",
    "DoorCrateriaBoss": "CardCrateriaBoss if Keysanity else RedDoors",
    "DoorNorfairL1": "CardNorfairL1 if Keysanity else Super",
    "DoorNorfairL2": "CardNorfairL2 if Keysanity else Super",
    "DoorNorfairBoss": "CardNorfairBoss if Keysanity else Super",
    # parts of regions
    "Gauntlet": ("CardCrateriaL1 and Morph and (Fly or SpeedBooster) and "
                 "(Ibj or UsePB and TwoPowerBombs or ScrewAttack)",
                 "CardCrateriaL1 and (Morph and (Bombs or TwoPowerBombs) or ScrewAttack or "
                 "SpeedBooster and UsePB and Energy >= 2)"),
    "Ship": "CardWreckedShipBoss and Passages",
    "Aqueduct": ("CardMaridiaL1 and (Fly or SpeedBooster or Grapple) or CardMaridiaL2 and MaridiaPortal",
                 "CardMaridiaL1 and (Gravity or HiJump and (Ice or SpringJump) and Grapple) or "
                 "CardMaridiaL2 and MaridiaPortal"),
    "Botwoon": ("SpeedBooster or MaridiaPortal", "Ice or SpeedBooster and Gravity or MaridiaPortal"),
    "Draygon": ("(CardMaridiaL1 and CardMaridiaL2 and Botwoon or MaridiaPortal) and CardMaridiaBoss and Gravity and "
                "(SpeedBooster and HiJump or Fly)",
                "(CardMaridiaL1 and CardMaridiaL2 and Botwoon or MaridiaPortal) and CardMaridiaBoss and Gravity"),
    "Norfair": "(BombWalls or SpeedBooster) and Super and Morph or UpperPortal",
    "Croc": "DoorNorfairBoss",
    "Bubble": ("Fly or Morph and (SpeedBooster or Passages) or HiJump or Ice", "Super"),
    "BubbleGrapple": "Fly or Grapple and (SpeedBooster or Passages) or HiJump or Ice",
    "Exit": ("Morph and (CardNorfairL2 or Gravity and Wave and (Grapple or SpaceJump))",
             "Morph and (CardNorfairL2 or BlueGate and (SpeedBooster or Fly or Grapple or "
             "HiJump and (SpringJump or Ice))) or Energy >= 5"),
    "WorstRoom": "(Fly or HiJump or SpringJump or Ice and Charge) and (Passages or ScrewAttack and SpaceJump)",
    "PD": "Hammer and Bow or Keysanity",
    "PDLamp": "Hammer and Bow and Lamp or Keysanity",
    "LaserBridge": "BigKeyTR and KeyTR >= 3 and Lamp and (Cape or Byrna or Shield >= 3)",
    "GTSides": "Hammer and Hookshot or Somaria and Firerod",
    "Armos": "Sword or Hammer or Bow or Magic >= 2 and (Somaria or Byrna) or Magic >= 4 and (Firerod or Icerod)",
    "GTKeyRoom": "KeyGT >= 3 and GTSides and Armos",
    "GTAscend": "BigKeyGT and KeyGT >= 3 and Bow and Torches",
}

MEDALLION = "{} and Sword and MoonPearl"
# region: (its name there, the way in, {location: rule})
REGIONS = {
    "CastleTower": ("Castle Tower", "KillMany and (Cape or MasterSword)", {
        357: "True", 358: "Lamp and KeyCT >= 1"}),
    "EasternPalace": ("Eastern Palace", "True", {
        359: "True", 360: "True", 361: "True", 362: "BigKeyEP", 363: "Lamp", 364: "BigKeyEP and Bow and Lamp"}),
    "DesertPalace": ("Desert Palace", "Book or Mirror and LiftHeavy and Flute or MirePortal and Mirror", {
        365: "BigKeyDP", 366: "Boots", 367: "True", 368: "KeyDP", 369: "KeyDP",
        370: "(LiftLight or MirePortal and Mirror) and BigKeyDP and KeyDP and Torches and "
             "(Sword or Hammer or Bow or Firerod or Icerod or Byrna or Somaria)"}),
    "TowerOfHera": ("Tower of Hera", "(Mirror or Hookshot and Hammer) and Enter('LightMountainWest')", {
        371: "True", 372: "True", 373: "KeyTH and Torches", 374: "BigKeyTH", 375: "BigKeyTH",
        376: "BigKeyTH and (Sword or Hammer)"}),
    "PalaceOfDarkness": ("Palace of Darkness", "MoonPearl and Enter('DarkNorthEast')", {
        377: "True",
        378: "KeyPD >= (1 if Holds(378, 'KeyPD') else 6 if PDLamp else 5)",
        379: "KeyPD >= 1 or Bow and Hammer", 380: "KeyPD >= 1 or Bow and Hammer", 381: "Bow", 382: "Bow",
        383: "KeyPD >= (4 if PDLamp else 3)",
        384: "KeyPD >= ((4 if PDLamp else 3) if Holds(384, 'KeyPD') else 6 if PDLamp else 5)",
        385: "Lamp and KeyPD >= (4 if PD else 3)", 386: "Lamp and KeyPD >= (4 if PD else 3)",
        387: "Lamp and KeyPD >= (6 if PD else 5)", 388: "Lamp and KeyPD >= (6 if PD else 5)",
        389: "BigKeyPD and Lamp and KeyPD >= (6 if PD else 5)",
        390: "Lamp and Hammer and Bow and BigKeyPD and KeyPD >= 6"}),
    "SwampPalace": ("Swamp Palace", "MoonPearl and Mirror and Flippers and Enter('DarkSouth')", {
        391: "True", 392: "KeySP", 393: "BigKeySP and KeySP and Hammer", 394: "KeySP and Hammer",
        395: "KeySP and Hammer", 396: "KeySP and Hammer", 397: "KeySP and Hammer and Hookshot",
        398: "KeySP and Hammer and Hookshot", 399: "KeySP and Hammer and Hookshot",
        400: "KeySP and Hammer and Hookshot"}),
    "SkullWoods": ("Skull Woods", "MoonPearl and Enter('DarkNorthWest')", {
        401: "True", 402: "True", 403: "BigKeySW", 404: "True", 405: "True", 406: "True", 407: "Firerod",
        408: "Firerod and Sword and KeySW >= 3"}),
    "ThievesTown": ("Thieves' Town", "MoonPearl and Enter('DarkNorthWest')", {
        409: "True", 410: "True", 411: "True", 412: "True", 413: "BigKeyTT and KeyTT", 414: "BigKeyTT",
        415: "BigKeyTT and Hammer and (Holds(415, 'KeyTT') or KeyTT)",
        416: "BigKeyTT and KeyTT and (Sword or Hammer or Somaria or Byrna)"}),
    "IcePalace": ("Ice Palace", "MoonPearl and Flippers and LiftHeavy and (Firerod or Bombos and Sword)", {
        417: "True", 418: "Hookshot or KeyIP >= 1", 419: "Hammer and LiftLight and (Hookshot or KeyIP >= 1)",
        420: "Hammer and LiftLight and (Hookshot or KeyIP >= 1)", 421: "True", 422: "True", 423: "BigKeyIP",
        424: "BigKeyIP and Hammer and LiftLight and KeyIP >= (1 if Somaria else 2)"}),
    "MiseryMire": ("Misery Mire", "MedallionMM and Sword and MoonPearl and (Boots or Hookshot) and Enter('Mire')", {
        425: "BigKeyMM or KeyMM >= 1", 426: "BigKeyMM or KeyMM >= 1", 427: "True", 428: "True",
        429: "Torches and KeyMM >= (2 if Holds(430, 'BigKeyMM') else 3)",
        430: "Torches and KeyMM >= (2 if Holds(429, 'BigKeyMM') else 3)",
        431: "BigKeyMM", 432: "BigKeyMM and Lamp and Somaria"}),
    "TurtleRock": ("Turtle Rock", "MedallionTR and Sword and MoonPearl and LiftHeavy and Hammer and Somaria and "
                   "Enter('LightMountainEast')", {
        433: "True", 434: "Firerod", 435: "Firerod", 436: "KeyTR >= 1",
        437: "KeyTR >= (2 if not Keysanity or Holds(437, 'BigKeyTR') else 3 if Holds(437, 'KeyTR') else 4)",
        438: "BigKeyTR and KeyTR >= 2", 439: "BigKeyTR and KeyTR >= 2", 440: "LaserBridge", 441: "LaserBridge",
        442: "LaserBridge", 443: "LaserBridge", 444: "BigKeyTR and KeyTR >= 4 and Lamp and Firerod and Icerod"}),
    "GanonsTower": ("Ganon's Tower", "MoonPearl and Enter('DarkMountainEast') and Crystals >= TowerCrystals and "
                    "Tokens >= TourianTokens * TowerCrystals // 7", {
        445: "Boots", 450: "Hammer and (Hookshot or Boots) and "
                           "KeyGT >= (3 if Holds(450, 'BigKeyGT') or Holds(450, 'KeyGT') else 4)",
        451: "Hammer and Hookshot and KeyGT >= (2 if Any((486, 487, 488, 489), 'BigKeyGT') or "
             "Holds(451, 'KeyGT') else 3)",
        490: "True", 491: "True", 492: "Somaria", 463: "KeyGT >= 3 and GTSides",
        464: "BigKeyGT and KeyGT >= 3 and GTSides", 465: "GTKeyRoom", 466: "GTKeyRoom", 467: "GTKeyRoom",
        468: "GTAscend", 469: "GTAscend", 470: "GTAscend",
        471: "BigKeyGT and KeyGT >= 4 and Bow and Torches and (Sword or Hammer) and Hookshot",
        **{i: "Hammer and Hookshot" for i in range(446, 450)},
        **{i: "Hammer and Hookshot and KeyGT >= (3 if Any(%r, 'BigKeyGT') else 4)" %
           (tuple(n for n in range(486, 490) if n != i),) for i in range(486, 490)},
        **{i: "Somaria and Firerod and KeyGT >= (3 if Any(%r, 'BigKeyGT') else 4)" %
           (tuple(n for n in range(459, 463) if n != i),) for i in range(459, 463)}}),
    "LightMountainWest": ("Light World Death Mountain West", "Flute or LiftLight and Lamp or MountainPortal", {
        256: "Book and MasterSword and (Mirror or Hammer and Hookshot)", 257: "Mirror", 258: "True", 259: "Lamp"}),
    "LightMountainEast": ("Light World Death Mountain East",
                          "Enter('LightMountainWest') and (Hammer and Mirror or Hookshot)", {
        260: "Mirror and MoonPearl and LiftHeavy", 261: "True", 262: "True", 263: "True", 264: "True", 265: "True",
        266: "True", 267: "True", 268: "True", 269: "Mirror and KeyTR >= 2 and Enter('TurtleRock')"}),
    "LightNorthWest": ("Light World North West", "True", {
        270: "Pendants >= 3", 271: "True", 272: "True", 273: "Prize('Agahnim') and Boots", 274: "Boots",
        275: "Mirror and MoonPearl and Enter('DarkNorthWest')",
        276: "Boots and (LiftHeavy or Mirror and MoonPearl and Enter('DarkNorthWest'))",
        277: "True", 278: "True", 279: "True", 280: "True", 281: "True", 282: "True", 283: "True", 284: "True",
        285: "True", 286: "True", 287: "True", 506: "True", 289: "Bottle", 290: "True",
        291: "Powder and (Hammer or MoonPearl and Mirror and LiftHeavy)"}),
    "LightNorthEast": ("Light World North East", "True", {
        292: "LiftLight or Flippers", 293: "Flippers", 510: "Flippers", 295: "Flippers", 296: "Mushroom",
        297: "True", 298: "True", 299: "True", 300: "Prize('PendantGreen')"}),
    "LightSouth": ("Light World South", "True", {
        301: "True", 496: "Boots", 497: "Shovel", 498: "Mirror and Enter('DarkSouth')", 499: "True", 500: "True",
        307: "True", 308: "True", 309: "True", 310: "True", 507: "True", 508: "Enter('DesertPalace')",
        509: "Mirror and (Flute and LiftHeavy or MirePortal) and LiftLight",
        314: "Book and MasterSword and Mirror and Enter('DarkSouth')", 315: "True", 316: "True",
        317: "Flippers and MoonPearl and Mirror and (Enter('DarkSouth') or Enter('DarkNorthEast'))",
        318: "Flippers", 319: "True"}),
    "HyruleCastle": ("Hyrule Castle", "True", {
        347: "True", 348: "LiftLight or Lamp and KeyHC", 349: "LiftLight or Lamp and KeyHC",
        350: "LiftLight or Lamp and KeyHC", 351: "Lamp", 352: "True", 353: "KeyHC", 354: "KeyHC", 355: "True",
        356: "True"}),
    "DarkMountainWest": ("Dark World Death Mountain West", "True", {
        320: "MoonPearl and Hammer and LiftLight and (Magic >= 2 and Cape or Byrna) and Enter('LightMountainWest')"}),
    "DarkMountainEast": ("Dark World Death Mountain East", "LiftHeavy and Enter('LightMountainEast')", {
        321: "MoonPearl and Hookshot", 322: "MoonPearl and Hookshot", 323: "MoonPearl and Hookshot",
        324: "MoonPearl and (Hookshot or Boots)", 325: "MoonPearl", 326: "MoonPearl"}),
    "DarkNorthWest": ("Dark World North West",
                      "MoonPearl and ((Prize('Agahnim') or DarkWorldPortal and Flippers) and Hookshot and "
                      "(Flippers or LiftLight or Hammer) or Hammer and LiftLight or LiftHeavy)", {
        327: "LiftLight and Cape", 328: "True", 329: "True", 330: "True", 331: "LiftHeavy and Hammer",
        332: "LiftHeavy", 333: "LiftHeavy"}),
    "DarkNorthEast": ("Dark World North East",
                      "Prize('Agahnim') or MoonPearl and (Hammer and LiftLight or LiftHeavy and Flippers or "
                      "DarkWorldPortal and Flippers)", {
        334: "MoonPearl and LiftLight", 335: "True",
        336: "RedCrystals >= 2 and MoonPearl and Enter('DarkSouth') and (Hammer or Mirror and Prize('Agahnim'))",
        337: "RedCrystals >= 2 and MoonPearl and Enter('DarkSouth') and (Hammer or Mirror and Prize('Agahnim'))"}),
    "DarkSouth": ("Dark World South",
                  "MoonPearl and ((Prize('Agahnim') or DarkWorldPortal and Flippers) and "
                  "(Hammer or Hookshot and (Flippers or LiftLight)) or Hammer and LiftLight or LiftHeavy)", {
        338: "True", 339: "True", 340: "True", 341: "True", 342: "True", 343: "True", 344: "True"}),
    "Mire": ("Dark World Mire", "Flute and LiftHeavy or MirePortal", {345: "MoonPearl", 346: "MoonPearl"}),

    "CrateriaWest": ("Crateria West", "BombWalls or SpeedBooster", {
        8: "True", 5: ("Gauntlet and Energy >= 1", "Gauntlet"),
        9: ("Gauntlet and Passages and Energy >= 2", "Gauntlet and Passages"),
        10: ("Gauntlet and Passages and Energy >= 2", "Gauntlet and Passages")}),
    "CrateriaCentral": ("Crateria Central", "True", {
        0: "DoorCrateriaL1 and (SpeedBooster or Fly)", 12: "Passages", 6: "BombWalls",
        11: "UsePB and Energy >= 2 and SpeedBooster",
        7: ("DoorCrateriaBoss and Passages", "DoorCrateriaBoss and Morph")}),
    "CrateriaEast": ("Crateria East", (
        "DoorCrateriaL2 and Super or DoorCrateriaL2 and UpperPortal and (Ice or HiJump or SpaceJump) or "
        "MaridiaPortal and Gravity and Super and (CardMaridiaL2 and BombWalls or Get(154)) or "
        "UsePB and Super and Gravity",
        "DoorCrateriaL2 and Super or DoorCrateriaL2 and UpperPortal and (Ice or HiJump or Fly or SpringJump) or "
        "MaridiaPortal and (CardMaridiaL2 and Super and (HiJump and Passages or Gravity and BombWalls) or "
        "Gravity and Get(154)) or "
        "UsePB and Super and (Gravity or HiJump and (Ice or SpringJump) and Grapple and CardMaridiaL1)"), {
        1: ("Morph and (SpeedBooster or Grapple or SpaceJump or Gravity and (Ibj or HiJump) or Enter('WreckedShip'))",
            "Morph"),
        2: "Enter('WreckedShip') and CardWreckedShipBoss and Passages",
        3: "Enter('WreckedShip') and CardWreckedShipBoss and Passages", 4: "True"}),
    "BlueBrinstar": ("Brinstar Blue", "True", {
        26: "True", 27: "UsePB", 28: "CardBrinstarL1 and Morph",
        29: ("CardBrinstarL1 and (Fly or HiJump or SpeedBooster or Ice)", "CardBrinstarL1"), 34: "Morph",
        36: "CardBrinstarL1 and UsePB", 37: "CardBrinstarL1 and UsePB"}),
    "GreenBrinstar": ("Brinstar Green", "BombWalls or SpeedBooster", {
        13: "CardBrinstarL2 and UsePB", 15: "Passages and RedDoors",
        16: ("RedDoors and SpeedBooster", "RedDoors and (Morph or SpeedBooster)"),
        17: ("RedDoors and SpeedBooster", "RedDoors and (Morph or SpeedBooster)"),
        18: ("SpeedBooster and Passages and RedDoors", "(Passages or Morph and ScrewAttack) and RedDoors"),
        19: ("SpeedBooster and RedDoors and Morph", "RedDoors and Morph"),
        30: "CardBrinstarL2 and UsePB", 31: "CardBrinstarL2 and UsePB and Super"}),
    "PinkBrinstar": ("Brinstar Pink", (
        "RedDoors and (BombWalls or SpeedBooster) or UsePB or "
        "UpperPortal and Morph and Wave and (Ice or HiJump or SpaceJump)",
        "RedDoors and (BombWalls or SpeedBooster) or UsePB or "
        "UpperPortal and Morph and BlueGate and (Ice or HiJump or SpringJump or Fly)"), {
        14: ("CardBrinstarBoss and Passages and Super", "(CardBrinstarBoss or CardBrinstarL2) and Passages and Super"),
        21: "True", 22: "True", 23: "Passages", 24: ("UsePB and Super and Energy >= 1", "UsePB and Super"),
        25: "Morph and (PowerBomb or Super or UpperPortal)",
        33: "UsePB and RedDoors and SpeedBooster and (Energy >= 1 or Gravity)",
        35: ("CardBrinstarL2 and UsePB and Wave and Energy >= 1", "CardBrinstarL2 and UsePB and (Wave or Super)")}),
    "RedBrinstar": ("Brinstar Red", (
        "(BombWalls or SpeedBooster) and Super and Morph or UpperPortal and (Ice or HiJump or SpaceJump)",
        "(BombWalls or SpeedBooster) and Super and Morph or UpperPortal and (Ice or SpringJump or HiJump or Fly)"), {
        38: ("UsePB and RedDoors and (Grapple or SpaceJump)",
             "UsePB and RedDoors and (Grapple or SpaceJump or (Ibj or HiJump and SpeedBooster or SpringJump) and "
             "(Varia and Energy >= 3 or Energy >= 5))"),
        39: "UsePB and Super", 40: ("(UsePB or Ice) and Super", "Super"), 41: "UsePB and Super",
        42: "Passages and Super"}),
    "Kraid": ("Brinstar Kraid", "(BombWalls or SpeedBooster or UpperPortal) and Super and Passages", {
        43: "CardBrinstarBoss", 48: "CardBrinstarBoss", 44: "UsePB"}),
    "WreckedShip": ("Wrecked Ship", (
        "Super and (DoorCrateriaL2 and (SpeedBooster or Grapple or SpaceJump or Gravity and (Ibj or HiJump)) or "
        "UsePB and Gravity or MaridiaPortal and Gravity and (BombWalls and CardMaridiaL2 or Get(154)))",
        "Super and (DoorCrateriaL2 or "
        "UsePB and (Gravity or HiJump and (Ice or SpringJump) and Grapple and CardMaridiaL1) or "
        "MaridiaPortal and (HiJump and Passages and CardMaridiaL2 or "
        "Gravity and (BombWalls and CardMaridiaL2 or Get(154))))"), {
        128: "Passages",
        129: ("Ship and CardWreckedShipL1 and UsePB and SpeedBooster and "
              "(Grapple or SpaceJump or Varia and Energy >= 2 or Energy >= 3)",
              "Ship and CardWreckedShipL1 and UsePB and SpeedBooster and (Varia or Energy >= 2)"),
        130: ("Ship and CardWreckedShipL1 and (Grapple or SpaceJump or Varia and Energy >= 2 or Energy >= 3)",
              "Ship and CardWreckedShipL1 and (Varia or Energy >= 1)"),
        131: "Ship",
        132: ("Ship and (HiJump or SpaceJump or SpeedBooster or Gravity)",
              "Ship and (Passages or SpringJump or HiJump or SpaceJump or SpeedBooster or Gravity)"),
        133: "Ship", 134: "Ship",
        135: ("Ship and CardWreckedShipL1 and (Grapple or SpaceJump or Varia and Energy >= 2 or Energy >= 3)",
              "Ship and CardWreckedShipL1 and (Varia or Energy >= 1)")}),
    "MaridiaOuter": ("Maridia Outer", (
        "Gravity and (Enter('NorfairUpperWest') and UsePB or "
        "MaridiaPortal and CardMaridiaL1 and CardMaridiaL2 and (Passages or ScrewAttack))",
        "Enter('NorfairUpperWest') and UsePB and (Gravity or HiJump and (SpringJump or Ice)) or "
        "MaridiaPortal and CardMaridiaL1 and CardMaridiaL2 and (Passages or Gravity and ScrewAttack or "
        "Super and (Gravity or HiJump and (SpringJump or Ice)))"), {
        136: ("SpeedBooster", "Gravity and SpeedBooster"), 137: "True",
        138: ("RedDoors and (Fly or SpeedBooster or Grapple)",
              "RedDoors and (Fly or SpeedBooster or Grapple or SpringJump and (Gravity or HiJump))"),
        139: "RedDoors"}),
    "MaridiaInner": ("Maridia Inner", (
        "Gravity and (Enter('NorfairUpperWest') and Super and UsePB and (Fly or SpeedBooster or Grapple) or "
        "MaridiaPortal)",
        "Super and Enter('NorfairUpperWest') and UsePB and "
        "(Gravity or HiJump and (Ice or SpringJump) and Grapple) or MaridiaPortal"), {
        143: ("Draygon and (ScrewAttack or Plasma) and (HiJump or Fly)",
              "Draygon and (Charge and Energy >= 3 or ScrewAttack or Plasma or SpeedBooster) and "
              "(HiJump or SpringJump or Fly or SpeedBooster)"),
        144: ("Aqueduct and Super and Passages",
              "Aqueduct and Super and (Gravity or HiJump and (SpaceJump or SpringJump))"),
        145: ("Aqueduct and Super and Passages",
              "Aqueduct and Super and (Gravity or HiJump and (SpaceJump or SpringJump))"),
        146: ("Aqueduct and Super", "Aqueduct and Super and (HiJump or Gravity)"),
        147: ("Aqueduct and Super", "Aqueduct and Super and (Gravity or HiJump and SpringJump)"),
        148: ("Aqueduct and SpeedBooster", "Aqueduct and Gravity"),
        149: ("Aqueduct and SpeedBooster", "Aqueduct and Gravity"),
        150: ("Super and Grapple and UsePB and (SpaceJump or HiJump)",
              "Super and Grapple and UsePB and (Gravity and (Fly or HiJump) or "
              "Ice and HiJump and SpringJump and SpaceJump)"),
        151: ("CardMaridiaL1 and CardMaridiaL2 and Botwoon or MaridiaPortal",
              "(CardMaridiaL1 and CardMaridiaL2 and Botwoon or MaridiaPortal) and Gravity"),
        152: "CardMaridiaL1 and CardMaridiaL2 and Botwoon or MaridiaPortal and CardMaridiaL2",
        154: "Draygon", **{i: "CardMaridiaL1 and Passages and Aqueduct and (Gravity or Ice or HiJump and SpringBall)"
                            for i in (140, 141, 142)}}),
    "NorfairUpperWest": ("Norfair Upper West", "Norfair", {
        49: ("Varia and (RedDoors and (Fly or HiJump or SpeedBooster) or "
             "Enter('NorfairUpperEast') and CardNorfairL2) and Morph",
             "HellRun and (RedDoors and (Fly or HiJump or SpeedBooster or SpringJump or Varia and Ice) or "
             "Enter('NorfairUpperEast') and CardNorfairL2) and Morph"),
        50: ("DoorNorfairL1 and Passages and Varia and SpeedBooster",
             "DoorNorfairL1 and Morph and (Varia or Energy >= 3)"),
        51: ("DoorNorfairL1 and UsePB and Varia and SpeedBooster",
             "DoorNorfairL1 and UsePB and (Varia or Energy >= 3) or "
             "BlueGate and Varia and SpeedBooster and DoorNorfairBoss and CardNorfairL1"),
        53: "RedDoors and Passages", 55: "RedDoors and Morph", 56: "RedDoors"}),
    "NorfairUpperEast": ("Norfair Upper East", (
        "Norfair and Varia and Super and (RedDoors and DoorNorfairL2 and (Fly or HiJump or SpeedBooster) or "
        "SpeedBooster and (CardNorfairL2 or Wave) and UsePB)",
        "Norfair and HellRun and (RedDoors and DoorNorfairL2 and "
        "(Fly or HiJump or SpeedBooster or SpringJump or Varia and Ice) or "
        "SpeedBooster and (CardNorfairL2 or BlueGate) and UsePB)"), {
        61: ("CardNorfairL2 and Morph and BubbleGrapple", "CardNorfairL2 and Morph and Super"),
        62: ("CardNorfairL2 and Morph and BubbleGrapple", "CardNorfairL2 and Morph and Super"),
        63: ("CardNorfairL2 and (Fly or Grapple and Morph and (SpeedBooster or Passages) or HiJump or Ice)",
             "CardNorfairL2 and Super"),
        64: "CardNorfairL2", 65: "CardNorfairL2 and Bubble", 66: "CardNorfairL2 and Bubble",
        67: ("CardNorfairL2 and Bubble or SpeedBooster and Wave and Morph and Super", "CardNorfairL2 or Varia"),
        68: ("Morph and (CardNorfairL2 and Bubble or SpeedBooster and Wave and Super)",
             "RedDoors and (CardNorfairL2 or Varia) and (Morph or Grapple or HiJump and Varia or SpaceJump)")}),
    "Crocomire": ("Norfair Upper Crocomire", (
        "Norfair and Varia and (DoorNorfairL1 and UsePB and SpeedBooster or SpeedBooster and Wave or "
        "RedDoors and DoorNorfairL2 and (Fly or HiJump or SpeedBooster) and (Passages or Gravity and Morph) and Wave) "
        "or Varia and LowerPortal and ScrewAttack and SpaceJump and Super and Gravity and Wave and "
        "(CardNorfairL2 or Morph)",
        "Norfair and (DoorNorfairL1 and UsePB and SpeedBooster and (Energy >= 3 or Varia) or "
        "SpeedBooster and (Energy >= 2 or Varia) and BlueGate or "
        "HellRun and RedDoors and DoorNorfairL2 and (Fly or HiJump or SpeedBooster or SpringJump or Varia and Ice) and "
        "(Passages or Varia and Morph) and BlueGate) or "
        "Varia and LowerPortal and ScrewAttack and SpaceJump and Super and Energy >= 2 and "
        "(CardNorfairL2 or Morph)"), {
        52: ("Croc and (Energy >= 1 or SpaceJump or Grapple)", "Croc"),
        54: ("Fly or Grapple or HiJump and SpeedBooster",
             "(Fly or Grapple or HiJump and (SpeedBooster or SpringJump or Varia and Ice)) and HellRun"),
        57: ("Croc and (Fly or HiJump or Grapple)", "Croc"), 58: "Croc and Morph",
        59: ("Croc and Morph and (Fly or SpeedBooster and UsePB)",
             "Croc and (SpeedBooster or Morph and (Fly or Grapple))"),
        60: ("Croc and Morph and (Fly or SpeedBooster and UsePB)",
             "Croc and (SpaceJump or Morph or Grapple or HiJump and SpeedBooster)")}),
    "NorfairLowerWest": ("Norfair Lower West", (
        "Varia and (Enter('NorfairUpperEast') and UsePB and SpaceJump and Gravity and "
        "(CardNorfairL2 or SpeedBooster and Wave) or LowerPortal and BombWalls)",
        "Enter('NorfairUpperEast') and UsePB and Varia and (HiJump or Gravity) and "
        "(CardNorfairL2 or SpeedBooster and BlueGate) or LowerPortal and BombWalls"), {
        70: ("UsePB and SpaceJump and Super",
             "UsePB and SpaceJump and Varia and (HiJump or Gravity or "
             "LowerPortal and (Fly or SpringJump or SpeedBooster) and Super)"),
        71: ("BombWalls and (Super or Charge) and (LowerPortal or UsePB and SpaceJump)",
             "BombWalls and Varia and (Super or Charge)"),
        79: ("BombWalls and (LowerPortal or UsePB and SpaceJump)", "BombWalls and (LowerPortal or Varia)"),
        73: ("Morph and Super and (Fly and UsePB and ((CardLowerNorfairL1 or Gravity) and CardNorfairL2 or "
             "Gravity and Wave and (Grapple or SpaceJump)) or UsePB and SpaceJump and (Super or Charge))",
             "Varia and Morph and Super and WorstRoom and (CardNorfairL2 or SpeedBooster or Fly or Grapple or "
             "HiJump and (SpringJump or Ice) or UsePB)")}),
    "NorfairLowerEast": ("Norfair Lower East", (
        "Varia and CardLowerNorfairL1 and (Enter('NorfairUpperEast') and UsePB and SpaceJump and Gravity or "
        "LowerPortal and BombWalls and Super and UsePB and Fly)",
        "Varia and CardLowerNorfairL1 and (Enter('NorfairUpperEast') and UsePB and (HiJump or Gravity) or "
        "LowerPortal and BombWalls and Super and (Fly or SpringJump or SpeedBooster)) and WorstRoom"), {
        74: "Exit", 75: ("Exit", "Exit and Passages"), 76: "Exit and UsePB",
        77: ("Exit", "Exit and Morph and BombWalls"),
        78: "Exit and CardLowerNorfairBoss and UsePB and Super", 80: "Exit"}),
}
# where the prizes are, in the order the seed lists them: region -> what beating its boss takes
BOSSES = {"EasternPalace": "Get(364)", "DesertPalace": "Get(370)", "TowerOfHera": "Get(376)",
          "PalaceOfDarkness": "Get(390)", "SwampPalace": "Get(400)", "SkullWoods": "Get(408)",
          "ThievesTown": "Get(416)", "IcePalace": "Get(424)", "MiseryMire": "Get(432)", "TurtleRock": "Get(444)",
          "Kraid": "Get(48)", "WreckedShip": "Enter('WreckedShip') and Ship", "MaridiaInner": "Get(154)",
          "NorfairLowerEast": "Get(78)"}
AGAHNIM = "Enter('CastleTower') and Lamp and KeyCT >= 2 and Sword"
HOME = {i: r for r, (_, _, rules) in REGIONS.items() for i in rules}

KEYS = {"CastleTower": "CT", "EasternPalace": "EP", "DesertPalace": "DP", "TowerOfHera": "TH", "SwampPalace": "SP",
        "PalaceOfDarkness": "PD", "SkullWoods": "SW", "ThievesTown": "TT", "IcePalace": "IP", "MiseryMire": "MM",
        "TurtleRock": "TR", "GanonsTower": "GT", "HyruleCastle": "HC"}
CARDS = [game.ITEM_KEYS[i] for i in range(0xD0, 0xE0)]
# what the rules may ask for: its name there -> in game.read_items()
HAVE = {"Bow": "bow", "Hookshot": "hookshot", "Mushroom": "mushroom", "Powder": "powder", "Firerod": "firerod",
        "Icerod": "icerod", "Bombos": "bombos", "Ether": "ether", "Quake": "quake", "Lamp": "lamp", "Hammer": "hammer",
        "Shovel": "shovel", "Flute": "flute", "Book": "book", "Bottle": "bottle", "Somaria": "somaria",
        "Byrna": "byrna", "Cape": "cape", "Mirror": "mirror", "Boots": "boots", "Flippers": "flippers",
        "MoonPearl": "pearl", "HalfMagic": "magic", "Grapple": "grapple", "Charge": "charge", "Ice": "ice",
        "Wave": "wave", "Plasma": "plasma", "Varia": "varia", "Gravity": "gravity", "Morph": "morph", "Bombs": "bombs",
        "SpringBall": "spring", "ScrewAttack": "screw", "HiJump": "hijump", "SpaceJump": "space",
        "SpeedBooster": "speed", "Missile": "missile", "Super": "super", "PowerBomb": "pb", "Sword": "sword",
        "Glove": "glove", "Shield": "shield"}
NAMES = set(HAVE) | set(CARDS) | {"Key" + k for k in KEYS.values()} | {"BigKey" + k for k in KEYS.values()} | {
    "MasterSword", "Mitt", "TwoPowerBombs", "Energy"}
MEDALLIONS = ("Bombos", "Ether", "Quake")


def _code(rule):
    return [compile(r, r, "eval") for r in (rule if isinstance(rule, tuple) else (rule, rule))]


_WORDS = {k: _code(r) for k, r in WORDS.items()}
_ENTER = {k: _code(r[1]) for k, r in REGIONS.items()}
_GET = {i: _code(r) for _, _, rules in REGIONS.values() for i, r in rules.items()}
_BEAT = {k: _code(r) for k, r in BOSSES.items()}
_BEAT["CastleTower"] = _code(AGAHNIM)


# ---- the seed --------------------------------------------------------------

class Seed:
    """What of a seed the rules ask for"""
    def __init__(self):
        self.hard = self.keysanity = False
        self.medallions = "Ether", "Quake"  # Misery Mire's and Turtle Rock's
        self.tower, self.tourian = 7, 4     # crystals for Ganon's Tower, bosses for Tourian
        self.prizes = {}                    # region -> "PendantGreen", "Pendant", "CrystalRed", "Crystal", "Token"
        self.marks = {}                     # region -> (0 a pendant, 0x40 a crystal, 0x80 a token; its bit)
        self.keys = {}                      # location -> the key of this world's that lies there
        self.own = {}                       # location -> what lies there for this player: an item's number


# what lies in Super Metroid's places in a one-player seed: the game's own objects, from $EED7 on, each of them bare,
# in an orb and hidden
_NUMBERS = {name: n for n, name in game.ITEM_KEYS.items()}
_OBJECTS = [_NUMBERS[k] for k in (
    "ETank Missile Super PowerBomb Bombs Charge Ice HiJump SpeedBooster Wave Spazer SpringBall Varia Gravity XRay "
    "Plasma Grapple SpaceJump ScrewAttack Morph ReserveTank").split()]


def _at(addr):
    """a place in the game's memory -> in the built ROM"""
    if addr & 0xFF8000 == 0x308000:
        return 0x400000 | addr & 0x7FFF
    return (0x400000 if addr < 0x800000 else 0) | addr & 0x3FFFFF


# the prizes' first and fourth bytes, in the order of BOSSES
_PRIZES = ((0x2A09D, 0x308052), (0x2A09E, 0x308053), (0x2A0A5, 0x30805A), (0x2A0A1, 0x308056), (0x2A0A0, 0x308055),
           (0x2A0A3, 0x308058), (0x2A0A6, 0x30805B), (0x2A0A4, 0x308059), (0x2A0A2, 0x308057), (0x2A0A7, 0x30805C),
           (0xF26002, 0xF26000), (0xF2600A, 0xF26008), (0xF26012, 0xF26010), (0xF2601A, 0xF26018))


def read_seed(f):
    """out of a built ROM"""
    def byte(addr, n=1):
        f.seek(_at(addr))
        return int.from_bytes(f.read(n), "little")
    s = Seed()
    flags = byte(0x80FF52, 2)
    s.hard, s.keysanity, many = bool(flags >> 8 & 3), bool(flags >> 13 & 1), flags >> 12 & 1
    s.medallions = tuple(MEDALLIONS[min(byte(a), 2)] for a in (0x308022, 0x308023))
    s.tower, s.tourian = byte(0x30805E), byte(0xF47200, 2)
    for region, (a, b) in zip(BOSSES, _PRIZES):
        bit, kind = byte(a), byte(b)
        s.marks[region] = kind, bit
        s.prizes[region] = "Token" if kind == 0x80 else ("CrystalRed" if bit in (1, 4) else "Crystal") \
            if kind == 0x40 else "PendantGreen" if bit == 4 else "Pendant"
    me = byte(0x80FF50, 2)
    f.seek(0x386000)
    table = f.read(512 * 8)
    for i, home in HOME.items():
        if many:
            _, item, owner = struct.unpack_from("<HHH", table, i * 8)
            if owner != me:
                continue
        elif i >= 256:
            item = byte(game.LOCATIONS[i][3])
        else:
            what = byte(game.LOCATIONS[i][3], 2)
            item = byte(game.LOCATIONS[i][3] + 5) if what >= 0xEFE0 else \
                _OBJECTS[(what - 0xEED7) // 4 % 21] if what >= 0xEED7 else 0
        name = game.ITEM_KEYS.get(item, "")
        if name in ("Key", "BigKey"):           # (one of the dungeon it lies in)
            name += KEYS.get(home, "")
        if name.startswith(("Key", "BigKey")):
            s.keys[i] = name
        if item in game.ITEMS and item:
            s.own[i] = _NUMBERS.get(name, item)
    return s


# ---- the answer ------------------------------------------------------------

class State(dict):
    """The rules' names, worked out as they are asked for. won: what counts as won, or None for all there is to win
    with what the player has"""
    key = 0                         # which of a player's it is

    def __init__(self, seed, items, won=None):
        super().__init__(items)
        self.seed, self.won, self.known = seed, won, {}
        self.n = int(seed.hard)
        self.update(Keysanity=seed.keysanity, TowerCrystals=seed.tower, TourianTokens=seed.tourian, Enter=self.enter,
                    Get=self.get_, Prize=self.prize, Any=lambda ids, key: any(seed.keys.get(i) == key for i in ids),
                    Holds=lambda i, key: seed.keys.get(i) == key)
        if not seed.keysanity:
            self.update(dict.fromkeys(CARDS, 1))

    def __missing__(self, name):
        if name in _WORDS:
            v = self.ask(_WORDS[name])
        elif name in NAMES:
            v = 0
        elif name in ("MedallionMM", "MedallionTR"):
            v = self[self.seed.medallions[name[-1] == "R"]]
        elif name in ("Pendants", "Crystals", "RedCrystals", "Tokens"):
            start = {"Pendants": "Pendant", "Crystals": "Crystal", "RedCrystals": "CrystalRed", "Tokens": "Token"}
            could = sum(1 for r, p in self.seed.prizes.items() if p.startswith(start[name]) and self.beat(r))
            v = could if self.won is None else self.won[name]
        else:
            raise KeyError(name)
        self[name] = v
        return v

    def ask(self, code):
        return eval(code[self.n], _NOTHING, self)

    def once(self, key, code):
        if key not in self.known:
            self.known[key] = bool(self.ask(code))
        return self.known[key]

    def enter(self, region):
        return self.once(region, _ENTER[region])

    def beat(self, region):
        return self.once((region, "beat"), _BEAT[region])

    def get_(self, i):
        return self.enter(HOME[i]) and self.once(i, _GET[i])

    def prize(self, name):
        if self.won is not None:
            return self.won[name]
        if name == "Agahnim":
            return self.beat("CastleTower")
        return any(self.beat(r) for r, p in self.seed.prizes.items() if p == name)

    def all(self):
        return {i for i in HOME if self.get_(i)}


_NOTHING = {"__builtins__": {}}


def inventory(seed, items, received=()):
    """what the player has, by the rules' names. items: game.read_items()'s answer; received: the items others sent"""
    have = items["have"]
    out = {name: have.get(key, 0) for name, key in HAVE.items()}
    out.update(MasterSword=out["Sword"] >= 2, Mitt=out["Glove"] >= 2, TwoPowerBombs=out["PowerBomb"] >= 10,
               Energy=have.get("etank", 0) + have.get("reserve", 0))
    out.update({"BigKey" + d: 1 for d in have.get("bigkeys", ())})
    # the game only has the keys not used yet: these are all there were
    for key in [seed.keys[i] for i in items["done"] if i in seed.keys] + [game.ITEM_KEYS.get(i, "") for i in received]:
        if key.startswith(("Key", "BigKey")):
            out[key] = out.get(key, 0) + 1
    if seed.keysanity:
        out.update({c: have.get("cards", 0) >> n & 1 for n, c in enumerate(CARDS)})
    return out


_SEWERS, _CELLS = {348, 349, 350}, {353, 354}


def quarter(room, x, y):
    """(the room, the bit read_items()'s been has for that part of it). x, y: in the room's tiles"""
    return room, 8 >> int(x >= 32) + 2 * int(y >= 32)


# where each treasure indoors lies: (room, the quarter's bit in read_items()'s been)
_LIES = {i: quarter(r, x % 64, y % 64)
         for p in PLACES["places"].values() for f in p for x, y, _, ids in f["i"] for i in ids
         for gx, gy, r in f["r"] if (gx, gy) == (x // 64, y // 64)}


def _open(seed, inv, won, items):
    """what they can walk to although the rules ask for more small keys: those reckon with every key spent on the
    wrong door, and leave out the ones that enemies drop"""
    been = items.get("been", b"")
    near = {i for i, (r, bit) in _LIES.items() if r < len(been) and been[r] & bit}
    if not items["done"] & _SEWERS:         # the guards on the way to Zelda's cell drop the keys to it
        near |= _CELLS
    near -= items["done"]
    if not near:
        return near
    state = State(seed, dict(inv, **{"Key" + d: 9 for d in KEYS.values()}), won)
    return {i for i in near if i in HOME and state.get_(i)}


def _won(have):
    """the bosses beaten, by the rules' names"""
    pendants, crystals = have.get("pendant_bits", 0), have.get("crystal_bits", 0)
    return {"Agahnim": have.get("agahnim", 0), "PendantGreen": pendants & 4, "Pendants": bin(pendants).count("1"),
            "Crystals": bin(crystals).count("1"), "RedCrystals": bin(crystals & 5).count("1"),
            "Tokens": sum(1 for b in ("kraid", "phantoon", "draygon", "ridley") if have.get(b))}


# the ways into the Dark World, as hands.WARPS has them: on Death Mountain, by Turtle Rock, on the mountain's east, north of
# Kakariko, south of the Eastern Palace, in the desert, south of Link's house, in Lake Hylia, and at the castle's gate
_WARPS = [_code(r) for r in (
    "Enter('LightMountainWest')", "Enter('LightMountainEast') and LiftHeavy and Hammer", "Enter('LightMountainEast') and LiftHeavy",
    "LiftHeavy or LiftLight and Hammer", "LiftLight and Hammer", "LiftHeavy and (Flute or MirePortal and Mirror)",
    "LiftLight and Hammer", "LiftHeavy and Flippers", "Prize('Agahnim')")]


def warps(state, n):
    """whether that player gets to the n-th of the ways into the Dark World, and it is open. Without the Moon Pearl too"""
    return state.once(("warp", n), _WARPS[n])


def now(seed, items, received=()):
    """-> the State of a player as they are"""
    return State(seed, inventory(seed, items, received), _won(items["have"]))


def reach(seed, items, received=()):
    """-> (the treasures they can get now, those they can once they beat a boss they are ready for)"""
    inv, won = inventory(seed, items, received), _won(items["have"])
    can = State(seed, inv, won).all() | _open(seed, inv, won, items)
    # with every boss they are ready for beaten, and those there are
    ready = State(seed, inv)
    could = {k: ready.prize(k) if k in ("Agahnim", "PendantGreen") else ready[k] for k in won}
    soon = State(seed, inv, {k: max(int(v), int(could[k])) for k, v in won.items()}).all()
    return can - items["done"], soon - can - items["done"]
