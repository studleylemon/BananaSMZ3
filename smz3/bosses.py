"""The bosses of both games while they are busy: they come, change or go down, and there is nothing to do but wait.

Each of Super Metroid's keeps what it does in a word of its own, the place in the game's program that runs it or, for the two Torizos and
Spore Spawn, the picture it is at. Found by watching each of them in the running game, from the door to its end.
Zelda's are found among the sixteen things that move in a room, by the same kind of watching."""
import struct

ENEMY = 0x7E0F78, 0x3C              # the first enemy of the room; all bosses are that one
BEATEN = 0x7ED828, 6                # a byte for each area
STEP, PICTURE = 0x30, 0x1A          # where in ENEMY the word is: $0FA8, $0F92

# enemy -> (where its word is, from and up to where it wakes or changes, the same where it goes down, its bit in BEATEN)
BOSSES = {
    0xEEFF: (PICTURE, ((0xB887, 0xB96C),), ((0xB1B0, 0xB224),), 4),                     # Bomb Torizo
    0xEF7F: (PICTURE, ((0xC9E2, 0xCAD8),), ((0xB1B0, 0xB224),), 4),                     # Golden Torizo
    0xE2BF: (STEP, ((0xC865, 0xC940), (0xC0A1, 0xC0A2), (0xAC4D, 0xAC4E), (0xAD3A, 0xAE24)),    # Kraid; he rises, too
             ((0xC360, 0xC860),), 1),
    0xE4BF: (0x3A, ((0xD4A9, 0xD5E7),), ((0xD948, 0xDB60),), 1),                        # Phantoon
    0xDE3F: (STEP, ((0x871B, 0x87F4),), ((0x9185, 0x9186), (0x9294, 0x92AC)), 1),       # Draygon
    0xDF3F: (PICTURE, ((0xE6C7, 0xE6E3),), (), 2),                                      # Spore Spawn
    0xE17F: (STEP, ((0xA354, 0xA480),), ((0xC538, 0xC610),), 1),                        # Ridley
    0xF293: (0x36, ((0x9878, 0x9879),), ((0x9A46, 0x9B60),), 2),                        # Botwoon
    0xDDBF: (STEP, (), ((2, 0x58),), 2),            # Crocomire (at 0x58 what is left of him waits for Samus)
    # Mother Brain: she gets up; the beam and what comes of it; her end, up to where the way out opens
    0xEC7F: (STEP, ((0x881D, 0x8F40), (0xB8EB, 0xC1F1), (0xAEE1, 0xB33D)), (), 0),
}


def busy(enemy, beaten):
    """enemy: what lies at ENEMY; beaten: the byte of the area at BEATEN"""
    boss = BOSSES.get(struct.unpack_from("<H", enemy)[0])
    if not boss:
        return False
    at, wakes, falls, bit = boss
    word, = struct.unpack_from("<H", enemy, at)
    within = lambda parts: any(a <= word < b for a, b in parts)
    return within(wakes) or not beaten & bit and within(falls)


SPRITES = 0x7E0D80, 0x140           # Zelda's sixteen: what a thing does, its state, its kind and so on, sixteen bytes each
ARMOS, LANMOLA, MOLDORM, AGAHNIM, HELMASAUR, ARRGHUS, MOTHULA = 0x53, 0x54, 0x09, 0x7A, 0x92, 0x8C, 0x88
BLIND, ICE, KHOLDSTARE, VITREOUS, TRINEXX, GANON = 0xCE, 0xA3, 0xA2, 0xBD, 0xCB, 0xD6
PUFF, HEADS = 0x8D, (0xCC, 0xCD)
KINGS = ARMOS, LANMOLA, MOLDORM, AGAHNIM, HELMASAUR, ARRGHUS, MOTHULA, BLIND, KHOLDSTARE, VITREOUS, TRINEXX, GANON


def busy_in_zelda(things):
    """things: what lies at SPRITES"""
    row = lambda at: things[at - 0xD80:at - 0xD70]
    does, since, state, kind, armor = (row(at) for at in (0xD80, 0xDB0, 0xDD0, 0xE20, 0xE60))
    here = {}                                   # kind -> the places of those that are alive
    for i in range(16):
        if state[i] == 9:
            here.setdefault(kind[i], []).append(i)
    for i in range(16):                         # the last of them falls apart
        if kind[i] in KINGS and (state[i] == 4 or state[i] == 6 and kind[i] not in here):
            return True
    hard = lambda k: any(armor[i] & 0x40 for i in here.get(k, ()))
    at = lambda k, *steps: any(does[i] in steps for i in here.get(k, ()))
    new = lambda k: k in here and not any(since[i] for i in here[k])
    return (any(armor[i] & 0x40 and not does[i] for i in here.get(ARMOS, ())) or    # they stand and shake
            new(LANMOLA) or new(AGAHNIM) or             # none has come out of the ground; he has not cast anything
            at(AGAHNIM, 6, 8, 10) or                    # he parts into three; his end, in the tower and later
            at(MOTHULA, 0, 1) or at(GANON, 0) or
            BLIND in here and all(since[i] < 2 for i in here[BLIND]) or     # still the maiden, or on the way
            hard(ARRGHUS) and PUFF not in here or       # bare, up and down again
            at(ICE, *range(1, 32)) or at(KHOLDSTARE, 2) or          # the ice breaks, the one in it becomes three
            at(TRINEXX, 0x80, 0xFF) or                  # the shell bursts; the end
            TRINEXX in here and all(k in here and at(k, 0) for k in HEADS))


# the great ones, for foes.py, and in Super Metroid also where Mother Brain is still in her tank
GREAT = {0xE2BF: "kraid", 0xE4BF: "phantoon", 0xDE3F: "draygon", 0xE17F: "ridley", 0xEC7F: "mb", 0xEEFF: "torizo", 0xEF7F: "gold"}
STATUE = {"torizo": 0xB885, "gold": 0xC9E0}     # the picture of those that sit there until their item is taken
TANK, DIES = 0x87E1, (0xAEE1, 0xB33D)
KING = {ARMOS: "armos", LANMOLA: "lanmo", MOLDORM: "moldorm", AGAHNIM: "aga1", HELMASAUR: "helma", ARRGHUS: "arrghus",
        MOTHULA: "mothula", BLIND: "blind", KHOLDSTARE: "khold", VITREOUS: "vitty", TRINEXX: "trinexx", GANON: "ganon"}


def foe(enemy, beaten):
    """busy()'s question for who it is -> (one of GREAT, "wakes", "falls" or "" while it fights), or None"""
    kind = struct.unpack_from("<H", enemy)[0]
    name = GREAT.get(kind)
    if not name:
        return None
    at, _, falls, bit = BOSSES[kind]
    word, = struct.unpack_from("<H", enemy, at)
    if name == "mb":
        if beaten & 2 or word < 0x8000 or word == TANK:
            return None
        falls = (DIES,)
    elif beaten & bit or word == STATUE.get(name):
        return None
    return name, "falls" if any(a <= word < b for a, b in falls) else "wakes" if busy(enemy, beaten) else ""


def foe_in_zelda(things):
    """the same out of SPRITES"""
    does, state, kind = (things[at - 0xD80:at - 0xD70] for at in (0xD80, 0xDD0, 0xE20))
    here = [i for i in range(16) if kind[i] in KING and state[i] in (4, 6, 9, 11)]
    if not here:
        return None
    i = next((i for i in here if state[i] == 9), here[0])
    name = KING[kind[i]]
    alive = any(state[n] in (9, 11) for n in here)
    ends = not alive or name == "aga1" and does[i] in (8, 10) or name == "trinexx" and does[i] == 0xFF
    return name, "falls" if ends else "wakes" if busy_in_zelda(things) else ""


ACROSS = 0x7E0D10, 0x10             # how far to the right each is, in its half of the room
DUG = 256                           # pictures from the one a Lanmola dives at to the one it comes up again at


def snakes(things, across):
    """the Lanmolas that are alive -> {its number: (pictures until it comes up, None while it is up; how far to the right;
    whether that is where it comes up)}, or None. things: what lies at SPRITES, across: at ACROSS"""
    does, left, state, kind = (things[at - 0xD80:at - 0xD70] for at in (0xD80, 0xDF0, 0xDD0, 0xE20))
    if LANMOLA not in kind:
        return None
    # it waits, throws up the sand where it comes up, flies in two parts, and is under the ground again
    return {i: ({0: left[i] + DUG // 2, 1: left[i], 4: left[i] + DUG // 2}.get(does[i]), across[i], does[i] == 1)
            for i in range(16) if kind[i] == LANMOLA and state[i] == 9 and does[i] < 5} or None


HOBO = 0x2B


def sleeper(things):
    """what the one under the bridge does: 0 he sleeps, 1 he wakes, 2 he has it in his hand, 3 it is theirs"""
    does, state, kind = (things[at - 0xD80:at - 0xD70] for at in (0xD80, 0xDD0, 0xE20))
    return max((does[i] for i in range(16) if kind[i] == HOBO and state[i] == 9), default=0)
