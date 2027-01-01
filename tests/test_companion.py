"""Offline tests: python3 tests/test_companion.py [SECONDS of random input, 20]"""
import base64
import collections
import hashlib
import io
import json
import math
import os
import random
import shutil
import struct
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
import zipfile
import zlib

import tidy  # noqa: F401  (its temporary files go when it ends)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from smz3 import (  # noqa: E402
    app, battery, bird, border, bosses, camp, credits, device, emu, ending, fanfare, finale, foes, folk, game, glass, hands, hotkeys, hints, icons, keyring, latch, launch, levels, logic, mapmaker, mapview, menus, music, names, net,
    players, pond, prizes, rest, rom, route, store, swords, sync, title, ui, voyage, ways, where, zebes)

PLAYS = int(os.environ.get("SMZ3_PLAYS", 7))        # what the random player's dice begin with
SOAK = float(sys.argv.pop(1)) if len(sys.argv) > 1 and sys.argv[1].replace(".", "").isdigit() else 20
SEED = json.load(open(HERE + "/seed.json"))
GUID = SEED["guid"].replace("-", "")
ROOM = 376748311             # the checksum of ending.make()'s picture


class Net(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(net.parse_code(net.share_link(GUID) + "/"), GUID)
        self.assertEqual(net.parse_code(" %s " % net.slug(GUID)), GUID)
        self.assertEqual(net.parse_code(GUID.upper()), GUID)
        for bad in ("", "abc", net.slug(GUID)[:-1], "x" * 23, "!" * 22):
            self.assertIsNone(net.parse_code(bad))

    def test_protobuf(self):
        f = net.fields(net.encode((1, -1), (2, "é"), (3, [0, 300]), (4, True), (5, None), (6, b"")))
        self.assertEqual((net._int(f, 1), net._str(f, 2), net._ints(f, 3), net._int(f, 4)), (-1, "é", [0, 300], 1))
        self.assertNotIn(5, f)
        self.assertRaises((ValueError, IndexError), net.fields, b"\x0a\x05ab")


class Roms(unittest.TestCase):
    def test_find(self):
        d = tempfile.mkdtemp()
        sm, z3 = b"\1" * rom.SM_SIZE, b"\2" * rom.Z3_SIZE
        keep = rom.SM_MD5, rom.Z3_MD5
        rom.SM_MD5, rom.Z3_MD5 = hashlib.md5(sm).hexdigest(), hashlib.md5(z3).hexdigest()
        try:
            os.makedirs(d + "/snes/hacks")
            open(d + "/snes/Super Metroid hack.sfc", "wb").write(b"\3" * rom.SM_SIZE)
            open(d + "/snes/hacks/anything.smc", "wb").write(b"\0" * 512 + sm)
            with zipfile.ZipFile(d + "/snes/z.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("readme.txt", "x")
                z.writestr("game.sfc", z3)
            open(d + "/snes/broken.zip", "wb").write(b"PK nothing")
            found = rom.find_games([d + "/snes"])
            self.assertEqual({k: rom.read_game(*v)[1] for k, v in found.items()}, {"sm": sm, "z3": z3})
            self.assertEqual(rom.find_games([], found), found)
            os.unlink(d + "/snes/z.zip")
            self.assertEqual(list(rom.find_games([d + "/snes"], found)), ["sm"])
        finally:
            rom.SM_MD5, rom.Z3_MD5 = keep

    def test_damage_is_an_error(self):
        self.assertRaises(rom.RomError, rom.apply_ips, bytearray(9), b"nope!")
        self.assertRaises(rom.RomError, rom.apply_seed, bytearray(9), struct.pack("<IH", 0, 50) + b"x")
        self.assertRaises(rom.RomError, rom.apply_seed, bytearray(9), struct.pack("<IH", 8, 2) + b"xy")


class Tracker(unittest.TestCase):
    def test_locations(self):
        self.assertEqual(len(game.LOCATIONS), 316)
        for loc in game.LOCATIONS:
            self.assertEqual(game.index_location(game.location_index(loc)), loc)
        # every Zelda check has a flag, and no two the same one
        table = b"".join(struct.pack("<HB", i // 4, 0) for i in range(game.CHEST_COUNT))
        checks = game.checks_for(table)
        self.assertEqual(set(checks), {i for i in game.LOCATIONS if i >= 256})
        fixed = list(game._Z3.values())
        self.assertEqual(len(set(fixed)), len(fixed))

    def test_reading(self):
        ram, sram = bytearray(0x20000), bytearray(0x8000)
        mem = game.Memory(lambda a, n: bytes(ram[a - 0x7E0000:a - 0x7E0000 + n]), lambda o, n: bytes(sram[o:o + n]))
        checks = {256 + 108: ("room", 0xC8, 0x800), 256 + 14: ("ow", 0x80), 256 + 40: ("npc", 0x2000)}
        # in A Link to the Past: its own things live, Super Metroid's from the save RAM
        ram[0xF359], ram[0xF38C], ram[0xF000 + 0x191], ram[0xF280 + 0x80] = 3, 0xC0, 0x08, 0x40
        ram[0xF411], ram[0xF36C], ram[0xF367] = 0x20, 40, 0x20
        ram[0xF364], ram[0xF365], ram[0xF368], ram[0xF369] = 0x04, 0x10, 0x20, 0x40     # compasses, then maps
        struct.pack_into("<H", sram, 0x3922, 399)
        struct.pack_into("<H", sram, 0x3902, 0x1004)
        sram[0x20C0 + 3] = 4
        self.assertIsNone(game.read_items(mem, checks))         # (no save is made yet)
        sram[0x3E1:0x3E3] = b"\xaa\x55"
        r = game.read_items(mem, checks)
        h = r["have"]
        self.assertEqual((r["game"], h["sword"], h["boomerang"], h["hearts"], h["bigkeys"], h["etank"]),
                         ("z3", 3, 3, 5, ["EP"], 3))
        self.assertEqual((h["compasses"], h["maps"]), (["DP", "GT"], ["TH", "HC"]))
        self.assertTrue(h["morph"] and h["bombs"] and not h.get("varia"))
        self.assertEqual(r["done"], {256 + 108, 256 + 14, 256 + 40} | ({26} & set(game.LOCATIONS)))
        # in Super Metroid the other way round
        sram[0x33FE:0x3400] = b"\xff\xff"
        sram[0x3B4A] = 1
        struct.pack_into("<H", ram, 0x09A4, 0x21)
        ram[0xD832] = 9
        self.assertIsNone(game.read_items(mem, checks))         # (the title screen)
        ram[0x998] = 8
        h = game.read_items(mem, checks)["have"]
        self.assertTrue(h["lamp"] and h["varia"] and h["gravity"] and h["kraid"] and h["ridley"])
        self.assertEqual(h["off"], ["gravity", "varia"])        # they have them, and wear neither
        struct.pack_into("<4H", ram, 0x09A2, 0x20, 0x21, 0x1002, 0x1003)
        h = game.read_items(mem, checks)["have"]
        self.assertEqual((h["off"], h["varia"], h["wave"]), (["varia", "wave"], 1, 1))
        self.assertFalse(h.get("morph") or h["sword"])


class Keys(unittest.TestCase):
    def test_chords(self):
        k = hotkeys.Hotkeys({"rewind": [316, 312], "save": [316, 311], "load": [316, 311, 310], "fast": [317]})
        self.assertEqual(k.feed(312, True), [])
        self.assertEqual(k.feed(312, False), [])
        self.assertEqual(k.feed(316, True), [])
        self.assertEqual(k.feed(312, True), [("rewind", True)])
        self.assertEqual(k.feed(316, False), [("rewind", False)])
        self.assertEqual(k.feed(312, False), [])
        k.feed(316, True), k.feed(310, True)
        self.assertEqual(k.feed(311, True), [("load", True)])       # the longer chord wins
        self.assertEqual(sorted(k.clear()), [("load", False)])
        self.assertEqual(k.feed(317, True), [("fast", True)])

    def test_buttons_the_game_uses(self):
        def fired(*events):
            k = hotkeys.Hotkeys(hotkeys.DEFAULTS)
            return [a for c, d in events for a, on in k.feed(c, d) if on]
        f, l1, r1, up, left, right = 316, 310, 311, 544, 546, 547
        self.assertEqual(fired((left, 1), (f, 1)), [])                          # walking, then F
        self.assertEqual(fired((r1, 1), (f, 1), (l1, 1)), ["load"])             # aiming, then F + L1
        self.assertEqual(fired((f, 1), (l1, 1), (r1, 1)), ["load"])             # a slipping finger
        self.assertEqual(fired((f, 1), (right, 1), (up, 1)), ["slot_up"])
        self.assertEqual(fired((f, 1), (right, 1), (right, 0), (right, 1)), ["slot_up"] * 2)
        self.assertEqual(fired((f, 1), (l1, 1), (l1, 0), (r1, 1)), ["load", "save"])
        self.assertEqual(fired((r1, 1), (r1, 0), (l1, 1), (left, 1)), [])       # no F at all

    def test_every_default_works(self):
        for action, chord in hotkeys.DEFAULTS.items():
            if chord:
                k = hotkeys.Hotkeys(hotkeys.DEFAULTS)
                self.assertEqual([x for c in chord for x in k.feed(c, True)], [(action, True)])
                self.assertEqual([x for c in reversed(chord) for x in k.feed(c, False)], [(action, False)])

    def test_capture(self):
        c = hotkeys.Capture()
        for e in ((311, True), (316, True), (999, True), (311, False)):
            c.feed(*e)
        self.assertEqual(c.chord, [316, 311])


def screen(**settings):
    """a companion with a game running, as far as the panel can tell -> (app, the room's page, its room)"""
    a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
    a.settings.update(settings)
    room = sync.Room(a.store, GUID)
    room.seed, room.world = {"mode": "multiworld", "number": 1, "hash": "x", "version": "1"}, 0
    room.g.update(client="c", side="z")
    room.worlds = [{"world": i, "name": n, "state": 6, "settings": ""} for i, n in enumerate(("Me", "Mia", "Boss"))]
    room.linked = room.online = True
    room.mail = {"rptr": 0, "wptr": 0, "sent_rptr": 0, "sent_wptr": 0}
    a.room, a.game_up = room, True
    a.emu.proc = type("P", (), {"poll": lambda s: None, "stdin": None, "returncode": 0})()
    a.emu.send = lambda text: None
    a.atlas.world = True
    a.atlas.areas = {n: (bytes(512 * 256 * 4), bytes(512 * 256 * 4), bytes(512 * 512 * 4)) for n in range(6)}
    a.atlas.start = lambda: None
    r = app.RoomScreen(a, room)
    a.push(r)
    a.tick(0)
    return a, r, room


NO_SAVE = type("NoSave", (), {"sram": lambda s, at, n: bytes(n)})()       # a memory with nothing beaten


def settle(a):
    """until what threads work out as the app starts has come in: each of those things brings a page of its own"""
    calm, draw = time.monotonic(), a.draw
    a.draw = lambda: (seen.append(1), draw())
    seen, had = [], 0
    while time.monotonic() - calm < .4 or a.finding:
        a.tick(.01)
        if len(seen) != had:
            calm, had = time.monotonic(), len(seen)
    a.draw = draw


def fills(m, o, c):
    """whether a sheet reaches over all of its window, or holds all there is of the map"""
    size = {"z": 264 * m.close, "s": 0}.get(m.view if m.inside is None else "in", 0)
    if m.view == "s":
        x0, y0, x1, y1 = mapview.BOUNDS[m.area]
        whole = o[3] >= (x1 - x0 + 2) * 24 and o[4] >= (y1 - y0 + 2) * 24
    elif m.inside is not None:
        b = where.floors(m.inside)[m.floor]["b"]
        whole = o[3] >= b[2] * m.per[0] and o[4] >= b[3] * m.per[1]
    else:
        whole = min(o[3:5]) >= size
    return whole or o[1] <= c[1] and o[2] <= c[2] and o[1] + o[3] >= c[1] + c[3] and o[2] + o[4] >= c[2] + c[4]


def words(a):
    return [o[3] for o in a.canvas.ops + a.over if o[0] == "t"]


def until(a, so, most=3):
    """goes on until that is so -> whether it came to be: what moves over the map takes its time"""
    end = time.monotonic() + most
    while not so() and time.monotonic() < end:
        a.tick(.01)
        time.sleep(.002)                        # (a turn for the other threads: this backend doesn't wait)
    return bool(so())


def show(a, n):
    """picks what the map shows from its list"""
    tap(a, "show")
    tap(a, "shows:%d" % n)


def tap(a, key):
    h = next(h for h in a.canvas.hits if h["key"] == key)
    x, y, w, hh = a.canvas.box(h)
    a.on_touch("down", x + w / 2, y + hh / 2)
    a.on_touch("up", x + w / 2, y + hh / 2)
    a.tick(0)


class Where(unittest.TestCase):
    def ram(self, **at):
        m = bytearray(0x20000)
        for k, v in at.items():
            struct.pack_into("<H", m, int(k[1:], 16), v)
        return lambda a, n: bytes(m[a - 0x7E0000:a - 0x7E0000 + n])

    def test_zelda(self):
        p = where.read(self.ram(a10=9, a22=3106, a20=1329, a8A=0x16), True)      # out of a save state
        self.assertEqual((p["g"], p["w"], int(p["x"]), int(p["y"])), ("z", 0, 194, 83))
        self.assertEqual(where.read(self.ram(a10=9, a8A=0x5B), True)["w"], 1)
        self.assertEqual(where.read(self.ram(a10=0x0B, a8A=0x80), True)["x"], 10)
        self.assertIs(where.read(self.ram(a10=0x0E, a10C=9, a11=10, a8A=0x96), True), False)     # landing by flute
        self.assertIs(where.read(self.ram(a10=0x09, a11=0x20, a8A=0x96), True), False)       # closing the map
        self.assertIsNone(where.read(self.ram(a10=1), True))
        self.assertEqual(where.read(self.ram(a10=0x12, a11=9), True), where.OVER)       # as the game went
        self.assertEqual(where.read(self.ram(a10=0x1B, a11=2, a10C=5), True), where.PICK)
        self.assertIs(where.read(self.ram(a10=5), True), False)
        self.assertIs(where.read(self.ram(a10=0x0E, a1A=0x100), True), False)       # a menu: where they were
        p = where.read(self.ram(a10=0x0E, a10C=9, a22=3106, a20=1329, a8A=0x16), True)      # unless that is known
        self.assertEqual((p["w"], int(p["x"]), int(p["y"])), (0, 194, 83))
        p = where.read(self.ram(a10=7, a1A=0x100, aA0=0x104, a22=0x100 * 0 + 4 * 512 + 256, a20=16 * 512 + 400), True)
        self.assertEqual(where.find(p)[0], "Link's House")
        p = where.read(self.ram(a10=7, a1A=0x100, aA0=0xC9, a22=9 * 512 + 256, a20=12 * 512 + 400), True)
        name, floor, x, y = where.find(p)
        bx, by, bw, bh = where.floors(name)[floor]["b"]
        self.assertEqual((name, floor), ("Eastern Palace", 0))
        self.assertTrue(bx <= x <= bx + bw and by <= y <= by + bh)

    def test_through_a_door(self):
        """from Hyrule Castle's hall to the throne room, as the game went: the number changes first, Link later"""
        spots = []
        for sub, room, y in ((0, 97, 3136), (0x12, 81, 3110), (0x12, 81, 3089), (0x12, 81, 3057), (0, 81, 2984)):
            p = where.read(self.ram(a10=7 | sub << 8, a1A=0x100, aA0=room, a22=760, a20=y), True)
            if p:
                self.assertEqual(where.find(p)[0], "Hyrule Castle")
                spots.append(p["room"] // 16 * 64 + p["y"])
            else:
                spots.append(None)
        self.assertEqual(spots, [393.5, None, None, 383.625, 374.5])
        self.assertEqual(where.read(self.ram(a10=9, a8A=0x80, a22=22 * 16), True)["x"], 181)        # the hobo's
        there = where.read(self.ram(a10=0x0E, a10C=7, a1A=0x100, a11=1, aA0=97, a22=760, a20=3136), True)
        self.assertEqual(there["room"], 97)                     # (a text box has steps of its own)

    def test_what_places_are_called(self):
        z = lambda **at: names.here(where.read(self.ram(**at), True))
        inside = lambda room, door, x=256, y=400: z(a10=7, a1A=0x100, aA0=room, a10E=door, a22=room % 16 * 512 + x,
                                                    a20=(room >> 4) * 512 + y)
        self.assertEqual(z(a10=9, a22=3106, a20=1329, a8A=0x16), ("Potion Shop Grounds", "Light World"))
        self.assertEqual(z(a10=9, a22=0x700, a20=0x700, a8A=0x5B), ("Pyramid", "Dark World"))
        self.assertEqual(z(a10=0x0B, a8A=0x80), ("Master Sword Grove", "Light World"))
        self.assertEqual(z(a10=0x0B, a8A=0x81), ("Zora's Domain", "Light World"))
        self.assertEqual(inside(0xC9, 8), ("Eastern Palace", "1F"))
        self.assertEqual(inside(0x70, 4, 128, 72), ("Hyrule Castle", "B2"))
        self.assertEqual(inside(0x12, 2), ("Sanctuary", ""))
        self.assertEqual(inside(0x11, 2), ("Hyrule Castle Sewers", "B1"))
        self.assertEqual(inside(0x104, 1), ("Link's House", ""))
        self.assertEqual(names.cave({"room": 0x122, "door": 0x65}), "Fortune Teller")
        self.assertEqual(names.cave({"room": 0x120, "door": 0x84}), "Good Bee Cave")        # two behind one number
        self.assertEqual(names.cave({"room": 0x120, "door": 0}), "Cave or house")
        self.assertEqual(names.cave({"room": 0xE4}), "Old Man's Home")
        m = bytearray(0x20000)
        struct.pack_into("<H", m, 0x998, 8)
        struct.pack_into("<HH5B", m, 0x79B, 0x92FD, 0, 0, 0, 20, 0, 4)
        ram = lambda a, n: bytes(m[a - 0x7E0000:][:n])
        self.assertEqual(names.here(where.read(ram, False)), ("Parlor", "Crateria"))
        struct.pack_into("<H", m, 0x79B, 0x8000)
        self.assertEqual(names.here(where.read(ram, False)), ("Crateria", ""))
        self.assertEqual([len(s) for s in names.SCREENS], [64, 64])
        for r in range(0x128):          # every room has a name, whatever door it was
            for door in (0, 0x5E):
                p = min(where.part(r, 32, 32) or [(32, 32)])
                self.assertTrue(all(isinstance(n, str) for n in names.here(
                    {"g": "z", "room": r, "door": door, "x": p[0], "y": p[1]})))

    def test_every_room_and_check(self):
        # between the castle's guards and Zelda's cell: only stairs lead there
        self.assertEqual(where.find({"room": 0x70, "x": 16, "y": 9})[0], "Hyrule Castle")
        self.assertEqual([f["l"] for f in where.floors("Hyrule Castle")][:4], ["B3", "B2", "B1", "1F"])
        self.assertIsNotNone(where.part(0x70, 16, 9))
        for r in range(0x128):          # any room there is has a map, and the place in it is found again
            p = where.part(r, 32, 32)
            x, y = min(p) if p else (32, 32)
            name, floor, _, _ = where.find({"room": r, "x": x, "y": y})
            self.assertTrue(where.floors(name)[floor]["r"])
        ids = []
        for name, floors in where.PLACES["places"].items():
            self.assertLess(where.PLACES["start"].get(name, 0), len(floors))
            for n, f in enumerate(floors):
                bx, by, bw, bh = f["b"]
                for x, y, _, i in f["i"]:
                    ids += i
                    self.assertTrue(bx <= x <= bx + bw and by <= y <= by + bh, (name, i))
                    if "c" in f:
                        self.assertEqual(where.find({"room": f["r"][0][2], "x": x, "y": y})[:2], (name, n))
        ids += [i for z in where.PLACES["z"] if not z[5] for i in z[4]] + [i for s in where.PLACES["s"] for i in s[4]]
        self.assertEqual(sorted(ids), sorted(game.LOCATIONS))

    def test_a_cave_over_several_floors_is_one_place(self):
        floors = {n: [(f["l"], f["r"][0][2]) for f in fl] for n, fl in where.PLACES["places"].items() if len(fl) > 1 and "c" in fl[0]}
        self.assertEqual(floors, {
            "Paradox Cave": [("1F", 255), ("2F", 239), ("3F", 223)], "Superbunny Cave": [("1F", 248), ("2F", 232)],
            "Bumper Cave": [("1F", 251), ("2F", 235)], "Fairy Ascension Cave": [("1F", 253), ("2F", 237)],
            "Spiral Cave": [("1F", 254), ("2F", 238)], "Spectacle Rock Cave": [("1F", 250), ("2F", 234)],
            "Blind's Hideout": [("B1", 285), ("1F", 281)]})
        for name, its in floors.items():
            for n, (_, room) in enumerate(its):             # stairs and holes stay in it, and lead up or down as they say
                ways = where.ways(where.floors(name)[n])
                for _, _, kind, to in ways:
                    if kind != "out":
                        self.assertEqual(to[0], name)
                        self.assertEqual((to[1] > n) - (to[1] < n), {"up": 1, "down": -1, "hole": -1, "door": 0}[kind], (name, n))
        ways = mapview.entries()                            # each mark on the world opens the floor its door leads to
        self.assertEqual([ways[n][1][:2] for n in ("Paradox Cave Upper", "Paradox Cave Lower")], [("Paradox Cave", 0), ("Paradox Cave", 1)])
        self.assertEqual(names.here({"g": "z", "room": 239, "door": 0x1F, "x": 50, "y": 20}), ("Paradox Cave", "2F"))

    def test_the_caves_of_a_room(self):
        """found by whole stretches of tiles: the same as from one tile to the next, corners too"""
        from smz3.mapmaker import is_out, mask
        for room in (0x10, 0xE3, 0xE8, 0xEF, 0xFF, 0x11D, 0x120):
            m, left = mask(room), None
            left = {(x, y) for x in range(64) for y in range(64) if not is_out(m, x, y)}
            while left:
                todo = [min(left)]
                cave = set(todo)
                while todo:
                    a, b = todo.pop()
                    new = {(a + i, b + j) for i in (-1, 0, 1) for j in (-1, 0, 1)} & left - cave
                    cave |= new
                    todo += new
                self.assertEqual(where.part(room, *max(cave)), cave)
                self.assertEqual(where._first(where._cave(room, *max(cave))), min(cave))
                left -= cave

    def test_samus(self):
        ram = self.ram(a998=8, a79F=1, a7A1=10, a7A3=5, aAF6=0x380, aAFA=0x180)
        self.assertEqual(where.read(ram, False), {"g": "s", "a": 1, "id": 0, "x": 13.0, "y": 7.0})
        self.assertIsNone(where.read(self.ram(a998=1), False))
        self.assertIs(where.read(self.ram(a998=0xB), False), False)
        states = [where.read(self.ram(a998=s), False) for s in (0x13, 0x15, 0x1A, 5, 6, 7)]     # as the game went
        self.assertEqual(states, [where.OVER] * 3 + [where.PICK, where.BEGINS, where.BEGINS])
        paused = self.ram(a998=0xF, a79F=1, a7A1=10, a7A3=5, aAF6=0x380, aAFA=0x180)
        self.assertEqual(where.read(paused, False), where.read(ram, False))


class Chests(unittest.TestCase):
    def test_the_table_is_where_the_built_rom_has_it(self):
        z3 = bytearray(rom.Z3_SIZE)
        z3[0xE96C:0xE96C + 6] = b"\x32\x00\x5F\x55\x00\x64"
        built = rom.merge(bytes(rom.SM_SIZE), bytes(z3))
        self.assertEqual(built[game.CHESTS:game.CHESTS + 6], z3[0xE96C:0xE96C + 6])
        self.assertEqual(game.CHESTS, rom.pc(0x01E96C))

    def test_a_chest_counts_before_link_leaves_the_room(self):
        ram, sram = bytearray(0x20000), bytearray(0x8000)
        sram[0x3E1:0x3E3] = b"\xaa\x55"
        mem = game.Memory(lambda a, n: bytes(ram[a - 0x7E0000:][:n]), lambda a, n: bytes(sram[a:a + n]))
        ram[0x10], ram[0x1B], ram[0xA0] = 7, 1, 0x55
        done = lambda: game.read_items(mem, {300: ("room", 0x55, 0x10), 301: ("room", 0x56, 0x10)})["done"]
        self.assertEqual(done(), set())
        ram[0x403] = 1
        self.assertEqual(done(), {300})
        ram[0x10] = 9
        self.assertEqual(done(), set())


class Music(unittest.TestCase):
    """MSU-1 packs"""
    def setUp(self):
        self.a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        self.a.work = lambda fn, done=None, fail=None: done(fn()) if done else fn()
        self.room = sync.Room(self.a.store, GUID)
        self.rom = os.path.join(self.a.store.folder, "SMZ3-x.sfc")
        with open(self.rom, "wb") as f:
            f.write(b"ab" + music.CODE + b"cd")

    def pack(self, folder, tracks, stem="t", head=b"MSU1"):
        d = os.path.join(self.a.music_folder(), folder)
        os.makedirs(d, exist_ok=True)
        for n in tracks:
            with open(os.path.join(d, "%s-%d.pcm" % (stem, n)), "wb") as f:
                f.write(head + bytes(9))

    @staticmethod
    def state(chip=False, zipped=False, version=14):
        core = b"#!s9xsnp:%04d\n" % version + b"NAM:000008:Removed\0" + b"RAM:-0" + b"\0\0\0\5" + b":" + b"abcde"
        core += music.CHIP[14] if chip else b""
        d = b"RASTATE\x01MEM " + struct.pack("<I", len(core)) + core + bytes(-len(core) % 8) + b"ACHV\3\0\0\0xyz" + bytes(5) + \
            b"END " + bytes(4)
        if zipped:
            z = [zlib.compress(d[i:i + 50]) for i in range(0, len(d), 50)]
            d = b"#RZIPv\x01#" + struct.pack("<IQ", 50, len(d)) + b"".join(struct.pack("<I", len(p)) + p for p in z)
        return d

    def test_packs(self):
        self.pack("Both", [1, 2, 35, 99, 101, 140])
        self.pack("Both", [3], head=b"RIFF")
        self.pack("Both", [4], stem="._t")
        self.pack("Deep/Zelda", [1, 2])
        self.pack("Odd", [70])
        self.pack("", [101], stem="loose")
        open(os.path.join(self.a.music_folder(), "new.zip"), "wb").close()
        got, zips = music.packs(self.a.music_folder())
        self.assertEqual({p.name: p.says() for p in got}, {
            "Both": "Zelda and Metroid: 3 and 2 tracks, 1 damaged", "Zelda": "Only Zelda: 2 tracks", "Odd": "No tracks SMZ3 plays",
            "loose": "Only Metroid: 1 track"})
        self.assertEqual(zips, [("new.zip", 0, False)])
        self.assertEqual([music.label(p.key) for p in got], ["Both", "loose", "Odd", "Zelda"])

    def test_the_tuner(self):
        t = music.table(range(1, 60))
        self.assertEqual(t, b"\xff" * 7 + b"\7" + bytes(24))                   # (as the game itself writes it)
        self.assertEqual(music.table([*range(101, 141)])[16:21], b"\xff" * 5)
        self.assertEqual(music.table([101, 142, 99, 200])[16:22], b"\1\0\0\0\0\2")
        ram = bytearray(0x8000)
        e = type("E", (), {"read_sram": lambda s, a, n: bytes(ram[a:a + n]),
                           "write_sram": lambda s, a, d: ram.__setitem__(slice(a, a + len(d)), d)})()
        t = music.Tuner([1, 101])
        t.look(e)
        self.assertEqual(sum(ram), 0)                                   # seen once: the game may be at it
        ram[music.TABLE] = 4
        t.look(e)
        self.assertEqual(ram[music.TABLE], 4)
        t.look(e)
        self.assertEqual(bytes(ram[music.TABLE:music.TABLE + 32]), music.table([1, 101]))
        self.assertEqual(sum(ram), 2)

    def test_lent_and_given_back(self):
        a = self.a
        self.assertEqual(a.with_music(self.room, self.rom), self.rom)
        self.pack("Both", [1, 101])
        a.settings["music"] = "Both/t"
        path = a.with_music(self.room, self.rom)
        self.assertEqual(sorted(os.listdir(os.path.dirname(path))), ["SMZ3-x-1.pcm", "SMZ3-x-101.pcm", "SMZ3-x.msu", "SMZ3-x.sfc"])
        self.assertTrue(music.sound(os.path.join(os.path.dirname(path), "SMZ3-x-1.pcm")))
        self.assertTrue(a.emu.tuner and not a.no_music)
        a.settings["music"] = ""
        self.assertEqual(a.with_music(self.room, self.rom), self.rom)
        self.assertFalse(os.path.exists(path))
        self.assertIsNone(a.emu.tuner)
        self.assertEqual(len(os.listdir(os.path.join(a.music_folder(), "Both"))), 2)    # the card's own stay

    def test_the_game_starts_all_the_same(self):
        a = self.a
        a.settings["music"] = "Gone/t"
        self.assertEqual(a.with_music(self.room, self.rom), self.rom)
        self.assertIn("isn't on the card", a.no_music)
        self.pack("Gone", [1])
        with open(self.rom, "wb") as f:
            f.write(b"a seed from before")
        self.assertEqual(a.with_music(self.room, self.rom), self.rom)
        self.assertIn("too old", a.no_music)

    def test_states_from_before(self):
        for zipped in (False, True):
            self.assertEqual(music.with_chip(self.state(zipped=zipped)), self.state(chip=True))
            self.assertIsNone(music.with_chip(self.state(chip=True, zipped=zipped)))
        for bad in (b"", b"RASTATE\x01", self.state()[:60], self.state(zipped=True)[:70], self.state().replace(b"#!s9", b"#!s8")):
            self.assertRaises((ValueError, struct.error, zlib.error), music.with_chip, bad)
        self.assertRaises(KeyError, music.with_chip, self.state(version=15))
        folder = self.a.store.game_folder(self.room.guid)
        base = os.path.join(folder, "states")
        os.makedirs(base)
        for n, d in ((".state", self.state()), (".state.auto", self.state(zipped=True)), (".state3", self.state(chip=True))):
            with open(os.path.join(base, "SMZ3-x" + n), "wb") as f:
                f.write(d)
            os.utime(os.path.join(base, "SMZ3-x" + n), (1e9, 1e9))
        self.assertEqual(music.ready_states(folder, "SMZ3-x"), 0)
        self.assertEqual(sorted(os.listdir(os.path.join(base, "before music"))), ["SMZ3-x.state", "SMZ3-x.state.auto"])
        self.assertEqual(set(emu.state_files(folder, self.rom).values()), {1e9})        # (as old as they were)
        with open(os.path.join(base, "SMZ3-x.state5"), "wb") as f:                      # one that can't be helped
            f.write(self.state(version=15))
        self.pack("Both", [1])
        self.a.settings["music"] = "Both/t"
        self.assertEqual(self.a.with_music(self.room, self.rom), self.rom)
        self.assertIn("save state", self.a.no_music)

    def test_numbers_the_other_way_round(self):
        for want, name, *ranges in (
                (False, "x", (1, 35), (101, 131)), (False, "x", (1, 60), (101, 141)), (False, "x", (1, 35), (101, 141)),
                (True, "x", (1, 31), (101, 134)), (True, "x", (1, 30), (101, 135)), (True, "x", (1, 41), (101, 160)),
                (False, "alttp_msu", (1, 35)), (False, "Some Orchestra", (1, 35)), (True, "supermetroid_msu1", (1, 31)),
                (True, "SM Redux/sm", (1, 31)), (False, "Super Metroid x Zelda", (1, 31)), (False, "smz3", (1, 31)),
                (False, "Metroid", (101, 131)), (True, "Zelda", (101, 134)), (False, "Metroid", (1, 60)), (False, "x", (99, 100))):
            files = [n for a, b in ranges for n in range(a, b)] + [99]
            self.assertEqual(music.turned(files, name), want, (name, ranges))
        self.pack("Old", [1, 30, 99, 101, 133])
        old = music.packs(self.a.music_folder())[0][0]
        self.assertEqual({n: os.path.basename(p) for n, p in old.tracks.items()},
                         {101: "t-1.pcm", 130: "t-30.pcm", 99: "t-99.pcm", 1: "t-101.pcm", 33: "t-133.pcm"})
        self.assertEqual((old.zelda, old.metroid), (2, 2))
        self.assertFalse(music.packs(self.a.music_folder(), {"Old/t": False})[0][0].other)

    def test_a_pack_for_each_game(self):
        a = self.a
        self.pack("One", [1, 2, 99, 101, 102])
        self.pack("Super Metroid", [1, 3, 99])
        a.use_music("One/t", "Super Metroid/t")
        path = a.with_music(self.room, self.rom)
        d = os.path.dirname(path)
        led = {f: os.path.relpath(os.readlink(os.path.join(d, f)), a.music_folder()) for f in os.listdir(d) if f.endswith("pcm")}
        self.assertEqual(led, {"SMZ3-x-1.pcm": "One/t-1.pcm", "SMZ3-x-2.pcm": "One/t-2.pcm", "SMZ3-x-99.pcm": "One/t-99.pcm",
                               "SMZ3-x-101.pcm": "Super Metroid/t-1.pcm", "SMZ3-x-103.pcm": "Super Metroid/t-3.pcm"})
        self.assertEqual(a.no_music, "")
        dots = os.path.join(a.store.folder, "SMZ3-V11.3.2-7-Me.sfc")
        os.rename(self.rom, dots)
        d = os.path.dirname(a.with_music(self.room, dots))              # the emulator looks for the second of these names
        for name in ("SMZ3-V11.3.2-7-Me", "SMZ3-V11.3"):
            self.assertLessEqual({name + ".msu", name + "-1.pcm", name + "-103.pcm"}, set(os.listdir(d)))
        os.rename(dots, self.rom)
        a.use_music("", "Super Metroid/t")
        d = os.path.dirname(a.with_music(self.room, self.rom))
        self.assertEqual(sorted(f for f in os.listdir(d) if f.endswith("pcm")), ["SMZ3-x-%d.pcm" % n for n in (101, 103, 99)])
        a.use_music("Gone/t", "Super Metroid/t")
        self.assertNotEqual(a.with_music(self.room, self.rom), self.rom)
        self.assertIn("Zelda's music pack isn't on the card", a.no_music)
        a.use_music("One/t", "One/t")
        self.assertIsNone(a.settings["music_m"])

    def zip(self, name, files, **more):
        path = os.path.join(self.a.music_folder(), name)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for f, d in files.items():
                z.writestr(f, d)
        return path

    def test_unpacking(self):
        folder, pcm = self.a.music_folder(), b"MSU1" + bytes(5000)
        tree = lambda d: sorted(os.path.relpath(os.path.join(b, f), folder) for b, _, fs in os.walk(os.path.join(folder, d)) for f in fs)
        self.zip("My: Pack.zip".replace(":", ""), {
            "Set/x-1.pcm": pcm, "Set/x-101.pcm": pcm, "Set/x.msu": b"", "Set/credits.txt": b"by", "Set/game.sfc": b"rom",
            "Set/._x-1.pcm": b"mac", "__MACOSX/Set/x-1.pcm": b"mac", "Set/run.exe": b"no"})
        parts = []
        self.assertTrue(music.unpack(folder, "My Pack.zip", parts.append))
        self.assertEqual(tree("My Pack"), ["My Pack/" + f for f in ("credits.txt", "x-1.pcm", "x-101.pcm", "x.msu")])
        self.assertEqual((parts[-1], parts), (1, sorted(parts)))
        self.assertEqual(music.packs(folder)[1], [("My Pack.zip", os.path.getsize(folder + "/My Pack.zip"), True)])
        self.assertRaisesRegex(music.PackError, "already", music.unpack, folder, "My Pack.zip")
        self.zip("two.zip", {"All/A/t-1.pcm": pcm, "All/B/t-1.pcm": pcm, "All/read.txt": b"x"})
        music.unpack(folder, "two.zip")
        self.assertEqual(tree("two"), ["two/A/t-1.pcm", "two/B/t-1.pcm", "two/read.txt"])
        self.zip("bad.zip", {"../../out/t-1.pcm": pcm, "/abs/t-2.pcm": pcm, "..\\..\\t-3.pcm": pcm, "a/C:evil?-4.pcm": pcm})
        music.unpack(folder, "bad.zip")
        self.assertEqual(len(tree("bad")), 4)
        self.assertEqual(sorted(os.listdir(self.a.store.folder)), sorted({"SMZ3-x.sfc", "music"} | set(os.listdir(self.a.store.folder))))
        self.assertFalse(os.path.exists(os.path.join(self.a.store.folder, "out")) or os.path.exists(os.path.join(folder, "t-3.pcm")))

    def test_zips_that_do_not_work(self):
        folder, pcm = self.a.music_folder(), b"MSU1" + random.Random(1).randbytes(300000)
        good = open(self.zip("ok.zip", {"t-1.pcm": pcm, "t-2.pcm": pcm}), "rb").read()
        locked = bytearray(good)
        for sign, at in ((b"PK\3\4", 6), (b"PK\1\2", 8)):
            i = locked.find(sign)
            while i >= 0:
                locked[i + at] |= 1
                i = locked.find(sign, i + 4)
        odd = good.replace(b"PK\1\2\x14\3\x14\0\0\0\x08", b"PK\1\2\x14\3\x14\0\0\0\x09")
        broken = bytearray(good)
        broken[100000] ^= 255
        for name, d, says in (("cut", good[:200000], "damaged"), ("none", b"", "damaged"), ("broken", bytes(broken), "damaged"),
                              ("locked", bytes(locked), "computer"), ("odd", odd, "computer")):
            with open(os.path.join(folder, name + ".zip"), "wb") as f:
                f.write(d)
            self.assertRaisesRegex(music.PackError, says, music.unpack, folder, name + ".zip")
        self.zip("words.zip", {"a.txt": b"x"})
        self.assertRaisesRegex(music.PackError, "no MSU-1 music", music.unpack, folder, "words.zip")
        self.zip("nest.zip", {"a.zip": b"x"})
        self.assertRaisesRegex(music.PackError, "more zips", music.unpack, folder, "nest.zip")
        self.assertRaisesRegex(music.PackError, "Only zips", music.unpack, folder, "a.7z")
        free, music.shutil.disk_usage = shutil.disk_usage, lambda p: type("D", (), {"free": 1000})
        try:
            self.assertRaisesRegex(music.PackError, "needs", music.unpack, folder, "ok.zip")
        finally:
            music.shutil.disk_usage = free
        self.assertFalse(music.unpack(folder, "ok.zip", stop=lambda: True))
        self.assertEqual([d for d in os.listdir(folder) if os.path.isdir(os.path.join(folder, d))], [])     # never half a pack
        os.makedirs(os.path.join(folder, ".x.part"))
        music.tidy(folder)
        self.assertFalse(os.path.exists(os.path.join(folder, ".x.part")))

    def test_deleting(self):
        folder = self.a.music_folder()
        self.pack("Both", [1, 2])
        self.pack("Both", [1], stem="other")
        self.pack("Alone", [1])
        self.pack("Mine", [1])
        self.pack("Deep/In", [1])
        for f in ("Alone/credits.txt", "Alone/t.msu", "Alone/.DS_Store", "Mine/photo.raw"):
            open(os.path.join(folder, f), "wb").close()
        self.pack("", [5], stem="loose")
        got = {p.key: p for p in music.packs(folder)[0]}
        self.assertEqual(music.size(folder, got["Both/t"]), 26)
        for k in ("Both/t", "Alone/t", "Mine/t", "Deep/In/t", "/loose"):
            music.delete(folder, got[k])
        self.assertEqual({d: os.listdir(os.path.join(folder, d)) for d in os.listdir(folder)},
                         {"Both": ["other-1.pcm"], "Mine": ["photo.raw"]})                  # (what isn't a pack's stays)

    def test_the_screen(self):
        a = self.a
        a.settings["resume"] = False                                    # (else a word after each change)
        self.pack("Both", [1, 101])
        self.pack("Odd", [70])
        a.push(app.Music(a))
        a.tick(0)
        self.assertIn("Zelda and Metroid: 1 and 1 track", words(a))
        tap(a, "r:1")
        a.tick(0)
        tap(a, "r:0")
        self.assertEqual(a.chosen_music(), ("Both/t", "Both/t"))
        tap(a, "r:1")                                                   # Zelda's off
        self.assertEqual(a.chosen_music(), ("", "Both/t"))
        self.assertEqual(app.Look(a).music(), "Both for Metroid")
        tap(a, "r:3")                                                   # the numbers, and back
        self.assertEqual(a.settings["music_ways"], {"Both/t": True})
        tap(a, "r:3")
        self.assertEqual(a.settings["music_ways"], {})
        tap(a, "back")
        tap(a, "r:2")
        a.tick(0)
        tap(a, "r:0")
        self.assertEqual(a.chosen_music(), ("", "Both/t"))              # nothing in it to play
        tap(a, "back")
        shutil.rmtree(os.path.join(a.music_folder(), "Both"))
        self.assertNotIn("Look again", words(a))
        tap(a, "back")
        a.push(app.Music(a))                                            # (it looks each time the page opens)
        a.tick(0)
        self.assertIn("Not on the card now", words(a))
        tap(a, "r:0")
        self.assertEqual(a.chosen_music(), ("", ""))

    def test_a_word_after_a_change(self):
        a = self.a
        said = lambda: isinstance(a.stack[-1], app.Ask) and a.stack[-1].title == "Music changed"
        a.use_music("One/t", "One/t")
        self.assertIn("save first", a.stack[-1].body)
        a.draw()
        self.assertEqual([h["key"] for h in a.canvas.hits], ["yes"])    # there is only OK
        tap(a, "yes")
        self.assertFalse(said())
        a.use_music("One/t", "One/t")                                   # no other than before
        self.assertFalse(said())
        a.emu.proc, a.built_music, a.built_ways = type("P", (), {"poll": lambda s: None})(), a.chosen_music(), {}
        self.assertFalse(a.music_waits())
        a.use_music("", "One/t")
        self.assertTrue(said() and a.music_waits())
        self.assertIn("then Reset", a.stack[-1].body)
        a.pop()
        a.use_music("One/t", "One/t")                                   # what it plays, after all
        self.assertFalse(said() or a.music_waits())
        a.emu.proc = None

    def test_reset_brings_the_new_music(self):
        fake = os.path.join(os.path.dirname(HERE), "tools", "fake_retroarch.py")
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator([sys.executable, fake]), [])
        self.addCleanup(lambda: a.emu.stop(2))
        room = sync.Room(a.store, GUID)
        room.seed, room.world = {"mode": "singleplayer", "number": 1, "hash": "x", "version": "11.3.2"}, 0
        room.worlds = [{"world": 0, "name": "Me", "state": 6, "settings": ""}]
        rom_file = os.path.join(a.store.folder, "SMZ3-V11.3.2-1-Me.sfc")
        with open(rom_file, "wb") as f:
            f.write(bytes(0x600000))
        a.room, a.build = room, lambda r, say: rom_file
        room.attach = lambda *x: None
        a.atlas.start = lambda: None
        r = app.RoomScreen(a, room)
        a.push(r)

        def until(what):
            end = time.monotonic() + 15
            while not what() and time.monotonic() < end:
                a.tick(.01)
            self.assertTrue(what())
        cfg = lambda: open(os.path.join(a.store.game_folder(GUID), "companion.cfg")).read()
        r.play()
        until(lambda: a.emu.running)
        first = a.emu.proc
        self.assertIn('savestate_auto_load = "true"', cfg())
        resets = []
        a.emu.reset = lambda: resets.append(1)
        a.act("reset")
        self.assertEqual((len(resets), a.emu.proc), (1, first))         # the same music: only the console's button
        a.use_music("One/t", "One/t")
        a.act("reset")
        until(lambda: a.emu.proc is not first and a.emu.running)
        self.assertEqual((len(resets), a.built_music, a.music_waits(), a.anew), (1, ("One/t", "One/t"), False, False))
        self.assertIn('savestate_auto_load = "false"', cfg())           # from the title screen
        self.assertIs(a.stack[-1], r)                                   # what was open over it is closed
        second = a.emu.proc
        a.act("quit")
        until(lambda: not a.game_up)
        for _ in range(20):
            a.tick(.01)
        self.assertIs(a.emu.proc, second)                               # closed is closed
        r.play()
        until(lambda: a.emu.proc is not second and a.emu.running)
        self.assertIn('savestate_auto_load = "true"', cfg())

    def test_install_and_delete_on_the_screen(self):
        a = self.a
        a.settings["resume"] = False                                    # (else a word after each change)
        path = self.zip("New.zip", {"t-1.pcm": b"MSU1" + bytes(9), "t-101.pcm": b"MSU1" + bytes(9)})
        a.push(app.Music(a))
        a.tick(0)
        self.assertIn("Install", words(a))
        tap(a, "r:1")
        a.tick(0)
        self.assertIn("New is installed", [o[3] for o in a.canvas.ops if o[0] == "t"] + [a.stack[-1].title])
        self.assertTrue(os.path.exists(path))                           # (only once it is said)
        self.assertEqual(a.chosen_music(), ("New/t", "New/t"))          # and it plays without another word
        tap(a, "yes")
        a.tick(0)
        self.assertFalse(os.path.exists(path))
        tap(a, "r:1")
        a.tick(0)
        tap(a, "r:0")
        a.built_music, a.emu.proc = a.chosen_music(), type("P", (), {"poll": lambda s: None})()
        tap(a, "r:4")
        self.assertIsInstance(a.stack[-1], app.OnePack)                 # it is playing
        a.emu.proc = None
        tap(a, "r:4")
        tap(a, "no")
        self.assertTrue(os.path.exists(os.path.join(a.music_folder(), "New")))
        tap(a, "r:4")
        tap(a, "yes")
        a.tick(0)
        self.assertEqual((os.listdir(a.music_folder()), a.chosen_music()), ([], ("", "")))
        self.assertIsInstance(a.stack[-1], app.Music)


class TitleScreen(unittest.TestCase):
    def test_the_checks(self):
        k = title.Check(0)
        k.step(0, ["Super Metroid"], True)
        k.step(9, ["Super Metroid"], True)
        self.assertIsNone(k.over)                                       # still looking
        k.step(10, ["Super Metroid"], False)
        self.assertEqual((k.over, k.good), (10, False))
        k.step(12, ["Super Metroid"], True)
        self.assertIsNone(k.over)                                       # looked for again
        k.step(13, [], True)
        self.assertIsNone(k.over)                                       # (it takes its time)
        k.step(15, [], False)
        self.assertEqual((k.over, k.good), (15, True))
        k.step(20, [], True)
        k.step(21, ["Super Metroid"], True)
        self.assertTrue(k.good)
        k.step(22, ["Super Metroid"], False)
        self.assertFalse(k.good)

    def test_it_moves_until_a_game_runs(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.tick(0)
        self.assertTrue(a.above.tops and a.above_due)
        seen = set()
        for miss in ([], ["A Link to the Past"], list(title.NAMES)):
            a.missing, a.title, born = lambda: miss, title.Title(a), time.monotonic()
            for n in range(160):                                        # eight seconds of it
                c = ui.Canvas()
                a.title.draw(c, born + n / 20)
                seen |= {o[1] for o in c.ops if o[0] == "i"}
                self.assertTrue(all(o[0] != "i" or o[1] in a.backend.images for o in c.ops))
                for o in c.ops:
                    if o[0] == "i":
                        self.assertTrue(min(o[2:6]) >= 0, o)
        self.assertLessEqual({"t.hyrule", "t.zebes", "t.ribbon", "t.across", "t.shine", "t.flash", "t.em", "t.shoot"}, seen)
        self.assertIn("v" + title.version(), "v" + open(os.path.join(HERE, "..", "VERSION")).read())
        a.game_up = True
        a.above_due = 0
        a.draw_above()
        self.assertIsNone(a.above_due)

    def test_one_dot_from_world_to_world(self):
        places = [p[2] for p in title.TOUR]
        self.assertEqual([p for p, q in zip(places, places[-1:] + places[:-1]) if p != q], [0, 1, 2, 1])
        middle = lambda p: (p[0], p[1] - title.MIDDLE[p[2]])
        for a, b in zip(title.TOUR, title.TOUR[1:] + title.TOUR[:1]):
            self.assertLess(math.dist(middle(a), middle(b)), 14)        # it never jumps
            if a[2] != 1 != b[2]:
                continue
            world = a if a[2] != 1 else b
            if a[2] != b[2]:                                            # by the house's door, and by the round one
                self.assertLess(math.dist(middle(world), (title.DOOR, None, title.RING)[world[2]]), 7)

    def test_into_zebes_without_turning_back(self):
        way = [title.TOUR[k][0] for k in range(len(title.TOUR)) if title.TOUR[k][2] == 1 and title.TOUR[k][1] > 285]
        come = next(k for k, p in enumerate(title.TOUR) if p[2] == 2)
        last = [p[0] for p in title.TOUR[come - 20:come + 8]]
        self.assertEqual(last, sorted(last, reverse=True))              # on to the left, and out of the door
        self.assertGreaterEqual(min(way), title.RING[0] - 1)

    def test_the_dot_becomes_link_and_samus_and_they_the_dot(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.little = {"t.link", "t.samus"}
        many = len(title.TOUR)

        def look(name, cell, steps):
            """-> how large it is at each step, and whether it is all light"""
            sizes, light = [], []
            for k in steps:
                c = ui.Canvas()
                a.title.traveller(c, k / 30, (0, lambda y: 0, 0), False)
                (o,) = [o for o in c.ops if o[1] == name]
                sizes.append(o[8] / cell[0])
                light.append(o[3] >= 6 * cell[1])
            return sizes, light
        for where, name, cell in ((0, "t.link", title.LINK), (2, "t.samus", title.SAMUS)):
            come = next(k for k, p in enumerate(title.TOUR) if p[2] == where)
            sizes, light = look(name, cell, [come + k + .01 for k in range(24)])
            self.assertLess(sizes[0], .4)                               # small and all light at first
            self.assertTrue(light[0] and not light[-1])
            self.assertEqual(sizes[-5:], [1] * 5)
            self.assertGreater(sum(p != q for p, q in zip(light, light[1:])), 2)
            gone = next(k for k, p in enumerate(title.TOUR) if p[2] != where and title.TOUR[k - 1][2] == where)
            sizes, light = look(name, cell, [gone - k + many + .95 for k in range(24, 0, -1)])
            self.assertEqual(sizes[:5], [1] * 5)
            self.assertLess(sizes[-1], .4)                              # and again as the door has them
            self.assertTrue(light[-1] and not light[0])
            c = ui.Canvas()
            a.title.traveller(c, (gone + many + .05) / 30, (0, lambda y: 0, 0), True)
            self.assertNotIn(name, [o[1] for o in c.ops])
        self.assertEqual({p[3] for p in title.TOUR[274 - 18:274]}, {1})     # Link looks at the house

    def test_the_words_are_in_the_middle_of_their_box(self):
        said = []

        class Pen(ui.Canvas):
            def menu(self, x, y, s, tint="g", align="l", room=None):
                said.append((s, x + (ui.menu_width(s.upper()) / 2 if align == "l" else 0)))
        for good, word in ((True, "Ready"), (False, "Not found")):
            for i, name in enumerate(("Super Metroid", "Link to the Past")):
                k = type("K", (), {"i": i, "since": 0, "over": 4, "good": good})
                a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
                said.clear()
                t = title.Title(a)
                pen, panel = Pen(), t.panel
                t.panel = lambda c, x, y, w, h, key, draw: draw(pen)
                t.check(pen, k, 9, 9)
                about = (18, 326)[i] + (52 + 296) / 2
                self.assertTrue({name, word} <= {s for s, _ in said}, said)
                for s, at in said:
                    if s in (name, word):
                        self.assertAlmostEqual(at, about, delta=1)

    def test_the_app_opens_out_of_the_dark(self):
        said = []

        class Panels(Null):
            hold = False

            def present(self, top, bottom, over=(), above=()):
                said.append(("held" if self.hold else "shown", bool(top), bool(bottom)))

            def iris(self, seconds, closes, stop):
                said.append(("closes" if closes else "opens", stop()))
        with unittest.mock.patch.object(app.App, "find_roms", lambda s, again=False: said.append("looks")):
            a = app.App(store.Store(tempfile.mkdtemp()), Panels(), emu.Emulator(), [], True)
            self.assertEqual(said, [])                                  # nothing else is begun before it is open
            a.tick(0)
            self.assertEqual(said[:3], [("held", True, True), ("opens", False), "looks"])
            self.assertEqual(said[3], ("shown", True, True))
            self.assertLess(time.monotonic() - a.title.born, 1)
            a.tick(0)
            self.assertEqual(said.count("looks"), 1)
            a.screen.back()
            a.tick(0)
            self.assertIsInstance(a.screen, app.Ask)
            said.clear()
            tap(a, "yes")
            self.assertEqual(said, [("held", True, True), ("closes", False)])
            self.assertTrue(a.quit and len(a.stack) == 1)
            a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [], True)
            a.tick(0)                                                   # (a panel that can't)
            a.leave()
            self.assertTrue(a.quit)

    def test_nothing_else_in_the_warp(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.little, a.missing, a.finding = {"t.link", "t.samus"}, lambda: [], False
        born = a.title.born
        for n in range(240):                                            # from the start, while Link walks about
            c = ui.Canvas()
            a.title.draw(c, born + n / 30)
            lights = [(o[6] + o[8] / 2, o[7] + o[9] / 2) for o in c.ops if o[0] == "i" and o[1] in ("t.glow", "t.small")]
            self.assertFalse([p for p in lights if 325 < p[0] < 490 and 150 < p[1] < 345])

    def test_link_is_himself_from_the_start(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.missing, a.finding, seen = lambda: [], True, []
        a.title.traveller = lambda c, t, moved, behind: seen.append(t)
        look = lambda t: a.title.draw(ui.Canvas(), a.title.born + t)
        look(1)
        a.finding = False                                               # found, and his picture isn't there yet
        look(4)
        self.assertEqual(seen, [])
        a.show_little({"t.link": (1, 1, bytes(4))})
        look(5)
        look(6)
        self.assertEqual([round(t, 3) for t in seen], [0, 0, 1, 1])     # then he comes out of the house
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.title.traveller = lambda c, t, moved, behind: seen.append(t)
        seen.clear()
        a.have_little({})                                               # without that game there is only the light
        a.title.draw(ui.Canvas(), a.title.born + 2)
        self.assertEqual(seen, [0, 0])

    def test_the_little_ones_are_drawn_link_first(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        end = time.monotonic() + 9
        while not a.settled and time.monotonic() < end:                 # its own look for the games is over
            a.tick(.01)
        posted, a.settled = [], False
        a.post = posted.append
        a.store.roms = {"sm": ("sm", None), "z3": ("z3", None)}
        read, make, asked = app.rom.read_game, players.little, []
        app.rom.read_game = lambda k, _: ("", k)
        a.work = lambda fn, done, fail: done(fn())
        players.little = lambda sm, z3: asked.append((sm, z3)) or {"t.link" if z3 else "t.samus": (1, 1, bytes(4))}
        try:
            a.make_little()
        finally:
            app.rom.read_game, players.little = read, make
        self.assertEqual(asked, [(None, "z3"), ("sm", None)])
        self.assertEqual((a.little, a.settled, a.sketching), (set(), True, False))
        posted[0]()
        self.assertEqual((a.little, sorted(a.pictures)), ({"t.link"}, ["t.link"]))
        self.assertEqual(app.App(store.Store(a.store.folder), Null(), emu.Emulator(), []).little, {"t.link"})    # kept already
        posted[1]()
        self.assertEqual(a.little, {"t.link", "t.samus"})

    def test_volume_and_brightness_show_in_the_bar(self):
        name, real = os.path.join(tempfile.mkdtemp(), "osd"), levels.FILE
        self.addCleanup(setattr, levels, "FILE", real)
        levels.FILE = name

        def press(text):                                                # as Banana OS does it
            with open(name + ".new", "w") as f:
                f.write(text)
            os.rename(name + ".new", name)
        press("volume 40\n")
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        seen = lambda: (a.tick(0), a.draw(), [o[3] for o in a.over if o[0] == "t"])[-1]
        self.assertEqual(seen(), [])                                    # from before the start
        for text, says in (("volume 45", ["45%"]), ("volume 0", ["Muted"]), ("brightness 8", ["8%"])):
            press(text + "\n")
            self.assertEqual(seen(), says)
        a.level_until = 0
        self.assertEqual(seen(), [])
        for text in ("", "volume", "volume x", "else 3", "volume 1 2"):
            press(text)
            self.assertEqual(seen(), [], text)
        os.unlink(name)
        self.assertEqual(seen(), [])

    def test_the_tunnels_shapes_come_with_the_app(self):
        kept, voyage._shapes = voyage._shapes, {}
        try:
            voyage.load()
            packed, voyage._shapes = voyage._shapes, {}
            self.assertEqual(sorted(packed), sorted({k[0] for k in voyage.KINDS.values()}))
            for name in packed:
                self.assertEqual(voyage.shape(name), packed[name], name)
        finally:
            voyage._shapes = kept

    def test_the_page_beneath_the_tunnel_waits(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.draw()
        a._clock = lambda now: 0
        drawn, real = [], a.draw
        a.draw = lambda: drawn.append(1) or real()
        now = time.monotonic()
        a.launch = launch.Launch(now)
        a.spread(now, a._launch)
        for _ in range(3):
            a.tick(0)
        self.assertEqual(len(drawn), 0)                                 # it opens over the page as it was last seen
        self.assertTrue(a.backend.rush and any(o[0] == "v" for o in a.over))
        a.launch.began = now - 1                                        # all is covered
        for _ in range(5):
            a.dirty = True
            a.tick(0)
        self.assertEqual((len(drawn), a.dirty, a.backend.rush), (0, True, True))
        a.launch.ends = time.monotonic()                                # it will open: the page is there by then
        a.tick(0)
        self.assertEqual(len(drawn), 1)

    def test_the_menus_music_leaves_the_speaker_to_the_game(self):
        said = []

        class Sound:
            want = lambda self, level: said.append(level) if level not in said else None
            hold = lambda self, wait=2: said.append("hold" if wait else "fades")
            free = lambda self: said.append("free")
            close = lambda self: said.append("close")
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.sound, room = Sound(), sync.Room(a.store, "f" * 32)
        a.room, a.make_border, a.with_music = room, lambda: None, lambda room, path: path
        path = os.path.join(a.store.folder, "seed.sfc")
        with open(path, "wb") as f:
            f.write(bytes(0x600000))
        a.build = lambda room, say: said.append("built") or path
        a.emu.start = lambda *x: (_ for _ in ()).throw(app.emu_mod.EmuError("no"))
        a.backend.lease, a.backend.leased, a.backend.unlease = (lambda: None,) * 3
        read, app.logic.read_seed = app.logic.read_seed, lambda f: said.append("read") or type("Rules", (), {})()
        self.addCleanup(setattr, app.logic, "read_seed", read)
        a.work = lambda fn, done=None, fail=None: done(fn())
        a.tick(0)
        failed = []
        a.play(lambda text: None, failed.append)                        # a start that goes wrong
        self.assertEqual((said, len(failed)), ([2, "built", "fades", "read", "hold", "free"], 1))
        a.push(app.Settings(a))
        for name in ("Quiet", "Off", "Loud", "Medium"):
            a.set("menu_music", (a.settings["menu_music"] - 1) % 4)
            a.draw()
            self.assertIn(name, words(a))
        a.shutdown()
        self.assertEqual(said[-1], "close")

    def test_play_pressed_twice_starts_one_game(self):
        """the second press comes before the page is drawn anew: it would take the top screen from the first one's game"""
        a, r, room = screen(music="One/t")
        a.game_up, a.emu.proc = False, None
        path, did, up = os.path.join(a.store.folder, "seed.sfc"), [], []
        with open(path, "wb") as f:
            f.write(bytes(0x600000))
        os.makedirs(os.path.join(a.music_folder(), "One"))
        for n in range(1, 40):
            with open(os.path.join(a.music_folder(), "One", "t-%d.pcm" % n), "wb") as f:
                f.write(b"MSU1" + bytes(8))
        a.build = lambda room, say: did.append("built") or path
        a.make_bird, a.make_glass, ready = lambda path: None, lambda: None, voyage.ready
        voyage.ready = lambda: None                     # (they take their time)
        self.addCleanup(setattr, voyage, "ready", ready)

        def lease():                                    # (the screen can be lent once)
            if up:
                raise OSError(0, "The top screen can't be lent to the game")
            up.append(1)
        a.backend.lease, a.backend.leased = lease, lambda: None
        a.backend.unlease = lambda: did.append("taken back") or up.clear()
        a.emu.start = lambda rom, *x: did.append(os.path.basename(os.path.dirname(rom))) or setattr(a.emu, "proc", type(
            "P", (), {"poll": lambda s: None, "stdin": None, "returncode": 0})())
        real = app.logic.read_seed, app.music.knows
        app.logic.read_seed, app.music.knows = lambda f: type("Rules", (), {"marks": {}})(), lambda rom: True
        self.addCleanup(setattr, app.logic, "read_seed", real[0])
        self.addCleanup(setattr, app.music, "knows", real[1])
        self.addCleanup(app.music.clear)
        for _ in range(3):
            r.play()
        self.assertTrue(until(a, lambda: "smz3ds-music" in did and a.game_up))
        until(a, lambda: False, .5)
        self.assertEqual((did, a.no_music), (["built", "smz3ds-music"], ""))
        # what lies there and can't go is no reason to do without the music
        clear, app.music.clear = app.music.clear, lambda: None
        try:
            again = app.music.lend(path, {1: path})
        finally:
            app.music.clear = clear
        self.assertTrue(os.path.exists(again) and os.path.dirname(again) != app.music.spot())
        app.music.clear()
        self.assertFalse(os.path.exists(again) or os.path.exists(app.music.spot()))

    def test_every_start_looks_for_the_games_itself(self):
        class Sums:                                     # two files that pass for the games
            sm, z3 = b"s" * rom.SM_SIZE, b"z" * rom.Z3_SIZE
        real = rom.SM_MD5, rom.Z3_MD5
        rom.SM_MD5, rom.Z3_MD5 = (hashlib.md5(d).hexdigest() for d in (Sums.sm, Sums.z3))
        roms, keep = tempfile.mkdtemp(), tempfile.mkdtemp()
        put = lambda name, d: open(os.path.join(roms, name), "wb").write(d)

        def start():
            a = app.App(store.Store(keep), Null(), emu.Emulator(), [roms])
            a.atlas.start = lambda: None
            self.assertEqual((len(a.missing()), a.lacking()), (2, []))  # nothing is taken for granted
            a.draw()
            self.assertFalse({"new", "join"} & {h["key"] for h in a.canvas.hits})
            self.assertIn("Waiting for the game scan", words(a))        # (and nothing said to be gone yet)
            self.assertFalse([h for h in a.canvas.hits if 144 <= h["box"][1] < 412])
            return a

        def wait(a):
            end = time.monotonic() + 20
            while (a.finding or not a.settled) and time.monotonic() < end:
                a.tick(.01)
            a.draw()
            return {h["key"] for h in a.canvas.hits}
        try:
            put("a.sfc", Sums.sm), put("b.smc", Sums.z3)
            a = start()
            self.assertLessEqual({"new", "join", "home:0"}, wait(a))
            self.assertEqual(sorted(store.Store(keep).known), ["sm", "z3"])
            os.remove(os.path.join(roms, "b.smc"))                      # gone before the next start
            a = start()
            keys = wait(a)
            self.assertEqual(a.lacking(), ["A Link to the Past"])
            self.assertFalse({"new", "join", "home:0", "home:1"} & keys)
            self.assertLessEqual({"again", "settings", "credits", "exit"}, keys)
            self.assertIn("Zelda no Densetsu: Kamigami no Triforce", words(a))
            self.assertIn("roms/snes", " ".join(words(a)))
            a.title.checks[1].since = a.title.checks[1].over = None
            for t in (0, 9):
                a.title.checks[1].step(100 + t, a.missing(), a.finding)
            self.assertFalse(a.title.checks[1].good)
            put("c.sfc", Sums.z3)                                       # and there again
            tap(a, "again")
            self.assertLessEqual({"new", "join", "home:0"}, wait(a))
            os.remove(os.path.join(roms, "c.sfc"))                      # taken away while the app runs: a build notices
            a.store.games["f" * 32] = {}
            room = sync.Room(a.store, "f" * 32)
            room.seed, room.patch = {"version": "11.3.2", "number": 1, "hash": "x"}, lambda: b"p"
            with self.assertRaisesRegex(rom.RomError, "moved or changed"):
                a.build(room, lambda text: None)
            wait(a)
            a.tick(0)
            wait(a)
            self.assertEqual(a.lacking(), ["A Link to the Past"])
        finally:
            rom.SM_MD5, rom.Z3_MD5 = real

    def test_the_little_ones_are_kept(self):
        keep = tempfile.mkdtemp()
        a = app.App(store.Store(keep), Null(), emu.Emulator(), [])
        self.assertEqual(a.little, set())
        a.show_little({"t.link": (1, 1, b"abcd")})
        a.show_little({"t.samus": (1, 1, b"efgh")}, "abc")
        a = app.App(store.Store(keep), Null(), emu.Emulator(), [])      # no game is there any more
        self.assertEqual((a.little, a.pictures["t.link"]), ({"t.link", "t.samus"}, (1, 1, b"abcd")))
        self.assertEqual(a.source, {"t.link": "own", "t.samus": "abc"})     # (made again out of what was played since)
        end = time.monotonic() + 9
        while not a.settled and time.monotonic() < end:
            a.tick(.01)
        self.assertEqual((a.little, len(a.lacking())), ({"t.link", "t.samus"}, 2))
        with open(os.path.join(keep, players.KEPT), "wb") as f:
            f.write(b"broken")
        self.assertEqual(app.App(store.Store(keep), Null(), emu.Emulator(), []).little, set())

    def test_the_little_ones_out_of_a_built_seed(self):
        keep, real, asked = tempfile.mkdtemp(), players.little, []
        path = os.path.join(keep, "seed.sfc")
        with open(path, "wb") as f:
            f.write(b"both")

        def little(sm, z3, built=None, only=None):
            asked.append((built and built.read(), only))
            return {only: (1, 1, b"abcd")} if built else {}
        players.little = little
        try:
            s = store.Store(keep)
            s.games["f" * 32] = {"rom": path}
            s.games["e" * 32] = {"rom": path + ".gone"}
            a = app.App(s, Null(), emu.Emulator(), [])                  # neither game on the card
            end = time.monotonic() + 9
            while (a.finding or a.sketching or not a.settled) and time.monotonic() < end:
                a.tick(.01)
        finally:
            players.little = real
        self.assertEqual(asked, [(b"both", "t.link"), (b"both", "t.samus")])     # once each, not again and again
        self.assertEqual((a.little, set(a.source)), ({"t.link", "t.samus"},) * 2)

    def test_the_little_ones_are_those_of_the_seed_played_last(self):
        keep, real, read, asked = tempfile.mkdtemp(), players.little, app.rom.read_game, []

        def little(sm, z3, built=None, only=None):
            asked.append(built.read().decode() if built else "own")
            return {} if asked[-1] == "bad" else {only or ("t.link" if z3 else "t.samus"): (1, 1, asked[-1].ljust(4).encode())}
        s = store.Store(keep)
        for n, (name, played) in enumerate((("old", 5), ("new", 9), ("bad", 0))):
            with open(os.path.join(keep, name), "wb") as f:
                f.write(name.encode())
            s.games["%x" % n * 32] = {"rom": os.path.join(keep, name), "rom_key": "k", "played": played}
        players.little, app.rom.read_game = little, lambda k, _: ("", k)
        try:
            a = app.App(s, Null(), emu.Emulator(), [])
            a.finding, a.store.roms = False, {"sm": ("sm", None), "z3": ("z3", None)}
            a.work = lambda fn, done=None, fail=None: done(fn())

            def shows():
                asked.clear()
                a.sketching, a.store.roms = False, {"sm": ("sm", None), "z3": ("z3", None)}
                a.make_little()
                while not a.jobs.empty():
                    a.jobs.get()()
                return {p[2].decode().strip() for p in a.pictures.values()}, len(asked)
            self.assertEqual(shows(), ({"new"}, 2))
            self.assertEqual(shows(), ({"new"}, 0))                     # nothing changed: not made again
            again = app.App(s, Null(), emu.Emulator(), [])
            self.assertEqual(again.source, a.source)                    # nor after the next start of the app
            s.games["0" * 32]["played"] = 10
            self.assertEqual(shows(), ({"old"}, 2))                     # another seed is played
            s.games["1" * 32]["played"] = 11
            self.assertEqual(shows(), ({"new"}, 2))                     # and the first again
            s.games["1" * 32]["rom_key"] = "other sprites"
            self.assertEqual(shows(), ({"new"}, 2))
            s.games["2" * 32]["played"] = 12
            self.assertEqual(shows(), ({"new"}, 4))                     # one that can't be read: the one before
            for g in s.games.values():
                g.pop("rom")
            self.assertEqual(shows(), ({"own"}, 2))                     # none is left: the games themselves
        finally:
            players.little, app.rom.read_game = real, read

    def test_the_bars_fill_once_and_wait(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        k, far = title.Check(0), []
        for n in range(400):                                            # twenty seconds of looking
            c = ui.Canvas()
            k.step(100 + n / 20, ["Super Metroid"], True)
            a.title.check(c, k, 100 + n / 20, n / 20)
            clips = [o[3] for o in c.ops if o[0] == "c"]
            far.append(max(clips, default=0))
        self.assertIsNone(k.over)
        self.assertEqual(far, sorted(far))                              # never back, never from the start again
        self.assertEqual(far[-1], 296)
        still = []
        for n in range(60):                                             # full: not a thing in it moves any more
            c = ui.Canvas()
            a.title.check(c, k, 121 + n / 20, 21 + n / 20)
            still.append(c.ops)
        self.assertTrue(all(o == still[0] for o in still))
        k.step(125, [], True)
        self.assertTrue(k.good)

    def test_the_scan_says_how_far_it_is(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.finding, a.scanned = True, (40, 312)
        a.draw()
        self.assertIn("40 of 312 ROM files checked", words(a))
        a.finding = False
        a.looked = True
        a.draw()
        self.assertNotIn("Waiting for the game scan", words(a))

    def test_no_dot_in_a_world_without_its_game(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        for at, p in enumerate(title.TOUR):
            c = ui.Canvas()
            a.title.traveller(c, (at + .1) / 30, (0, lambda y: 0, 0), p[2] == 1)
            if p[2] != 1:
                self.assertEqual(c.ops, [])
        a.title.out, a.title.last = 0, a.title.born + 3                 # his picture comes while he'd be under way
        a.title.came({"t.samus"})
        self.assertEqual(a.title.out, 0)
        a.title.came({"t.link"})
        self.assertIsNone(a.title.out)                                  # he comes out of the house

    def test_a_little_link_and_samus(self):
        self.assertEqual(players.little(None, None), {})
        self.assertEqual(players.little(bytes(0x300000), bytes(0x8000)), {})    # (not what it should be)
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        for little in (set(), {"t.link"}, {"t.link", "t.samus"}):
            a.little = little
            for at, (x, y, where, row, n) in enumerate(title.TOUR):
                c, t = ui.Canvas(), (at + .1) / 30
                a.title.traveller(c, t, (0, lambda y: 0, 0), where != 1)
                self.assertEqual(c.ops, [])                             # it is drawn once
                a.title.traveller(c, t, (0, lambda y: 0, 0), where == 1)
                seen = {o[1] for o in c.ops if o[0] == "i"} - {"t.glow", "t.small", "em.z"}
                self.assertEqual(seen, little & {("t.link", "", "t.samus")[where]})
                for o in c.ops:
                    if o[1] in little:                                  # a picture of its sheet
                        w, h = (4 * 14, 12 * 20) if o[1] == "t.link" else (10 * 32, 12 * 32)
                        self.assertTrue(o[2] + o[4] <= w and o[3] + o[5] <= h)
        a.title.traveller(c, 1e6, (0, lambda y: 0, 0), False)           # and after many rounds

    def test_the_battery_before_a_game(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        every = [app.Home(a), app.Donate(a), app.Credits(a), app.Settings(a), app.Look(a), app.Music(a), app.Emu(a), app.Keys(a), app.NewGame(a),
                 app.Keyboard(a, "Find", "", print), app.Ask(a, "Delete it?", "", "Delete", print),
                 app.Choose(a, "Link's sprite", [("Link %d" % i, i) for i in range(60)], 3, print)]
        for s in every:
            a.stack[1:] = [s]
            for power in (None, (64, False)):
                a.power, a.power_at = power, time.monotonic() + 99
                a.draw()
                self.assertEqual("64%" in words(a), bool(power), type(s).__name__)
                self.assertTrue(all(o[1] > ui.W - 92 for o in a.canvas.ops if o[0] == "t" and o[3] == "64%"))   # at the right
                self.assertNotIn("64%", [o[3] for o in a.above.ops + a.above.over() if o[0] == "t"])    # only below

    def test_a_coffee_for_who_made_it(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.draw()
        self.assertNotEqual(a.canvas.hits[0]["key"], "coffee")          # the pad starts at the games
        tap(a, "coffee")
        self.assertIsInstance(a.stack[-1], app.Donate)
        a.draw()
        self.assertIn("Thanks for all the support!", " ".join(words(a)))
        self.assertEqual(a.stack[-1].code, app.qr.encode(credits.DONATE))
        self.assertTrue(credits.DONATE.startswith("https://www.paypal.com/donate/?hosted_button_id="))
        a.on_key(304, True)

    def test_the_credits(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.draw()
        boxes = [a.canvas.box(next(h for h in a.canvas.hits if h["key"] == k)) for k in ("settings", "credits", "coffee", "exit")]
        for (x, _, w, _), (x2, *_) in zip(boxes, boxes[1:]):
            self.assertLessEqual(x + w, x2)                             # side by side
        self.assertLessEqual(boxes[-1][0] + boxes[-1][2], ui.W - 12)
        tap(a, "credits")
        s, seen, last = a.stack[-1], set(), -1
        self.assertIsInstance(s, app.Credits)
        a.on_key(545, True)                                          # the first press only shows where the pad is
        while a.scroll["credits"] != last:                              # all the way down with the pad
            last = a.scroll["credits"]
            a.draw()
            seen |= {o[3] for o in a.canvas.ops if o[0] == "t"}
            a.on_key(545, True)
            a.draw()
        seen = " ".join(seen)
        for _, _, what in credits.PARTS:
            for one in what:
                for name in one if len(one) > 2 else one[1].split(", "):
                    self.assertTrue(all(word in seen for word in name.split()), name)
        self.assertEqual(credits.PARTS[0], ("SMZ3-DS", "both", (("App", "studleylemon"), ("Title art", "studleylemon"))))
        for kind, text, _ in s.lines:
            if kind in ("part", "games"):
                self.assertTrue(all(ui.menu_width(t.upper()) for t in ([text] if kind == "part" else text)), text)
        s.tab(-99)
        a.draw()
        self.assertEqual(a.scroll["credits"], 0)
        s.back()
        self.assertIsInstance(a.stack[-1], app.Home)

    def test_no_battery_on_a_finished_game(self):
        a, r, room = screen()
        a.power, a.power_at, a.game_up = (64, False), time.monotonic() + 99, False
        room.g["end"] = collections.defaultdict(lambda: 7, {"at": 1.7e9, "places": [100, 90]})
        s = app.End(a, room)
        a.push(s)
        for i in range(len(s.pages.names)):
            s.pages.go(i)
            a.draw()
            self.assertNotIn("64%", words(a))

    def test_play_ends_with_a_celebration(self):
        a, r, room = screen()
        keys = lambda: {h["key"] for h in a.canvas.hits}
        end = room.g["end"] = collections.defaultdict(lambda: 7, {"at": 1.7e9, "places": ["100/216", "90/100"], "mail": 0})
        r.show_end()                                            # (looked at later: there is nothing to end)
        a.tick(0)
        self.assertNotIn("leave", keys())
        a.pop()
        room.credits, closed = end, []
        a.tick(0)
        a.tick(0)
        self.assertIsInstance(a.screen, app.End)
        for i in range(4):                                      # on each of its pages, and nothing lies on another
            tap(a, "end:%d" % i)
            row = sorted(a.canvas.box(h) for h in a.canvas.hits if a.canvas.box(h)[1] == 434)
            self.assertEqual(len(row), 6)
            for (x, _, w, _), (x2, *_) in zip(row, row[1:]):
                self.assertLessEqual(x + w, x2)
            self.assertLessEqual(row[-1][0] + row[-1][2], ui.W - 12)
            self.assertFalse([w for w in words(a) if w.endswith("…") or w.endswith("...")])
        a.emu.stop = lambda *_: closed.append(1)
        tap(a, "leave")
        self.assertIs(a.screen, r)
        self.assertIsInstance(a.voyage, finale.Finale)
        until = time.monotonic() + 2
        while not closed and time.monotonic() < until:
            time.sleep(.01)
        self.assertEqual((closed, a.leaving), ([1], True))
        v = a.voyage
        v.began -= finale.LEAST + 1                             # the game takes its time: it goes on
        a.tick(0)
        self.assertIsNone(v.ends)
        a._game_ended()
        a.tick(0)
        self.assertIsNotNone(v.ends)
        v.ends -= 1
        a.dirty = True
        a.tick(0)
        self.assertIsNone(a.voyage)
        self.assertIn("play", keys() | {"play"} if a.lacking() else keys())
        v = finale.Finale(0, end, "Boots Bow Lamp Sword")       # it can't stay for ever
        v.step(finale.MOST - 1, True)
        self.assertIsNone(v.ends)
        v.step(finale.MOST + 1, True)
        self.assertIsNotNone(v.ends)
        for i in range(140):                                    # every picture can be drawn, and keeps to the panel
            t, c, v = i * .05, ui.Canvas(), finale.Finale(0, end, "Boots Bow Lamp Sword")
            v.ends = 6 if t > 6 else None
            self.assertEqual(v.draw(c, t), t < 6 + voyage.ENDS)
            a.backend.present(None, c.ops)

    def test_one_height_in_the_top_line(self):
        a, r, room = screen()
        a.power, a.power_at = (64, False), time.monotonic() + 99
        r.spoiler, r.steps = [], []
        pages = [(r, page, opened) for page in range(5) for opened in (False, True)] + \
            [(p, 0, False) for p in (app.Settings(a), app.Music(a), app.Keys(a), app.Look(a), app.Emu(a),
                                     app.Choose(a, "Link's sprite", [("Link %d" % i, i) for i in range(60)], 0, print))]
        for s, page, r.spoiler_open in pages:
            a.stack[2:] = [] if s is r else [s]
            r.page = page
            a.draw()
            line = [a.canvas.box(h) for h in a.canvas.hits if h["key"] not in ("route",) and a.canvas.box(h)[1] < 44]
            self.assertTrue(line)
            for _, y, _, h in line:
                self.assertEqual((y, h), (app.TOP, app.TALL), (type(s).__name__, page))

    def test_one_gap_between_the_buttons(self):
        a, r, room = screen()
        a.power, a.power_at = (64, False), time.monotonic() + 99
        room.worlds = [dict(w, settings='{"keyshuffle":"keysanity"}') for w in room.worlds]     # (all five views)
        r.spoiler, r.steps = [], []

        def look(name, gaps, y, h):
            a.dirty = True
            a.tick(0)
            row = sorted({(b[0], b[0] + b[2]) for b in map(a.canvas.box, (
                x for x in a.canvas.hits if x["key"] not in ("route", "tools"))) if (b[1], b[3]) == (y, h)})
            for (_, end), (start, _) in list(zip(row, row[1:]))[:gaps]:
                self.assertAlmostEqual(start - end, app.GAP, 3, "%s: %s" % (name, row))
            return row
        self.assertEqual(look("top", 9, app.TOP, app.TALL)[0][0], 12 + 84 + app.GAP)
        for view in "zs":
            r.map.game(view)
            row = look("map", 9, 50, 36)
            self.assertEqual((row[0][0], row[-1][1], len(row)), (12, 628, 5))
        row = look("tools", 0, 362, 60)
        gaps = [b[0] - e[1] for e, b in zip(row, row[1:])]              # (the slot's arrows touch; without a state there is no Load)
        self.assertEqual((gaps[:2], set(gaps[2:])), ([0, app.GAP], {app.GAP, 64 + 2 * app.GAP}))
        self.assertEqual(row[-1][1] + app.GAP, 608)                     # (where the row's tab is)
        r.go(1)
        look("views", 4, app.TOP, app.TALL)
        r.spoiler_open = True
        r.go(3)
        look("spoiler", 9, app.TOP, app.TALL)
        self.assertEqual([look("refine", 9, 50, 42)[k][k and 1] for k in (0, -1)], [12, 628])
        r.gear = True
        r.go(1)
        r.gear = True
        look("settings", 9, 58, 86)
        a.push(app.Keyboard(a, "Find", "", print))
        look("letters", 9, 166, 56)

    def test_a_tap_on_play_goes_off(self):
        a, r, room = screen()
        a.game_up, a.emu.proc, r.play, a.missing, tapped = False, None, lambda: tapped.append(1), lambda: [], []
        look = lambda: (a.draw(), [o for o in a.canvas.ops if o[0] == "g" and o[5] == "#FFD95A"])[1]
        self.assertFalse(look())
        a.pressed = "play"
        self.assertTrue(look())
        a.pressed, r.busy = None, "Building"
        self.assertTrue(look())                                         # a short tap shows too
        self.assertTrue(a.due)                                          # and it ends by itself
        next(h for h in a.canvas.hits if h["key"] == "play")["fn"]()
        self.assertFalse(tapped)                                        # not started twice
        a.title.struck -= 1
        self.assertFalse(look())
        self.assertIn("Building", words(a))

    def test_from_play_to_the_map(self):
        room = type("R", (), {"where": None, "resting": None, "menu_at": None})()
        new = lambda: launch.Launch(100)
        k = new()
        k.step(101, "Building the game", False, room, False)
        k.step(160, "Building the game", False, room, False)
        self.assertIsNone(k.ends)        # however long that takes
        k.step(161, "", True, room, True)
        k.step(170, "", True, room, True)
        self.assertIsNone(k.ends)                                       # it runs, but doesn't say where they are
        room.where = {"g": "z"}
        k.step(171, "", True, room, False)
        self.assertIsNone(k.ends)                                       # the maps aren't there yet
        k.step(172, "", True, room, True)
        self.assertEqual(k.ends, 172)
        k = new()
        k.step(100.5, "", True, room, True)
        self.assertEqual(k.ends, 100 + launch.LEAST)                    # not over before one sees it
        k = new()
        k.step(101, "", True, room, False)
        k.step(102 + launch.MAPS, "", True, room, False)
        self.assertTrue(k.ends)                                         # maps that never come
        room.where, room.menu_at = None, 90
        k = new()
        k.step(105, "", True, room, True)
        self.assertIsNone(k.ends)
        k.step(106 + launch.MENU, "", True, room, True)
        self.assertTrue(k.ends)                                         # the game waits at its own menu
        room.menu_at = None
        k = new()
        k.step(105, "", True, room, True)
        k.step(106 + launch.MOST, "", True, room, True)
        self.assertTrue(k.ends)                                         # a game that says nothing
        k = new()
        k.step(105, "Building the game", False, room, True)
        k.step(105.5, "", False, room, True)
        self.assertEqual(k.ends, 105.5)                                 # it couldn't be started
        k = new()
        k.step(105, "", True, room, True)
        k.step(106, "", False, room, True)
        self.assertEqual(k.ends, 106)                                   # it closed again
        k = new()
        k.up = 101
        for n in range(400):
            now = 100 + n / 30
            k.ends = 110 if now >= 110 else None
            c = ui.Canvas()
            more = k.draw(c, now)
            self.assertEqual(more, now < 110 + launch.ENDS)
            self.assertTrue(all(min(o[2:6]) >= 0 for o in c.ops if o[0] == "i"))
            self.assertTrue(k.covers(now) or now < 100.5 or now >= 110)

    def test_waiting_for_the_game_to_be_started(self):
        room = type("R", (), {"where": None, "resting": None, "idles": False, "entered": 0})()
        new = lambda: launch.Wait(100, 5)
        w = new()
        self.assertIsNone(w.step(160, "Building the game", False, room, 5))
        self.assertEqual(w.words("Building the game", room), ("Getting Ready", "Building the game"))
        self.assertEqual(w.step(160, "", False, room, 5), "end")        # it couldn't be started
        w.step(161, "", True, room, 5)
        room.idles = True
        self.assertIsNone(w.step(900, "", True, room, 5))               # as long as they like
        self.assertIsNone(w.words("", room))
        room.resting = where.PICK
        room.idles, room.entered = False, 901
        self.assertEqual(w.step(901, "", True, room, 5), "enter")
        self.assertEqual(w.step(901, "", True, room, 6), "end")         # by a slot: they are there at once
        w, room.entered, room.where = new(), 99, {"g": "z"}             # (what was before the reset)
        self.assertIsNone(w.step(101, "", True, room, 5))
        self.assertEqual(w.step(102 + w.LOST, "", True, room, 5), "end")
        room.where, w = None, new()
        self.assertIsNone(w.step(101, "", True, room, 5))
        self.assertEqual(w.step(102 + w.SILENT, "", True, room, 5), "end")
        q = launch.Quick(100)
        self.assertLess(q.ends + q.OPENS, 100.7)
        self.assertEqual([q.covers(t) for t in (100.1, 100.25, 100.4)], [False, True, False])
        self.assertEqual([q.has_shut(t) for t in (100.1, 100.25, 100.4)], [False, True, True])     # (a slow moment)
        self.assertLess(3 * ui.menu_width("GETTING READY"), app.W - 60)
        for n in range(300):                                            # alone, the two stay in their box
            c = ui.Canvas()
            w.draw(c, 100 + n / 7, 50, 306, None)
            self.assertFalse([o for o in c.ops if o[0] == "t" or o[1] == "letters"])
            for o in c.ops:
                if o[0] == "i" and o[1].startswith("em."):
                    self.assertTrue(o[6] >= 18 and o[6] + o[8] <= 622 and o[7] >= 56 and o[7] + o[9] <= 350, o)

    def test_a_reset_waits_and_then_enters(self):
        a, r, room = screen()
        a.emu.reset = lambda: None
        room.where, room.items = {"g": "z", "w": 0, "x": 120, "y": 130}, None
        r.go(2)
        a.act("reset")
        self.assertIsInstance(a.launch, launch.Quick)
        self.assertEqual(r.page, 0)
        a.tick(0)
        self.assertFalse(a.wait.shown)                                  # the map stays until it is out of sight
        a.launch.began -= .25
        a.launch.ends -= .25
        a.tick(0)
        self.assertTrue(a.wait.shown)
        a.launch.began -= 2
        a.launch.ends -= 2
        a.hot, a.dirty = None, True
        a.tick(0)
        a.tick(0)
        self.assertIsNone(a.launch)
        self.assertEqual(len([o for o in a.over if o[0] == "i" and o[1] in ("em.s", "em.z")]), 2)
        self.assertIn("slot_up", [h["key"] for h in a.canvas.hits])
        self.assertNotIn("places", [h["key"] for h in a.canvas.hits])
        room.where, room.idles, room.crossing = None, True, "s"
        a.tick(0)
        self.assertIsNone(a.voyage)                                     # one way at a time
        room.idles, room.entered = False, time.monotonic()
        a.tick(0)
        self.assertIsInstance(a.launch, launch.Launch)
        self.assertTrue(a.wait and a.launch.chosen)
        a.launch.began -= 1
        a.tick(0)
        self.assertIsNone(a.wait)                                       # the map lies beneath now
        room.resting = where.PICK                                       # (left over from the choice)
        a.tick(0)
        self.assertIsNone(a.launch.ends)
        room.resting, room.where = None, {"g": "z", "w": 0, "x": 120, "y": 130}
        a.tick(0)
        self.assertTrue(a.launch.ends)
        a.launch = None                                                 # a slot loaded at the title: no more to see
        a.act("reset")
        a.launch, a.wait.shown, room.idles = None, True, True
        a.tick(0)
        room.idles = False
        a.emu.loads += 1
        a.tick(0)
        self.assertTrue(a.wait is None and a.launch is None)

    def test_the_tutorial_ends_as_the_game_starts(self):
        a, r, room = screen()
        a.emu.reset = lambda: None
        keys = lambda: [h["key"] for h in a.canvas.hits]

        def wait(step):
            a.launch, a.voyage = None, None
            room.where, room.idles, room.entered, room.resting = None, True, 0, None
            a.wait, a.dirty = launch.Wait(time.monotonic(), a.emu.loads, True), True
            r.go(0)
            a.tick(0)
            tap(a, "tour")
            r.step_tour(step)
            a.dirty = True
            a.tick(0)
            self.assertIn("tour:next", keys())
        for step in (0, 14, 99):                                        # the first, one of another page, the settings
            wait(step)
            room.idles, room.entered = False, time.monotonic()
            a.tick(0)
            self.assertIsInstance(a.launch, launch.Launch)
            self.assertIsNotNone(r.tour)                                # there until the tunnel covers it
            a.launch.began -= launch.OPENS + .1
            a.tick(0)
            self.assertEqual((r.tour, r.page, r.gear, a.wait), (None, 0, False, None))
            self.assertTrue(a.launch.covers(time.monotonic()))
            room.where = {"g": "z", "w": 0, "x": 120, "y": 130}
            a.launch.began -= 9
            a.tick(0)
            a.launch.ends = time.monotonic() - 9
            a.dirty = True
            a.tick(0)
            a.tick(0)
            self.assertIn("places", keys())
            self.assertFalse([k for k in keys() if k.startswith("tour")])
        wait(3)                                                         # a slot was loaded: right there, no tunnel
        room.idles, room.where = False, {"g": "z", "w": 0, "x": 120, "y": 130}
        a.emu.loads += 1
        a.tick(0)
        self.assertEqual((r.tour, a.wait), (None, None))

    def test_a_restart_from_retroarch_waits_too(self):
        a, r, room = screen()
        room.where = {"g": "z", "w": 0, "x": 120, "y": 130}

        a.emu.quiet_until = -9                                          # (the clock may have begun with this program)

        def looks(ago, **has):
            a.wait = a.launch = None
            room.idles, room.menu_at, room.credits = True, time.monotonic() - ago, None
            for k, v in has.items():
                setattr(room, k, v)
            r.ended = room.credits                                      # (their summary was seen)
            r.go(2)
            a.tick(0)
            return bool(a.wait), r.page
        self.assertEqual(looks(0.5), (False, 2))                        # a slip, as far as one can tell
        self.assertEqual(looks(2), (True, 0))
        self.assertIsInstance(a.launch, launch.Quick)
        self.assertEqual(looks(2, credits={"at": 1}), (False, 2))       # the credits look like that, too
        self.assertEqual(looks(2, idles=False, menu_at=None), (False, 2))
        a.emu.quiet_until = time.monotonic() + 1                        # a state is loading
        self.assertEqual(looks(2), (False, 2))
        a.emu.quiet_until = -9
        a.game_up = False
        a.wait = a.launch = None
        self.assertFalse(a.started_over(time.monotonic()))
        a.game_up = True
        a.push(app.Keys(a))                                             # another page stays; the wait is there after it
        room.idles, room.menu_at = True, time.monotonic() - 2
        a.tick(0)
        a.tick(0)
        self.assertIsInstance(a.screen, app.Keys)
        r.go(0)
        a.pop()
        a.tick(0)
        a.tick(0)
        self.assertTrue(a.wait and a.wait.shown)
        self.assertEqual(len([o for o in a.over if o[0] == "i" and o[1] in ("em.s", "em.z")]), 2)
        room.idles, room.menu_at, room.entered = False, None, time.monotonic()
        a.tick(0)
        self.assertIsInstance(a.launch, launch.Launch)                  # and once they start their file: into the world

    def test_play_goes_on_or_waits(self):
        a, r, room = screen()
        a.game_up, a.emu.proc, a.missing, a.play = False, None, lambda: [], lambda say, fail: None
        folder = os.path.join(a.store.game_folder(room.guid), "states")
        os.makedirs(folder, exist_ok=True)

        def kind():
            a.launch = a.wait = None
            r.play()
            return type(a.launch).__name__, bool(a.wait)
        self.assertEqual(kind(), ("Quick", True))                       # never built
        room.g["rom"] = "/x/SMZ3-V11.3.2-1-Me.sfc"
        self.assertEqual(kind(), ("Quick", True))                       # nothing to go on from
        open(os.path.join(folder, "SMZ3-V11.3.2-1-Me.state.auto"), "w").close()
        self.assertEqual(kind(), ("Launch", False))
        room.g["at_menu"] = True                                        # it was closed at its title screen
        self.assertEqual(kind(), ("Quick", True))
        room.g["at_menu"], a.settings["resume"] = False, False
        self.assertEqual(kind(), ("Quick", True))
        a.settings["resume"], a.anew = True, True
        self.assertEqual(kind(), ("Quick", True))

    def test_play_shows_the_way_to_the_game(self):
        a, r, room = screen()
        a.game_up, a.emu.proc, a.missing = False, None, lambda: []
        said = []
        a.play = lambda say, fail: said.append((say, fail))
        a.goes_on = lambda: True
        r.play()
        a.tick(0)
        self.assertLess(2 * ui.menu_width(launch.WORDS.upper()), app.W - 60)     # (it can be written, and fits)
        self.assertEqual([o[0] for o in a.over if o[0] == "v"], ["v"])  # over everything
        a.launch.began -= 1
        a.on_touch("down", 100, 350)
        self.assertIsNone(a.touch)                                      # what lies beneath can't be touched
        said[0][1]("The seed can't be read")                            # it fails: the page is back, and says why
        a.tick(0)
        self.assertTrue(a.launch.ends)
        a.launch.ends -= 5
        a.dirty = True
        a.tick(0)
        a.tick(0)
        self.assertIsNone(a.launch)
        self.assertIn("The seed can't be read", words(a))
        r.play()
        a.tick(0)
        a.on_key(304, True)                                             # B goes back meanwhile
        a.tick(0)
        self.assertIsNone(a.launch)

    def test_an_even_pace(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.tick(0)
        a.above_calm = a.now
        for cost, beats in ((.004, 2), (.02, 2), (.03, 3), (.028, 3), (.06, 5), (1, 12)):       # (at 60 a second)
            a.backend.beat = lambda: (100.0, 1 / 60)
            a.above_cost = cost
            a._next_above()
            self.assertEqual(a.above_beats, beats, cost)
            self.assertAlmostEqual(a.above_at, 100 + beats / 60)
            self.assertLess(100, a.above_due)
            if cost < .1:
                self.assertLess(a.above_due + cost, a.above_at)             # done in time
        a.above_cost = .004
        a._next_above()
        self.assertEqual(a.above_beats, 12)                                 # not back at once
        a.now += 4
        a._next_above()
        self.assertEqual(a.above_beats, 1)

    def test_when_the_panel_shows_it(self):
        out, into = os.pipe()
        d, p = object.__new__(device.Display), device.Panel()
        d.fd, d.panels, d.waited = out, [p], 0
        p.crtc, p.every, p.flying, p.at, p.sent = 71, 1 / 60, True, 0, 0
        now = time.monotonic()
        os.write(into, struct.pack("=IIQIIII", 2, 32, 71, int(now), int(now % 1 * 1e6), 5, 71))
        d._landed(p)
        self.assertFalse(p.flying)
        self.assertAlmostEqual(p.at, now, 4)
        for sent, seen in ((.004, 1), (.0167, 2), (.04, 3)):
            p.sent = p.at + sent
            self.assertAlmostEqual(d.beat(p)[0], p.at + seen / 60, 4)
        p.sent = p.at + 50                      # long ago: beats of our own, never one that has been
        self.assertTrue(0 <= d.beat(p)[0] - p.sent <= 1 / 60)
        os.close(out), os.close(into)

    def test_it_stays_off_the_border(self):
        for x, y, w, h in (title.HYRULE, title.ZEBES, title.RIBBON, title.LOGO):
            self.assertTrue(x > 40 and y - 4 > 2 * title.EDGE and x + w < ui.W - 40 and y + h + 4 < 406, (x, y, w, h))


class Play(unittest.TestCase):
    def test_status(self):
        a, r, room = screen()
        self.assertIn("All caught up", words(a))
        room.owed = [[1, 1, 2], [2, 1, 2]]
        self.assertEqual(r.status(), ("2 items on the way to you", ui.GOLD))
        room.owed, room.mail["sent_wptr"] = [], 1
        self.assertEqual(r.status(), ("Sending 1 item to your friends", ui.GOLD))
        room.online = False
        self.assertEqual(r.status()[1], ui.ORANGE)

    def test_nobody_on_the_map(self):
        """the game over screen and the one to choose a start on gray the map out"""
        a, r, room = screen()
        room.where = {"g": "z", "w": 0, "x": 50, "y": 120}
        look = lambda: (setattr(a, "dirty", True), a.tick(0), [h["key"] for h in a.canvas.hits])[2]
        veiled = lambda: any(o[:2] == ("i", "veil") for o in a.over)
        self.assertTrue(any(k.startswith("m:") for k in look()) and not veiled())
        for rests in (where.OVER, where.PICK):
            room.resting, a.note_text = rests, ""
            keys = look()
            self.assertTrue(until(a, veiled) and "veil" in keys and rests in words(a))
            self.assertFalse(any(k.startswith("m:") for k in keys))
            tap(a, "veil")                                      # to plan where to go
            self.assertTrue(any(k.startswith("m:") for k in look()))    # (at once, while it still clears)
            self.assertTrue(until(a, lambda: not veiled()))
        room.resting = None
        self.assertNotIn("veil", look())
        room.resting = where.PICK                               # the next time it is there again
        self.assertIn("veil", look())

    def test_world_map_goes_to_the_world_they_are_in(self):
        a, r, room = screen()
        m = r.map
        dark = next(z for z in mapview.PLACES["z"] if z[0] == 1 and z[5] == "Swamp Palace")
        for zoom in (False, True):
            for w, out in ((1, {"g": "z", "w": 1, "x": dark[1], "y": dark[2]}), (0, {"g": "z", "w": 0, "x": 50, "y": 120})):
                for at in (out, {"g": "z", "room": 0x28, "door": 0, "x": 32, "y": 50}):     # outside, and in a place
                    room.outdoors, room.where = out, at
                    m.game("z")
                    m.set_zoom(zoom)
                    m.inside, m.world, m.picking = "Eastern Palace", 1 - w, True
                    a.dirty = True
                    a.tick(0)
                    tap(a, "world")
                    self.assertEqual((m.world, m.inside, m.picking), (w, None, False), (zoom, at))
                    a.dirty = True
                    a.tick(0)
        room.where = room.outdoors = None                       # nobody is in sight: the one that showed
        m.world, m.picking, a.dirty = 1, True, True
        a.tick(0)
        tap(a, "world")
        self.assertEqual(m.world, 1)

    def test_a_dungeons_big_key_map_and_compass(self):
        a, r, room = screen()
        m = r.map
        m.game("z")

        def look(place, **have):
            room.items = {"game": "z3", "done": set(), "have": have} if have else None
            m.inside, m.floor, a.dirty = place, 0, True
            a.tick(0)
            return [on for _, _, on in m._owned()], [h["key"] for h in a.canvas.hits if h["key"].startswith("own:")]
        all_ = ["own:bigkey", "own:map", "own:compass"]
        self.assertEqual(look("Eastern Palace", bigkeys=["EP"], maps=["DP"], compasses=["EP"]), ([True, False, True], all_))
        for key, says in zip(all_, ("Big Key: Found", "Map: Not found", "Compass: Found")):
            tap(a, key)
            self.assertEqual(a.note_text, says)
        self.assertEqual(look("Hyrule Castle", bigkeys=[], maps=["HC"]), ([True], ["own:map"]))
        for place, have in (("Castle Tower", {"maps": ["HC"]}), ("Eastern Palace", {}), (None, {"maps": ["EP"]})):
            self.assertEqual(look(place, **have), ([], []))         # none there, not known yet, out in the world
        for place in mapview.CODES:                                 # a place shown whole keeps clear of them
            for f in where.floors(place):
                x, w, _, t = m._fit(place, f, len(where.floors(place)) > 1, m.box_h, False)[:4]
                self.assertLessEqual(x + w / 2 + f["b"][2] * t / 2, m.box_x + m.box_w - 54)

    def test_words_over_the_map_come_and_go(self):
        r, box = rest.Rest(), (12, 92, 616, 264)
        over, pick = (where.OVER, "r", "Tap", True), (where.PICK, "g", "Tap", True)

        def at(now):
            c = ui.Canvas()
            moves = r.draw(c, now, box, 320, 206)
            return moves, [o[2] for o in c.ops if o[:2] == ("i", "veil")], c.ops
        self.assertFalse(r.shows(5))
        r.turn(over, True)
        self.assertEqual(at(10)[:2], (True, []))                # (from the first picture of it on)
        self.assertTrue(0 < at(10.2)[1][0] < rest.SHADES - 1)
        self.assertEqual(at(12)[:2], (False, [rest.SHADES - 1]))
        r.turn(pick, True)                                      # the veil stays for the next words
        self.assertEqual([at(20 + t / 10)[1] for t in range(12)], [[rest.SHADES - 1]] * 12)
        self.assertFalse(at(22)[0])
        r.turn(None, True)
        self.assertTrue(r.shows(30) and at(30)[0] and r.shows(30.2))
        self.assertTrue(at(30.2)[1][0] < rest.SHADES - 1)
        self.assertEqual(at(30.4), (False, [], []))
        self.assertFalse(r.shows(30.4))
        r.turn(over, False)                                     # it was so before they looked: at once
        self.assertEqual(at(40)[:2], (False, [rest.SHADES - 1]))
        r.turn(None, False)
        self.assertFalse(r.shows(40))

    def test_the_rooms_they_walked_through(self):
        """Metroid's map colours the squares the game has as seen; the app keeps them for when Zelda is on"""
        bit = lambda *at: bytes(sum(0x80 >> (x & 7) for x, y in at if (x >> 5) * 128 + y * 4 + (x >> 3) % 4 == i)
                                for i in range(256))
        crateria, brinstar = bit((23, 5), (24, 5), (25, 5), (31, 7), (32, 7), (63, 31)), bit((5, 6))
        self.assertEqual(where.runs(crateria), [(23, 5, 3), (31, 7, 2), (63, 31, 1)])
        self.assertEqual((where.runs(bytes(256)), where.runs(b"\xff" * 256)[0]), ([], (0, 0, 64)))
        a, r, room = screen()
        m = bytearray(0x20000)
        m[0x998], m[0x79F], m[0x7F7:0x8F7], m[0xCE52:0xCF52] = 8, 0, crateria, brinstar

        class Emu:
            loads, zelda, asked = 0, False, 0

            def sram_parts(self, off, n):
                return [(0x1000000, n)]

            def read_all(self, parts):
                self.asked += 1
                return {(at, n): (b"\0\0" if self.zelda else b"\1\0") if at == 0x1000000 else
                        bytes(m[at - 0x7E0000:][:n]) for at, n in parts}
        emu, spot = Emu(), {"g": "s", "a": 0, "id": 0x92FD, "x": 23.2, "y": 5.1}
        for _ in range(9):
            room._walk(emu, spot)
        self.assertEqual(emu.asked, 3)                      # only for a while after each new square
        self.assertEqual([bytes.fromhex(h) for h in room.g["walked"][:3]], [crateria, brinstar, bytes(256)])
        room.where = spot
        a.dirty = True
        a.tick(0)
        self.assertEqual(a.atlas.drawn[:2], (0, ((23, 5, 3), (31, 7, 2), (63, 31, 1))))
        self.assertEqual([o[2:6] for o in a.canvas.ops if o[:2] == ("i", "map.area")], [(0, 0, 512, 256)])   # all as one
        kept = room.g["walked"]
        emu.zelda = True                                    # its memory means something else then
        room._walk(emu, dict(spot, x=24.4))
        room._walk(emu, {"g": "z", "w": 0, "x": 5, "y": 5})
        self.assertEqual(room.g["walked"], kept)
        emu.zelda, m[0x7F7:0x8F7] = False, bytes(256)       # a state from before
        emu.loads = 1
        room._walk(emu, spot)
        self.assertEqual(room.g["walked"][0], "00" * 256)
        px = bytes((58, 38, 84, 255, 165, 255, 255, 255, 0, 0, 0, 0, 255, 0, 0, 255))
        self.assertEqual(mapview.seen(px), bytes((200, 48, 124, 255, 165, 255, 255, 255, 0, 0, 0, 0, 255, 0, 0, 255)))

    def test_an_area_is_one_picture(self):
        """the squares they have been in and those that would hold them lie exactly on it"""
        a, r, room = screen()
        n, got = 512 * 256, []
        plain, pink, red, yellow = (b"".join(bytes((k, i & 255, i >> 8 & 255, i >> 16)) for i in range(n)) for k in (1, 2, 3, 4))
        a.atlas.areas[1] = plain, pink, red + yellow
        a.backend.image = lambda name, w, h, px, bottom=False: got.append((name, w, h, px))
        ask = [(5, 6, 3), (63, 31, 1)], [(6, 6), (9, 0)], [(7, 6, 2, 2)]
        self.assertEqual([a.atlas.area(1, *ask) for _ in range(3)], ["map.area"] * 3)
        (name, w, h, px), = got                                         # made once
        self.assertEqual((name, w, h, len(px)), ("map.area", 512, 256, len(plain)))
        for i in range(n):
            at = i % 512 // 8, i // 4096
            kind = 3 if at in ((7, 6), (8, 6), (7, 7), (8, 7)) else 4 if at in ask[1] else 2 if at in ((5, 6), (63, 31)) else 1
            if px[i * 4:i * 4 + 4] != bytes((kind,)) + plain[i * 4 + 1:i * 4 + 4]:
                self.fail((at, kind))
        a.atlas.area(1, ask[0], [], [])
        self.assertEqual(len(got), 2)
        del a.atlas.areas[2]
        self.assertEqual(a.atlas.area(2, *ask), "map.s2")               # not read yet

    def test_rooms_that_would_hold_them(self):
        held = lambda area, flags=b"", **have: {t[0] for t in zebes.traps(have, flags, area)}
        premap, supers, xray = 0x9B9D, 0x9BC8, 0xA2CE
        self.assertTrue({premap, supers} <= held(1))
        self.assertIn(premap, held(1, morph=1))                 # the ball alone doesn't do
        self.assertIn(premap, held(1, bombs=1))
        self.assertFalse({premap, supers, xray} & held(1, morph=1, bombs=1))
        self.assertNotIn(premap, held(1, morph=1, pb=5))
        self.assertNotIn(xray, held(1))                         # no way in that far without the ball
        self.assertIn(xray, held(1, morph=1))
        flags = bytearray(where.FLAGS[1])
        flags[0x88 + 0x25 // 8] = 1 << 0x25 % 8                 # its door was opened once
        self.assertNotIn(premap, held(1, bytes(flags)))
        self.assertIn(supers, held(1, bytes(flags)))
        self.assertIn(0xA59F, held(1, bytes(flags)))
        flags[1] = 1                                            # Kraid is beaten
        self.assertNotIn(0xA59F, held(1, bytes(flags)))
        self.assertNotIn(0xA59F, held(1, missile=5))
        self.assertIn(0xDA60, held(4, missile=5))
        self.assertIn(0xDA60, held(4, missile=5, gravity=1, morph=1, pb=5, screw=1))       # no way back up
        self.assertIn(0xDA60, held(4, missile=5, gravity=1, hijump=1))
        for up in {"space": 1}, {"morph": 1, "bombs": 1}, {"hijump": 1, "speed": 1}:
            self.assertFalse({0xDA60, 0xD78F} & held(4, missile=5, gravity=1, **up))
        self.assertIn(0xD78F, held(4, gravity=1, grapple=1))
        said = lambda **have: {t[0]: t[3] for t in zebes.traps(have, b"", 4)}[0xDA60]
        self.assertTrue(said().startswith("Gravity") and said(gravity=1).startswith("Missiles"))
        self.assertTrue(said(gravity=1, missile=5).startswith("Space Jump"))
        self.assertNotIn(0xD78F, held(4, gravity=1, hijump=1))
        for r, ((area, x, y, w, h), *_) in zebes.TRAPS.items():
            bx, by, ex, ey = mapview.BOUNDS[area]
            self.assertTrue(r in names.ROOMS and bx <= x and by <= y and x + w - 1 <= ex and y + h - 1 <= ey, hex(r))
        taken = {(on, x, y) for w in mapview.WARPS for _, on, x, y in w[1:]}
        for _, area, x, y, _ in zebes.STATIONS:
            bx, by, ex, ey = mapview.BOUNDS[area]
            self.assertTrue(bx <= x <= ex and by <= y <= ey and (area, x, y) not in taken)

    def test_stations_and_warnings_on_the_map(self):
        a, r, room = screen()
        room.items = dict(room.items or {}, have={}, done=set())
        room.where = {"g": "s", "a": 1, "id": 0x9AD9, "x": 9.0, "y": 6.0}
        look = lambda: (setattr(a, "dirty", True), a.tick(0), [h["key"] for h in a.canvas.hits])[2]
        keys = look()
        self.assertTrue({"trap:9b9d:5", "boss:kraid"} <= set(keys))
        self.assertIn((6, 5, 3, 1), a.atlas.drawn[3])
        self.assertEqual(sum(k.startswith("station:") for k in keys), sum(q[1] == 1 for q in zebes.STATIONS))
        for h in list(a.canvas.hits):                           # what each tells fits the bar
            if h["key"].split(":")[0] in ("trap", "boss", "station"):
                h["fn"]()
                a.dirty = True
                a.draw()
                said = words(a)
                for line in a.note_text.split("\n"):
                    self.assertIn(line, said)
        for area in range(6):
            room.where = dict(room.where, a=area)
            look()
            for h in list(a.canvas.hits):
                if h["key"].startswith("trap:"):
                    h["fn"]()                               # what to bring, in one line
                    self.assertTrue(a.note_text.startswith("Bring ") and "\n" not in a.note_text)
                    self.assertLessEqual(ui.width(a.note_text, 16, 1), app.SAY, a.note_text)
        room.where = dict(room.where, a=1)
        room.items["have"] = {"morph": 1, "bombs": 1}
        self.assertNotIn("trap:9b9d:5", look())
        room.items["have"] = {}
        a.settings["traps"] = False
        self.assertFalse([k for k in look() if k.startswith("trap:")])
        px = bytes((58, 38, 84, 255)) * (512 * 256)
        red = mapview.striped(px, 1)
        self.assertEqual((red[(40 * 512 + 48) * 4 + 3], red[(40 * 512 + 47) * 4 + 3], len(red)), (255, 0, len(px) * 2))

    def test_rooms_that_take_power_bombs_to_leave(self):
        def held(hard=False, flags=b"", **have):
            seed = logic.Seed()
            seed.hard = hard
            most = dict.fromkeys(("Morph", "PowerBomb", "TwoPowerBombs", "Missile", "Super", "Varia", "Gravity", "HiJump",
                                  "Ice", "Wave", "Charge", "SpaceJump", "SpeedBooster", "Grapple"), 1)
            items = dict({n: 0 for n in logic.NAMES}, **dict(most, Energy=9, **have))
            return route.short(logic.State(seed, items), flags)
        rooms = lambda got: {t[0] for t in got}
        tower, tank, climb, kihunter, gauntlet, screwed = 0xA253, 0x9F64, 0x96BA, 0xA4DA, 0x92B3, 0xB6C1
        bosses_ = b"\xff" * 8 + bytes(where.FLAGS[1] - 8)
        for hard in (False, True):
            none = rooms(held(hard, bosses_))
            self.assertTrue({tank, climb, kihunter, screwed} <= none)
            self.assertNotIn(screwed, rooms(held(hard, bosses_, ScrewAttack=1)))
            self.assertEqual(rooms(held(hard, bosses_, Bombs=1)), {tank})            # what Bombs don't open
            self.assertEqual((held(hard, PowerBomb=0), held(hard, Morph=0)), ([], []))
            # where an enemy brings new ones: the Gauntlet, by the Etecoons, Kraid's, Ridley's, Shaktool's
            self.assertNotIn(tower, none)               # (what opens its blocks opens its yellow door)
            self.assertFalse(none & {gauntlet, 0x9AD9, 0xA471, 0xB5D5, 0xD8C5, route.SHIP} | none & route.CLEAR)
        foes, ways.FOES = ways.FOES, {}
        try:
            self.assertTrue({gauntlet, 0x9AD9, 0xA471, 0xB5D5, 0xD8C5} <= rooms(held(flags=bosses_)))
        finally:
            ways.FOES = foes
        self.assertNotIn(tower, rooms(held()) | rooms(held(flags=b"\xff" * where.FLAGS[1])))
        for room_, (area, x, y), squares in held(flags=bosses_):
            q = route.ROOMS[room_]
            self.assertTrue(q["a"] == area and q["x"] <= x < q["x"] + q["w"] and q["y"] <= y < q["y"] + q["h"], hex(room_))
            self.assertIn((area, x, y), squares)
        for r, parts in ways.FOES.items():
            for part, rules in parts.items():
                self.assertTrue(r in route.ROOMS and len(rules) in (1, 2))
        for r in route.ROOMS:                                           # each has its squares, all of them its own
            q, rows = route.ROOMS[r], route.cells(r)
            self.assertTrue(rows, hex(r))
            for x, y, n in rows:
                self.assertTrue(q["x"] <= x and x + n <= q["x"] + q["w"] and q["y"] <= y < q["y"] + q["h"], hex(r))

        a, r, room = screen()
        room.where = {"g": "s", "a": 1, "id": 0x9AD9, "x": 9.0, "y": 6.0}
        a.work = lambda fn, done=None, fail=None: done(fn())

        def look(**have):
            room.items = dict(room.items or {}, have=dict(have), done=set())
            room.player = logic.now(logic.Seed(), room.items)
            room.player.key = time.monotonic()
            for _ in range(2):
                a.dirty = True
                a.tick(0)
            return list(a.atlas.drawn[2]), \
                {h["key"]: h["fn"] for h in a.canvas.hits if h["key"].startswith("trap:")}
        low, signs = look(morph=1, pb=5, super=5, missile=5)
        self.assertTrue(low and {"trap:a4da:19", "trap:9f64:9"} <= set(signs))
        signs["trap:a4da:19"]()
        self.assertEqual(a.note_text, "Bring enough Power Bombs to get out")
        low, signs = look(morph=1, pb=5, super=5, missile=5, bombs=1)
        self.assertTrue(low and "trap:9f64:9" in signs and "trap:a4da:19" not in signs)
        signs["trap:9f64:9"]()
        self.assertEqual(a.note_text, "Bring Power Bombs, Bombs won't get you out")
        self.assertLessEqual(ui.width(a.note_text, 16, 1), app.SAY)
        self.assertFalse(look(morph=1)[0])                              # no Power Bombs: red alone
        self.assertIn("trap:9b9d:5", look(morph=1)[1])
        a.settings["traps"] = False
        self.assertEqual(look(morph=1, pb=5), ([], {}))
        a.settings["traps"] = True
        room.worlds = [dict(w, settings='{"race":"true"}') for w in room.worlds]
        self.assertEqual(look(morph=1, pb=5), ([], {}))

    def test_play_after_the_seed_was_closed(self):
        a, r, room = screen()
        a.room, ran = None, []
        a.work = lambda *q: ran.append(q)
        r.play()
        self.assertEqual((ran, r.busy), ([], ""))

    def test_elevators_go_to_the_other_map(self):
        a, r, room = screen()
        room.where = {"g": "s", "a": 0, "id": 0x92FD, "x": 20.0, "y": 5.0}
        look = lambda: (setattr(a, "dirty", True), a.tick(0), {h["key"]: h for h in a.canvas.hits})[2]
        for zoom in (False, True):
            for n, ends in enumerate(zebes.LIFTS + zebes.HALLS):
                for end, (area, x, y, _, _) in enumerate(ends):
                    for part in ("", "-") if ends[1 - end][3] else ("",):       # its arrow, its name
                        r.map.set_zoom(zoom)
                        r.map.ride(n, end)
                        key = "lift:%d.%d%s" % (n, end, part)
                        hits = look()
                        self.assertIn(key, hits)
                        bx, by, w, h = hits[key]["box"]
                        if not zoom:                            # (zoomed, the words are on the sheet that slides)
                            wide, high = hits[key]["box"][2:]
                            self.assertEqual((wide, high), (len(ends[1 - end][3]) * 8 + 7, 28) if part else (28, 28))
                            self.assertTrue(12 <= bx and bx + w <= 628, (key, bx, w))
                            plates = [h["box"] for k, h in hits.items() if k.startswith("lift:") and k[-1] == "-"]
                            for i, q in enumerate(plates):      # (their plates are 16 high, their boxes 28)
                                for o in plates[:i]:
                                    self.assertTrue(q[0] >= o[0] + o[2] or o[0] >= q[0] + q[2] or
                                                    abs(q[1] - o[1]) >= 18, (q, o))
                        elif part:                              # all of the word is on that sheet, cut nowhere
                            sheet = next(o for o in a.canvas.over() if o[0] == "s")
                            at = next(h["box"] for h in a.canvas.hits if h["key"] == key)
                            self.assertTrue(sheet[5] <= at[0] and at[0] + at[2] <= sheet[5] + sheet[3], (key, at, sheet[1:7]))
                        hits[key]["fn"]()
                        there = ends[1 - end]
                        self.assertEqual((r.map.view, r.map.area, r.map.cam), ("s", there[0], list(there[1:3])))

    def test_a_screenshot_has_the_touch_screen_too(self):
        shown = []

        class Panels(Null):
            hold = False

            def present(self, top, bottom, over=(), above=()):
                if self.hold:
                    shown.append([o[3] for o in list(bottom) + list(over) if o[0] == "t"])

            def photo(self):
                return 2, 1, bytes((3, 2, 1, 255, 30, 20, 10, 255))         # (blue first)
        a, r, room = screen()
        a.backend = Panels()
        folder = os.path.join(a.store.game_folder(room.guid), "screenshots")
        for page in (0, 1):                                                 # of any page, and none of them says so
            r.page = page
            a.act("screenshot")
            self.assertFalse([w for w in shown[-1] if "Screenshot" in w])
            end = time.monotonic() + 5
            while not (os.path.isdir(folder) and [f for f in os.listdir(folder) if f.endswith(".png")]) and time.monotonic() < end:
                a.tick(.01)
            found = os.listdir(folder)
            self.assertEqual(len(found), 1, found)
            self.assertRegex(found[0], r"^touch-screen-\d{6}-\d{6}\.png$")
            with open(os.path.join(folder, found[0]), "rb") as f:
                self.assertEqual(ui.read_png(f.read()), (2, 1, bytes((1, 2, 3, 255, 10, 20, 30, 255))))
            os.remove(os.path.join(folder, found[0]))
        said = []
        a.alert = said.append
        with unittest.mock.patch.object(app.ui, "write_png", side_effect=OSError(28, "No space left")):
            a.act("screenshot")
            end = time.monotonic() + 5
            while not said and time.monotonic() < end:
                a.tick(.01)
        self.assertIn("No space left", said[0])

    def test_a_games_page_comes_and_goes_in_a_circle(self):
        said = []

        class Panels(Null):
            hold, pictures = False, [1, 1]

            def present(self, *q):
                said.append("held" if self.hold else "shown")

            def keep(self, n=1):
                return n

            def wipe(self, old, seconds, away):
                said.append(("wipe", old, away))

            def iris(self, seconds, closes, stop, unlit=()):
                said.append(("iris", closes, unlit))
        a, r, room = screen()
        a.backend = Panels()

        def then(do):
            said.clear()
            do()
            a.dirty = True
            a.tick(0)
            return list(said)
        a.game_up, page = False, a.stack.pop()
        then(lambda: None)
        self.assertEqual(then(lambda: a.push(page)), ["held", ("wipe", [0, 1], False)])
        self.assertEqual(then(lambda: a.push(app.Settings(a))), ["shown"])      # what lies over it is no way out
        self.assertEqual(then(a.stack.pop), ["shown"])
        self.assertEqual(then(a.stack.pop)[:2], ["held", ("wipe", [0, 1], True)])
        then(lambda: a.push(page))
        self.assertEqual(then(lambda: setattr(a, "game_up", True)), ["shown"])
        a.make_little, a.backend.unlease, a.unmute = lambda: None, lambda: None, lambda: None
        a.emu.proc, a.leaving = None, True
        self.assertEqual(then(a._game_ended), [("iris", True, (0,)), "held", ("iris", False, ())])
        self.assertEqual(then(lambda: None), ["shown"])
        a.game_up, a.anew, page.play = True, True, lambda: None                 # it starts again at once: nothing closes
        self.assertEqual(then(a._game_ended), ["shown"])

    def test_the_row_slides_between_two_pictures(self):
        said = []

        class Panels(Null):
            hold = False

            def present(self, *q):
                said.append("held" if self.hold else "shown")

            def keep(self):
                said.append("kept")
                return "old"

            def sweep(self, *q):
                said.append(q)
        a, r, room = screen(map_zoom=True)
        a.backend = Panels()
        room.where = room.outdoors = {"g": "z", "w": 0, "x": 100, "y": 100}
        for away in (True, False):
            a.dirty = True
            a.tick(0)
            x, y, w, h = next(q["box"] for q in a.canvas.hits if q["key"] == "tools")
            a.on_touch("down", x + 8, y + h // 2)                           # with a finger: the page is to be drawn then
            a.tick(0)
            said.clear()
            a.on_touch("up", x + 8, y + h // 2)
            self.assertFalse(a.dirty)
            self.assertEqual(said[:2], ["kept", "held"])
            self.assertEqual(said[2][0::2][:2], ("old", away))
            self.assertEqual(said[2][4], (590, 98, 36, 230))                # the sun as it is without the row
            self.assertEqual((len(said), a.settings["tools"]), (3, not away))
        a.toast("Something", ui.GREEN)                                      # there is more on the page: no slide
        a.tick(0)
        said.clear()
        tap(a, "tools")
        self.assertEqual((set(said), a.settings["tools"]), ({"shown"}, False))

    def test_the_buttons_slide_away(self):
        a, r, room = screen(map_zoom=False)
        look = lambda: (setattr(a, "dirty", True), a.tick(0), {h["key"]: h for h in a.canvas.hits})[2]
        row = {"slot_down", "slot_up", "save", "rewind", "fast", "pause", "shot"}
        spots = [{"g": "z", "w": 0, "x": 100, "y": 100}, {"g": "s", "a": 2, "id": 0xA7DE, "x": 10.3, "y": 4.4},
                 {"g": "z", "room": 0x12, "door": 0, "x": 20, "y": 20}]

        def boxes():                            # (where the map can be dragged: all of its place)
            return [p[0] for p in a.canvas.pans if p[2]]
        self.assertLessEqual(row | {"tools"}, set(look()))
        tap(a, "tools")
        self.assertFalse(a.settings["tools"])
        self.assertFalse(row & set(look()))
        for spot in spots:
            room.where = spot
            for zoom in (False, True):
                r.map.set_zoom(zoom)
                r.map.track()
                hits = look()
                self.assertFalse(row & set(hits))
                self.assertIn("tools", hits)
                self.assertIs(a._under(630, 390), hits["tools"])            # over whatever of the map lies there
                self.assertTrue(all(y == 92 and h == 336 for _, y, _, h in boxes()), boxes())
                self.assertGreater(max(x + w for x, _, w, _ in boxes()), 630)
        r.map.turn_places()
        self.assertNotIn("tools", look())                       # (a list takes all of the place)
        r.map.turn_places()
        look()
        tap(a, "tools")
        self.assertTrue(a.settings["tools"])
        look()
        self.assertLessEqual(row | {"tools"}, set(look()))
        self.assertTrue(all(h == 264 for _, _, _, h in boxes()))

    def test_the_way_out_of_the_menu_is_noticed(self):
        a, r, room = screen()
        spot = {"g": "z", "w": 0, "x": 50, "y": 120}
        # playing; reset; the title, its demo, the menu, the choice of a place; on the way; there
        answers = [spot, where.BEGINS, False, None, False, None, where.PICK, where.BEGINS, spot, None, spot, spot]
        seen, real = [], where.ask
        room.emu = type("E", (), {"sram": 1, "running": True, "paused": False, "fresh": True, "loads": 0,
                             "quiet_until": 0, "held": set()})()

        def ask(emu, flag, tell=None, more=()):
            seen.append((room.idles, room.entered > 0))
            if len(seen) == 10:
                room.entered = 0
            room.closed = len(answers) == 1
            return answers.pop(0)
        where.ask, room.closed = ask, False
        try:
            room._where_loop()
        finally:
            where.ask = real
        no, idle, now = (False, False), (True, False), (False, True)
        self.assertEqual(seen, [no] * 4 + [idle] * 4 + [now, now, idle, now])     # (without the way there, too)

    def test_what_they_walked_up_to_is_within_reach_at_once(self):
        """Blind, without the small key the rules ask for: as they come in, before the next look at the game's memory"""
        a, r, room = screen(map_show=mapview.CAN)
        blind, lair = 416, logic._LIES[416]
        self.assertEqual(lair, logic.quarter(0xAC, 50, 50))
        room.rules = logic.Seed()
        room.items = {"game": "z3", "done": set(), "been": bytes(0x128), "have": {
            "sword": 2, "pearl": 1, "hammer": 1, "glove": 2, "mirror": 1, "flippers": 1, "agahnim": 1, "bigkeys": ["TT"]}}
        room._reckon(room.items, [])
        self.assertIn(414, room.reach[0])                       # (they can get into the place)
        self.assertNotIn(blind, room.reach[0])
        room.emu = type("E", (), {"sram": 1, "running": True, "paused": False, "fresh": True, "loads": 0, "tuner": None,
                                  "quiet_until": 0, "held": set(), "find_memory": lambda s: False})()
        at = {"g": "z", "room": 0xBC, "door": 0, "x": 50, "y": 5}
        real, where.ask, room.closed = where.ask, lambda emu, flag, tell=None, more=(): dict(at), False
        room._look = lambda emu: None
        loops = [threading.Thread(target=t, daemon=True) for t in (room._where_loop, room._game_loop)]
        try:
            for t in loops:
                t.start()
            self.assertTrue(until(a, lambda: room.quarter == logic.quarter(0xBC, 50, 5)))
            self.assertFalse(until(a, lambda: blind in room.reach[0], .4))
            at.update(room=0xAC, y=60, moves=1)                 # through the door
            self.assertFalse(until(a, lambda: blind in room.reach[0], .4))
            del at["moves"]
            told = []
            room.changed = lambda: told.append(blind in room.reach[0])
            self.assertTrue(until(a, lambda: blind in room.reach[0], 1))
            self.assertTrue(until(a, lambda: True in told, 1))  # and the page is drawn anew with it
        finally:
            room.closed = True
            for t in loops:
                t.join(3)
            where.ask = real
        self.assertEqual(room.items["been"], bytes(0x128))      # (what the game itself says stays as it is)
        room._reckon(dict(room.items, done={blind}), [])
        self.assertNotIn(blind, room.reach[0])

    def test_a_boss_of_zelda_that_keeps_one_waiting(self):
        """each as it was seen in the running game: (kind, what it does, since, state, armor)"""
        m = bytearray(0x20000)
        e = type("E", (), {"sram_parts": lambda s, o, n: [(0x1000000, n)], "read_all": lambda s, p: {
            (at, n): b"\0\0" if at == 0x1000000 else bytes(m[at - 0x7E0000:][:n]) for at, n in p}})()

        def red(*things, module=(7, 0), under=0):
            m[0xD80:0xEC0] = bytes(0x140)
            m[0x10], m[0x11], m[0x10C] = module + (under,)
            for i, thing in enumerate(things):
                for at, v in zip((0xE20, 0xD80, 0xDB0, 0xDD0, 0xE60), thing + (0, 0, 9, 0)[len(thing) - 1:]):
                    m[at + i] = v
            got = []
            where.ask(e, game.GAME_FLAG, lambda side, world, more=None: side == "b" and got.append(more))
            return got[0]
        ice = (0xA3, 5, 0, 9, 0x40)
        for waits in (
                [(0x53, 0, 0, 9, 0x40)] * 6, [(0x54,), (0x54, 1)], [(0x7A, 1)], [(0x7A, 10, 0x78)], [(0x88, 1, 0x70)],
                [(0xD6, 0)], [(0xCE, 0, 1)], [(0x8C, 3, 0, 9, 0x40)], [ice], [(0xA2, 2)],
                [(0xCB, 0, 0x60, 9, 0x40), (0xCC,), (0xCD,)], [(0xCB, 0xFF, 0x60, 9, 0x40)], [(0xCB, 0x80, 0x50, 9, 0x40)],
                [(0x92, 3, 3, 6)], [(0xBD, 0, 0, 4)], [(0x53, 0, 0, 6)]):
            self.assertTrue(red(*waits), waits)
            self.assertFalse(red(*waits, module=(9, 0)), waits)     # out of doors these are other things
        for fights in (
                [], [(0x53,)] * 6, [(0x54, 1, 0x70), (0x54,)], [(0x09,)], [(0x7A, 3, 0x58)], [(0x92,)],
                [(0x88, 2, 0x70)], [(0xD6, 1)], [(0xCE, 0, 2), (0xCE,)], [(0x8C, 3, 0, 9, 0x40), (0x8D,)], [(0x8C, 5)],
                [(0xA3, 0, 0, 9, 0x40)], [(0xA2, 1)], [(0xBD, 0, 0, 9, 0x40)], [(0xCB, 0, 0x60, 9, 0x40), (0xCC, 2), (0xCD,)],
                [(0xCB, 1, 0x50, 9, 0x40)], [(0x53, 0, 0, 6), (0x53,)], [(0x41, 0, 0, 6)]):
            self.assertFalse(red(*fights), fights)
        self.assertTrue(red((0xD6,), module=(0x0E, 2), under=7))    # he speaks
        self.assertFalse(red((0xD6,), module=(0x0E, 1), under=7))   # the menu

    def test_a_boss_that_keeps_one_waiting(self):
        """the panel pulses red from the moment it wakes to the one the fight begins, and again as it goes down"""
        m = bytearray(0x20000)
        put = lambda at, v: struct.pack_into("<H", m, at, v)
        game_is = [b"\xff\xff"]
        e = type("E", (), {"sram_parts": lambda s, o, n: [(0x1000000, n)], "read_all": lambda s, p: {
            (at, n): game_is[0] if at == 0x1000000 else bytes(m[at - 0x7E0000:][:n]) for at, n in p}})()
        a, r, room = screen()
        a.game_up = True

        def red():
            where.ask(e, game.GAME_FLAG, lambda *now: now[0] == "b" and room._cross(e, *now))
            a.tick(0)
            a.draw_over()
            self.assertEqual(room.waking, any(o[:2] == ("i", "alarm") for o in a.over))
            return room.waking
        put(0x998, 8)
        put(0x79B, 0x9804)
        self.assertFalse(red())
        put(0xF78, 0xEEFF)                                  # the Bomb Torizo sits there with its item
        put(0xF92, 0xB885)
        self.assertFalse(red())
        put(0xF92, 0xB88F)                                  # taken: it wakes
        self.assertTrue(red())
        a.set("bosses", False)
        a.tick(0)
        a.draw_over()
        self.assertFalse(any(o[:2] == ("i", "alarm") for o in a.over))
        s = app.Settings(a)
        s.bosses()                                          # turned on again, it shows what it looks like
        self.assertTrue(a.settings["bosses"] and a.sample > time.monotonic())
        room.alarm, a.game_up = None, False
        a.draw()
        self.assertTrue(any(o[:2] == ("i", "alarm") for o in a.over))
        a.sample, a.game_up = 0, True
        a.draw()
        self.assertFalse(any(o[:2] == ("i", "alarm") for o in a.over))
        put(0x998, 0x0F)                                    # the pause screen
        self.assertFalse(red())
        put(0x998, 8)
        game_is[0] = b"\0\0"                                # the other game's memory means something else
        self.assertFalse(red())
        game_is[0] = b"\xff\xff"
        self.assertTrue(red())
        game_is[0] = b"\xff\0"                             # Super Metroid again, but the game was started there
        room.alarm = None
        self.assertTrue(red())
        room.alarm -= 2                                     # no word from the game any more
        self.assertFalse(room.waking)
        put(0xF92, 0xB9C8)                                  # it walks
        self.assertFalse(red())
        put(0xF92, 0xB1D4)                                  # it falls apart, until the door opens
        self.assertTrue(red())
        m[0xD828] = 4
        self.assertFalse(red())
        for boss, area, at, waits, fights in (
                (0xE2BF, 1, 0xFA8, (0xC865, 0xC924, 0xAC4D), (0xAEA4, 0xAEC4, 0xBBEA)),
                (0xE4BF, 3, 0xFB2, (0xD4A9, 0xD596), (0xD4A8, 0xD5E7, 0xD82A)),
                (0xDE3F, 4, 0xFA8, (0x871B, 0x878B), (0x87F4, 0x8A90)),
                (0xE17F, 2, 0xFA8, (0xA377, 0xA478), (0xB2F3, 0xB321)),
                (0xDF3F, 1, 0xF92, (0xE6CB, 0xE6D3), (0xE6E3, 0xE719)),
                (0xF293, 4, 0xFAE, (0x9878,), (0x989D, 0x99E4)),
                (0xDDBF, 2, 0xFA8, (2, 0x40), (0, 0x58)),
                (0xEF7F, 2, 0xF92, (0xC9EA, 0xCACA), (0xC9E0, 0xD269)),
                (0xEC7F, 5, 0xFA8, (0x8829, 0x8F33, 0xB91A, 0xC1F0, 0xAEE1), (0x87E1, 0xB605, 0xB87D, 0xC24E, 0xB3B5))):
            put(0xF78, boss)
            m[0x79F] = area
            for words_, want in ((waits, True), (fights, False)):
                for w in words_:
                    put(at, w)
                    self.assertEqual(red(), want, (hex(boss), hex(w)))

    def test_the_game_is_watched_through_a_death(self):
        a, r, room = screen()
        spot = {"g": "z", "w": 0, "x": 50, "y": 120}
        answers = [spot, False, where.OVER, where.OVER, False, spot, where.PICK, False, None]
        seen, real = [], where.ask
        room.emu = type("E", (), {"sram": 1, "running": True, "paused": False, "fresh": False, "loads": 0,
                             "quiet_until": 0, "held": set()})()

        def ask(emu, flag, tell=None, more=()):
            seen.append((room.where, room.resting))
            room.closed = len(answers) == 1
            return answers.pop(0)
        where.ask, room.closed = ask, False
        try:
            room._where_loop()
        finally:
            where.ask = real
        seen.append((room.where, room.resting))
        over, pick = (spot, where.OVER), (spot, where.PICK)
        self.assertEqual(seen[1:], [(spot, None)] * 2 + [over] * 3 + [(spot, None), pick, pick, (None, None)])

    def test_the_bar_says_where_you_are(self):
        a, r, room = screen()
        room.where = {"g": "z", "room": 0x70, "door": 4, "x": 16, "y": 9}
        dot = lambda: next(o[5] for o in a.canvas.ops if o[0] == "r" and o[2:5] == (20, 12, 12))
        look = lambda: (setattr(a, "dirty", True), a.tick(0), words(a))[2]
        said = look()
        self.assertTrue("Hyrule Castle" in said and "B2" in said and "All caught up" not in said)
        self.assertEqual(dot(), ui.GREEN)
        room.owed = [[1, 1, 2], [2, 1, 2]]                      # the dot alone tells of the connection
        self.assertNotIn("2 items on the way to you", look())
        self.assertEqual(dot(), ui.GOLD)
        tap(a, "status")                                        # until it is asked
        self.assertIn("2 items on the way to you", look())
        a.note_text, room.online = "", False
        self.assertIn("B2", look())
        self.assertEqual(dot(), ui.ORANGE)
        room.online, room.linked = True, False                  # there is something to do
        self.assertIn("Start a new file in the game to connect", look())
        room.linked = True
        room.news.append("Mia: hello")                          # what has no banner still shows
        self.assertIn("Mia: hello", look())
        for power in (None, (100, True)):                       # every name fits, beside a battery too
            a.power, a.news_text = power, ""
            a.power_at = time.monotonic() + 99
            every = [(n, w) for w, s in zip(("Light World", "Dark World"), names.SCREENS) for n in s]
            every += [(n, "" if "Wrecked Ship" in n else "Wrecked Ship") for n in names.ROOMS.values()] + [(n, "") for _, n in names.DOORS.values()]
            real = names.here
            try:
                for one in sorted(set(every)):
                    names.here = lambda pos: one
                    a.draw()
                    self.assertIn(one[0], words(a))
            finally:
                names.here = real

    def test_news_one_at_a_time_in_the_connections_colour(self):
        a, r, room = screen()
        e = lambda i, frm, to: {"id": i, "from": frm, "to": to, "item": 0x0A, "type": net.ITEM_FOUND}
        for x in (e(1, 1, 0), e(2, 0, 2), e(3, 0, 0), e(1, 1, 0), e(4, 1, 2)):
            room.tell(x)
        self.assertEqual(list(room.news), ["Mia found your Hookshot", "You found Boss' Hookshot"])
        room.online = False
        now = time.monotonic()
        seen = []
        for t in (0, 1, 4.3, 4.5, 8, 9.05, 9.1):          # (each as long as its banner)
            a._clock(now + t)
            a.draw()
            seen.append(a.news_text)
        self.assertEqual(seen, ["Mia found your Hookshot"] * 3 + ["You found Boss' Hookshot"] * 2 + ["", ""])
        a.news_text = "Mia found your Hookshot"
        a.draw()
        self.assertIn(ui.ORANGE, [o[6] for o in a.canvas.ops if o[0] == "t" and o[3] == a.news_text])

    def test_a_hotkey_lights_its_button(self):
        a, r, room = screen()
        fill = lambda key: next(o[5] for h in a.canvas.hits if h["key"] == key for o in a.canvas.ops
                                if o[0] == "r" and tuple(o[1:5]) == tuple(h["box"]))
        for action, key in (("save", "save"), ("screenshot", "shot")):
            a.act(action)
            a.act(action, False)
            a.tick(0)
            self.assertEqual(fill(key), ui.INK)
            time.sleep(0.4)
            a.tick(0)
            self.assertNotIn(fill(key), (ui.INK, ui.ZELDA.lit))
        self.assertIn("Screenshot saved", words(a))
        a.act("rewind")
        a.tick(0)
        self.assertEqual(fill("rewind"), ui.ZELDA.lit)
        a.act("rewind", False)
        a.act("pause")
        a.tick(0)
        self.assertEqual(fill("pause"), ui.ZELDA.lit)
        self.assertNotIn(fill("rewind"), (ui.INK, ui.ZELDA.lit))
        a.act("load")                       # nothing in the slot: said, and not lit
        a.tick(0)
        self.assertIn("Slot 0 is empty", words(a))
        self.assertFalse(a.lit("load"))
        a.act("slot_up")
        a.tick(0)
        self.assertIn("Slot 1", words(a))
        self.assertTrue(a.lit("slot_up"))

    def test_the_map_follows(self):
        a, r, room = screen(map_zoom=True)
        m = r.map
        go = lambda p: (setattr(room, "where", p), setattr(room, "outdoors", p if p and "w" in p else room.outdoors),
                        r.__class__ and setattr(a, "dirty", True), a.tick(0))
        go({"g": "z", "w": 0, "x": 100, "y": 100})
        self.assertEqual((m.view, m.world, m.middle), ("z", 0, (100, 100)))
        go({"g": "z", "w": 0, "x": 110, "y": 100})
        self.assertEqual(m.middle, (110, 100))
        a.on_touch("down", 300, 220), a.on_touch("move", 200, 220), a.on_touch("up", 200, 220)
        a.tick(0)
        self.assertFalse(m.follow)
        self.assertEqual(m.middle, (160, 100))
        go({"g": "z", "w": 0, "x": 111, "y": 100})
        self.assertEqual(m.middle, (160, 100))      # it stays while the player looks around
        tap(a, "follow")
        time.sleep(0.25)
        a.dirty = True
        a.tick(0)
        self.assertEqual((m.follow, m.middle), (True, (111, 100)))
        tap(a, "game")
        self.assertEqual((m.follow, m.view), (False, "s"))
        go({"g": "z", "room": 0xC9, "x": 32, "y": 50})      # a new place: along again
        self.assertEqual((m.follow, m.view, m.inside, m.floor), (True, "z", "Eastern Palace", 0))
        tap(a, "floor:1")
        self.assertEqual((m.follow, m.floor), (False, 1))
        m.set_zoom(True)
        a.tick(0)
        self.assertEqual(m._fit("Eastern Palace", where.floors("Eastern Palace")[1], True, m.box_h, True)[0], m.box_x)    # closer, the map goes on
        tap(a, "floor:0")                           # beneath the floors, which still take the taps
        self.assertEqual((m.follow, m.floor), (False, 0))
        m.set_zoom(False)
        a.tick(0)
        tap(a, "leave")
        self.assertIsNone(m.inside)
        self.assertEqual(m.outdoors()[1:], (111, 100))
        go({"g": "s", "a": 2, "x": 9.5, "y": 8})
        self.assertEqual((m.follow, m.view, m.area), (True, "s", 2))
        self.assertIs(a.canvas.th, ui.METROID)      # and the colours with it
        go(None)                                    # the title screen
        tap(a, "follow")
        tap(a, "gear")
        self.assertIn("Sprites, hearts, beeps", words(a))
        r.back()
        self.assertFalse(r.gear)

    def test_a_plain_door_is_told_from_what_is_reachable(self):
        m = screen()[1].map
        for th, show, edge in ((ui.ZELDA, mapview.CAN, ui.ZELDA.edge), (ui.DARK, 0, ui.DARK.edge),
                               (ui.DARK, mapview.CAN, mapview.STONE[0])):       # the Dark World's own is much like NOW
            m.app.settings["map_show"], c = show, ui.Canvas()
            c.th = th
            m._tag(c, "in:0", 0, 0, 20, 20)
            self.assertEqual(c.ops[1][5], edge)

    def test_the_list_of_places(self):
        a, r, room = screen()
        m = r.map
        every = [p for g in range(3) for p in m.places(g)]
        self.assertEqual(sorted(i for p in every for i in p[1]), sorted(i for i in game.LOCATIONS if i >= 256))
        self.assertEqual(len({p[0] for p in every}), len(every))
        self.assertIn("Hyrule", words(a))
        tap(a, "places")
        self.assertIn("Hyrule", words(a))
        self.assertEqual([w for w in words(a) if w in ("Dungeons", "Light World", "Dark World")], ["Light World", "Dark World", "Dungeons"])
        tap(a, "group:2")
        self.assertEqual([w for w in words(a) if w in mapview.DUNGEONS], list(mapview.DUNGEONS))
        tap(a, "place:Swamp Palace")                # a dungeon opens
        self.assertEqual((m.inside, m.picking, m.follow), ("Swamp Palace", False, False))
        self.assertIn("Swamp Palace", words(a))
        tap(a, "leave")                             # and shows where it is on the way out
        self.assertEqual((m.inside, m.world, m.target[3]), (None, 1, "Swamp Palace"))
        self.assertIn("Swamp Palace", words(a))
        tap(a, "places")
        tap(a, "group:0")
        tap(a, "place:Bombos Tablet")               # nothing to go into: shown on the world
        self.assertEqual((m.inside, m.world, m.target[3]), (None, 0, "Bombos Tablet"))
        a.set("map_zoom", True)
        a.tick(0)
        self.assertEqual(m.middle, m.target[1:3])
        tap(a, "places")
        r.back()                                    # B closes the list, not the game
        self.assertFalse(m.picking)
        tap(a, "places")
        tap(a, "world")
        self.assertEqual((m.inside, m.target, m.picking), (None, None, False))
        tap(a, "follow")
        self.assertTrue(m.follow)
        # it opens on the list of where one is
        a.settings["map_zoom"] = False
        cave = {"g": "z", "room": 0x10B, "door": 0, "x": 20, "y": 20}
        for at, out, group in (({"g": "z", "w": 0, "x": 60, "y": 90}, None, 0), ({"g": "z", "w": 1, "x": 60, "y": 90}, None, 1),
                               ({"g": "z", "room": 0x70, "door": 4, "x": 16, "y": 9}, {"g": "z", "w": 0, "x": 128, "y": 110}, 2),
                               (cave, {"g": "z", "w": 1, "x": 60, "y": 90}, 1), (cave, {"g": "z", "w": 0, "x": 60, "y": 90}, 0)):
            room.where, room.outdoors = at, out
            a.moved()
            m.track()
            a.dirty, end = True, time.monotonic() + 3
            a.tick(0)
            while (a.dirty or a.held(a.now)) and time.monotonic() < end:     # (a door darkens the map for a moment first)
                a.tick(.01)
            tap(a, "places")
            self.assertEqual((m.picking, m.group), (True, group), at)
            tap(a, "group:%d" % ((group + 1) % 3))                  # another one stays while it is open
            a.tick(0)
            self.assertEqual(m.group, (group + 1) % 3)
            tap(a, "places")
        room.where, room.outdoors = {"g": "s", "a": 1, "x": 9, "y": 8}, None      # in Metroid: what the map shows
        a.moved()
        a.settings["map_zoom"] = True
        for world in (1, 0):
            m.look()
            m.game("z")
            m.inside, m.world, a.dirty = None, world, True
            a.tick(0)
            tap(a, "places")
            self.assertEqual(m.group, world)
            tap(a, "places")

    def test_no_tabs_before_the_game(self):
        a, r, room = screen()
        tabs = lambda: [h["key"] for h in a.canvas.hits if h["key"].startswith("tab:")]
        self.assertEqual(len(tabs()), 5)
        r.go(1)
        a._game_ended()
        a.emu.proc = None
        a.tick(0)
        self.assertEqual((r.page, tabs()), (0, []))
        r.tab(1)                                    # nor by the shoulder buttons
        self.assertEqual(r.page, 0)
        for key, page in (("players", 4), ("activity", 2)):
            tap(a, key)
            self.assertEqual((r.page, tabs()), (page, []))
            tap(a, "back")
            self.assertEqual((r.page, a.screen), (0, r))

    def test_what_i_found_myself(self):
        """is kept with its time, once, and stands among the session's events"""
        a, r, room = screen()
        room.checks = {}
        rules = room.rules = logic.Seed()
        rules.own = {256: 0x0B, 0: 0xC2, 257: 0x24, 300: 0x49}
        done, real = set(), (game.read_items, ending.running, logic.reach)
        game.read_items = lambda mem, checks=None: {"game": "z3", "have": {}, "done": set(done)}
        ending.running, logic.reach = lambda *a: False, lambda *a: None
        e = type("E", (), {"memory": lambda s: NO_SAVE, "loads": 0})()
        try:
            done |= {256}
            room._look(e)
            self.assertNotIn("own", room.g)
            room._look(e)
            self.assertEqual(room.g["own"], [[0, 256, 0x0B]])           # from before the app kept count
            done |= {0, 1}                                              # (1 is another player's)
            room._look(e)
            done -= {0}
            room._look(e)
            self.assertEqual(len(room.g["own"]), 1)                     # seen only once
            done |= {0}
            room._look(e)
            room._look(e)
            at = room.g["own"][1][0]
            self.assertEqual(room.g["own"][1:], [[at, 0, 0xC2]])
            self.assertLess(abs(time.time() - at), 5)
            done -= {0}
            for _ in range(3):
                room._look(e)
            done |= {0}
            for _ in range(3):                                          # an older state, and found again
                room._look(e)
            self.assertEqual(len(room.g["own"]), 2)
        finally:
            game.read_items, ending.running, logic.reach = real
        self.assertEqual(store.Store(a.store.folder).games[GUID]["own"], room.g["own"])
        ev = lambda i, t, **k: dict({"id": i, "from": 1, "to": 0, "type": net.ITEM_FOUND, "item": 0x0B, "location": 0,
                                     "message": "", "confirmed": True,
                                     "time": time.strftime(sync.STAMP, time.gmtime(t))}, **k)
        room.events = {1: ev(1, at - 60), 2: ev(2, at + 60), 3: ev(3, at - 90), 4: ev(4, 0, time="?")}
        self.assertEqual([e["id"] for e in room.activity()], [4, 3, 2, -2, 1, -1])
        room.others = {1: {5: ev(5, at + 90, to=2), 2: ev(2, at + 60, confirmed=False)}}
        self.assertEqual([e["id"] for e in room.activity()], [5, 4, 3, 2, -2, 1, -1])
        self.assertTrue(all(e["confirmed"] for e in room.activity()))           # (mine are the fresher ones)
        r.go(2)
        a.tick(0)
        self.assertIn("You found Missile", words(a))
        self.assertIn(game.LOCATIONS[256][0], words(a))                 # (no time to show)
        self.assertIn("Bow from Mia", words(a))
        self.assertIn("Mia found Bow for Boss", words(a))
        asked, real = [], net.get_report
        net.get_report = lambda token, seed, after, world, types: (asked.append((world, after)), ([], []))[1]
        room.token, room.seed["id"], room.others = "t", 1, {1: {7: ev(7, at, confirmed=False), 9: ev(9, at)}}
        try:
            room.poll_others()
        finally:
            net.get_report = real
        self.assertEqual(asked, [(1, 7), (2, 0)])               # what was still on its way is asked for again
        room.events, room.others, room.seed["mode"] = {}, {}, "singleplayer"
        a.dirty = True
        a.tick(0)
        self.assertIn("You found Missile", words(a))

    def test_my_own_finds_are_news(self):
        a, r, room = screen()
        room.checks, room.rules = {}, logic.Seed()
        room.rules.own = {i: 0x0B if i > 255 else 0xC2 for i in range(300)}
        del room.rules.own[7]
        now, real = [None], (game.read_items, ending.running, logic.reach)
        game.read_items = lambda mem, checks=None: now[0] and {"game": "z3", "have": {}, "done": set(now[0])}
        ending.running, logic.reach = lambda *a: False, lambda *a: None
        e = type("E", (), {"memory": lambda s: NO_SAVE, "loads": 0})()

        def look(done, times=2):
            now[0] = done
            for _ in range(times):
                room._look(e)
            said = list(room.news)
            room.news.clear()
            return said
        try:
            start = {0, 1, 256}
            self.assertEqual(look(start), [])                           # a save goes on
            self.assertEqual(look(start | {257}, 1), [])
            self.assertEqual(look(start | {257}, 1), ["You found Bow"])
            self.assertEqual(look(start | {257}, 5), [])                # once
            self.assertEqual(look({2}, 1), [])                          # a slip for one look
            self.assertEqual(look(start | {257}, 3), [])
            self.assertEqual(look(start | {257, 7}, 3), [])             # another player's: the session tells
            self.assertEqual(look(start | {257, 7, 3, 258}), ["You found Missile", "You found Bow"])
            look(start)                                                 # rewound, or a life lost
            self.assertEqual(look(start | {257}), ["You found Bow"])
            e.loads = 1                                                 # a state
            self.assertEqual(look(start | {3, 4}, 4), [])
            self.assertEqual(look(start | {3, 4, 5}), ["You found Missile"])
            look(None, 1)                                               # the start-up screens
            self.assertEqual(look(start | {3}, 4), [])
            self.assertEqual(look(set(range(100)), 4), [])
            room.news.append("You found Bow")
            a.tick(0)
            self.assertIn("You found Bow", words(a))
        finally:
            game.read_items, ending.running, logic.reach = real

    def test_nothing_is_taken_before_a_save_is(self):
        """what the RAM holds as a game starts is not what was found"""
        a, r, room = screen()
        room.seed["mode"], room.checks, room.rules = "normal", {}, logic.Seed()
        room.rules.own = {i: 0xC2 for i in range(100)}
        room.g["own"] = [[0, 1, 0xC2]] + [[50.5, i, 0xC2] for i in range(2, 60)] + [[70.5, 61, 0xC2]]     # as 1.0.12 did
        wram, sram = bytearray(b"\x55" * 0x20000), bytearray(b"\x60" * 0x8000)
        e = type("E", (), {"loads": 0, "memory": lambda s: game.Memory(
            lambda at, n: bytes(wram[at - 0x7E0000:at - 0x7E0000 + n]), lambda at, n: bytes(sram[at:at + n]))})()
        look = lambda: [room._look(e) for _ in range(3)]
        look()
        wram[0x998:0x99A] = b"\x08\0"                                   # the save RAM isn't its own yet
        look()
        self.assertIsNone(room.items)
        self.assertEqual(len(room.g["own"]), 60)
        wram[:], sram[:] = bytes(0x20000), bytes(0x8000)
        sram[game.GAME_FLAG:game.GAME_FLAG + 2] = b"\xff\xff"
        sram[0x3E1:0x3E3] = b"\xaa\x55"
        wram[0x998], wram[0xD870] = 8, 0x0C                             # two of those it told of
        look()
        self.assertEqual(room.items["done"], {2, 3})
        self.assertEqual([o[1] for o in room.g["own"]], [1, 2, 3, 61])
        wram[0x998], wram[0xD870:0xD880] = 1, b"\xff" * 16              # begun anew: the title
        look()
        self.assertEqual((room.items["done"], len(room.g["own"])), ({2, 3}, 4))

    def test_a_state_into_another_area_is_told(self):
        a, r, room = screen()
        e = type("E", (), {"loads": 0, "held": set(), "quiet_until": 0})()
        zelda, dark, cave = {"g": "z", "w": 0}, {"g": "z", "w": 1}, {"g": "z", "room": 5, "door": 0}
        area = lambda n: {"g": "s", "a": n, "id": 0x92FD}

        def see(p, side="s", flag=None, load=False):
            e.loads += load
            room.crossing = None
            for _ in range(2):
                room._cross(e, side, p.get("w"), flag)
                room._land(e, p)
            return room.crossing
        self.assertIsNone(see(area(1)))                                 # the first there is
        self.assertIsNone(see(area(4)))                                 # by a door: no state
        self.assertEqual(see(area(2), load=True), "area:2")
        self.assertIn(see(area(2), load=True), (None, ""))              # the same area
        self.assertEqual(see(dark, "z", True, load=True), "dark")
        self.assertTrue(room.dark)
        self.assertEqual(see(cave, "z", False, load=True), "light")     # indoors by the game's flag
        self.assertFalse(room.dark)
        room.about, room.leap = None, True                              # saved and quit
        self.assertEqual(see(area(0)), "area:0")

    def test_the_hotkeys_say_what_they_do(self):
        a, r, room = screen()
        a.emu.proc = type("P", (), {"poll": lambda s: None, "stdin": None, "returncode": 0})()
        self.assertIsNone(a.doing())
        a.did("save", "Saved in slot 1")
        a.emu.fast = True
        self.assertEqual(a.doing(), ("save", "Saved in slot 1"))
        a.dirty = True
        a.tick(0)
        self.assertIn("Saved in slot 1", words(a))
        a.hot = a.hot[:2] + (time.monotonic() - 0.01,)                  # its time is up, the other goes on
        a.tick(0)
        self.assertEqual(a.doing()[1], "Fast forward")
        a.emu.held.add("REWIND")
        for page in range(5):
            r.go(page)
            a.dirty = True
            a.tick(0)
            self.assertIn("Rewinding", words(a))
        a.emu.held.clear()
        a.emu.fast = False
        self.assertIsNone(a.doing())
        a.emu.proc = None

    def test_a_sprite_is_asked_about(self):
        a, r, room = screen()
        look = app.Look(a)
        look._lists = {"link": [("Original", ""), ("Boo", "boo")], "samus": [("Original", "")]}
        a.push(look)
        look.sprite("Link's sprite", "link")
        a.tick(0)
        tap(a, "c:1")
        self.assertIsInstance(a.screen, app.Ask)
        self.assertEqual(a.settings["link"], "")
        a.tick(0)
        self.assertIn("another area", " ".join(words(a)))
        next(h for h in a.canvas.hits if h["key"] == "yes")["fn"]()
        self.assertEqual(a.settings["link"], "boo")
        while a.screen is not look:
            a.pop()
        note = lambda: (setattr(a, "dirty", True), a.tick(0), any(w.startswith("Changes show") for w in words(a)))[2]
        self.assertFalse(note())                                        # no game runs
        a.emu.proc = type("P", (), {"poll": lambda s: None, "stdin": None, "returncode": 0})()
        a.built_look = a.look()
        self.assertFalse(note())                                        # nothing is different from the game's
        a.settings["quick_swap"] = not a.settings["quick_swap"]
        self.assertTrue(note())
        a.settings["quick_swap"] = not a.settings["quick_swap"]
        self.assertFalse(note())                                        # and back again
        a.settings["link"] = ""
        look.sprite("Link's sprite", "link")
        a.tick(0)
        tap(a, "c:1")                                                   # back to the one the game shows: no question
        self.assertNotIsInstance(a.screen, app.Ask)
        self.assertEqual(a.settings["link"], "boo")
        a.emu.proc = None

    def test_alone_there_are_no_players(self):
        a, r, room = screen()
        room.seed["mode"], a.dirty = "normal", True
        a.tick(0)
        self.assertEqual([h["key"] for h in a.canvas.hits if h["key"].startswith("tab:")], ["tab:%d" % i for i in range(4)])
        r.tab(-1)
        self.assertEqual(r.page, 3)
        a.game_up, a.dirty = False, True
        a.tick(0)
        self.assertFalse({"share", "players"} & {h["key"] for h in a.canvas.hits})

    def test_the_fanfare(self):
        a, r, room = screen()
        a.sheets.add("icons")
        news = lambda i, head="You found": sync.News("You found " + game.item_name(i), i, head)
        room.tell({"id": 1, "from": 1, "to": 0, "item": 0x0A, "type": net.ITEM_FOUND})
        room.tell({"id": 2, "from": 0, "to": 2, "item": 0xB4, "type": net.ITEM_FOUND})
        self.assertEqual([n.head for n in room.news], ["Mia found your", "Sent to Boss"])
        a.tick(0)
        self.assertEqual(a.party[0], "Mia found your Hookshot")
        big = lambda: [o for o in a.over if o[0] == "t" and o[3] == "Hookshot"]
        hits = [h["key"] for h in a.canvas.hits]
        a.party = a.party[0], a.party[1] - 1
        a.dirty = True
        a.tick(0)
        self.assertGreater(big()[0][4], 30)
        self.assertEqual([h["key"] for h in a.canvas.hits], hits)               # nothing is in the way of a finger
        a.party = a.party[0], a.party[1] - 2
        a.dirty = True
        a.tick(0)
        self.assertTrue(big())                                                  # (it stays for over four seconds)
        a.party = a.party[0], a.party[1] - 2
        a.dirty = True
        a.tick(0)
        self.assertEqual((big(), a.party), ([], None))
        for i in game.ITEMS:                                # every one fits, on the screen and in its line
            for t in (0, 0.1, 0.3, 1, 2.3):
                c = ui.Canvas()
                self.assertTrue(fanfare.draw(c, news(i, "Averyveryverylongname found your"), t, True))
                for o in c.ops:
                    if o[0] == "r":
                        self.assertTrue(o[1] >= -200 and o[3] > 0 and o[4] > 0)
                    if o[0] == "t" and t >= 1:
                        self.assertLessEqual(o[1] + ui.width(o[3], o[4], o[5]), 640)
                        self.assertNotIn("\u2026", o[3])
        z = mapmaker.z_text()                               # and in the letters of its own game, where they are there
        n, (cw, tall) = len(mapmaker.S_TEXT), mapmaker.CELL["s"]
        own = {"z": mapmaker.spread("z", z), "s": mapmaker.spread("s", (n * cw, tall, b"\xff" * (n * cw * tall * 4)))}
        self.assertTrue(all(w > 2 for _, w in own["z"].values()))
        for i in game.ITEMS:
            c, which = ui.Canvas(), "s" if i >= 0xB0 else "z"
            fanfare.draw(c, news(i), 2.3, True, own)
            o = [o for o in c.ops if o[0] == "i" and o[1] == "map.text." + which]
            self.assertEqual(len(o), len(game.item_name(i).replace(" ", "")), game.item_name(i))
            self.assertFalse([x for x in c.ops if x[0] == "t" and x[3] == game.item_name(i)])
            for x, y, w, h in (x[6:10] for x in o):
                self.assertTrue(130 <= x and x + w <= 632 and 224 - 20 <= y and y + h <= 224 + 58, (i, x, y, w, h))
        c = ui.Canvas()
        fanfare.draw(c, news(0xFFFF), 2.3, True, {"s": {"I": (0, 8)}})     # a letter it lacks: all in ordinary ones
        self.assertFalse([o for o in c.ops if o[1] == "map.text.s"])
        room.news.extend([news(0x0B)] * 9)                  # many at once: the status line does
        a.news_text = ""
        a._clock(time.monotonic())
        self.assertIsNone(a.party)
        room.news.clear()
        a.settings["fanfare"], a.news_text = False, ""
        room.news.append(news(0x0B))
        a._clock(time.monotonic())
        self.assertEqual((a.news_text, a.party), ("You found Bow", None))
        # its clock starts once the page is there, and no page is drawn while the banner opens or closes
        a.settings["fanfare"], a.news_text, drawn, real = True, "", [], a.draw
        a.draw = lambda: (drawn.append(1), real())[1]
        room.news.append(news(0x0A))
        a.tick(0)
        self.assertEqual((len(drawn), a.partying), (1, a.party[0]))
        for at, page in ((.1, 0), (1, 1), (fanfare.LASTS - .1, 0), (fanfare.LASTS + .1, 1)):
            a.party, a.dirty = (a.party[0], time.monotonic() - at), True
            drawn.clear()
            a.tick(0)
            self.assertEqual(len(drawn), page, at)

    def test_the_dark_worlds_colours(self):
        a, r, room = screen()
        room.where, room.dark = {"g": "z", "w": 1, "x": 9, "y": 9}, True
        room.g["side"] = room._side = "z"
        a.tick(0)
        self.assertIs(a.hyrule, ui.DARK)
        for zoom in (False, True):
            r.map.set_zoom(zoom)
            for kind, world, colours in (("light", 0, ui.ZELDA), ("dark", 1, ui.DARK)):
                a.voyage, a.dirty = None, True
                a.tick(0)
                before, over, worn = a.canvas, list(a.over), a.worn
                room.crossing, room.dark = kind, bool(world)            # by the mirror they are there at once
                room.where = {"g": "z", "w": world, "x": 200, "y": 200}
                room.moved()
                for t in (0, 0.2, 0.5):                                 # until it is covered the page stays as it was
                    a.voyage and setattr(a.voyage, "began", time.monotonic() - t)
                    a.dirty, a.over_due = True, 0
                    a.tick(0)
                    self.assertIs(a.canvas, before)
                    self.assertIs(a.worn, worn)
                    self.assertEqual([o for o in a.over[:len(over)]], over)
                    self.assertFalse([o for o in a.over if o[0] == "v"][0][8])
                a.voyage.began = time.monotonic() - voyage.OPENS - 0.05
                a.tick(0)
                self.assertIsNot(a.canvas, before)                      # and then it changes, behind it
                self.assertIs(a.worn, colours)
                self.assertTrue([o for o in a.over if o[0] == "v"][0][8])
        room.where, room.crossing = None, "dark"                        # called off: at once
        a.tick(0)
        room.crossing, room.dark = "", True
        a.tick(0)
        self.assertIs(a.worn, ui.DARK)
        a.voyage, room.dark = None, True
        a.tick(0)
        self.assertIs(a.hyrule, ui.DARK)
        room.g["side"] = room._side = "s"                               # in Metroid there is none
        a.tick(0)
        self.assertIs(a.hyrule, ui.ZELDA)

    def test_stairs_and_doors_lead_on(self):
        a, r, room = screen()
        m, find = r.map, where.find
        for room_, ways in where.DOORS.items():             # every one of them leads somewhere, and stairs lead back
            for x, y, kind, *to in ways:
                self.assertIn(kind, mapview.WAYS)
                if kind == "out":
                    self.assertTrue(to[0] in (0, 1) and 0 < to[1] < 256 and 0 < to[2] < 256, (room_, to))
                    continue
                here, there = (find({"room": n, "x": b, "y": c})[0] for n, b, c in ((int(room_), x, y), to))
                self.assertTrue(here == there or not {here, there} & set(mapview.DUNGEONS), (here, there))
                if kind == "door":
                    self.assertIn([to[1], to[2], "door", int(room_), x, y], where.DOORS[str(to[0])])
                if kind in ("up", "down"):
                    self.assertIn([to[1], to[2], "down" if kind == "up" else "up", int(room_), x, y], where.DOORS[str(to[0])])
        for name, floors in where.PLACES["places"].items(): # out of every place, near where the world's map has it
            outs = [w[3] for f in floors for w in where.ways(f) if w[2] == "out"]
            spots = [z for z in where.PLACES["z"] if z[5] == name]
            if name in mapview.DUNGEONS:
                self.assertTrue(any(abs(o[1] - z[1]) + abs(o[2] - z[2]) < 14 and o[0] == z[0] for o in outs for z in spots), name)
        self.assertIn((144, 100.5, "up", ("Eastern Palace", 1, 144, 100.5)), where.ways(where.floors("Eastern Palace")[0]))

        def ways():
            a.dirty = True
            a.tick(0)
            return [h["key"] for h in a.canvas.hits if h["key"].startswith("way:")]
        m.open("Eastern Palace")
        self.assertEqual(len(ways()), 2)
        kinds = [w[2] for w in m.ways[1]]
        self.assertIn("out", kinds)
        tap(a, "way:%d" % kinds.index("up"))
        self.assertEqual((m.inside, m.floor, m.chosen, m.follow), ("Eastern Palace", 1, mapview.LANDED, False))
        self.assertEqual(a.note_text, "Eastern Palace 2F")
        self.assertEqual(ways(), ["way:0"])
        tap(a, "way:0")
        self.assertEqual(m.floor, 0)
        ways()
        tap(a, "way:%d" % kinds.index("out"))
        self.assertEqual((m.inside, m.world, m.target[3]), (None, 0, "Way out of Eastern Palace"))
        self.assertEqual(ways(), [])

    def test_a_mark_opens_where_its_door_leads(self):
        a, r, room = screen(map_zoom=True, map_show=1, tools=False)
        m, ways = r.map, mapview.entries()
        for z in mapview.PLACES["z"]:
            if not z[5]:
                continue
            n, (place, floor, x, y), door = ways[z[3]]
            self.assertLessEqual(abs(door[1] - 1 - z[1]) + abs(door[2] - 1 - z[2]), 2, z)       # it stands on its door
            m.spot(z[3], z[4], z[5], False)
            self.assertEqual((m.inside, m.floor), (place, floor), z)
            if z[3] not in ("Kakariko Tavern",):            # (whose mark is at the back)
                self.assertTrue(any(w[2] == "out" and door in where.doors(w[3]) for w in
                                    where.ways(where.floors(place)[floor])), z)
            a.dirty = True
            a.tick(0)
            m.leave()                                       # and back to the same mark
            self.assertEqual(list(m.target[:4]), z[:4])
        # the chest of the house with the chickens is behind its other door
        z = next(z for z in mapview.PLACES["z"] if z[3] == "Chicken House")
        m.choose(z[3], z)
        self.assertNotEqual(m.inside, "Chicken House")
        door = next(w for w in where.ways(where.floors(m.inside)[0]) if w[2] == "door")
        m.go_way("door", door[3])
        self.assertEqual(m.inside, "Chicken House")
        self.assertTrue(m.locate(z[4][0], 0))               # and shown at once where it is looked for
        self.assertEqual(m.inside, "Chicken House")
        # all four ways into Desert Palace: one is its mark, the others lie around it
        for close in (2., 3.5, 5.):
            m.view, m.inside, m.world, m.follow, m.cam, m.close, m.near = "z", None, 0, False, [40, 196], close, False
            a.dirty = True
            a.tick(0)
            hits = {h["key"]: a.canvas.box(h) for h in a.canvas.hits}
            mid = lambda k: (hits[k][0] + hits[k][2] / 2, hits[k][1] + hits[k][3] / 2)
            mark, by = mid("m:Desert Palace"), {w[6]: "in:%d" % n for n, w in enumerate(where.ENTRANCES) if 9 <= w[6] <= 12}
            self.assertNotIn(by[9], hits)
            for e, k, way in ((10, 0, 1), (11, 0, -1), (12, 1, -1)):
                self.assertGreater((mid(by[e])[k] - mark[k]) * way, 17)

    def test_closer_without_a_new_page(self):
        """while two fingers or the slider are on their way only the map changes, and each place is where it will be"""
        a, r, room = screen(map_zoom=True, map_show=1)
        m, real, pages = r.map, a.draw, []
        room.where = {"g": "z", "w": 0, "x": 128, "y": 128}
        a.tick(0)
        m.game("z")
        m.look()
        m.cam, m.world, m.close = [120, 130], 0, 2.
        a.dirty = True
        a.tick(0)
        settle(a)
        a.draw = lambda: (pages.append(1), real())
        a.on_touch("down", 300, 220)
        a.on_touch("two", 280, 220, 360, 220)
        a.tick(0)
        n = len(pages)
        for i in range(1, 30):
            a.on_touch("two", 280 - i * 2, 220, 360 + i * 2, 220)
            a.tick(0)
            z = [o for o in a.over if o[0] == "z"]
            self.assertEqual(len(z), 1)
            self.assertAlmostEqual(z[0][5], m.close / 2, 3)
        self.assertEqual(len(pages), n)
        k, dx, dy, ground, pins = z[0][5:]
        self.assertEqual([o[1] for o in ground], ["map.z0"])
        grown = sorted((x * k + dx, y * k + dy) for x, y, _ in pins)
        a.on_touch("two")
        a.tick(0)
        self.assertEqual(len(pages), n + 1)
        self.assertFalse([o for o in a.over if o[0] == "z"])
        # the marks of the new page are where they had gone, but for doors that stand aside from one
        now = [(a.canvas.box(h)[0] + a.canvas.box(h)[2] / 2, a.canvas.box(h)[1] + a.canvas.box(h)[3] / 2)
               for h in a.canvas.hits if h["key"].startswith(("m:", "warp:", "in:", "vortex:"))]
        near = sum(1 for x, y in grown if any(abs(x - p) < 2.5 and abs(y - q) < 2.5 for p, q in now))
        self.assertGreater(len(grown), 100)
        self.assertGreater(near, len(grown) - 12)
        # and the player stays on their place
        m.track()
        a.dirty = True
        a.tick(0)
        m.set_close(m.close + .7, True)
        a.draw_over()
        self.assertEqual(m.around, (320, 224))

    def test_all_of_a_world_is_drawn_once(self):
        a, r, room = screen(map_zoom=True, map_show=1)
        m, real, pages = r.map, a.draw, []
        settle(a)
        for m.close in (2., 3.5, 5.):
            m.game("z")
            m.follow, m.inside, m.world, m.cam = False, None, 0, [128, 128]
            a.dirty = True
            a.tick(0)
            a.draw = lambda: (pages.append(1), real())
            sheet = {id(o[7]) for o in a.over if o[0] == "s"}
            for x, y in ((0, 0), (256, 0), (256, 256), (0, 256)):
                m.cam, a.over_due = [x, y], 0
                a.tick(0)
                self.assertEqual({id(o[7]) for o in a.over if o[0] == "s"}, sheet)
            self.assertEqual(pages, [])
            a.draw = real

    def test_the_pad_goes_by_what_shows_of_the_map(self):
        a, r, room = screen(map_zoom=True, map_show=1)
        m = r.map
        for cam in ([40, 60], [128, 128], [220, 200]):
            m.game("z")
            m.follow, m.inside, m.world, m.cam, m.close = False, None, 0, cam, 5.
            a.dirty = True
            a.tick(0)
            rnd, a.pad, a.focus = random.Random(2), True, "places"
            for _ in range(60):
                a._move(*rnd.choice(((0, 1), (0, 1), (1, 0), (-1, 0), (0, -1))))
                h = next(h for h in a.canvas.hits if h["key"] == a.focus)
                if h.get("slides"):
                    x, y, w, hh = a.canvas.box(h)
                    self.assertTrue(0 <= x + w / 2 < 640 and 92 <= y + hh / 2 < 428, a.focus)

    def test_the_line_tells_of_the_map_that_shows(self):
        a, r, room = screen()
        m = r.map
        room.where = room.outdoors = {"g": "z", "w": 0, "x": 204, "y": 84}
        a.tick(0)
        self.assertIn("Potion Shop Grounds", words(a))

        def look(do):
            do()
            a.note_text, a.dirty = "", True
            a.tick(0)
            return words(a)
        cave = where.find({"room": 0xE3, "x": 16, "y": 60})[0]
        for part in (cave, where.find({"room": 0xE3, "x": 48, "y": 50})[0], "Magic Bat"):
            w = look(lambda: m.open(part))
            self.assertNotIn("Potion Shop Grounds", w)
            self.assertGreaterEqual(w.count("Magic Bat's Cave"), 2)     # in the line, and over the map
        self.assertIn("Brinstar", look(lambda: (m.game("s"), m.pick_area(1))))
        self.assertIn("Potion Shop Grounds", look(m.track))

    def test_the_cave_of_the_magic_bat(self):
        """from its entrance through both rooms to the bat, and back"""
        here = where.find({"room": 0xE3, "x": 16, "y": 60})[:2]
        way = [here]
        while way[-1][0] != "Magic Bat":
            way.append(next(q[3][:2] for q in where.ways(where.floors(way[-1][0])[way[-1][1]])
                            if q[2] == "door" and q[3][:2] not in way))
        self.assertEqual(len(way), 3)
        self.assertEqual([q[3][:2] for q in where.ways(where.floors("Magic Bat")[0])], [way[1]])

    def test_the_slider_is_seen_through(self):
        """as the sun over it: in pictures, for a plain shape hides what is under it"""
        a, r, room = screen(map_zoom=True)
        m = r.map
        m.game("z")
        for m.close in (2., 3.3, 5.):
            a.dirty = True
            a.tick(0)
            ops = a.canvas.ops + a.over
            parts = [o for o in ops if o[0] == "i" and o[1].startswith("close.")]
            self.assertEqual({o[1] for o in parts}, {k[0] for k in app.KNOBS})
            knob = next(o for o in parts if o[1] == "close.knob")
            for o in parts:                                                 # (one lies on another by its shade at most)
                if o[1] == "close.track":
                    self.assertTrue(o[7] + o[9] <= knob[7] + 5 or o[7] >= knob[7] + knob[9] - 5, (o, knob))
            self.assertFalse([o for o in ops if o[0] == "r" and len(o[5]) > 7])
        px = ui.soft(*app.KNOBS[3][1:])                                     # as clear as the sun, with edges as soft
        at = lambda x, y: tuple(px[(y * 26 + x) * 4:][:4])
        sheet, (x0, y0, w0, h0) = ui.glyph_sheet(), ui.glyph("sun", ui.GHOST)
        self.assertEqual(at(0, 0)[3], 0)
        self.assertGreater(at(13, 13)[3], 250)                              # (its own shade lies under it, as under the sun)
        self.assertAlmostEqual(at(13, 13)[0], sheet[2][((y0 + 12) * sheet[0] + x0 + 12) * 4 + 3], delta=6)
        self.assertGreater(len({at(x, 13) for x in range(13)}), 4)

    def test_the_worlds_keep_their_zoom(self):
        """whatever it is in a place, and whichever way one comes back out"""
        fairy, first = where.find({"room": 0x115, "x": 48, "y": 60}), (1, 28, 205)
        for world in (True, False):
            for place in (True, False):
                a, r, room = screen(map_zoom=world)
                m = r.map
                m.close = 3.5
                room.where = room.outdoors = {"g": "z", "w": 0, "x": 211, "y": 165}
                m._shown = lambda: False
                a.dirty = True
                a.tick(0)
                for really in (True, False):                # they are in there; or it is looked into, by its button
                    if really:
                        room.where = {"g": "z", "room": 0x115, "x": 48, "y": 60}
                        a.dirty = True
                        a.tick(0)
                    else:
                        m.go_way("in", fairy, (0, 211, 165))
                    self.assertEqual((m.inside, m.zoom), (fairy[0], False))
                    for back in (lambda: m.go_way("out", first), m.leave, m.whole, lambda: m.game("s")):
                        m.view, m.inside = "z", fairy[0]
                        m.set_zoom(place)
                        self.assertEqual((m.zoom, a.settings["map_zoom"]), (place, world))
                        back()
                        self.assertEqual((m.zoom, a.settings["map_zoom"], m.close), (world, world, 3.5))
                    m.game("z")

    def test_out_of_a_cave_with_many_doors(self):
        a, r, room = screen(map_zoom=True)
        m = r.map
        shared = 0
        for w, x, y, n, rx, ry, _ in where.ENTRANCES:       # looked into by its button, each leads back to where it is
            to = where.find({"room": n, "x": rx, "y": ry})
            m.go_way("in", to, (w, x, y))
            outs = [q[3] for q in where.ways(where.floors(to[0])[to[1]]) if q[2] == "out"]
            out = next((q for q in outs if (w, x, y) in where.doors(q)), None)
            if not out:
                continue                                    # (a hole one falls into)
            shared += len(where.doors(out)) > 1
            m.go_way("out", out)
            self.assertEqual(m.target[:3], (w, x, y))
        self.assertEqual(shared, 17)
        # walked into, by where they were; and with nothing to go by it doesn't guess
        fairy, first = {"g": "z", "room": 0x115, "x": 48, "y": 60}, (1, 28, 205)
        self.assertEqual(len(where.doors(first)), 7)
        for at in ((0, 211, 165), (1, 104, 48)):
            for p in (dict(zip("wxy", at), g="z"), fairy):
                room.where = p
                room.outdoors = p if "w" in p else room.outdoors
                m._shown = lambda: False
                a.dirty = True
                a.tick(0)
            m.go_way("out", first)
            self.assertEqual(m.target[:3], at)
        room.where = room.outdoors = m.entered = None
        m.look()
        m.inside, m.target = where.find(fairy)[0], None
        m.go_way("out", first)
        self.assertEqual((m.target, a.note_text), (None, "Several doors lead here, in different places"))

    def test_doors_beside_and_ways_in_from_the_world(self):
        a, r, room = screen()
        m = r.map
        cave = lambda n: next(where.find({"room": n, "x": x, "y": y}) for w, _, _, q, x, y, _ in where.ENTRANCES if q == n)
        west, east = cave(0xE6), cave(0xE7)
        self.assertEqual({names.title(p[0]) for p in (west, east)}, {"Death Mountain Return Cave"})
        self.assertEqual(names.title("Sick Kid"), "Sick Kid's House")
        for w in where.ENTRANCES:                           # each has a name
            self.assertNotEqual(names.title(where.find({"room": w[3], "x": w[4], "y": w[5]})[0]), names.CAVE, w)

        def keys(kind):
            a.dirty = True
            a.tick(0)
            return [h["key"] for h in a.canvas.hits if h["key"].startswith(kind)]
        m.go_way("in", west)
        self.assertTrue(keys("way:"))
        tap(a, "way:%d" % [w[2] for w in m.ways[1]].index("door"))
        self.assertEqual((m.inside, a.note_text), (east[0], "Death Mountain Return Cave"))

        a.settings["map_zoom"], a.settings["map_show"], m.near = True, 2, False     # no marks: a button on every one
        m.look()
        m.inside, m.world, m.cam = None, 0, [101, 38]
        self.assertFalse(m.marked)
        n = next(i for i, w in enumerate(where.ENTRANCES) if w[3] == 0xE7)
        shown = keys("in:")
        self.assertIn("in:%d" % n, shown)
        self.assertTrue(all(where.ENTRANCES[int(k[3:])][0] == 0 for k in shown))
        tap(a, "in:%d" % n)
        self.assertEqual((m.inside, m.follow), (east[0], False))
        m.inside, m.cam = None, [40, 140]
        bare = keys("in:")
        a.settings["map_show"] = 1                                  # where a mark shows that leads in, none
        sick = "in:%d" % next(i for i, w in enumerate(where.ENTRANCES) if w[3] == 0x102)
        self.assertIn(sick, bare)
        self.assertNotIn(sick, keys("in:"))
        a.settings["map_zoom"] = False
        self.assertEqual(keys("in:"), [])                           # they would be too small

    def test_the_tutorial(self):
        from smz3 import tour
        a, r, room = screen()
        room.idles = True

        def look():
            a.wait = launch.Wait(time.monotonic(), a.emu.loads, True)
            a.dirty = True
            a.tick(0)
        keys = lambda: [h["key"] for h in a.canvas.hits]
        full, seen = [dict(w, settings='{"keyshuffle":"keysanity"}') for w in room.worlds], {}
        a.settings["tools"] = False                                     # (put away: it shows them all the same)
        for up in (True, False):
            for alone in (False, True):
                for race in (False, True):
                    a.game_up = up
                    room.worlds = [dict(w, settings='{"race":"%s"}' % str(race).lower()) for w in full]
                    room.seed = dict(room.seed, mode="singleplayer" if alone else "multiworld")
                    r.page, r.view, r.gear = 0, 1, False
                    look()
                    tap(a, "tour")
                    titles, light = [], tour.light
                    many = len(tour.steps(r))
                    tour.light = lambda hits, at: titles.append(light(hits, at)) or titles[-1]
                    try:
                        for n in range(many):
                            look()
                            self.assertTrue(titles[-1], tour.steps(r)[n])       # what it tells of is there
                            self.assertTrue(all(k.startswith("tour:") for k in keys()))
                            self.assertEqual(("tour:back" in keys(), "tour:close" in keys()), (n > 0, n + 1 < many))
                            tap(a, "tour:next")
                    finally:
                        tour.light = light
                    self.assertEqual((r.tour, r.page, r.view, r.gear), (None, 0, 1, False))
                    seen[up, alone, race] = {q.title for q in tour.steps(r)}
                    look()
                    self.assertIn("tour", keys())
                    names_ = seen[up, alone, race]
                    self.assertEqual("Players" in names_, not alone)
                    for t in ("Hints", "The eye", "Save states", "Speed", "Screenshot", "More room"):
                        self.assertEqual(t in names_, not race)
                    said = " ".join(q.text for q in tour.steps(r))
                    self.assertEqual("Reachable" in said, not race)
        a.game_up = True
        room.worlds = full
        r.start_tour()
        r.step_tour([q.title for q in tour.steps(r)].index("Hints"))
        boxes, light = [], tour.light                                   # two buttons have a box each
        tour.light = lambda hits, at: boxes.extend(light(hits, at)) or boxes[-2:]
        try:
            look()
        finally:
            tour.light = light
        (x, y, w, h), (_, y2, _, h2) = one, two = boxes[-2:]
        self.assertTrue(y + h < y2 or y2 + h2 < y)
        dark = tour.shade([one, two])
        self.assertEqual(sum(b[2] * b[3] for b in dark + [one, two]), 640 * 480)
        between = min(y + h, y2 + h2) + 2
        self.assertTrue(any(b[0] <= x + 9 < b[0] + b[2] and b[1] <= between < b[1] + b[3] for b in dark))
        r.end_tour()
        room.seed = dict(room.seed, mode="multiworld")
        for title, seen in (("Activity", ["tab:2"]), ("Players", ["tab:4", "share"]), ("The settings", ["reset", "quit"])):
            r.start_tour()
            r.step_tour([q.title for q in tour.steps(r)].index(title))
            step = tour.steps(r)[r.tour]
            hits, light = {}, tour.light
            tour.light = lambda h, at: hits.update({q["key"]: q["box"] for q in h}) or light(h, at)
            try:
                look()
            finally:
                tour.light = light
            high = 112 + 23 * len(ui.wrap(step.text, 17, 0, 640 - 72))
            for k in seen:                                              # in the light, and clear of the words
                x, y, w, h = hits[k]
                self.assertTrue(y >= step.low or y + h <= step.low - high, (title, k))
                self.assertTrue(any(b[0] <= x and b[1] <= y and x + w <= b[0] + b[2] and y + h <= b[1] + b[3]
                                    for b in light([{"key": q, "box": b} for q, b in hits.items()], step.at)), (title, k))
            self.assertTrue([o for o in a.over if o[0] == "i" and o[1] == "dusk" and o[3] == 120 * tour.GLASS])
            r.end_tour()
        r.page, r.view = 0, 1
        look()
        tap(a, "tour")
        r.tab(1)
        self.assertEqual(r.tour, 1)
        r.back()
        self.assertIsNone(r.tour)
        r.page = 2
        r.start_tour()                                                  # it goes with the game, under a finger too
        look()
        held = [h["fn"] for h in a.canvas.hits]
        a.game_up, a.wait = False, None
        a.tick(0)
        self.assertEqual((r.tour, r.page), (None, 2))
        for fn in held:
            fn()
        self.assertEqual((r.tour, r.page), (None, 2))

    def test_a_race_in_the_dark(self):
        ram = bytearray(0x20000)
        ram[0x10], ram[0xA0], ram[0x22], ram[0x20] = 7, 0x77, 0x80, 0x80
        ram[0x23], ram[0x21], ram[0x1B] = 0x0E, 0x0E, 1
        e = type("E", (), {"sram_parts": lambda s, o, n: [(0x1000000, n)], "read_all": lambda s, p: {
            (at, n): b"\0\0" if at == 0x1000000 else bytes(ram[at - 0x7E0000:][:n]) for at, n in p}})()
        a, r, room = screen()
        for unlit, torches, lamp, dark in ((0, 0, 0, False), (1, 0, 0, True), (1, 1, 0, False), (1, 0, 1, False)):
            ram[0xC005], ram[0x45A], ram[0xF34A] = unlit, torches, lamp
            room.where = where.ask(e, game.GAME_FLAG)
            self.assertEqual(room.where.get("dark", False), dark)
            for race in ("false", "true"):
                room.worlds = [dict(w, settings='{"race":"%s"}' % race) for w in room.worlds]
                a.dirty = True
                a.tick(0)
                hides = dark and race == "true"
                says = lambda: ("The map comes back with a light" in words(a)) == hides
                self.assertTrue(until(a, says), (unlit, torches, lamp, race))
                self.assertEqual(any(h["key"].startswith("way:") for h in a.canvas.hits), not hides)

    def test_the_map_goes_and_comes_at_a_door(self):
        a, r, room = screen(map_zoom=True)
        m = r.map
        shades = lambda: [o[3] // 120 for o in a.over if o[0] == "i" and o[1] == "dusk"]
        dark = lambda: sum(o[3] * o[4] for o in a.over if o[0] == "r" and o[5] == mapview.NIGHT)     # so much of the box is
        whole = m.box_w * 264

        def at(**where_):
            if where_:
                room.where = dict({"g": "z"}, **where_)
                room.shuts = None
            a.over_due = 0
            a.tick(0)

        def late(seconds):
            """so long after it began"""
            if m.dusk is not None:
                m.dusk = time.monotonic() - seconds
                m.came = m.came and m.dusk
            else:
                m.dawn = [time.monotonic() - seconds] * 2
            at()
        ready, m._ready = m._ready, lambda key: True
        field, hera, up = {"w": 0, "x": 120, "y": 120}, {"room": 0x77, "door": 0, "x": 32, "y": 50}, \
            {"room": 0x31, "door": 0, "x": 32, "y": 50}
        at(**field)
        at()
        self.assertEqual((m.dusk, m.dawn, shades(), dark()), (None, None, [], 0))
        # the game's circle closes: so does the map's, around where he is; the page waits meanwhile
        room.shuts = time.monotonic() - .1, None
        at()
        some, page = dark(), a.canvas
        self.assertTrue(m.round and 0 < some < whole)
        self.assertEqual(m.around, (320, 224))
        a.dirty = True
        late(.2)
        self.assertGreater(dark(), some)
        late(1)
        self.assertEqual((dark(), a.canvas, m.inside), (whole, page, None))         # shut, for as long as the game takes
        at(**hera)
        self.assertEqual((m.inside, m.dusk, dark()), ("Tower of Hera", None, whole))
        self.assertIsNot(a.canvas, page)
        late(.15)
        self.assertTrue(0 < dark() < whole)
        late(mapview.DAWN)
        self.assertEqual((m.dawn, dark(), shades()), (None, 0, []))
        # from room to room in a shade, and only where another map comes
        room.shuts = time.monotonic(), 0x77
        at()
        self.assertIsNone(m.dusk)
        room.shuts = time.monotonic(), 0x31
        at()
        self.assertEqual((m.dusk is not None, m.round), (True, False))
        late(.15)
        some = shades()[0]
        self.assertTrue(0 < some < mapview.DUSKS - 1 and not dark())
        late(1)
        self.assertEqual(set(shades()), {mapview.DUSKS - 1})
        at(**up)
        self.assertEqual((m.floor, m.dusk, set(shades())), (2, None, {mapview.DUSKS - 1}))
        late(.2)
        self.assertLess(shades()[0], some + 1)
        late(1)
        # without a word before it: once they are there. It waits for the pictures, but not for ever
        m._ready = lambda key: False
        at(**field)
        self.assertEqual((m.inside, m.round), ("Tower of Hera", True))
        late(mapview.DUSK + .1)
        self.assertEqual(m.inside, "Tower of Hera")
        late(mapview.DUSK + mapview.WAITS + .1)
        self.assertEqual((m.inside, m.dusk), (None, None))
        late(1)
        m._ready = ready
        self.assertTrue(m._ready(("z", 0)))
        # one that comes to nothing, or that is never heard of again
        room.shuts = time.monotonic(), None
        at()
        at(**field)
        self.assertEqual((m.dusk, m.dawn is not None), (None, True))
        late(1)
        room.shuts = time.monotonic() - mapview.LOST, None
        at()
        self.assertIsNone(m.dusk)
        # nothing of it on the way to the other world or game, and while the map isn't there
        for to in (dict(w=1, x=120, y=120), dict(g="s", a=0, id=0x91F8, x=20, y=5)):
            at(**to)
            self.assertEqual((m.dusk, m.dawn), (None, None))
        at(**field)
        r.go(1)
        at()
        at(**hera)
        self.assertEqual((m.dusk, m.inside), (None, "Tower of Hera"))

    def test_every_place_fills_the_map(self):
        """as far as it goes, and with all of its buttons in sight"""
        places = {where.find({"room": w[3], "x": w[4], "y": w[5]})[0] for w in where.ENTRANCES} | \
            set(mapview.PLACES["places"])
        for tools in (True, False):
            a, r, room = screen(map_zoom=False, tools=tools)
            m, high = r.map, 264 if tools else 336
            for p in places:
                m.open(p)
                for m.floor in range(len(where.floors(p))):
                    a.dirty = True
                    a.tick(0)
                    f = where.floors(p)[m.floor]
                    x, w, side, t = m._fit(p, f, len(where.floors(p)) > 1, high, False)[:4]
                    wide, tall = f["b"][2] * t, f["b"][3] * t
                    self.assertTrue(wide <= w and tall <= high, (p, m.floor))
                    self.assertTrue(wide > w - 45 or tall > high - 45, (p, m.floor, wide, tall))
                    ways = [h for h in a.canvas.hits if h["key"].startswith("way:")]
                    self.assertEqual(len(ways), len(where.ways(f)), (p, m.floor))
                    for h in ways:
                        bx, by, bw, bh = h["box"]
                        self.assertTrue(x <= bx + 5 and bx + bw - 5 <= x + w and 92 <= by + 4 and by + bh - 4 <= 92 + high,
                                        (p, m.floor, h["box"]))

    def test_two_doors_in_a_row_are_one_shade(self):
        """between two caves of a room he is in the wall for a while: that is no place of its own"""
        for number, path, ends in (
                (0x55, [(16, 40, 0), (16, 33, 1), (16, 31, 1), (24, 27, 1), (24, 20, 1), (24, 20, 0)], ("Link's Uncle",) * 2),
                (0x108, [(24, 48, 0), (31, 48, 1), (33, 48, 1), (36, 48, 1), (40, 48, 0)], (None, "Chicken House")),
                (0xE3, [(48, 42, 0), (48, 36, 1), (48, 30, 1), (48, 24, 1), (48, 20, 0)], (None, "Magic Bat"))):
            a, r, room = screen()
            m = r.map
            m._ready = lambda key: True
            goes, real = [], m._goes
            m._goes = lambda *q: (goes.append(q), real(*q))
            seen = []
            for n, (x, y, moves) in enumerate(path):
                room.where = dict({"g": "z", "room": number, "door": 0, "x": x, "y": y}, **{"moves": True} if moves else {})
                for _ in range(3):
                    if m.dusk is not None:                              # (long enough for a shade of its own)
                        m.dusk -= .4
                        m.came = m.came and m.came - .4
                    a.dirty, a.over_due = m.dusk is None, 0
                    a.tick(0)
                    seen.append((m.inside, m.dusk is not None))
                self.assertNotIn((number, 0, 0), [q[0] for q in seen])
            self.assertLessEqual(len(goes), 1, number)
            if ends[0] != ends[1]:
                self.assertEqual(len(goes), 1, number)
            self.assertEqual(seen[-1], (ends[1], False), number)
            self.assertLessEqual(len({q[0] for q in seen}), 2)
            dark = [q[1] for q in seen]                                 # dark once, in one piece, and clear at the end
            self.assertEqual("".join("01"[d] for d in dark).strip("0").count("0"), 0, number)
        # who only stands in a door stays on the map they came by
        room.where = {"g": "z", "room": 0x108, "door": 0, "x": 24, "y": 48}
        m.track()
        m.dusk = None
        a.dirty = True
        a.tick(0)
        n = len(goes)
        first = where.find(room.where)[0]
        room.where = dict(room.where, x=32)
        a.dirty = True
        a.tick(0)
        if where.between(room.where):
            self.assertEqual(m.me()[0][1], where.find({"room": 0x108, "x": 24, "y": 48})[0])

    def test_how_the_game_tells_of_a_door(self):
        ram, got, (a, r, room) = bytearray(0x20000), [], screen()
        e = type("E", (), {"loads": 0, "held": set(), "quiet_until": 0, "sram_parts": lambda s, o, n: [(0x1000000, n)],
                           "read_all": lambda s, p: {(at, n): b"\0\0" if at == 0x1000000 else
                                                     bytes(ram[at - 0x7E0000:][:n]) for at, n in p}})()

        def told(module, sub=0, inside=1, wide=0, number=0x77, y=0xE80, x=0xE80):
            ram[0x10], ram[0x11], ram[0x1B], ram[0x67C], ram[0xA0] = module, sub, inside, wide, number
            ram[0x20:0x22], ram[0x22:0x24] = struct.pack("<H", y), struct.pack("<H", x)
            got.clear()
            p = where.ask(e, game.GAME_FLAG, lambda *now: now[0] == "i" and (got.append(now[2]), room._cross(e, *now)))
            return p, got[0]
        self.assertEqual(told(7)[1], None)
        self.assertEqual(told(0x0F, wide=126), (False, (0, None)))
        self.assertAlmostEqual(told(0x0F, wide=63)[1][0], .15, 2)
        self.assertEqual(room.shuts[1], None)
        self.assertEqual(told(0x10)[0]["room"], 0x77)                   # it opens around him: he is there
        self.assertEqual(told(0x10, inside=0)[0]["w"], 0)
        self.assertEqual(told(7, 14, number=0x31), (False, (0, 0x31)))  # on the stairs
        self.assertEqual(told(7, 14)[1], None)
        room.shuts = None
        e.held = {"REWIND"}
        told(0x0F, wide=126)
        self.assertIsNone(room.shuts)
        self.assertEqual(where.leads(0x31), ("Tower of Hera", 2))
        self.assertIsNone(where.leads(next(iter(where._caves)))[1])

    def test_both_worlds_from_edge_to_edge(self):
        a, r, room = screen(map_zoom=False, map_show=1, tools=False)
        a.dirty = True
        a.tick(0)
        hits = {h["key"]: h["box"] for h in a.canvas.hits}
        self.assertEqual((hits["into:0"][0], hits["into:1"][0] + hits["into:1"][2]), (0, ui.W))
        self.assertLessEqual(hits["into:0"][0] + hits["into:0"][2], hits["into:1"][0])
        x, y, w, h = hits["tools"]
        marks = [(k, b) for k, b in hits.items() if k.startswith(("m:", "warp:"))]
        self.assertGreater(len(marks), 70)
        for k, (a_, b, c, d) in marks:                  # none lies behind the arrow, or off the panel
            mx, my = a_ + c / 2, b + d / 2
            self.assertFalse(x <= mx < x + w and y <= my < y + h, k)
            self.assertTrue(0 < mx < ui.W and 92 < my < 428, k)

    def test_closer_on_a_world(self):
        a, r, room = screen(map_zoom=True)
        m = r.map
        look = lambda: (setattr(a, "dirty", True), a.tick(0))
        room.where = None
        m.show((0, 100, 120, "Somewhere"))
        look()
        self.assertFalse([w for w in words(a) if w == "Somewhere"])     # no name over the map
        self.assertEqual(m.close, 2)
        here = lambda x, y: (m.middle[0] + (x - 320) / m.close, m.middle[1] + (y - 224) / m.close)
        was = here(300, 200)
        a.on_touch("down", 250, 200)
        a.on_touch("two", 250, 200, 350, 200)
        self.assertIsNone(a.touch)
        a.on_touch("two", 200, 200, 400, 200)
        look()
        self.assertEqual(m.close, 4)
        for p, q in zip(here(300, 200), was):                           # what lies between the fingers stays there
            self.assertAlmostEqual(p, q, 4)
        a.on_touch("two", 0, 200, 600, 200)
        self.assertEqual((m.close, a.settings["map_close"]), (5, 2))
        a.on_touch("two")
        a.on_touch("move", 500, 300), a.on_touch("up", 500, 300)        # the finger that is left does nothing
        self.assertEqual((a.two, a.settings["map_close"]), (None, 5))
        self.assertEqual(mapview.MapView(a, room).close, 5)             # it is kept
        # the slider: a tap on it, on its ends, and dragged
        look()
        box = next(h["box"] for h in a.canvas.hits if h["key"] == "close")
        for key, close in (("farther", 4.5), ("closer", 5)):
            tap(a, key)
            self.assertEqual(m.close, close)
            look()
        tap(a, "close")
        self.assertTrue(3 < m.close < 4)
        look()
        x, y, cam, was = box[0] + 20, box[1] + 50, list(m.middle), m.close
        a.on_touch("down", x, y), a.on_touch("move", x, y + 27), a.on_touch("up", x, y + 27)
        self.assertAlmostEqual(m.close, was - .75, 4)
        self.assertEqual((list(m.middle), a.settings["map_close"]), (cam, round(m.close, 2)))
        # around the player it stays with them; a button under the first finger is let go
        room.where = {"g": "z", "w": 0, "x": 90, "y": 90}
        m.track()
        look()
        held = []
        a.touch = {"hit": {"hold": held.append}}
        a.on_touch("two", 100, 200, 200, 200), a.on_touch("two", 100, 200, 180, 200), a.on_touch("two")
        self.assertTrue(m.follow and held == [False])
        # nowhere else: not on both worlds, not in a place, not in Metroid
        for do in (lambda: m.set_zoom(False), lambda: m.open("Tower of Hera"), lambda: m.game("s")):
            do()
            look()
            was = m.close
            a.on_touch("two", 100, 200, 200, 200), a.on_touch("two", 100, 200, 400, 200), a.on_touch("two")
            self.assertEqual(m.close, was)
            self.assertFalse([h for h in a.canvas.hits if h["key"] == "close"])
        for odd in (None, "x", 99, -1):
            a.settings["map_close"] = odd
            self.assertTrue(2 <= mapview.MapView(a, room).close <= 5)

    def test_the_page_of_keys(self):
        a, r, room = screen()
        room.worlds = [dict(w, settings='{"keyshuffle":"keysanity"}') for w in room.worlds]
        self.assertEqual(sorted(keyring.BIG), sorted(d for d, _, _ in keyring.LIGHT + keyring.DARKER if d not in ("HC", "CT")))
        self.assertEqual(keyring.small(room), {})                       # before the game has answered
        r.go(1)
        r.set_view(4)

        def look(big, cards, got):
            room.items = {"game": "z3", "done": set(), "have": {"bigkeys": big, "cards": cards}}
            room.rules, room.counted, a.dirty = object(), (room.items, ()), True
            a.tick(0)
        real, found = keyring.logic.inventory, {}
        keyring.logic.inventory = lambda rules, items, received: found
        try:
            look([], 0, {})
            keys = [h["key"] for h in a.canvas.hits if h["key"][:4] in ("key:", "card")]
            self.assertEqual((len(keys), len(set(keys))), (13 + 16, 13 + 16))
            self.assertIn("0 of 11 big, 0 of 29 small", words(a))
            found = {"KeyPD": 4, "KeyHC": 9}
            look(["PD", "EP"], 0b101, {})
            self.assertIn("2 of 11 big, 5 of 29 small", words(a))      # (never more than there are)
            self.assertIn("2 of 16", words(a))
            for key, says in (("key:PD", "Palace of Darkness\nbig key, 4 of 6 small keys"), ("key:EP", "Eastern Palace\nbig key"),
                              ("key:HC", "Hyrule Castle\n1 of 1 small key"), ("key:DP", "Desert Palace\nno big key yet, 0 of 1 small key"),
                              ("card:2", "Crateria\nboss keycard, found"), ("card:13", "Wrecked Ship\nboss keycard, not found")):
                tap(a, key)
                self.assertEqual(r.told, says)
                self.assertIn(says.split("\n")[0], words(a))
            for t in (0, .1, .3, .44, .5, 1.3, 2.9):                    # the light that goes over them
                c = ui.Canvas()
                again = []
                keyring._glint(c, [("key", 9, 9), ("card", 9, 9)], t, lambda s=0: again.append(s))
                self.assertEqual((len(again), bool(c.ops)), (1, t % keyring.EVERY < keyring.LASTS))
        finally:
            keyring.logic.inventory = real

    def test_a_race_gets_no_help(self):
        a, r, room = screen(map_show=mapview.CAN)
        room.g["peek"], r.treasures, asked = True, {0: ("Hookshot", 0)}, []
        r.get_treasures = lambda: asked.append(1)
        place = next(z for z in mapmaker.PLACES["z"] if len(z[4]) == 1)
        room.reach, r.map.chosen, r.map.going = ((), ()), tuple(place[4]), None
        room.player, real = logic.now(logic.Seed(), {"have": {}, "done": set()}), mapview.route.home
        keys = lambda: [h["key"] for h in a.canvas.hits]

        def look():
            a.dirty = True
            a.tick(0)
            return [k for k in keys() if k in ("eye", "route") or k.startswith("tab:")]
        mapview.route.home = lambda i: 1
        try:
            for settings, race in (('{"race":"false"}', False), ('{"mode": "x", "race": "true"}', True)):
                room.worlds = [dict(w, settings=settings) for w in room.worlds]
                self.assertEqual(room.race, race)
                got = look()
                self.assertEqual([k for k in ("eye", "route", "tab:3") if k in got], [] if race else ["eye", "route", "tab:3"])
                self.assertEqual([k for k in got if k[:4] == "tab:"], ["tab:%d" % i for i in range(5) if i != 3 or not race])
                self.assertEqual((r.map.show_now, bool(r.map.items()), bool(r.treasure(place[4], "x"))),
                                 (0, False, False) if race else (mapview.CAN, True, True))
                r.map.turn_shows()
                look()
                self.assertEqual("shows:%d" % mapview.CAN in keys(), not race)
                self.assertEqual(sum(k.startswith("shows:") for k in keys()), 5 - race)
                r.map.turn_shows()
                seen = []
                for _ in range(5):                                      # the shoulder buttons go round them all
                    r.tab(1)
                    look()
                    seen.append(r.page)
                self.assertEqual(seen, [1, 2, 4, 0, 1] if race else [1, 2, 3, 4, 0])
                r.go(3)
                look()
                self.assertEqual(r.page, 0 if race else 3)
                r.go(0)
        finally:
            mapview.route.home = real
        self.assertEqual((a.settings["map_show"], room.g["peek"], asked), (mapview.CAN, True, []))     # as it was, for others

    def test_a_race_goes_by_the_rules(self):
        a, r, room = screen()
        sent, begun = [], []
        a.emu.press = a.emu.hold = a.emu.toggle_fast = a.emu.toggle_pause = lambda *q: sent.append(q)
        a.emu.save_state = a.emu.load_state = lambda *q: sent.append(q)
        a.emu.set_slot = lambda *q: sent.append(q)
        row = lambda: [h["key"] for h in a.canvas.hits if h["key"] in ("save", "load", "rewind", "fast", "pause", "tools", "slot_up")]

        def look():
            a.dirty = True
            a.tick(0)
        look()
        self.assertTrue(row() and a.resumes)
        for tools in (True, False):
            a.settings["tools"] = tools
            room.worlds = [dict(w, settings='{"race":"true"}') for w in room.worlds]
            look()
            self.assertEqual((row(), a.resumes), ([], False))
        a.settings["tools"] = True
        for action in hotkeys.NO_RACE:
            a.act(action)
            a.act(action, False)
        self.assertEqual((sent, a.hot[1]), ([], "Off in a race seed"))
        self.assertTrue(set(hotkeys.NO_RACE) < set(hotkeys.DEFAULTS))
        a.act("mute")
        self.assertEqual(len(sent), 1)                                  # what isn't banned goes on
        a.emu.toggle_fast = a.emu.press
        room.alarm = time.monotonic()
        look()
        self.assertFalse([o for o in a.over if o[0] == "i" and o[1].startswith("alarm")])
        r.turn_gear()
        look()
        self.assertFalse([h for h in a.canvas.hits if h["key"] == "menu"])
        tap(a, "race")
        self.assertIsInstance(a.stack[-1], app.Race)
        look()
        self.assertFalse([h for h in a.canvas.hits if h["key"] == "no"])
        tap(a, "yes")
        self.assertIs(a.stack[-1], r)
        # it starts like any other: they were told when it was made
        a.game_up, a.play, a.begin = False, lambda say, fail: begun.append(1), lambda: None
        a.emu.proc = None
        r.play()
        self.assertEqual((len(begun), a.stack[-1]), (1, r))
        r.busy = ""

    def test_a_race_starts_without_states(self):
        for race in (False, True):
            a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
            room = sync.Room(a.store, GUID)
            room.seed, room.world = {"mode": "singleplayer", "number": 1, "hash": "x", "version": "11.3.2"}, 0
            room.worlds = [{"world": 0, "name": "Me", "state": 6, "settings": '{"race":"%s"}' % str(race).lower()}]
            path, got = os.path.join(a.store.folder, "x.sfc"), []
            with open(path, "wb") as f:
                f.write(bytes(0x600000))
            a.room, a.build = room, lambda r, say: path
            a.emu.start = lambda path, folder, options, fd: got.append((options["resume"], options["rewind"]))
            a.play(lambda t: None, lambda t: None)
            end = time.monotonic() + 9
            while not got and time.monotonic() < end:
                a.tick(.01)
            self.assertEqual(got, [(not race, not race)])
            self.assertTrue(a.settings["resume"] and a.settings["rewind"])      # (for the other games)

    def test_a_way_out_pressed_as_the_map_goes_out(self):
        a, r, room = screen()
        r.map.inside = None
        r.map.go_way("out", ("z", 0, 100, 100))
        self.assertIsNone(r.map.inside)

    def test_the_glass_of_the_tunnel(self):
        a, r, room = screen()
        room.g["side"] = room._side = "s"
        mem = {}

        class E:
            loads, held, quiet_until = 0, set(), 0

            def sram_parts(self, at, n):
                return [("ram", 2)]

            def read_all(self, parts):
                got = {p: bytearray(p[1]) for p in parts}
                for p in parts:
                    for at, d in mem.items():
                        if p[0] == "ram":
                            got[p][:] = b"\xff\xff"
                        elif p[0] <= at < p[0] + p[1]:
                            got[p][at - p[0]:at - p[0] + len(d)] = d
                return {p: bytes(d) for p, d in got.items()}
        e, word = E(), lambda n: struct.pack("<H", n)

        def seen(state=8, id=glass.ROOM, door=0, y=0x180, broken=0, step=0xD4E6, left=1, tunnel=glass.TUNNEL):
            """what the app makes of the game as it is then"""
            mem.clear()
            mem.update({0x7E0998: word(state), 0x7E079B: word(id) + bytes([0, 0, 4, 0, 11, 0, 17]), 0x7E078D: word(door),
                        0x7E0AF6: word(0x80) + word(0) + word(y), 0x7ED821: bytes([broken]),
                        0x7E1C37 + 6: word(tunnel), 0x7E1D27 + 6: word(step), 0x7EDE1C + 6: word(left)})
            where.ask(e, 0, lambda *now: now[0] == "g" and room._cross(e, *now))
            a.tick(0)
            return room.glass[0]
        panes = lambda: [o for o in a.over if o[0] == "i" and o[1] == "glass"]
        self.assertEqual(seen(), "pane")
        self.assertIsNone(a.glass)                                      # without its picture none comes
        size = glass.picture()
        a.backend.image("glass", *size)
        self.assertEqual(seen(id=0xCF54), "")
        for door, out, way in ((0xA360, 0xA348, 1), (0xA378, 0xA33C, -1)):      # in at either end, on to the other
            self.assertEqual((seen(9, 0xCF54, door), a.glass.way), ("pane", way))
            page = a.canvas
            a.dirty, a.over_due = True, 0
            a.tick(0)
            self.assertIs(a.canvas, page)                               # (the page waits for it)
            self.assertGreater(panes()[0][6] * way, 0)
            a.glass.began -= 1
            self.assertEqual(seen(door=door), "pane")
            a.dirty = True
            a.tick(0)
            self.assertEqual([o[6:10] for o in panes()], [(0, 0, ui.W, ui.H)])
            self.assertEqual((seen(9, door=out), a.glass.way), ("", way))
            a.glass.at, a.over_due = time.monotonic() - .3, 0
            a.tick(0)
            self.assertLess(panes()[0][6] * way, 0)
            a.glass.at, a.over_due = time.monotonic() - 1, 0
            a.tick(0)
            self.assertEqual((a.glass, panes()), (None, []))
        for no in (dict(broken=8), dict(y=0x60), dict(y=0x260), dict(id=0xCF80), dict(state=9, door=0xA360, broken=8),
                   dict(state=9, door=0xA39C), dict(state=9, door=0xA324), dict(state=0x13)):
            self.assertEqual((seen(**no), a.glass), ("", None), no)
        # a Power Bomb: it cracks when the tunnel does, bursts with it, and the shards fall to the end
        self.assertEqual((seen(), a.glass.what), ("pane", "pane"))
        self.assertEqual(seen(step=0xD4F0), "pane")
        self.assertEqual((seen(step=0xD4FC, left=48), a.glass.what), ("crack", "crack"))
        a.over_due = 0
        a.tick(0)
        self.assertEqual([o[3] for o in panes()], [0, 240])
        self.assertEqual((seen(step=0xD50F, left=96), a.glass.what), ("burst", "burst"))
        a.glass.at, a.over_due = time.monotonic() - .1, 0
        a.tick(0)
        self.assertGreater(len(panes()), 40)
        self.assertEqual((seen(broken=8), a.glass.what), ("", "burst"))
        a.glass.at, a.over_due = time.monotonic() - glass.FALLS, 0
        a.tick(0)
        self.assertEqual((a.glass, panes()), (None, []))
        for gone in (dict(tunnel=0), dict(step=0xD517)):                # over, a moment before the game's word for it
            self.assertEqual((seen(**gone), a.glass), ("", None), gone)
        self.assertEqual(seen(), "pane")                                # rewound: it is whole again, at once
        self.assertFalse(a.glass.moves(time.monotonic()))
        a.settings["voyage"] = False
        a.tick(0)
        a.glass and a.glass.draw(ui.Canvas(), time.monotonic() + 1)
        self.assertEqual(a.glass.what if a.glass else "", "")
        # the picture: the shards lie in it and in the pane, and cover it
        w, h, px = size
        self.assertEqual((w, len(px)), (glass.A, w * h * 4))
        self.assertGreaterEqual(sum(q[2] * q[3] for q in glass.SHARDS), glass.A * glass.B)
        for sx, sy, wide, high, x, y in glass.SHARDS:
            self.assertTrue(sx + wide <= w and 4 * glass.B <= sy and sy + high <= h and x + wide <= glass.A and y + high <= glass.B)

    def test_the_flutes_bird(self):
        a, r, room = screen()
        emu_ = type("E", (), {"loads": 0, "held": set(), "quiet_until": 0})()
        room.where, room.g["side"], room._side = {"g": "z", "w": 0, "x": 70, "y": 180}, "z", "z"
        a.tick(0)
        room._cross(emu_, "f", None, True)
        self.assertEqual((room.crossing, room.flown), ("bird", room.where))
        a.tick(0)
        self.assertIsNone(a.voyage)                                     # without its picture none comes
        a.backend.image("bird", 1, 1, bytes(4))
        room._cross(emu_, "f", None, True)
        self.assertIsNone(room.crossing)                                # once a flight
        for held, quiet in (({"REWIND"}, 0), (set(), time.monotonic() + 9)):
            emu_.held, emu_.quiet_until = held, quiet                   # back into one, or by a state
            room._cross(emu_, "f", None, False)
            room._cross(emu_, "f", None, True)
            self.assertIsNone(room.crossing)
        emu_.quiet_until = 0
        room._cross(emu_, "f", None, False)
        room._cross(emu_, "f", None, True)
        a.tick(0)
        page, birds = a.canvas, lambda: [o for o in a.over if o[0] == "i" and o[1] == "bird"]
        self.assertEqual(len(birds()), 1)
        room.where = {"g": "z", "w": 0, "x": 204, "y": 88}              # they land before it is in front
        room.moved()
        a.voyage.began, a.over_due = time.monotonic() - .4, 0
        a.tick(0)
        self.assertIs(a.canvas, page)
        a.voyage.began = a.voyage.ends = time.monotonic() - bird.COMES
        a.voyage.ends += bird.COMES
        a.tick(0)
        self.assertIsNot(a.canvas, page)                                # and now it is
        x, y, w, h = birds()[0][6:10]
        self.assertTrue(x < 0 and x + w > ui.W and y < 0 and y + h > ui.H)
        a.voyage.ends, a.over_due = time.monotonic() - bird.STAYS - bird.GOES, 0
        a.tick(0)
        self.assertEqual((a.voyage, birds()), (None, []))
        # its way: always onward, half a circle, in one go
        b = bird.Swoop(0, None)
        b.arrive(.3)
        way = [b.way(t / 100) for t in range(int(100 * (bird.COMES + bird.STAYS + bird.GOES)) + 1)]
        self.assertTrue(all(0 <= p <= q and q - p < .06 for p, q in zip(way, way[1:])) and way[-1] > .97, way)
        b = bird.Swoop(0, {"g": "z", "w": 0, "x": 70, "y": 180})        # where they already are: it waits, but not for ever
        self.assertFalse(b.there({"g": "z", "w": 0, "x": 71, "y": 180}))
        self.assertTrue(b.opens(1) and not b.opens(bird.COMES + bird.LONGEST))
        self.assertTrue(b.draw(ui.Canvas(), 1.2) and not b.draw(ui.Canvas(), 3))
        self.assertEqual([len(p) for p in (bird.FRAMES, bird.TILTS)], [3, 5])

    def test_the_flute_as_the_game_tells_it(self):
        def told(module, sub, step, sm=b"\0\0"):
            class E:
                def sram_parts(self, at, n):
                    return [("ram", 2)]

                def read_all(self, parts):
                    got = {p: bytes(p[1]) for p in parts}
                    got["ram", 2] = sm
                    got[where.ASKS[0]] = bytes((module, sub)) + bytes(0x90)
                    got[0x7E0200, 1] = bytes((step,))
                    return got
            out = []
            where.ask(E(), 0, lambda side, world, more=None: out.append(more) if side == "f" else None)
            return out
        self.assertEqual([told(0x0E, 0x0A, n)[0] for n in (0, 5, 6, 7, 9)], [False, False, True, True, True])
        self.assertEqual((told(0x0E, 7, 7), told(9, 0, 7), told(0x0E, 0x0A, 7, b"\xff\xff")), ([False],) * 3)

    def test_crossing_to_another_world(self):
        a, r, room = screen()
        emu_ = type("E", (), {"loads": 0, "held": set(), "quiet_until": 0})()

        def see(*looks):
            """what is told on the way through these"""
            out = []
            for side, world in looks:
                room._cross(emu_, side, world)
                if room.crossing is not None:
                    out.append(room.crossing)
                    room.crossing = None
            return out
        z, d, s, inside = ("z", 0), ("z", 1), ("s", None), ("z", None)
        self.assertEqual(see(z, z, inside, z), [])                      # the first sight, and a house
        self.assertEqual(see(d, d, inside, inside, z, z), ["dark", "light"])
        self.assertEqual(see(s, z, z), [])                              # (one slip is none)
        self.assertEqual(see(s, s, s, inside, inside, d, d), ["s", "z"])
        emu_.loads = 1
        self.assertEqual(see(s, s), [""])                               # a state
        emu_.held.add("REWIND")
        self.assertEqual(see(z, z), ["", ""])
        emu_.held.clear()
        self.assertEqual(see(z, z), [])
        emu_.quiet_until = time.monotonic() + 9
        self.assertEqual(see(d), [""])
        emu_.quiet_until = 0
        room.about = None                                               # a new start
        self.assertEqual(see(s, s), [])

        def ride(*looks):
            """the same in Metroid, by the room whose elevator leaves"""
            out = []
            for lift in looks:
                room._cross(emu_, "s", None, lift)
                out += [room.crossing] if room.crossing is not None else []
                room.crossing = None
            return out
        room.about, room.dark, room.leap = None, False, False
        for world, more, says in ((0, False, False), (0, True, False), (1, True, True), (None, False, False)):
            room._cross(emu_, "z", world, more)                         # the flag alone, a moment early, is not enough
            self.assertEqual(room.dark, says)
        room.about = room.crossing = None
        room._cross(emu_, "s", None)
        self.assertEqual(ride(None, 0x9938, 0x9938, None, None), [0x9938])       # once a ride
        self.assertEqual(ride(0x9AD9, None, 0x1234, None), [0x9AD9])             # (not one of an unknown room)
        emu_.loads = 2
        self.assertEqual(ride(0x9938, 0x9938), [""])                    # into the middle of one, by a state
        for start, (to, down, name) in zebes.RIDES.items():
            if down in ("up", "down"):                  # (a door's number isn't a room's)
                self.assertEqual(zebes.RIDES[to][:2], (start, {"up": "down", "down": "up"}[down]))
            self.assertTrue(voyage.Voyage(start, 0).there({"g": "s", "id": to}))
            self.assertFalse(voyage.Voyage(start, 0).there({"g": "s", "id": start}))
            self.assertFalse(voyage.Voyage(start, 0).there({"g": "z", "w": 0}))
            self.assertIn(name, voyage.AREAS)

        over = lambda: [o for o in a.over if o[0] == "v"]
        spot = {"g": "s", "a": 0, "id": 0x91F8, "x": 23.2, "y": 5.1}
        room.crossing, room.where = "s", None
        a.tick(0)
        self.assertEqual((a.voyage.kind, room.crossing, len(over())), ("s", None, 1))
        self.assertFalse(over()[0][8])                                  # it opens: the page is still around it
        a.voyage.began -= 1.2
        a.dirty = True
        a.tick(0)
        self.assertTrue(over()[0][8])
        page = r.page
        tap(a, "tab:2")                                                  # nobody can see what they'd touch
        self.assertEqual((r.page, a.touch), (page, None))
        a.voyage.began -= 3
        a.tick(0)
        self.assertIsNone(a.voyage.ends)                                # still on the way
        room.where = spot
        a.tick(0)
        self.assertIsNotNone(a.voyage.ends)
        a.voyage.ends -= 1
        a.dirty = True
        a.tick(0)
        self.assertEqual((a.voyage, over()), (None, []))
        room.crossing = "dark"
        a.tick(0)
        a.voyage.began -= voyage.MOST + 1                               # whatever happens, it ends
        a.dirty = True
        a.tick(0)
        self.assertIsNotNone(a.voyage.ends)
        room.crossing = ""
        a.voyage = voyage.Voyage("s", time.monotonic())
        a.tick(0)
        self.assertIsNotNone(a.voyage.ends)
        a.voyage = None
        a.settings["voyage"], room.crossing = False, "z"
        a.tick(0)
        self.assertEqual((a.voyage, room.crossing), (None, None))
        for kind in voyage.KINDS:
            for t, left in ((0, None), (0.3, None), (0.6, None), (2, None), (3, 0.01), (3, 0.3), (3, 0.69)):
                c, v = ui.Canvas(), voyage.Voyage(kind, 100 - t)
                v.ends = None if left is None else 100 - left
                self.assertTrue(v.draw(c, 100))
                self.assertEqual(len(c.ops[0][7]), voyage.ACROSS * voyage.DOWN * 4)
                a.backend.present(None, c.ops)

    def test_the_top_rows_line_up(self):
        a, r, room = screen()
        at = {h["key"]: h for h in a.canvas.hits}
        for up, down in (("eye", "follow"), ("gear", "zoom")):
            self.assertEqual(at[up]["box"][::2] + at[up]["box"][3:], at[down]["box"][::2] + at[down]["box"][3:])

    def test_the_lists_show_how_far_and_what_is_beaten(self):
        seed = {"number": 5, "hash": "KEESE WAVER RIO", "mode": "multiworld", "version": "11.3.2"}
        end = {"places": ["200/216", "90/100"]}
        no, both, metroid = [False, False], [True, True], [True, False]
        for g, want in (({}, (None, no)), ({"got": 0}, (0, no)), ({"got": 158, "beat": metroid}, (50, metroid)),
                        ({"got": 315}, (99, no)), ({"got": 316, "end": end}, (100, both)), ({"end": end}, (91, both)),
                        ({"end": end, "beat": metroid}, (91, both)),
                        ({"own": [[0, 1, 2], [0, 3, 2]]}, (None, no)),          # (what they sent isn't among those)
                        ({"own": [[0, i, 2] for i in range(32)], "seed": dict(seed, mode="singleplayer")}, (10, no))):
            self.assertEqual(sync.progress(dict({"seed": seed}, **g)), want)
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.missing = lambda: []
        base = {"seed": seed, "client": "c", "world": 0, "worlds": [
            {"world": i, "name": n * 6, "state": 0, "settings": ""} for i, n in enumerate(("Long", "Name", "Here"))]}
        a.store.games.update({"%032x" % i: dict(base, played=9 + i, **g) for i, g in enumerate((
            {"got": 158, "beat": metroid}, {"got": 300, "end": end}, {"got": 31, "beat": [False, True], "gone": 5, "rom": "x"}))})
        a.store.games["f" * 32] = dict(base, opened=5)

        def shown():
            a.dirty = True
            a.tick(0)
            return words(a)
        def emblems():
            """whether each row's are lit, from the top: the Metroid, the Triforce"""
            rows = {}
            for o in a.canvas.ops:
                if o[0] == "i" and o[1] in ("em.s", "em.z", "t.em") and o[7] > 190:
                    rows.setdefault(o[7], []).append((o[6], o[1] != "t.em"))
            self.assertTrue(all(len(r) == 2 for r in rows.values()))
            return [[lit for _, lit in sorted(r)] for _, r in sorted(rows.items())]
        w = shown()
        self.assertEqual(("50%" in w, "94%" in w, "Not played" in w), (True, True, True))
        self.assertEqual(emblems(), [both, metroid, no])
        tap(a, "home:1")
        w = shown()
        self.assertEqual(("50%" in w, "94%" in w, "9%" in w), (True, True, True))
        self.assertEqual(emblems(), [[False, True], both, metroid])

    def test_how_much_is_found_is_kept(self):
        s = store.Store(tempfile.mkdtemp())
        r = sync.Room(s, GUID)
        r.rules = type("Rules", (), {"own": {1: 7}})()
        for done, want in (({1, 2, 3}, 3), ({1, 2, 3, 4}, 4), ({1}, 1)):        # (an older state: less again)
            r._found(done)
            self.assertEqual((r.g["got"], len(r.g["own"])), (want, 1))
        kept, r.store.save = [], lambda: kept.append(1)
        r._found({1})
        self.assertEqual(kept, [])

    def test_each_game_is_beaten_on_its_own(self):
        ram = bytearray(0x8000)
        mem = type("M", (), {"sram": lambda s, at, n: bytes(ram[at:at + n])})()
        for sm, z3, want in ((0, 0, [False, False]), (1, 0, [True, False]), (0, 1, [False, True]), (1, 1, [True, True]),
                             (0xFFFF, 0x55AA, [False, False])):         # (a save RAM nobody has written yet)
            ram[0x3402:0x3404], ram[0x3506:0x3508] = sm.to_bytes(2, "little"), z3.to_bytes(2, "little")
            self.assertEqual(game.beaten(mem), want)
        room, kept = sync.Room(store.Store(tempfile.mkdtemp()), GUID), []
        room.linked, room.store.save = True, lambda: kept.append(1)
        fake = type("E", (), {"memory": lambda s: mem, "loads": 0})()
        ram[0x3402:0x3404], ram[0x3506:0x3508] = b"\1\0", b"\0\0"
        old, game.read_items = game.read_items, lambda *_: None         # at the start-up screens nothing is known
        try:
            room._look(fake)
            self.assertNotIn("beat", room.g)
            game.read_items = lambda *_: {"game": "sm", "have": {}, "done": set()}
            room._look(fake)
            room._look(fake)
        finally:
            game.read_items = old
        self.assertEqual((room.g["beat"], kept), ([True, False], [1]))

    def test_delete_and_history(self):
        d = tempfile.mkdtemp()
        a = app.App(store.Store(d), Null(), emu.Emulator(), [])
        a.missing = lambda: []
        folder = a.store.game_folder(GUID)
        rom_path = os.path.join(folder, "SMZ3-V11.3.2-5-Me.sfc")
        keep = ["patch-0.bin", "saves/SMZ3-V11.3.2-5-Me.srm", "states/SMZ3-V11.3.2-5-Me.state1", "companion.cfg"]
        for n in keep + [rom_path]:
            os.makedirs(os.path.dirname(os.path.join(folder, n)), exist_ok=True)
            open(os.path.join(folder, n), "wb").write(n.encode())
        g = {"seed": {"number": 5, "hash": "KEESE WAVER RIO", "mode": "multiworld", "version": "11.3.2"}, "client": "c",
             "worlds": [{"world": 0, "name": "Me", "state": 0, "settings": ""}], "world": 0, "played": 9, "rom": rom_path}
        other = {"seed": dict(g["seed"], number=6), "client": "c", "worlds": [], "opened": 5}
        a.store.games.update({GUID: g, "f" * 32: other})
        home = a.screen

        def wait(until):
            end = time.monotonic() + 5
            while time.monotonic() < end and not until():
                a.tick(0.01)
            a.dirty = True
            a.tick(0)
            self.assertTrue(until())
        shown = lambda k: {h["key"][len(k):] for h in a.canvas.hits if h["key"].startswith(k)}
        a.dirty = True
        a.tick(0)
        self.assertEqual(shown("g:"), {GUID, "f" * 32})
        tap(a, "del:" + GUID)
        self.assertIn("will not be deleted", " ".join(words(a)))
        tap(a, "no")
        self.assertTrue(os.path.exists(rom_path))
        tap(a, "del:" + GUID)
        tap(a, "yes")
        wait(lambda: g.get("gone"))
        self.assertFalse(os.path.exists(rom_path))
        self.assertEqual([open(os.path.join(folder, n), "rb").read() for n in keep], [n.encode() for n in keep])
        self.assertEqual(shown("g:"), {"f" * 32})
        self.assertIn(GUID, store.Store(d).games)
        tap(a, "home:1")
        self.assertEqual((shown("back:"), shown("h:")), ({GUID}, set()))        # (the other was never played)
        built, old = [], a.build

        def build(room, say):
            built.append((room.guid, room.seed["number"], room.world))
            say("Building the game")
            if len(built) == 1:
                raise rom.RomError("no")
            open(rom_path, "wb").write(b"new")
        try:
            a.build = build
            tap(a, "back:" + GUID)
            wait(lambda: not home.busy)
            self.assertTrue(g.get("gone"))                  # it failed: still there to try again
            tap(a, "back:" + GUID)
            wait(lambda: not home.busy)
        finally:
            a.build = old
        self.assertEqual(built, [(GUID, 5, 0)] * 2)
        self.assertFalse(g.get("gone"))
        self.assertEqual((shown("back:"), shown("h:")), (set(), {GUID}))
        tap(a, "home:0")
        self.assertEqual(shown("g:"), {GUID, "f" * 32})
        # for good, while it is still active, and then as one deleted before: the saves and the player's place stay
        for active in (True, False):
            if not active:
                g["gone"] = 5
            before = json.loads(json.dumps(g))
            tap(a, "home:1")
            tap(a, "forget:" + GUID)
            said = " ".join(words(a))
            self.assertEqual(("saves stay" in said, "Active Games" in said), (True, active))
            tap(a, "no")
            self.assertEqual((shown("forget:"), a.store.games[GUID]), ({GUID}, before))
            tap(a, "forget:" + GUID)
            tap(a, "yes")
            wait(lambda: GUID not in a.store.games)
            self.assertEqual((shown("forget:"), GUID in store.Store(d).games), (set(), False))
            self.assertFalse(os.path.exists(rom_path))
            self.assertEqual([open(os.path.join(folder, n), "rb").read() for n in keep], [n.encode() for n in keep])
            tap(a, "home:0")
            self.assertEqual(shown("g:"), {"f" * 32})
            # the recycle bin, also after a new start: back in History, from where its ROM can be had again
            self.assertEqual([b[0] for b in store.Store(d).bin()], [GUID])
            tap(a, "home:1")
            tap(a, "bin")
            self.assertIn("Recycle bin", home.app.screen.title)
            tap(a, "restore:" + GUID)
            self.assertIs(a.screen, home)                   # (it was the last one)
            self.assertEqual((shown("back:"), shown("bin")), ({GUID}, set()))
            again = store.Store(d)
            self.assertEqual((again.bin(), again.games[GUID]["client"], bool(again.games[GUID]["gone"])), ([], "c", True))
            self.assertNotIn("binned", again.games[GUID])
            tap(a, "forget:" + GUID)                        # and once more, for its code to find it
            tap(a, "yes")
            wait(lambda: GUID not in a.store.games)
            self.assertEqual(shown("bin"), {""})
            start = a.work
            a.work = lambda *_: None                        # (without the net)
            try:
                a.open_room(GUID)                           # by its code
            finally:
                a.work = start
            g = a.store.games[GUID]
            self.assertEqual((g["client"], g["seed"], g.get("gone")), ("c", before["seed"], None))
            self.assertTrue(a.room.joined)
            a.close_room()
            a.stack = a.stack[:1]
            a.dirty = True
            a.tick(0)
        a.store.games["9" * 32] = dict(json.loads(json.dumps(g)), gone=5)       # asked for twice before the first is through
        os.makedirs(a.store.game_folder("9" * 32), exist_ok=True)
        a.delete_game("9" * 32, True)
        a.delete_game("9" * 32, True)
        wait(lambda: "9" * 32 not in a.store.games)
        a.delete_game("9" * 32, True)
        a.restore_game("9" * 32, None, lambda: None)
        for t in threading.enumerate():             # (it may still be written)
            if t.daemon and t is not threading.current_thread():
                t.join(1)
        shutil.rmtree(a.store.game_folder("9" * 32))
        a.store.binned = None
        # a card that is full: nothing is lost
        old, a.store.put_away = a.store.put_away, lambda guid: open(d + "/no/such/folder", "w")
        tap(a, "home:1")
        tap(a, "forget:" + GUID)
        tap(a, "yes")
        wait(lambda: a.toast_text)
        a.store.put_away = old
        self.assertIn(GUID, a.store.games)
        a.store.bring_back("e" * 32)                        # one that never was
        self.assertNotIn("e" * 32, a.store.games)

    def test_the_eye_shows_the_items_on_the_map(self):
        named = {l["itemName"] for l in json.load(open(HERE + "/spoiler.json"))["locations"]}
        self.assertEqual([n for n in named if game.map_icon(n) not in icons.NAMES], [])
        a, r, room = screen()
        m, own = r.map, room.world or 0
        other = next(w["world"] for w in room.worlds if w["world"] != own)
        q, two = next(q for q in mapview.PLACES["s"] if q[0] == 1 and len(q[4]) == 1), \
            next(q for q in mapview.PLACES["s"] if len(q[4]) == 2)
        a.sheet = lambda name: True
        a.settings["map_show"] = 1

        def look(ids, area):
            m.view, m.area, a.dirty = "s", area, True
            m.pick_area(area)
            a.dirty = True
            a.tick(0)
            return [o[2:6] for o in a.canvas.ops if o[0] == "i" and o[1] == "icons"], words(a)
        i, = q[4]
        look(q[4], 1)                                                   # (first it goes to where they stand)
        at = lambda name, on: tuple(icons.source(name, on, True))
        r.treasures = {k: ("Nothing", own) for k in game.LOCATIONS}
        r.treasures[i] = "Hookshot", own
        self.assertNotIn(at("hookshot", True), look(q[4], 1)[0])        # shut
        room.g["peek"] = True
        m.done = set()
        self.assertIn(at("hookshot", True), look(q[4], 1)[0])
        self.assertTrue(room.multiworld)
        letter = room.name(other)[0].upper()
        before = look(q[4], 1)[1].count(letter)
        r.treasures[i] = "Hookshot", other
        self.assertEqual(look(q[4], 1)[1].count(letter), before + 1)    # whose it is
        room.items = dict(room.items or {"have": {}}, done={i})
        m.done = {i}
        got = look(q[4], 1)[0]
        self.assertIn(at("hookshot", False), got)                       # taken: gray
        self.assertNotIn(at("hookshot", True), got)
        r.treasures.update(zip(two[4], (("Lamp", own), ("Turtle Rock Big Key", own))))
        got = look(two[4], two[0])[0]
        self.assertTrue({at("lamp", True), at("bigkey", True)} <= set(got))
        i, j = two[4]                                                   # only what the map is set to show
        lamp, key = at("lamp", True), at("bigkey", True)

        def mark_canvas():
            c = ui.Canvas()
            c.clip(0, 0, ui.W, ui.H)
            return c

        def tells(show, done=(), now=()):
            a.settings["map_show"], m.done, room.reach = show, set(done), (set(now), set())
            room.items = dict(room.items, done=set(done))
            seen = set(look(two[4], two[0])[0])
            a.note_text = ""
            m.spot(two[3], two[4], None, True)
            return lamp in seen, key in seen, "Lamp" in a.note_text, "Big Key" in a.note_text
        self.assertEqual(tells(mapview.CAN), (False,) * 4)              # out of reach: as with the eye shut
        self.assertIn("not reachable yet", a.note_text)
        self.assertEqual(tells(mapview.CAN, now=[i]), (True, False, True, False))
        self.assertEqual(tells(mapview.CAN, now=[i, j]), (True,) * 4)
        self.assertEqual(tells(mapview.CAN, [i], [i, j]), (False, True, False, True))
        self.assertEqual(tells(0, [j]), (True, False, True, False))
        self.assertEqual(tells(mapview.OPEN, [j]), (False, False, False, True))     # (gray)
        self.assertEqual(tells(1), (True,) * 4)
        m.chosen, frames, corners = tuple(two[4]), [], m._corners                                # the frame goes about both, not between them
        m._corners = lambda c, x, y, r, high=None, led=False: frames.append((r, high or r))
        for zoom, size in ((True, 24), (False, 16)):
            m._marks(mark_canvas(), [(300, 200, two[3], two[4], None)], True, zoom)
            m._marks(mark_canvas(), [(300, 200, q[3], q[4], None)], True, zoom)     # (not the one chosen: no frame)
            wide, high = frames.pop()
            self.assertFalse(frames)
            self.assertGreaterEqual(wide - 3, size + 1)
            self.assertGreaterEqual(high - 3, size // 2)
        m.chosen = tuple(q[4])
        m._marks(mark_canvas(), [(300, 200, q[3], q[4], None)], True, True)
        self.assertEqual(frames.pop(), (11, 11))                        # one alone: a square, as ever
        m._corners = corners
        m.set_show(mapview.CAN)                                         # what was told goes with it
        self.assertNotIn("Lamp", a.note_text)
        def canvas():
            c = ui.Canvas()
            c.clip(0, 0, ui.W, ui.H)
            return c
        # any cave, house or dungeon: one or two items show themselves, more stay a place with their number
        room.g["peek"], a.settings["map_show"], m.done, room.reach = True, 1, set(), None
        room.items = dict(room.items, done=set())
        r.treasures = {k: ("Lamp", own) for k in game.LOCATIONS if k % 7}   # (some unknown: a question mark)
        for zoom in (False, True):
            for z in (z for z in mapview.PLACES["z"] if z[5]):
                c = canvas()
                m._marks(c, [(300, 200, z[3], z[4], z[5])], big=zoom)
                kinds = [o[1] for o in c.ops if o[0] == "i"]
                if len(z[4]) <= 2:
                    self.assertEqual(kinds, ["icons"] * len(z[4]), z[3])
                else:
                    self.assertEqual((kinds, [o[3] for o in c.ops if o[0] == "t"]), (["glyphs"], [str(len(z[4]))]), z[3])
        z = next(z for z in mapview.PLACES["z"] if z[5] and len(z[4]) == 5)     # of five: what the filter leaves counts
        r.treasures = {k: ("Lamp", own) for k in game.LOCATIONS}

        def five(show, done, now=()):
            a.settings["map_show"], m.done, room.reach = show, set(z[4][:done]), (set(now), set())
            out = []
            for zoom in (False, True):
                c = canvas()
                m._marks(c, [(300, 200, z[3], z[4], z[5])], big=zoom)
                out.append((sum(o[:2] == ("i", "icons") for o in c.ops), [o[3] for o in c.ops if o[0] == "t"]))
            self.assertEqual(out[0], out[1])
            return out[0]
        for show in (0, 1):
            self.assertEqual([five(show, n) for n in (2, 3, 4)], [(0, ["3"]), (2, []), (1, [])])
        self.assertEqual((five(0, 5), five(1, 5)), ((0, []), (0, [])))
        self.assertEqual([five(mapview.CAN, 1, z[4][:n]) for n in (1, 2, 3, 4)], [(0, []), (1, []), (2, []), (0, ["3"])])
        self.assertEqual([five(mapview.OPEN, n) for n in (0, 1, 2, 3, 5)],
                         [(0, []), (1, []), (2, []), (0, ["3"]), (0, ["5"])])
        m.done = set()
        z = next(z for z in mapview.PLACES["z"] if z[5] and len(z[4]) == 2)
        a.settings["map_show"], room.reach = mapview.CAN, ({z[4][0]}, set())    # one of two in reach: a dot for the other
        c = canvas()
        m._marks(c, [(300, 200, z[3], z[4], z[5])])
        self.assertEqual(sum(o[0] == "i" for o in c.ops), 1)
        self.assertTrue(any(o[0] == "r" and "#9AA4AE" in o for o in c.ops))
        room.g["peek"], room.reach = False, None                        # shut: no numbers on the small map, as before
        a.settings["map_show"], c = 1, canvas()
        m._marks(c, [(300, 200, "Hype Cave", [1, 2, 3], "Hype Cave")])
        self.assertFalse([o for o in c.ops if o[0] == "t"])
        room.g["peek"] = True
        r.treasures = None                                              # (not here yet: the marks stay)
        r.peeking = True
        self.assertNotIn(at("lamp", True), look(two[4], two[0])[0])

    def test_the_eye(self):
        spoiler = json.load(open(HERE + "/spoiler.json"))
        mine = {l["locationId"]: l for l in spoiler["locations"] if l["worldId"] == 0}
        self.assertEqual(sorted(mine), sorted(game.LOCATIONS))
        a, r, room = screen()
        asked, old = [], net.spoiler

        def wait():
            end = time.monotonic() + 5
            while time.monotonic() < end and (r.peeking or a.dirty):
                a.tick(0.01)
        say = lambda i: mine[i]["itemName"] + (" for " + room.name(mine[i]["itemWorldId"])
                                               if mine[i]["itemWorldId"] else "")
        spot = next(z for z in mapview.PLACES["z"] if z[3] == "Flute Spot")
        cave = next(z for z in mapview.PLACES["z"] if z[5] and len(z[4]) == 1)
        two = next(s for s in mapview.PLACES["s"] if len(s[4]) == 2)
        try:
            net.spoiler = lambda g, k="": asked.append(g) or spoiler
            tap(a, "m:Flute Spot")                      # shut: no secrets, and nobody is asked
            self.assertEqual((a.note_text, asked), ("Flute Spot: not opened", []))
            a.note_text = ""
            tap(a, "eye")
            wait()
            self.assertEqual(a.note_text, "Flute Spot: " + say(spot[4][0]))     # (tapped before: told at once)
            r.map.chosen, a.note_text = None, ""
            tap(a, "eye")
            tap(a, "eye")
            self.assertEqual(a.note_text, "")                   # nothing tapped: it just opens
            tap(a, "m:Flute Spot")
            self.assertEqual(a.note_text, "Flute Spot: " + say(spot[4][0]))
            self.assertIn(a.note_text, words(a))
            self.assertEqual(r.map.chosen, tuple(spot[4]))
            r.map.spot(cave[3], cave[4], cave[5], False)        # a cave with one: it opens, and is told
            self.assertEqual((r.map.inside, a.note_text), (cave[5], cave[3] + ": " + say(cave[4][0])))
            self.assertEqual(r.map.chosen, tuple(cave[4]))
            a.note_text = ""
            r.map.spot("Eastern Palace", list(range(359, 365)), "Eastern Palace", False)
            self.assertEqual(a.note_text, "")                   # not a whole dungeon at once
            r.map.spot(two[3], two[4], None, True)
            self.assertEqual(a.note_text, "\n".join(game.LOCATIONS[i][0] + ": " + say(i) for i in two[4]))
            a.tick(0)
            for i in two[4]:
                self.assertTrue(any(w.startswith(game.LOCATIONS[i][0][:20]) for w in words(a)))
            long = r.treasure([spot[4][0]], "A place with a very long name, " * 2)
            self.assertEqual(long.count("\n"), 1)               # too long for a line: the item below
            self.assertEqual(len(asked), 1)
            # the next time: from the card, without internet
            net.spoiler = lambda g, k="": self.fail("asked again")
            r.treasures = None
            a.dirty = True
            wait()
            self.assertEqual(len(r.treasures), len(game.LOCATIONS))
            r.map.spot(spot[3], spot[4], None, False)
            tap(a, "eye")
            self.assertEqual(a.note_text, "Flute Spot: not opened")     # shut: the secret goes at once
            tap(a, "eye")
            self.assertEqual(a.note_text, "Flute Spot: " + say(spot[4][0]))
            tap(a, "eye")
            r.map.spot(spot[3], spot[4], None, False)
            self.assertEqual(a.note_text, "Flute Spot: not opened")

            # a seed that keeps its spoiler: the eye shuts again
            def locked(g, k=""):
                raise net.NetError("no")
            net.spoiler = locked
            a, r, room = screen()
            tap(a, "eye")
            wait()
            self.assertFalse(room.g["peek"])
            self.assertEqual(a.note_text, "no")
        finally:
            net.spoiler = old

    def test_all_of_a_place_shows_on_the_way_in(self):
        """and outside the zoom is what it was, whatever they did with it in there"""
        out, metroid = {"g": "z", "w": 0, "x": 100, "y": 100}, {"g": "s", "a": 2, "x": 20, "y": 8}
        cave, hall = {"g": "z", "room": 0x11B, "x": 16, "y": 50}, {"g": "z", "room": 0xC9, "x": 32, "y": 50}
        for before in (True, False):
            a, r, room = screen(map_zoom=before)
            r.map._shown = lambda: False                                # (at once)

            def go(p):
                room.where, a.dirty = p, True
                a.tick(0)
                self.assertEqual(a.settings["map_zoom"], before)        # (kept, should the app close in there)
                return r.map.zoom
            self.assertEqual(go(out), before)
            for place in (cave, hall):
                self.assertFalse(go(place))
                self.assertIsNotNone(r.map.inside)
                self.assertFalse(go(None))                              # (between two rooms)
                self.assertFalse(go(place))
                tap(a, "zoom")
                self.assertTrue(r.map.zoom)
                self.assertTrue(go(dict(place, y=48)))                  # their own choice stays, in there
                self.assertEqual(go(out), before)
            self.assertFalse(go(cave))
            self.assertEqual(go(metroid), before)
            self.assertFalse(go(cave))
            self.assertEqual(go(out), before)
            tap(a, "zoom")
            self.assertEqual(a.settings["map_zoom"], not before)        # outside it is the setting's
            before = not before
            self.assertEqual(go(out), before)

    def test_the_player_glides(self):
        a, r, room = screen(map_zoom=False)
        a.players = True
        m, at = r.map, []
        for p in ({"g": "z", "w": 0, "x": 100, "y": 100}, {"g": "z", "w": 0, "x": 102, "y": 100},
                  {"g": "z", "w": 0, "x": 102, "y": 99}):
            start = room.where_at = time.monotonic()
            room.where, a.dirty = p, True
            while time.monotonic() < start + 0.4:
                room.where_at = start + (time.monotonic() - start) // .07 * .07
                a.tick(0.01)
                at.append(m.at[1:])
            self.assertEqual(m.at[1:], (p["x"], p["y"]))        # it gets there
        steps = sorted({x for x, _ in at})
        self.assertGreater(len(steps), 2)                       # by way of the places between
        self.assertLess(max(b - q for q, b in zip(steps, steps[1:])), 1.7)
        for far in ({"g": "z", "w": 0, "x": 200, "y": 100}, {"g": "z", "w": 1, "x": 200, "y": 101}):
            room.where, a.dirty = far, True                     # the flute, the mirror: there at once
            a.tick(0)
            self.assertEqual(m.at[1:], (far["x"], far["y"]))
        pics = {o[1] for o in a.over if o[0] == "i"}
        self.assertIn("me.z", pics)
        room.where, a.dirty = {"g": "s", "a": 2, "x": 20, "y": 8}, True
        a.tick(0)
        self.assertIn("me.s-", {o[1] for o in a.over if o[0] == "i"})

    def test_a_steady_walk_is_drawn_steadily(self):
        """the game is asked at uneven moments; the steps drawn are even all the same, and only the top is redrawn"""
        a, r, room = screen(map_zoom=False)
        a.players, m, old = True, r.map, time.monotonic
        now, rnd, drawn, base = [1000.0], random.Random(4), [], []
        real = a.draw
        a.draw = lambda: (base.append(1), real())
        time.monotonic = lambda: now[0]
        try:
            ask = now[0]
            while now[0] < 1004:
                if now[0] >= ask:
                    ask = now[0] + rnd.uniform(.065, .1)
                    room.where = {"g": "z", "w": 0, "x": 100 + (now[0] - 1000) * 8, "y": 100}
                    room.where_at = now[0]
                    a.moved()
                a.tick(0)
                if not drawn or m.at and m.at[1] != drawn[-1][1]:
                    drawn.append((now[0], m.at and m.at[1] or 100))
                now[0] += 1 / 60
        finally:
            time.monotonic = old
        late = [d for d in drawn if d[0] > 1001]
        speed = [(q[1] - p[1]) / (q[0] - p[0]) for p, q in zip(late, late[1:])]
        self.assertGreater(len(late), 60)
        self.assertGreater(min(speed), 5)
        self.assertLess(max(speed), 11)                         # (8 is the walk)
        self.assertLess(len(base), 12)

    def test_a_zoomed_map_slides_under_the_player(self):
        a, r, room = screen(map_zoom=True)
        a.players, m, old = True, r.map, time.monotonic
        now, base, real, spots = [1000.0], [], a.draw, []
        a.draw = lambda: (base.append(now[0]), real())
        time.monotonic = lambda: now[0]
        sheet = lambda: next(o for o in a.over if o[0] == "s")
        try:
            for walk in (lambda t: {"g": "z", "w": 0, "x": 20 + t * 6, "y": 20 + t * 6},
                         lambda t: {"g": "s", "a": 2, "x": 4 + t * .7, "y": 8},
                         lambda t: {"g": "z", "room": 0xC9, "x": 32, "y": 50 - t * 5}):
                room.where = walk(0)
                a.dirty = True
                a.tick(0)
                m.set_zoom(True)                    # (indoors it isn't at first)
                start, spots[:], base[:] = now[0], [], []
                while now[0] < start + 30:
                    room.where, room.where_at = walk(now[0] - start), now[0]
                    if room.where["y"] < 5:
                        break
                    a.moved()
                    for _ in range(4):
                        a.tick(0)
                        now[0] += 1 / 60
                    c, o = next(o for o in a.over if o[0] == "c"), sheet()
                    x, y = [(o[6] + o[8] / 2, o[7] + o[9] / 2) for o in a.over if o[0] == "i" and o[1][:3] == "me."][0]
                    self.assertLessEqual(max(abs(x - c[1] - c[3] / 2), abs(y - c[2] - c[4] / 2)), 1, walk)     # always
                    self.assertTrue(fills(m, o, c), (o[:7], c))             # and the map fills the window
                    spots.append((o[1] - o[5], o[2] - o[6]))
                self.assertGreater(len(set(spots)), 20)
                self.assertLess(len(base), (now[0] - start) / 2)    # it is only drawn again every few seconds
            # a treasure is touched where it is now, not where it was drawn
            room.where = {"g": "z", "w": 0, "x": 60, "y": 150}
            m.track()
            a.dirty = True
            a.tick(0)
            for i in range(60):
                room.where, room.where_at = dict(room.where, x=60 + i * .5), now[0]
                a.moved()
                now[0] += .07
                a.tick(0)
            self.assertNotEqual(a.canvas.shift, (0, 0))
            for h in [h for h in a.canvas.hits if h.get("slides")]:
                x, y, w, hh = a.canvas.box(h)
                if 40 < x < 560 and 120 < y < 300:
                    self.assertEqual(a._under(x + w / 2, y + hh / 2)["key"], h["key"])
        finally:
            time.monotonic = old
    def test_the_prizes_flash_on_the_maps(self):
        a, r, room = screen()
        a.atlas.world = True
        rules = logic.Seed()
        rules.marks = {"EasternPalace": (0, 4), "TowerOfHera": (0x80, 2), "MiseryMire": (0x40, 1), "Kraid": (0x40, 0x10),
                       "NorfairLowerEast": (0x80, 1)}
        room.rules = rules
        none = dict(pendant_bits=0, crystal_bits=0, kraid=0, phantoon=0, draygon=0, ridley=0)

        def cells(turn, **have):
            room.items = {"game": "z3", "have": dict(none, **have), "done": set(), "been": b""}
            a.dirty = True
            a.tick(0)
            a.now = (turn + .5) * prizes.BEAT
            return sorted(o[2] // prizes.SIZE for o in a.canvas.over() if o[0] == "i" and o[1] == "prizes")
        r.map.game("z")
        self.assertEqual(cells(0), [0, 4, 13])                          # green pendant, red crystal, Phantoon's token
        self.assertEqual(cells(1), [10])                                # the crystal's number, 6; the others go out
        for h in a.canvas.hits:
            if h["key"].startswith("prize:"):
                x, y, w, hh = a.canvas.box(h)
                self.assertTrue(12 <= x + w / 2 <= 628 and 92 <= y + hh / 2 <= 356, h["key"])
        next(h for h in a.canvas.hits if h["key"] == "prize:MiseryMire")["fn"]()
        self.assertEqual(a.note_text, "Misery Mire: Red crystal, number 6")
        self.assertEqual(cells(0, pendant_bits=4, crystal_bits=1), [13])        # those they have are gone
        self.assertEqual(cells(0, pendant_bits=4, crystal_bits=1, phantoon=1), [])
        r.map.game("s")
        r.map.pick_area(1)
        self.assertEqual((cells(0), cells(1)), ([3], [6]))              # under Kraid: a blue crystal, 2
        r.map.pick_area(2)
        self.assertEqual(cells(0), [12])                                # under Ridley: Kraid's token
        self.assertEqual(cells(0, kraid=1), [])
        rules.keysanity = True                                          # each shows once its map is found
        self.assertEqual((cells(0), cells(0, markers=["kraid"]), cells(0, markers=["ridley"])), ([], [], [12]))
        r.map.game("z")
        self.assertEqual((cells(0), cells(0, maps=["EP"]), cells(0, maps=["EP", "MM"])), ([], [0], [0, 4]))
        room.rules = None
        self.assertEqual(cells(0), [])
        self.assertEqual(len(prizes.PLACES) + len(prizes.ZEBES), 14)
        self.assertLessEqual(set(prizes.PLACES), {z[3] for z in mapview.PLACES["z"]})

    def test_the_prizes_pictures(self):
        f = io.BytesIO(bytes(0x600000))
        self.assertRaises(ValueError, prizes.pictures, f)               # nothing of the randomizer's there
        d = bytearray(0x600000)
        put = lambda at, b: d.__setitem__(slice(logic._at(at), logic._at(at) + len(b)), b)
        put(prizes.LOADER, bytes.fromhex("5c000051"))
        put(0x510000, bytes.fromhex("e0f0b0008a290faabf00105185028505bf0210518501bf0410518500"))
        put(0x511000, bytes((0, 0x50, 0, 0x20, 0, 0x00)))
        put(0x502000, b"\xff" * 0x300)
        put(prizes.COLORS, struct.pack("<H", 0x7C1F) * 60)
        w, h, px = prizes.pictures(io.BytesIO(d))
        self.assertEqual((w, h, len(px)), (16 * 18, 18, 16 * 18 * 18 * 4))
        self.assertEqual(px[(9 * w + 13 * 18 + 9) * 4:][:4], b"\xff\x00\xff\xff")       # a token's middle
        self.assertEqual(px[(9 * w + 9) * 4:][:4], bytes(4))            # and an empty pendant

    def test_places_have_their_own_marks(self):
        a, r, room = screen(map_zoom=True, map_show=1)
        m, seen = r.map, {}
        size = {tuple(ui.glyph("%s0%d" % (k, e))): (k, e) for k in ("dungeon", "cave", "house") for e in (0, 1)}
        for done in (set(), set(game.LOCATIONS)):
            room.items = {"have": {}, "done": done, "game": "z3"}
            for z in mapview.PLACES["z"]:
                m.look()
                m.view, m.inside, m.world, m.cam, a.dirty = "z", None, z[0], list(z[1:3]), True
                a.tick(0)
                ops = next(o for o in a.over if o[0] == "s")[7]
                x, y = (b - c for b, c in zip((320, 224), a.canvas.shift))
                got = {(size[o[2:6]], n) for n, o in enumerate(ops) if o[0] == "i" and o[1] == "glyphs" and o[2:6] in size
                       and abs(o[6] + o[8] / 2 - x) < 2 and abs(o[7] + o[9] / 2 - y) < 2}
                kind = "dungeon" if z[5] in mapview.DUNGEONS else "house" if z[5] in mapview.HOUSES else "cave"
                self.assertEqual({g[0] for g in got}, {(kind, int(bool(done)))} if z[5] else set(), z)
                if z[5]:                                        # and how many are left in there, also when it is one
                    n = max(g[1] for g in got)
                    nums = [ops[n + 2][3]] if n + 2 < len(ops) and ops[n + 1][0] == "r" else []
                    self.assertEqual(nums, [] if done else [str(len(z[4]))], z)

    def test_battery(self):
        d, was = tempfile.mkdtemp(), battery.FOLDER

        def put(name, **files):
            os.makedirs(os.path.join(d, name), exist_ok=True)
            for k, v in files.items():
                with open(os.path.join(d, name, k), "w") as f:
                    f.write(v + "\n")
        try:
            battery.FOLDER = d + "/none"
            self.assertIsNone(battery.read())
            a, r, room = screen()
            self.assertFalse([w for w in words(a) if w.endswith("%")])      # nothing to say: the line is as wide as ever
            self.assertIn(12, [o[1] for o in a.canvas.ops if o[0] == "r" and o[2:4] == (8, 500)])
            battery.FOLDER = d
            self.assertIsNone(battery.read())
            put("usb", type="USB", online="0")
            put("battery", type="Battery", capacity="", status="Discharging")
            self.assertIsNone(battery.read())
            put("battery", capacity="57")
            self.assertEqual(battery.read(), (57, False))
            a.tick(0)
            self.assertFalse(a.power)                           # (not asked at every turn)
            for percent, online, color in ((57, "0", app.GREEN), (100, "0", app.GREEN), (20, "0", app.ORANGE),
                                           (10, "0", app.RED), (0, "0", app.RED), (5, "1", app.GREEN)):
                put("battery", capacity=str(percent))
                put("usb", online=online)
                a.power_at = 0
                a.tick(0)
                self.assertIn("%d%%" % percent, words(a))
                ops = a.canvas.ops
                body = next(i for i, o in enumerate(ops) if o[0] == "r" and o[1:5] == (22, 21, 20, 10))
                self.assertEqual(ops[body + 1][5], color)
                self.assertTrue(2 <= ops[body + 1][3] <= 20)
                bolt = ui.glyph("bolt", ui.BLACK)
                self.assertEqual(any(o[0] == "i" and o[2:6] == bolt for o in ops), online == "1")
            a.dirty, a.power_at = False, 0                      # the same again: nothing is drawn anew
            c = a.canvas
            a.tick(0)
            self.assertIs(a.canvas, c)
            room.online = room.linked = False                   # every word of the line has room beside it
            r.app.emu.paused = False
            for text in ("Mia found your Wrecked Ship Level 1 Keycard", "You found Wwwwwwwwwwwwwwww's Wrecked Ship Level 1 Keycard",
                         "Start the game: then this shows what is reachable"):
                a.note_text, a.note_until, a.dirty = text, time.monotonic() + 9, True
                a.tick(0)
                said = [o for o in a.canvas.ops if o[0] == "t" and o[1] == 136 and o[2] < 40]
                self.assertEqual(" ".join(o[3] for o in said), text)        # (all of it, on two lines if need be)
                self.assertTrue(all(ui.width(o[3], o[4], 1) <= app.SAY for o in said))
            a.note_text = ""
            for online, linked, mail in ((0, 0, {}), (1, 0, {}), (1, 1, {"wptr": 128, "rptr": 0}), (1, 1, {"sent_wptr": 99})):
                room.online, room.linked, room.mail = bool(online), bool(linked), mail
                self.assertLess(ui.width(r.status()[0], 16, 1), app.SAY)
        finally:
            battery.FOLDER = was

    def test_a_new_game_starts_in_metroid(self):
        a, _, room = screen()
        del room.g["side"]
        a.stack[-1] = r = app.RoomScreen(a, room)
        a.dirty = True
        a.tick(0)
        self.assertEqual((r.map.view, r.map.area), ("s", 0))            # Crateria, and in its colours
        self.assertIs(a.theme(), ui.METROID)
        r.go(1)
        self.assertEqual(r.view, 1)                                     # its items too
        r.go(0)
        room.where = {"g": "z", "w": 0, "x": 100, "y": 100}
        a.tick(0)
        self.assertEqual((r.map.view, room.g["side"]), ("z", "z"))
        self.assertIs(a.theme(), ui.ZELDA)
        for side, played, view in (("z", 1, "z"), ("s", 1, "s"), (None, 1, "z"), (None, None, "s")):
            room.g.update(side=side, played=played)
            for k in ("side", "played"):
                if room.g[k] is None:
                    del room.g[k]
            self.assertEqual(app.RoomScreen(a, room).map.view, view)    # going on: where they were

    def test_the_end(self):
        """the credits: their numbers, on a page that comes by itself, once"""
        a, r, room = screen()
        sram = bytearray(0x8000)
        put = lambda at, kind, *v: struct.pack_into("<" + kind, sram, at, *v)
        put(0x43E, "I", 60 * 15245)
        put(0x3A00, "I", 60 * 12493 + 59)
        put(0x425, "BB", 0x34, 0x52)
        put(0x42A, "B", 0xF1)
        put(0x3A00 + 2 * 22, "H", 214)
        flag = game.GAME_FLAG
        put(flag, "H", 0xFFFF)
        # (nothing but the save RAM is a game's while they roll)
        mem = game.Memory(lambda at, n: b"\xff" * n, lambda at, n: bytes(sram[at:at + n]))
        room.checks = {}
        room.items = have = {"game": "z3", "have": {"mail": 1}, "done": {1, 2, 300}}
        room.where = {"g": "z", "w": 0, "x": 100, "y": 100}
        e = type("E", (), {"memory": lambda s: mem, "loads": 0, "sram_parts": lambda s, o, n: [(0x1000000 + o, n)],
                           "read_all": lambda s, p: {q: bytes(sram[q[0] - 0x1000000:][:2]) if q[0] >= 0x1000000 else
                                                     bytes(q[1]) for q in p}})()
        self.assertFalse(ending.running(mem, flag))
        sram[flag] = ending.CREDITS                 # (one byte only: the other is what the last game left)
        self.assertIsNone(where.ask(e, flag))
        room._look(e)
        self.assertIs(room.items, have)
        end = room.g["end"]
        self.assertEqual([end[k] for k in ("boss1", "boss2", "boss3", "boss4", "gtkey", "missiles", "mail", "places")],
                         [3, 4, 5, 2, 17, 214, 1, ["1/216", "2/100"]])
        a.on_touch("down", 300, 200)                # (a finger on the map)
        a.tick(0)
        self.assertNotIsInstance(a.screen, app.End)
        while a.screen is not r:
            a.pop()
        a.on_touch("up", 300, 200)
        a.tick(0)
        a.tick(0)
        self.assertIsInstance(a.screen, app.End)
        self.assertTrue({"Game complete", "7:42:18", "4:14:05", "3:28:13", "1/216", "214"} <= set(words(a)))
        for i, w in ((1, "Bosses beaten with"), (2, "Lining up doors"), (3, "Finished in 7:42:18")):
            tap(a, "end:%d" % i)
            a.tick(0)
            self.assertIn(w, words(a))
        a.screen.tab(1)
        self.assertEqual(a.screen.pages.page, 0)
        room._look(e)
        self.assertIs(room.g["end"], end)
        a.tick(0)
        tap(a, "done")
        a.tick(0)
        a.tick(0)
        self.assertIs(a.screen, r)                  # put away, and back with a tap
        self.assertIn("Game complete. Tap for the summary", words(a))
        tap(a, "end")
        self.assertIsInstance(a.screen, app.End)
        put(flag, "H", 0)                           # a state from before: on with the game
        room.multiworld and setattr(room, "rules", None)
        mem.ram = lambda at, n: bytes(n)
        room._look(e)
        self.assertIsNone(room.credits)
        room.where = {"g": "z", "w": 0, "x": 100, "y": 100}
        a.tick(0)
        a.tick(0)
        self.assertIs(a.screen, r)
        at = end["at"]
        sram[flag] = ending.CREDITS
        room._look(e)
        self.assertEqual(room.g["end"]["at"], at)   # the same end, not another
        a.tick(0)
        self.assertIsInstance(a.screen, app.End)
        a.back() if hasattr(a, "back") else a.screen.back()
        a.game_up = False
        a.dirty = True
        a.tick(0)
        tap(a, "end")                               # later, from the game's page
        self.assertIsInstance(a.screen, app.End)
        room.seed["mode"] = "singleplayer"
        self.assertEqual(len(a.screen.pages.names), 3)

    def test_either_world(self):
        a, r, room = screen(map_zoom=False)
        room.where = {"g": "z", "w": 0, "x": 60, "y": 90}
        a.tick(0)
        for k, spots in ((1, range(400, 560)), (0, range(90, 250))):
            a.settings["map_zoom"] = False
            a.dirty = True
            a.tick(0)
            x, y = next((x, y) for y in range(150, 300, 5) for x in spots     # (where nothing lies)
                        if a._under(x, y)["key"] == "into:%d" % k)
            a.on_touch("down", x, y)
            a.on_touch("up", x, y)
            a.tick(0)
            self.assertTrue(r.map.zoom and r.map.world == k and not r.map.follow)
            left = 12 + 310 * k + 153 - 132
            self.assertTrue(abs(r.map.middle[0] + 4 - (x - left)) < 2 and abs(r.map.middle[1] + 4 - (y - 92)) < 2)
            self.assertIn(("Light World", "Dark World")[k], words(a))
            was = r.map.middle
            tap(a, "other")
            self.assertEqual((r.map.world, r.map.middle), (1 - k, was))
            room.where = dict(room.where, x=room.where["x"] + 2)    # walking on doesn't take it away
            a.moved()
            a.tick(0)
            self.assertEqual((r.map.world, r.map.middle), (1 - k, was))
            tap(a, "follow")
            self.assertTrue(r.map.follow and r.map.world == 0)
            tap(a, "other")                                     # nor does it matter who is followed
            self.assertEqual(r.map.world, 1)
            tap(a, "follow")
        a.settings["map_zoom"], a.dirty = False, True
        a.tick(0)
        a.game_up, a.focus, a.pad = False, "into:1", True       # with the buttons: its middle
        a.on_key(305, True)
        self.assertEqual((r.map.world, r.map.cam), (1, [128, 128]))

    def test_the_way_and_the_tapped_one_have_boxes_of_their_own(self):
        a, r, room = screen(map_zoom=True, map_show=1)
        m = r.map
        one, other = [q for q in mapview.PLACES["s"] if q[0] == 1 and len(q[4]) == 1][:2]
        room.player, room.items = logic.State(logic.Seed(), {"Morph": 1}), {"have": {}, "done": set(), "game": "sm"}
        q, seen, real = route.ROOMS[0x9CB3], [], m._corners
        room.where = {"g": "s", "a": 1, "id": 0x9CB3, "x": q["x"], "y": q["y"]}
        a.settings["map_zoom"] = False
        m._corners = lambda c, x, y, r, high=None, led=False: seen.append(led)

        a.dirty = True
        a.tick(0)                                               # (the map goes to where they are first)

        def boxes(going, tapped):
            m.game("s")
            m.pick_area(1)
            m.done, m.going, m.chosen, a.dirty = set(), going, tapped, True
            seen.clear()
            a.tick(0)
            return set(seen)
        self.assertEqual(boxes(None, tuple(one[4])), {False})
        self.assertEqual(boxes(tuple(one[4]), tuple(one[4])), {True})
        self.assertEqual(boxes(tuple(one[4]), tuple(other[4])), {True, False})
        m._corners = real

    def test_what_can_be_got(self):
        a, r, room = screen(map_zoom=False, map_show=0)
        m = r.map
        taps = [mapview.SHOWS[0][a.settings["map_show"]]]
        for n in (mapview.CAN, 1, 2, 0):
            show(a, n)
            taps.append(mapview.SHOWS[0][a.settings["map_show"]])
        self.assertEqual(taps, ["Unopened", "Reachable", "All chests", "No chests", "Unopened"])
        room.items = {"have": {"boots": 1}, "done": {271}, "game": "z3"}
        show(a, mapview.CAN)
        self.assertEqual(a.note_text, "")                       # (switching to it says nothing)
        room.reach = logic.reach(logic.Seed(), room.items)
        a.dirty = True
        a.tick(0)
        self.assertIn("%d reachable" % m.can(m.shown()), words(a))
        z = {q[3]: q for q in mapview.PLACES["z"]}
        n = m.can(z["Pegasus Rocks"][4]), m.can(z["Mushroom"][4]), m.can(z["King's Tomb"][4])
        self.assertEqual(n, (1, 0, 0))
        count = lambda q: m.count(q[3], q[4], False)
        self.assertEqual(count(z["Pegasus Rocks"]), "Pegasus Rocks: reachable now")
        self.assertEqual(count(z["King's Tomb"]), "King's Tomb: not reachable yet")
        for view, of in (("z", "group"), ("s", "area")):        # the list of places: so many in reach there, else so many left
            m.game(view)
            for on in (mapview.CAN, 0, 1, 2, mapview.OPEN):
                a.settings["map_show"], m.picking, a.dirty = on, True, True
                m.group = 1
                a.tick(0)
                t = [w for w in words(a) if w.split(" ")[0].isdigit()]
                self.assertEqual((any("reachable" in w for w in t), any(w.endswith(" left") for w in t)),
                                 (on == mapview.CAN, on != mapview.CAN), (view, on, t))
        m.game("z")
        a.settings["map_show"] = mapview.CAN
        room.reach = room.reach[0], {276}
        self.assertEqual(count(z["King's Tomb"]), "King's Tomb: reachable once you beat a boss")
        for zoom in (False, True):                              # and the colours are there
            a.settings["map_zoom"] = zoom
            m.look()
            m.cam, m.world, a.dirty = list(z["King's Tomb"][1:3]), 0, True
            a.tick(0)
            flat = str(a.canvas.ops + a.over)
            self.assertTrue(mapview.NOW in flat and mapview.SOON in flat, zoom)

    def test_a_finger_moves_only_the_map(self):
        a, r, room = screen(map_zoom=True)
        a.players, m, real, whole = True, r.map, a.draw, []
        room.where = {"g": "z", "w": 0, "x": 128, "y": 128}
        a.tick(0)
        a.draw = lambda: (whole.append(1), real())
        a.on_touch("down", 300, 220)
        rnd, x, y = random.Random(3), 300, 220
        for i in range(200):
            x, y = min(620, max(20, x + rnd.randrange(-9, 14))), min(340, max(100, y + rnd.randrange(-9, 10)))
            if i == 150:
                x, y = 30, 110                                  # all the way at once
            a.on_touch("move", x, y)
            a.tick(0)
            self.assertEqual([round(v * 2) for v in m.middle], [round(max(0, min(256, 128 - d / 2)) * 2)
                                                               for d in (x - 300, y - 220)])
            c, o = next(o for o in a.over if o[0] == "c"), next(o for o in a.over if o[0] == "s")
            self.assertTrue(fills(m, o, c), (i, o[:7], c))      # there is map all over the window
        self.assertLess(len(whole), 15)
        a.on_touch("up", x, y)
        self.assertFalse(m.follow)

    def test_the_rules_play_a_seed(self):
        """samus.link's own playthrough of a seed, step by step, and what the ROM says of it"""
        spoiler = json.load(open(HERE + "/spoiler.json"))
        worlds = sorted(spoiler["seed"]["worlds"], key=lambda w: w["worldId"])
        kinds = {"CrystalBlue": "Crystal", "PendantNonGreen": "Pendant"}
        seeds, have, got = [], [collections.Counter() for _ in worlds], set()
        for w in worlds:
            s, state = logic.Seed(), json.loads(w["worldState"])
            s.medallions, s.tower = tuple(state["medallions"]), state["towerCrystals"]
            s.tourian = state["tourianBossTokens"]
            s.prizes = {r: "Token" if p.startswith("Boss") else kinds.get(p, p)
                        for r, p in zip(logic.BOSSES, state["rewards"])}
            seeds.append(s)
        items = {}
        for l in spoiler["locations"]:
            at = l["worldId"], l["locationId"]
            items[at] = l["itemWorldId"], game.ITEM_KEYS[l["itemId"]]
            if l["itemWorldId"] == at[0] and "Key" in items[at][1]:
                seeds[at[0]].keys[at[1]] = items[at][1]

        def held(c):
            return dict(c, Energy=c["ETank"] + c["ReserveTank"], Glove=c["ProgressiveGlove"],
                        Sword=c["ProgressiveSword"], Mitt=c["ProgressiveGlove"] > 1, MasterSword=c["ProgressiveSword"] > 1,
                        TwoPowerBombs=c["PowerBomb"] > 1, Shield=c["ProgressiveShield"])
        steps = json.loads(spoiler["seed"]["spoiler"])[:-1]
        for n, step in enumerate(steps):
            new = {(w, i) for w, s in enumerate(seeds) for i in logic.State(s, held(have[w])).all()} - got
            names = {"%s (%s)" % (game.LOCATIONS[i][0], worlds[w]["player"]) for w, i in new}
            self.assertEqual(set(step) - names, set(), n)
            self.assertEqual({k for s in steps[n + 1:] for k in s} & names, set(), n)
            got |= new
            for at in new:
                have[items[at][0]][items[at][1]] += 1
        w, rom_ = SEED["worlds"][0], bytearray(0x600000)
        patch, at = rom.gunzip(base64.b64decode(w["patch"])), 0
        while at < len(patch):
            to, n = struct.unpack_from("<IH", patch, at)
            rom_[to:to + n] = patch[at + 6:at + 6 + n]
            at += 6 + n
        got = logic.read_seed(io.BytesIO(rom_))
        own = {l["locationId"]: l["itemName"] for l in spoiler["locations"] if l["worldId"] == l["itemWorldId"] == 0}
        self.assertEqual(set(got.own), set(own))
        for i, n in got.own.items():                # (its maps and compasses go without their dungeon's name)
            self.assertTrue(own[i].endswith(game.item_name(n)), (own[i], n))
        got.own, marks, got.marks = {}, got.marks, {}
        self.assertEqual(vars(got), vars(seeds[0]))
        self.assertEqual(set(marks), set(logic.BOSSES))
        words = {"PendantGreen": "Green pendant", "CrystalRed": "Red crystal",
                 "CrystalBlue": "Blue crystal"}
        got.marks, seen = marks, set()
        for r, p in zip(logic.BOSSES, json.loads(worlds[0]["worldState"])["rewards"]):
            says = prizes.waiting(got, {}, r)[0]
            seen.add(says)
            if p.startswith("Boss"):
                self.assertEqual(says, p[9:] + "'s token")
            elif p == "PendantNonGreen":
                self.assertIn(says, ("Red pendant", "Blue pendant"))
            else:
                self.assertTrue(says.startswith(words[p]), (says, p))
        self.assertEqual(len(seen), 14)             # each of them once

    def test_where_they_have_been_is_read(self):
        """in Zelda out of the work RAM, in Metroid out of the save"""
        room, bit = logic._LIES[353]
        for z3 in (True, False):
            ram, sram = bytearray(0x20000), bytearray(0x8000)
            sram[0x3E1:0x3E3] = b"\xaa\x55"
            struct.pack_into("<H", sram, game.GAME_FLAG, 0 if z3 else 0xFFFF)
            ram[0x10], ram[0x998] = 7, 8
            (ram if z3 else sram)[(0xF000 if z3 else 0) + room * 2] = 0x50 | bit
            it = game.read_items(game.Memory(lambda at, n: bytes(ram[at - 0x7E0000:][:n]),
                                             lambda at, n: bytes(sram[at:at + n])), {})
            self.assertEqual({r: b for r, b in enumerate(it["been"]) if b}, {room: bit})
            it["done"] = {348}
            self.assertIn(353, logic.reach(logic.Seed(), it)[0])

    def test_reach_goes_by_where_they_have_been(self):
        """the rules ask for more small keys than it may take: a chest they stood beside is within reach"""
        s = logic.Seed()
        have = {"sword": 1}
        look = lambda done=(), been=b"", **more: logic.reach(
            s, {"have": dict(have, **more), "done": set(done), "been": been})[0]

        def at(*ids):
            b = bytearray(0x128)
            for i in ids:
                b[logic._LIES[i][0]] |= logic._LIES[i][1]
            return bytes(b)
        self.assertEqual(logic._LIES[352][0], 0x72)
        castle = look() & set(range(347, 357))
        self.assertEqual(castle, {347, 352, 353, 354, 355, 356})        # the guards drop the keys to the cell
        self.assertFalse(look(done=[348]) & {353, 354})                 # (used up in the sewers, maybe)
        self.assertIn(353, look(done=[348], been=at(353)))
        self.assertNotIn(353, look(done=[348, 353], been=at(353)))
        self.assertNotIn(351, look(been=at(351)))                       # it still takes a lamp
        self.assertIn(351, look(been=at(351), lamp=1))
        first, dark = 357, 358                                          # Castle Tower's
        self.assertNotIn(dark, look(done=[first], cape=1, lamp=1))
        self.assertIn(dark, look(done=[first], cape=1, lamp=1, been=at(dark)))
        self.assertNotIn(dark, look(done=[first], lamp=1, been=at(dark)))       # the way in as ever

    def test_reach_goes_by_what_is_won(self):
        s = logic.Seed()
        s.prizes = {r: "Crystal" for r in logic.BOSSES}
        s.prizes["EasternPalace"] = "PendantGreen"
        s.keys = {358: "KeyCT", 357: "KeyCT", 362: "BigKeyEP"}
        have = {"sword": 2, "lamp": 1, "bow": 1, "boots": 1}
        look = lambda done=(), **more: logic.reach(s, {"have": dict(have, **more), "done": set(done)})
        now, soon = look()
        self.assertTrue(358 not in now | soon and 300 not in now | soon)     # keys first
        now, soon = look([357, 358], bigkeys=["EP"])
        self.assertTrue({273, 300} <= soon and not {273, 300} & now)        # Lumberjack Tree, Sahasrahla: a boss first
        now, soon = look([357, 358], bigkeys=["EP"], agahnim=1, pendant_bits=4)
        self.assertTrue({273, 300} <= now)
        self.assertFalse((now | soon) & {357, 358})                          # what is open is done
        self.assertIn(348, logic.reach(s, {"have": have, "done": set()}, [0xA0])[0])   # a key another player sent

    def test_a_loaded_state_shows_at_once(self):
        """without a step, on every page, and also when the map was dragged elsewhere or a list was open"""
        z, near, s = {"g": "z", "w": 0, "x": 100, "y": 100}, {"g": "z", "w": 0, "x": 104, "y": 100}, \
            {"g": "s", "a": 2, "x": 20, "y": 8}
        for zoom in (True, False):
            a, r, room = screen(map_zoom=zoom)
            a.players, room.emu, m = True, a.emu, r.map
            for page in range(len(r.PAGES)):
                for there, back in ((s, z), (z, s), (near, z)):
                    room.where = room._side = None
                    room.where = there
                    r.go(page)
                    a.tick(0)
                    m.look()
                    m.cam, m.picking = [10, 10], page == 0
                    a.dirty = True
                    a.tick(0)
                    a.emu.loads += 1
                    room.where = back
                    a.moved()
                    a.tick(0)
                    self.assertIs(a.worn, ui.METROID if back["g"] == "s" else ui.ZELDA, page)
                    self.assertEqual((m.follow, m.picking, m.view), (True, False, back["g"]))
                    if page == 0:
                        self.assertEqual(m.at[1:], (back["x"], back["y"]))
                        self.assertTrue([o for o in a.over if o[0] == "i" and o[1][:3] == "me."])

    def test_the_player_shows_up_by_going(self):
        """nothing but where they are changes: out of nowhere, a cave, a house"""
        a, r, room = screen(map_zoom=False)
        r.map._shown = lambda: False                            # (at once)
        a.players = True
        room.where = room.outdoors = None
        a.tick(0)
        seen = lambda: [o[6:8] for o in a.over if o[0] == "i" and o[1] == "me.z"]
        self.assertEqual(seen(), [])
        for p in ({"g": "z", "w": 0, "x": 100, "y": 100}, {"g": "z", "room": 0xC9, "x": 32, "y": 50},
                  {"g": "z", "w": 0, "x": 120, "y": 100}, {"g": "z", "w": 0, "x": 160, "y": 90}):
            room.where = p
            room.outdoors = p if "w" in p else room.outdoors
            a.moved()
            time.sleep(0.04)                                    # (a beat)
            a.tick(0)
            self.assertEqual(len(seen()), 1)
            where_to = seen()
            a.dirty = True
            a.tick(0)
            self.assertEqual(seen(), where_to)
        for w in (0, 1):                                        # each world has its half of the panel
            room.where = {"g": "z", "w": w, "x": 128, "y": 128}
            a.moved()
            time.sleep(0.04)
            a.tick(0)
            self.assertAlmostEqual(seen()[0][0] + players.LINK[0] / 2, 165 + 310 * w, delta=2)

    def test_a_warp_shows_its_other_end(self):
        a, r, room = screen()
        m = r.map
        for n, w in enumerate(mapview.WARPS):
            for side in (0, 1):
                m.warp(n, side)
                a.dirty = True
                a.tick(0)
                self.assertEqual((m.view, m.world if side else m.area), ("z" if side else "s", w[1 - side][1]))
                self.assertEqual((m.follow, m.chosen), (False, w[1 - side][0]))
                self.assertIn("warp:%d" % n, {h["key"] for h in a.canvas.hits})
                tap(a, "warp:%d" % n)                           # and back
                a.tick(0)
                self.assertEqual(m.chosen, w[side][0])
                self.assertIn("warp:%d" % n, {h["key"] for h in a.canvas.hits})

    def test_every_page_changes_with_the_game(self):
        a, r, room = screen()
        z, s = {"g": "z", "w": 0, "x": 100, "y": 100}, {"g": "s", "a": 2, "x": 20, "y": 8}
        pages = [(0, 0)] + [(1, v) for v in range(4)] + [(p, 0) for p in range(2, len(r.PAGES))]
        for page, view in pages:
            room.where = z
            r.go(page)
            if page == 1:
                r.set_view(view)
            a.tick(0)
            for where_, th in ((s, ui.METROID), (None, ui.METROID), (z, ui.ZELDA)):     # (None: on the way through)
                room.where = where_
                a.tick(0)                               # and nothing else happens
                back = [o[1] for o in a.canvas.ops if o[0] == "i"][0]
                self.assertEqual((page, view, back), (page, view, th.back))
        for first, then, th in ((z, s, ui.METROID), (s, z, ui.ZELDA)):      # back on the map: its very first picture
            room.where = first
            r.go(0)
            a.tick(0)
            r.go(1)
            a.tick(0)
            room.where = then
            r.go(0)
            a.tick(0)                                   # the very first picture
            self.assertIs(a.canvas.th.name, th.name)
            self.assertEqual([o[1] for o in a.canvas.ops if o[0] == "i"][0], th.back)
        a.push(app.Settings(a))                         # over the game too
        room.where = s
        a.tick(0)
        self.assertEqual([o[1] for o in a.canvas.ops if o[0] == "i"][0], ui.METROID.back)

    def test_the_list_of_areas(self):
        a, r, room = screen()
        m = r.map
        room.items = {"have": {}, "done": set(game.AREAS["Crateria"][:3]), "game": "sm"}
        tap(a, "game")
        self.assertIn("10 left", words(a))
        tap(a, "places")
        self.assertEqual([w for w in words(a) if w in mapview.AREAS], ["Crateria"] + list(mapview.AREAS))
        for t in ("31 left", "30 left", "8 left", "18 left", "No items here", "3 of 13 found"):
            self.assertIn(t, words(a))
        tap(a, "area:4")
        self.assertEqual((m.area, m.picking, m.follow), (4, False, False))
        self.assertIn("18 left", words(a))
        tap(a, "places")
        r.back()
        self.assertFalse(m.picking)

    def test_the_warps(self):
        a, r, room = screen()
        a.atlas.world = True
        m, n = r.map, len(mapview.WARPS)
        shown = lambda: {h["key"] for h in a.canvas.hits if h["key"].startswith("warp:")}
        self.assertEqual(n, 4)
        a.settings["map_zoom"] = False
        m.game("z")
        a.dirty = True
        a.tick(0)
        self.assertEqual(shown(), {"warp:%d" % i for i in range(n)})
        tap(a, "warp:0")
        self.assertEqual(a.note_text, "Warp 1: Crateria Map Room\nIts other end: Fortune Teller at Lake Hylia")
        self.assertEqual((m.view, m.chosen), ("s", mapview.WARPS[0][1][0]))
        a.settings["map_zoom"] = True                       # far from one: nothing is drawn off the map
        room.where = {"g": "z", "w": 0, "x": 20, "y": 20}
        m.track()
        a.dirty = True
        a.tick(0)
        self.assertTrue({h["key"] for h in a.canvas.hits if h["key"].startswith("warp:") and
                         12 <= a.canvas.box(h)[0] < 628 and 92 <= a.canvas.box(h)[1] < 428} <= {"warp:1"})
        a.settings["map_zoom"], room.where = False, None
        seen = {}
        for area in range(len(mapview.AREAS)):
            m.game("s")
            m.area, a.dirty = area, True
            a.tick(0)
            seen[mapview.AREAS[area]] = shown()
        self.assertEqual({k: v for k, v in seen.items() if v}, {
            "Crateria": {"warp:0"}, "Norfair": {"warp:1", "warp:3"}, "Maridia": {"warp:2"}})
        self.assertIsNone(m.chosen)

    def test_summary(self):
        a, r, room = screen()
        done = set(game.AREAS["Eastern Palace"]) | set(game.AREAS["Crateria"][:3])
        room.items = {"have": {}, "done": done, "game": "z3"}
        r.go(1)
        a.tick(0)
        tap(a, "view:2")
        got = words(a)
        for t in ("9 of 316 found", "307 left", "2%", "6/216", "3/100", "6/6", "3/13"):
            self.assertIn(t, got)
        self.assertEqual({h["key"][4:] for h in a.canvas.hits if h["key"].startswith("sum:")}, set(game.AREAS))
        tap(a, "sum:Crateria")
        self.assertEqual((r.view, r.area), (3, "Crateria"))
        room.items = None                               # before the game answers
        r.set_view(2)
        a.dirty = True
        a.tick(0)
        self.assertIn("0 of 316 found", words(a))

    def test_items_apart_by_game(self):
        a, r, room = screen()
        room.items = {"have": {"sword": 1, "morph": 1, "kraid": 1}, "done": set(), "game": "z3"}
        keys = lambda: {h["key"][2:] for h in a.canvas.hits if h["key"].startswith("i:")}
        z3 = {t[0] for t in game.TRACKER[:game.Z3_COUNT]}
        sm = {t[0] for t in game.TRACKER[game.Z3_COUNT:]} | {b for b, _ in game.BOSSES}
        r.go(1)
        a.tick(0)
        self.assertEqual(keys(), z3)                # plain tiles, until the menus are drawn
        self.assertIn("1 of 33", words(a))
        tap(a, "view:1")
        self.assertEqual(keys(), sm)
        self.assertIn("2 of 25", words(a))
        a.atlas.menus = True
        r.set_view(0)
        a.dirty = True
        a.tick(0)
        self.assertEqual(keys(), z3 - {"pendants", "crystals"} | {"pendant%d" % i for i in range(3)} |
                         {"crystal%d" % i for i in range(7)})
        tap(a, "view:1")
        self.assertEqual(keys(), sm)
        tap(a, "i:kraid")
        self.assertIn("Kraid is beaten", words(a))
        r.set_view(3)
        a.dirty = True
        a.tick(0)
        self.assertIn("0 / 216", words(a))

    def test_items_follow_the_game(self):
        a, r, room = screen()
        room.items = {"have": {}, "done": set()}

        def be(g):
            room.where = {"g": g, "a": 0, "x": 1, "y": 1} if g == "s" else {"g": g, "w": 0, "x": 1, "y": 1}
            a.tick(0)
        be("s")
        tap(a, "tab:1")
        self.assertEqual((r.view, a.theme()), (1, ui.METROID))
        be("z")                                     # through a portal, with the tab open
        self.assertEqual((r.view, a.theme()), (0, ui.ZELDA))
        tap(a, "view:1")                            # a look at the other game stays
        be("z")
        self.assertEqual((r.view, a.theme()), (1, ui.METROID))
        tap(a, "view:3")                            # so do the checks
        be("s")
        self.assertEqual(r.view, 3)
        tap(a, "tab:0")
        be("z")
        tap(a, "tab:1")
        self.assertEqual(r.view, 0)

    def test_the_menus_names(self):
        self.assertEqual(menus.wrap("Bow and Silver Arrows"), ["Bow and Silver", "Arrows"])
        self.assertEqual(menus.wrap("Bottles: 2"), ["Bottles 2"])
        self.assertEqual(menus.wrap("Hammer: Not found"), ["Hammer", "Not found"])
        have = menus.owned({"pendant_bits": 0b100, "crystal_bits": 0b10})
        self.assertEqual([k for k in menus.Z3 if have.get(k)], ["pendant2", "crystal1"])
        self.assertEqual(menus.name("pendant2", 1), "Pendant of Courage")
        self.assertEqual(menus.name("crystal1", 1), "Crystal 1")
        for box in menus.BOXES:
            for label in [box[4]] + [q[1] for q in box[6]]:
                if isinstance(label, str):
                    self.assertFalse(set(label) - set(menus.SMALL), label)
        for spots in (menus.Z3, menus.SM):
            for k, (x, y, w, h) in spots.items():
                self.assertTrue(0 <= x <= menus.W - w and 0 <= y <= menus.H - h, k)
                for v in (0, 1, 4):
                    for line in menus.wrap(menus.name(k, v)):
                        self.assertLessEqual(len(line), 19)
                        self.assertFalse(set(line.upper()) - set(menus.BIG) - {" "}, line)

    def test_what_is_switched_off_is_gray(self):
        w, h, px = menus.gray((2, 2, bytes((9, 9, 9, 9) * 2 + (255, 181, 0, 255, 24, 12, 0, 0))))
        self.assertEqual((w, h, px), (2, 1, bytes((115, 115, 115, 255, 9, 9, 9, 0))))
        have, said = {"varia": 1, "ice": 1, "off": ["ice"]}, []
        for metroid in (True, False):
            c = ui.Canvas()
            menus.draw(c, 52, metroid, have, lambda *q: said.append(q), ("", ""))
            drawn = [tuple(o[2:6]) for o in c.ops if o[0] == "i" and o[1] == "menu.off"]
            self.assertEqual(drawn, [menus.SM["ice"]] if metroid else [])
            for hit in c.hits:
                if hit["key"] in ("i:ice", "i:varia"):
                    hit["fn"]()
        self.assertEqual([t for _, t in said], ["Varia Suit", "Ice Beam: Turned off"])

    def test_the_menus_letters(self):
        for th in (ui.ZELDA, ui.METROID, ui.BOTH):
            self.assertIn(th.tint, ui._L["tints"])
        self.assertIsNone(ui.menu_width("日本"))
        c = ui.Canvas()
        c.menu(10, 10, "日本語")                     # a name they can't write
        c.menu(10, 40, "a very long name indeed", "g", "l", 60)
        self.assertEqual([o[0] for o in c.ops], ["t", "t"])

    def test_a_new_game_shows_all(self):
        a, r, room = screen(map_show=mapview.CAN)
        a.emu.proc = None
        path = os.path.join(a.store.folder, "rom")
        open(path, "wb").close()
        a.build = lambda room, say: path
        a.work = lambda fn, done=None, fail=None: done(fn()) if fail and done else None
        a.backend.lease, a.backend.leased = lambda: None, lambda: None
        a.emu.start, a.have_players, real = lambda *q: None, lambda d: None, (logic.read_seed, players.make)
        logic.read_seed, players.make, room.attach = lambda f: logic.Seed(), lambda p: {}, lambda *q: None
        try:
            for was, then in ((mapview.CAN, 1), (0, 0)):            # the first start, and every later one
                a.settings["map_show"], a.game_up = was, False
                a.play(lambda t: None, self.fail)
                self.assertTrue(a.game_up and room.g["played"])
                self.assertEqual(a.settings["map_show"], then)
        finally:
            logic.read_seed, players.make = real
        self.assertEqual(store.Store(tempfile.mkdtemp()).settings["map_show"], 1)

    def test_marks(self):
        a, r, room = screen(map_show=0)
        room.items = {"have": {}, "done": set(range(359, 365))}      # all of Eastern Palace
        a.dirty = True
        a.tick(0)
        keys = lambda: {h["key"] for h in a.canvas.hits}
        self.assertNotIn("m:Eastern Palace", keys())
        tap(a, "show")
        self.assertEqual([h["key"] for h in a.canvas.hits if h["key"].startswith("shows:")],
                         ["shows:%d" % n for n in (2, mapview.OPEN, 0, mapview.CAN, 1)])
        r.back()
        show(a, mapview.CAN)
        self.assertNotIn("m:Eastern Palace", keys())             # (nor among what they can get)
        show(a, mapview.OPEN)
        self.assertIn("m:Eastern Palace", keys())                # what they have, and nothing else
        self.assertNotIn("m:Library", keys())
        tap(a, "show")
        self.assertFalse([k for k in keys() if k.startswith("m:")])     # the list lies over the map
        r.back()
        self.assertFalse(r.map.choosing)
        show(a, 1)
        self.assertIn("m:Eastern Palace", keys())
        a.canvas.hits[:] = [h for h in a.canvas.hits if h["key"] == "m:Eastern Palace"]
        tap(a, "m:Eastern Palace")
        self.assertEqual(r.map.inside, "Eastern Palace")
        self.assertNotIn("left", " ".join(words(a)))
        show(a, 2)
        self.assertFalse([k for k in keys() if k.startswith("m:")])


class Quick(unittest.TestCase):
    def test_memory_in_words(self):
        self.assertEqual(emu._bytes("00 0A ff 7F".split()), b"\x00\x0a\xff\x7f")
        self.assertEqual(emu._bytes("0 A ff 7".split()), b"\x00\x0a\xff\x07")
        self.assertEqual(emu._bytes("1 2".split()), b"\1\2")               # (two digits, but not of one byte)
        self.assertRaises(ValueError, emu._bytes, ["no", "descriptor"])

    def test_what_is_held_is_sent_at_once(self):
        e, sent = emu.Emulator(), []
        proc = type("P", (), {"poll": lambda s: None if e.on else 0})()
        e.on, e.send = True, lambda k: sent.append((k, time.monotonic()))
        t = threading.Thread(target=e._hold, args=(proc,), daemon=True)
        t.start()
        for _ in range(3):
            time.sleep(0.1)                 # (it rests)
            self.assertEqual(sent, [])
            start = time.monotonic()
            e.hold("REWIND", True)
            time.sleep(0.1)
            e.hold("REWIND", False)
            self.assertLess(sent[0][1] - start, 0.03)
            self.assertGreater(len(sent), 4)
            time.sleep(0.03)
            sent.clear()
        e.on = False
        t.join(2)
        self.assertFalse(t.is_alive())

    def test_the_ribbon_at_any_height(self):
        for y in list(title.GIVES) + [0, 150.25, 400]:
            self.assertEqual(title.GIVES.get(y, title.ease((y - 143) / 142)), title.ease((y - 143) / 142))


class Maps(unittest.TestCase):
    def test_clouds(self):
        cloud, land, white = (bytes.fromhex(c) for c in ("dee7f7ff", "4abd39ff", "ffffffff"))
        self.assertEqual(mapview.cloudless(cloud + land + white + cloud), bytes(4) + land + white + bytes(4))

    def test_files_and_caves(self):
        d = {"a": (4, 2, bytes(range(32))), "b": (1, 1, b"abcd")}
        self.assertEqual(mapmaker.unpack(mapmaker.pack(d)), d)
        with self.assertRaises(Exception):
            mapmaker.unpack(mapmaker.pack(d)[:-6])
        px = mapview.only(b"\xff" * (128 * 128 * 4), 128, {(0, 0), (1, 0), (5, 3)})
        self.assertEqual(px.count(b"\xff"), 3 * 2 * 2 * 4)
        self.assertEqual(px[(6 * 128 + 10) * 4:][:8], b"\xff" * 8)

    @unittest.skipUnless(os.environ.get("SMZ3_ROMS"), "needs the two games")
    def test_the_quick_floor(self):
        """it leaves all as the game's own loop does"""
        z3 = rom.read_game(*rom.find_games([os.environ["SMZ3_ROMS"]])["z3"])[1]
        rooms, quick, took = mapmaker.Rooms(z3), mapmaker._floor_fast, []
        look = lambda c: (bytes(c.w), c.a, c.x, c.y, c.d, c.db, c.p, c.s, c.k, c.pc)
        for room in (0x01, 0x1C, 0x55, 0x104, 0x11E):
            got = []
            for fast in (lambda c: took.append(quick(c)) or took[-1], lambda c: False):
                mapmaker._floor_fast = fast
                try:
                    got.append(look(rooms.load(room, mapmaker.PLACES["main"][room])))
                finally:
                    mapmaker._floor_fast = quick
            self.assertEqual(*got)
        self.assertIn(True, took)

    @unittest.skipUnless(os.environ.get("SMZ3_ROMS"), "needs the two games")
    def test_the_real_games(self):
        found = rom.find_games([os.environ["SMZ3_ROMS"]])
        z3, sm = (rom.read_game(*found[k])[1] for k in ("z3", "sm"))
        for w, h, px in [mapmaker.world(z3, k) for k in (0, 1)] + [mapmaker.area(sm, 5), mapmaker.marks(z3, sm),
                                                                     mapmaker.signs(sm)]:
            self.assertEqual(len(px), w * h * 4)
            self.assertGreater(len({px[i:i + 4] for i in range(0, len(px), 4)}), 3)
        path = os.path.join(tempfile.mkdtemp(), "x.sfc")
        for data, names in ((bytes(rom.merge(sm, z3)), {"me.end", "me.z", "me.s", "me.s-", "me.c", "me.c-", "me.link", "me.side",
                                                             "me.hold"}), (bytes(6 << 20), set())):
            with open(path, "wb") as f:
                f.write(data)
            d = players.make(path)
            self.assertEqual(set(d), names)             # Link, Samus, the statue; nothing out of an empty ROM
            for w, h, px in d.values():
                self.assertEqual(len(px), w * h * 4)
                self.assertGreater(len({px[i:i + 4] for i in range(0, len(px), 4)}), 20)
        d = ending.make(z3)
        self.assertEqual([d[n][:2] for n in ("room", "dark", "triforce")], [(256, 192), (256, 192), (28, 28)])
        self.assertEqual(zlib.crc32(d["room"][2]), ROOM)    # (as the game shows it: compared once with an emulator)
        with self.assertRaises((RuntimeError, ValueError, IndexError)):
            ending.make(bytes(1 << 20))
        d = menus.make(z3, sm)
        for k in ("z", "s"):
            w, h, px = d[k]
            row = lambda y, x, n: px[(y * w + x) * 4:][:n * 4]
            for name, (x, y, bw, bh) in (menus.SM if k == "s" else menus.Z3).items():
                if (name, 1) not in menus.LEVELS:       # there, and not the same as when it is missing
                    off, on = (b"".join(row(y + q + o, x, bw) for q in range(bh)) for o in (0, menus.H))
                    self.assertNotEqual(off, on, name)
                    self.assertTrue(any(on[::4]), name)
                    if k == "s" and bh == 8:            # a label: its orange, and dark letters on it
                        letters = on[8 * 4:bw * 4]
                        self.assertEqual(letters[:4], bytes(menus.Metroid.ON) + b"\xff", name)
                        self.assertIn(bytes(menus.Metroid.ON_INK), on, name)
        w, _, px = d["bits"]
        level = lambda i: b"".join(px[(y * w + i * 16) * 4:][:64] for y in range(16))
        self.assertEqual(len({level(i) for i in range(len(menus.LEVELS))}), len(menus.LEVELS))
        rooms = mapmaker.Rooms(z3)
        for r in (0x104, 0x0C):
            px = rooms.draw(r, mapmaker.PLACES["main"][r])
            for n in mapmaker.SIZES:
                self.assertEqual(len(px[n]), n * n * 4)
                shown = sum(1 for v in px[n][3::4] if v)
                self.assertAlmostEqual(shown / n / n, sum(not mapmaker.is_out(mapmaker.mask(r), x, y) for x in range(64)
                                                          for y in range(64)) / 4096)
            self.assertGreater(len({px[384][i:i + 4] for i in range(0, 384 * 384 * 4, 4)}), 20)


class Slots(unittest.TestCase):
    def test_the_slot_stays_for_the_next_time(self):
        a, s, r = screen()
        a.act("slot_up")
        a.act("slot_up")
        tap(a, "slot_up")
        self.assertEqual((a.emu.slot, r.g["slot"]), (3, 3))
        tap(a, "slot_down")
        self.assertEqual(r.g["slot"], 2)
        d = tempfile.mkdtemp()
        rom_path = d + "/x.sfc"
        open(rom_path, "wb").write(bytes(0x600000))
        e = emu.Emulator([sys.executable, os.path.join(os.path.dirname(HERE), "tools", "fake_retroarch.py")])
        e.start(rom_path, d, {"slot": 3})
        try:
            self.assertEqual(e.slot, 3)
            e.save_state()                          # (the first thing that is done: it goes there too)
            end = time.monotonic() + 8
            while time.monotonic() < end and not emu.state_files(d, rom_path):
                time.sleep(0.05)
            self.assertEqual(sorted(emu.state_files(d, rom_path)), [3])
        finally:
            e.stop()

    def test_quick_taps(self):
        d = tempfile.mkdtemp()
        rom_path = d + "/x.sfc"
        open(rom_path, "wb").write(bytes(0x600000))
        e = emu.Emulator([sys.executable, os.path.join(os.path.dirname(HERE), "tools", "fake_retroarch.py")])
        e.start(rom_path, d, {})
        try:
            for n in (1, 0, 5, 2, 1):               # faster than RetroArch can step
                e.set_slot(n)
            self.assertEqual(e.slot, 1)
            e.save_state()
            e.set_slot(3)                           # (the save still belongs to slot 1)
            e.save_state()
            e.load_state()
            end = time.monotonic() + 8
            while time.monotonic() < end and "LOAD_STATE_SLOT 3" not in open(d + "/retroarch.log").read():
                time.sleep(0.05)
            self.assertEqual(sorted(emu.state_files(d, rom_path)), [1, 3])
            log = open(d + "/retroarch.log").read().split("\n")
            at, saved = 0, []
            for line in log:
                at += {"STATE_SLOT_PLUS": 1, "STATE_SLOT_MINUS": -1}.get(line, 0)
                saved += [at] if line == "SAVE_STATE" else []
            self.assertEqual((saved, at), ([1, 3], 3))
            self.assertLess(log.index("SAVE_STATE"), log.index("LOAD_STATE_SLOT 3"))
            cfg = open(d + "/companion.cfg").read()
            self.assertIn('input_player1_analog_dpad_mode = "1"\n', cfg)      # (the left stick moves them too)
            for k in ("enable_hotkey", "rewind", "toggle_fast_forward", "save_state", "load_state"):
                self.assertIn('input_%s_btn = "nul"' % k, cfg)
        finally:
            e.stop(2)


class Border(unittest.TestCase):
    def test_the_picture_around_the_game(self):
        for w, h, hole in ((640, 480, (64, 16, 512, 448)), (1024, 768, (128, 48, 768, 672))):
            self.assertEqual(border.hole(w, h), hole)
            d = border.picture(w, h)
            self.assertEqual(struct.unpack_from(">II", d, 16), (w, h))
            at = d.index(b"IDAT")
            px = zlib.decompress(d[at + 4:at + 4 + struct.unpack_from(">I", d, at - 4)[0]])
            self.assertEqual(len(px), h * (w * 4 + 1))
            x, y, gw, gh = hole
            alpha = [px[v * (w * 4 + 1) + 1:][3:w * 4:4] for v in range(h)]
            for v, row in enumerate(alpha):         # clear where the game is, and nowhere else
                inside = y <= v < y + gh
                self.assertEqual(row, b"\xff" * x + (b"\0" if inside else b"\xff") * gw + b"\xff" * (w - x - gw))
        self.assertIsNone(border.hole(200, 200))

    def test_a_border_that_fails_is_left_out(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.settings["integer"] = True
        a.backend.size = lambda: a.backend.nothing_like_that
        self.assertIsNone(a.make_border())

    def test_a_restart_is_asked_for(self):
        class Up:
            stdin, returncode = None, 0

            def poll(self):
                return None
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        a.push(app.Emu(a))
        change = lambda: next(r for r in a.stack[-1].rows() if r[0] == "Pixel-perfect picture")[2]()
        for up, resume, title, word in ((False, True, "on", "next time"), (True, True, "off", "where you left off"),
                                        (True, False, "on", "Save first")):
            a.emu.proc, a.settings["resume"] = Up() if up else None, resume
            change()
            ask = a.stack[-1]
            self.assertIsInstance(ask, app.Ask)
            self.assertEqual((ask.title, ask.no), ("Pixel-perfect picture " + title, ""))
            self.assertIn(word, ask.body)
            self.assertEqual("restarted" in ask.body, up)
            a.draw()
            ask.go()
            self.assertIsInstance(a.stack[-1], app.Emu)
        a.emu.proc = None

    def test_the_emulator_is_told(self):
        fake = os.path.join(os.path.dirname(HERE), "tools", "fake_retroarch.py")
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator([sys.executable, fake]), [])
        self.assertIsNone(a.make_border())                          # not chosen
        a.settings["integer"] = True
        self.assertIsNone(a.make_border())                          # a panel of an unknown size: the black there was
        a.backend.size = lambda: (640, 480)
        made = a.make_border()
        self.assertEqual(made[1:], (640, 480))
        self.assertTrue(os.path.exists(made[0]) and os.path.exists(made[0][:-3] + "png"))
        self.assertIn(os.path.basename(made[0])[:-3] + "png", open(made[0]).read())
        self.assertEqual(a.make_border(), made)
        rom_path = os.path.join(a.store.folder, "x.sfc")
        with open(rom_path, "wb") as f:
            f.write(bytes(0x8000))
        for options, has in (({"integer": True, "border": made}, True), ({"integer": True, "border": None}, False),
                             ({"integer": False, "border": made}, False)):
            a.emu.start(rom_path, a.store.folder, options)
            cfg = open(a.store.folder + "/companion.cfg").read()
            a.emu.stop(2)
            self.assertEqual('input_overlay = "%s"' % made[0] in cfg, has)
            self.assertEqual('custom_viewport_width = "512"' in cfg, has)
            self.assertIn('video_scale_integer = "%s"' % ("true" if options["integer"] and not has else "false"), cfg)


class Null:
    """A backend with no screens: random touches and buttons"""
    def __init__(self):
        self.next, self.images = [], set()

    def poll(self, wait):
        n, self.next = self.next, []
        return n

    def wake(self):
        pass

    def present(self, top, bottom, over=(), above=()):
        for ops in (top or [], bottom or [], over, above):
            depth = 0
            for o in ops:
                depth += {"c": 1, "u": -1}.get(o[0], 0)
                assert depth in (0, 1), "clips"
                if ops is not above and (o[0] == "i" and o[1] in ("letters", "metroid") or o[1:2] == ("em.s",)):
                    assert 0 <= o[6] and o[6] + o[8] <= ui.W, o
                    assert o[1] in self.images, o
                if o[0] == "t":
                    assert -5 <= o[1] <= ui.W and o[1] + ui.width(o[3], o[4], o[5]) <= ui.W + 4, o
                    json.dumps(o)

    def image(self, name, *a, **k):
        self.images.add(name)

    def drop(self, name):
        self.images.discard(name)

    def has_image(self, name):
        return name in self.images

    def lease(self):
        return None

    def leased(self):
        pass

    unlease = leased


class NewSeed(unittest.TestCase):
    def test_a_page_opened_while_it_is_made(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        opened, jobs = [], []
        a.open_room = opened.append
        a.work = lambda fn, done=None, fail=None: jobs.append(done)
        n = app.NewGame(a)
        a.push(n)
        n.got({"version": "11.3.2", "options": json.load(open(HERE + "/options.json"))})
        n.make()
        a.push(app.Settings(a))
        jobs[-1]({"guid": GUID})
        self.assertEqual((opened, n.busy, len(a.stack)), ([GUID], "", 1))

    def test_a_race_seed_says_what_is_off_first(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        jobs = []
        a.work = lambda fn, done=None, fail=None: jobs.append(done)
        n = app.NewGame(a)
        a.push(n)
        n.got({"version": "11.3.2", "options": json.load(open(HERE + "/options.json"))})
        self.assertIn("race", n.values)
        n.values["race"], before = "true", len(jobs)
        for key, made in (("no", 0), ("yes", 1)):
            a.dirty = True
            a.tick(0)
            tap(a, "make")
            self.assertIsInstance(a.stack[-1], app.Race)
            self.assertEqual(len(jobs), before)
            self.assertIn("Map in dark rooms without a light", app.Race.OFF)
            self.assertTrue(all(ui.width(t, 16, 0) <= 300 for t in app.Race.OFF))
            a.dirty = True
            a.tick(0)
            tap(a, key)
            self.assertEqual((a.stack[-1], len(jobs) - before, bool(n.busy)), (n, made, bool(made)))


class Icons(unittest.TestCase):
    def test_every_tile_has_its_icons(self):
        w, h, px = icons.sheet()
        self.assertEqual((w, h, len(px)), (256, icons.ROWS * 48, 256 * icons.ROWS * 48 * 4))
        names = [n for t in game.TRACKER for n in ([t[2]] if isinstance(t[2], str) else t[2])] + [b for b, _ in game.BOSSES]
        self.assertEqual(set(names), set(icons.NAMES) - set(icons.smalls.DRAWN))      # (those are the map's)

        def pixels(name, on):
            x, y, _, _ = icons.source(name, on)
            return [tuple(px[((y + j) * w + x + i) * 4:][:4]) for j in range(16) for i in range(16)]
        for n in names:
            color, gray = [p for p in pixels(n, 1) if p[3]], [p for p in pixels(n, 0) if p[3]]
            self.assertEqual(len(color), len(gray))
            self.assertEqual(len(color) > 20, n not in icons.FROM_ROM, n)
            for r, g, b, _ in gray:
                self.assertTrue(max(r, g, b) < 130 and max(r, g, b) - min(r, g, b) < 25, n)
        self.assertEqual(icons.sheet(bytes(rom.SM_SIZE)), icons.sheet())       # not a real game: no crash

    def test_levels(self):
        t = {t[0]: t for t in game.TRACKER}
        self.assertEqual([game.tile_icon(t["sword"], v) for v in (0, 1, 4, 9)], ["sword1", "sword1", "sword4", "sword4"])
        self.assertEqual([game.tile_name(t["boomerang"], v) for v in (0, 2, 3)],
                         ["Boomerang: Not found", "Red Boomerang", "Both Boomerangs"])
        self.assertEqual(game.tile_name(t["missile"], 35), "Missiles: 35")
        self.assertEqual(game.tile_name(t["varia"], 1), "Varia Suit")


class Spoiler(unittest.TestCase):
    def test_hide_and_show(self):
        a = app.App(store.Store(tempfile.mkdtemp()), Null(), emu.Emulator(), [])
        room = type("Room", (), {"worlds": [], "guid": GUID, "g": {}, "name": lambda self, w: "P%d" % w})()
        r = app.RoomScreen(a, room)
        asked = []
        a.work = lambda fn, done=None, fail=None: asked.append(done)

        def press(key):
            c = ui.Canvas()
            r.draw_spoiler(c)
            shown = json.dumps(c.ops)
            next(h for h in c.hits if h["key"] == key)["fn"]()
            return "Lamp" in shown

        self.assertFalse(press("show"))
        loc = {"worldId": 0, "locationArea": "Crateria", "locationId": 0, "itemName": "Lamp", "locationName": "x",
               "itemWorldId": 0}
        asked[0]((([loc], []), {}))
        self.assertTrue(press("hide"))
        self.assertFalse(press("show"))         # hidden, and back without asking again
        self.assertTrue(press("hide"))
        self.assertEqual(len(asked), 1)


class Activity(unittest.TestCase):
    def test_what_is_on_its_way_says_so(self):
        a, r, room = screen()
        e = {"id": 5, "seq": 1, "from": 0, "to": 1, "item": 0x12, "location": 0x8008, "type": net.ITEM_FOUND,
             "time": "12/28/2026 16:08:10", "message": "", "confirmed": False}
        room.activity = lambda: [e]
        a.work = lambda *x, **k: None
        for there in (False, True):
            e["confirmed"] = there
            r.go(2)
            a.dirty = True
            a.tick(0)
            self.assertEqual("On its way" in words(a), not there)
            self.assertEqual(ui.glyph("wait", ui.BLACK) in [o[2:6] for o in a.canvas.ops if o[:2] == ("i", "glyphs")],
                             not there)


class Hints(unittest.TestCase):
    def setUp(self):
        d = json.load(open(HERE + "/spoiler.json"))
        self.locs, self.steps = d["locations"], json.loads(d["seed"]["spoiler"])
        self.states = {int(w["worldId"]): json.loads(w["worldState"]) for w in d["seed"]["worlds"]}
        self.worlds = [{"world": int(w["worldId"]), "name": w["player"], "settings": w["settings"]}
                       for w in d["seed"]["worlds"]]
        self.items = {(l["worldId"], l["locationId"]): (l["itemWorldId"], game.ITEM_KEYS.get(l["itemId"], ""), l["itemId"])
                      for l in self.locs}

    def test_they_lead_through_the_seed(self):
        """two who take all of their own they get to, and for each other only what a hint says"""
        seeds, have, got, events = {}, {w: collections.Counter() for w in self.states}, set(), []
        for w in self.states:
            seeds[w] = hints.seed_of(w, self.states[w], self.worlds[w]["settings"])
            seeds[w].keys = {i: k for (v, i), (o, k, _) in self.items.items() if v == o == w and "Key" in k}

        def take(w, i):
            owner, key, n = self.items[w, i]
            got.add((w, i))
            have[owner][key] += 1
            if owner != w:
                events.append({"type": net.ITEM_FOUND, "location": game.location_index(i), "from": w, "to": owner,
                               "item": n})
        names_ = {w["world"]: w["name"] for w in self.worlds}
        at = {"%s (%s)" % (l["locationName"], names_[l["worldId"]]): (l["worldId"], l["locationId"]) for l in self.locs}
        steps = {at[k]: n for n, sphere in reversed(list(enumerate(self.steps))) for k in sphere if k in at}
        need, count = hints.needed(self.locs, self.steps, self.states, self.worlds), []
        self.assertLess(len(need), len(steps) * 0.7)
        for _ in range(200):
            new = True
            while new:
                can = {w: logic.State(s, hints.held(have[w])).all() for w, s in seeds.items()}
                new = [(w, i) for w in can for i in can[w] if self.items[w, i][0] == w and (w, i) not in got]
                for at in new:
                    take(*at)
            mine = dict(hints.held(have[0]), **{k: have[0][k] * 5 for k in ("Missile", "Super", "PowerBomb")})
            found = hints.find(self.locs, self.steps, self.states, self.worlds, events, 0, mine, can[0],
                               {i for w, i in got if w == 0}, need)
            firm = [h for h in found if h.sure]
            if not firm:
                break
            self.assertEqual(found[0], firm[0])
            self.assertEqual({h.step for h in firm}, {min(steps[k] for k in need if k not in got)})      # none of later
            count.append(len(firm))
            self.assertTrue(all(h.step <= firm[0].step for h in found))
            self.assertFalse({(h.world, h.place) for h in firm} & got)
            for h in firm:
                self.assertIn(h.place, can[h.world])
            take(firm[0].world, firm[0].place)
        for w, s in seeds.items():                                  # with no more than that from the other
            self.assertTrue(all(logic.State(s, hints.held(have[w])).beat(b) for b in logic.BOSSES))
        self.assertLess(max(count), 9)
        self.assertLessEqual(need, got)                             # nobody is stuck: all of it is taken

    def test_what_was_worked_out_before_counts_only_for_the_same(self):
        rnd = random.Random(2)
        for w in self.states:
            own = {i: k for (v, i), (o, k, _) in self.items.items() if v == o == w}
            sent = collections.Counter(k for (v, _), (o, k, _) in self.items.items() if o == w != v)
            new = lambda: hints._World(hints.seed_of(w, self.states[w], self.worlds[w]["settings"]), own, sent)
            one = new()
            for _ in range(12):
                took = set(rnd.sample(sorted(own), len(own) * rnd.randrange(3, 10) // 10))
                can = new().reach(took.__contains__)[0]
                self.assertEqual(one.reach(took.__contains__)[0], can)
                some = set(rnd.sample(sorted(one.can), 9))              # and no more is looked at than it takes
                self.assertEqual(some - one.reach(took.__contains__, some)[0], some - can)

    def test_steps_they_are_past(self):
        """nobody is told what others find for themselves: who sent things from a later step is through the earlier"""
        when = hints.steps_of(self.locs, self.steps, self.worlds)
        need, gone, back = hints.needed(self.locs, self.steps, self.states, self.worlds), 0, 0
        for me in (0, 1):
            for upto in range(1, len(self.steps), 2):       # all of the steps before is taken
                past = [(k, v) for k, v in self.items.items() if when[k] is not None and when[k] < upto]
                events = [{"type": net.ITEM_FOUND, "location": game.location_index(i), "from": w, "to": o, "item": n}
                          for (w, i), (o, _, n) in past if w != o]
                old, new = (hints.find(self.locs, self.steps, self.states, self.worlds, events, me, need=need,
                                       done={i for (w, i), _ in past if w == me}, suppose=s) for s in (False, True))
                sure = lambda hs: {h for h in hs if h.sure}
                self.assertEqual(sure(old), sure(new))
                first = [h for h in old if h.step == 0 and not h.sure]
                if not sure(old):                           # they may have missed something after all
                    self.assertLessEqual(set(old), set(new))
                    back += len(first)
                elif upto > 5:
                    self.assertFalse([h for h in new if h.step == 0])
                    gone += len(first)
        self.assertGreater(gone, 9)
        self.assertGreater(back, 9)

    def test_the_page(self):
        a, r, room = screen()
        room.worlds, room.world, room.others, room.events = self.worlds, 0, {}, {}
        room.name = lambda w: self.worlds[w]["name"]
        r.go(3)
        r.spoiler, r.steps, r.state = self.locs, self.steps, self.states
        a.work = lambda fn, done=None, fail=None: done(fn())
        look = lambda: (setattr(a, "dirty", True), a.tick(0), {h["key"]: h for h in a.canvas.hits})[2]
        room.counted = None
        look()["hint"]["fn"]()
        self.assertIsInstance(r.hint, str)                          # nothing to go by yet
        room.rules = hints.seed_of(0, self.states[0], self.worlds[0]["settings"])
        items = {"have": {}, "done": set()}
        room.counted, room.reach = (items, []), logic.reach(room.rules, items)
        seen = []
        while not seen or r.hint_of[0] != 1 or len(seen) == 1:
            look()["hint"]["fn"]()
            seen.append(r.hint)
        n = r.hint_of[1]
        self.assertEqual((len(set(seen)), len(seen), seen[0]), (n, n + 1, seen[-1]))        # all of them, then again
        self.assertIn("Get a hint", words(a))
        self.assertTrue(all(h.step == 0 for h in seen))
        for h in {h for h in seen if h.sure}:                       # all of that step is taken: on to the next
            l = next(l for l in self.locs if (l["worldId"], l["locationId"]) == (h.world, h.place))
            room.events[len(room.events)] = {"id": len(room.events), "type": net.ITEM_FOUND, "from": h.world, "to": h.owner,
                                             "location": game.location_index(h.place), "item": l["itemId"]}
        have = {"morph": 1, "mushroom": 1, "super": 5, "pb": 5, "missile": 5, "gloves": 1}
        items = {"have": have, "done": {k[1] for k in hints.needed(self.locs, self.steps, self.states, self.worlds) if k[0] == 0
                                        and hints.steps_of(self.locs, self.steps, self.worlds)[k] == 0}}
        room.counted, room.reach = (items, []), logic.reach(room.rules, items)
        look()["hint"]["fn"]()
        self.assertGreater(r.hint.step, 0)
        self.assertIn("Get a hint", words(a))
        polled, room.poll_others = [], lambda: polled.append(1)
        room.worlds = self.worlds + [dict(self.worlds[1], world=2, name="Third")]
        look()["hint"]["fn"]()
        self.assertEqual(polled, [1])                               # what the others found for each other counts too
        room.worlds, r.hint = self.worlds, seen[0]
        self.assertFalse(r.spoiler_open)
        text = r.hint_words(seen[0])
        self.assertTrue(text.startswith("Hmm, TESTB should probably check out Eastern Palace"), text)
        self.assertNotIn("Glove", text)                             # not what it is
        look()["hinted"]["fn"]()
        self.assertEqual((r.page, r.map.chosen, r.map.zoom), (0, (seen[0].place,), True))

    def test_a_treasure_of_the_log_shows_on_the_map(self):
        a, r, room = screen()
        room.worlds, room.world = self.worlds, 0
        room.name = lambda w: self.worlds[w]["name"]
        r.spoiler, r.steps, r.state, r.spheres = self.locs, self.steps, self.states, []
        look = lambda: (setattr(a, "dirty", True), a.tick(0), {h["key"]: h for h in a.canvas.hits})[2]
        a.set("map_show", 2)                                        # marks off: this one shows all the same
        room.where, m = None, r.map
        for l in self.locs:
            r.go(3)
            r.show_place(l["worldId"], l["locationId"])
            self.assertEqual(r.page, 0, l["locationName"])
            self.assertIn(l["locationId"], m.chosen)
            self.assertTrue(m.zoom)
        for w, i, name in ((1, 53, "Hi-Jump Boots"), (0, 53, "Hi-Jump Boots"), (1, 362, None), (1, 256, None)):
            r.show_place(w, i)
            self.assertIn(self.worlds[w]["name"] + "'s world", a.note_text)
            hits = look()
            marks = [h for h in hits if h.startswith("m:")]
            self.assertEqual(len(marks), 1, (i, marks))
            if name:
                self.assertEqual(marks, ["m:" + name])
            room.player = logic.now(logic.Seed(), {"have": {}, "done": set()})
            self.assertEqual("route" in look(), w == 0 and i == 53)     # no way to someone else's
        r.go(3)
        r.spoiler_open = True
        look()["s:0"]["fn"]()                                       # by a tap on its line
        self.assertEqual(r.page, 0)


class Slopes(unittest.TestCase):
    """the two rooms that the game's map draws as slopes: the line goes down their middle"""
    def test_the_course(self):
        on = lambda cells: sum(route.course(0, cells), [])
        down = [(17, 5), (16, 5), (15, 5), (15, 6), (14, 6), (13, 6), (13, 7), (12, 7), (11, 7)]
        there, back = on(down), on(down[::-1])
        self.assertEqual(there, back[::-1])
        self.assertEqual((there[:2], there[-3:]), ([(17, 5), (16.5, 5, 1)], [(12.5, 7, 1), (12, 7), (11, 7)]))
        for q in there[1:-2]:                                           # two along for each one down
            self.assertEqual((16.5 - q[0]) / 2, q[1] - 5)
        self.assertEqual(on([(11, 7), (12, 7)]), [(11, 7), (12, 7)])    # elsewhere the squares as they are
        self.assertEqual(sum(route.course(1, down), []), down)                   # and on another area's map
        self.assertEqual(on(down[3:5]), [(15, 5.75, 1), (14, 6.25, 1)]) # from the middle of it

    def test_the_pieces(self):
        at = lambda x, y: (x * 24, y * 24)
        line = mapview._runs(sum(mapview._points(0, [(17, 5), (16, 5), (15, 5), (15, 6), (14, 6), (13, 6), (13, 7), (12, 7)], at), []))
        self.assertEqual((line[0], line[-1]), (((408, 120), (396, 120)), ((300, 168), (288, 168))))
        for (x0, y0), (x1, y1) in line[1:-1]:
            self.assertEqual((x0 - x1) / 2, y1 - y0)
        for (_, b), (c, _) in zip(line, line[1:]):
            self.assertEqual(b, c)                                      # without a gap
        self.assertEqual(mapview._runs([(0, 0), (24, 24)]), [((0, 0), (24, 0)), ((24, 0), (24, 24))])
        c = ui.Canvas()
        mapview._stroke(c, (10, 40), (50, 20), 2, "#FFFFFF")
        drawn = [op[1:5] for op in c.ops]
        for x in range(10, 50):                                         # every column of it, about its middle
            self.assertTrue(any(a <= x < a + w and b <= 40 - (x - 10) / 2 <= b + h for a, b, w, h in drawn), x)
        self.assertEqual((min(q[0] for q in drawn), max(q[0] + q[2] for q in drawn)), (8, 52))

    @unittest.skipUnless(os.environ.get("SMZ3_ROMS"), "needs the two games")
    def test_it_stays_inside_the_walls(self):
        """on the game's own map: no wall within two of its pixels above and below the middle"""
        sm = rom.read_game(*rom.find_games([os.environ["SMZ3_ROMS"]])["sm"])[1]
        for key, ends in route.SLOPES.items():
            r = route.ROOMS[key]
            w, _, px = mapmaker.area(sm, r["a"])
            (x0, y0), (x1, y1) = ends
            for k in range(33):
                x, y = (int((o + a + (b - a) * k / 32 + .5) * 8) for o, a, b in ((r["x"], x0, x1), (r["y"], y0, y1)))
                for up in range(-2, 3):
                    self.assertEqual(px[((y + up) * w + x) * 4:][:4], bytes((58, 38, 84, 255)), (hex(key), k, up))


class Hairpins(unittest.TestCase):
    """a way that has to go back over squares it came by"""
    def runs(self, cells):
        return mapview._runs(sum(mapview._points(1, cells, lambda x, y: (x * 100, y * 100)), []))

    def test_out_and_back_lie_side_by_side(self):
        for flip in (lambda x, y: (x, y), lambda x, y: (x, -y), lambda x, y: (y, x), lambda x, y: (-y, -x)):
            for cells in ([(0, 0), (1, 0), (2, 0), (1, 0), (1, 1)], [(1, -1), (1, 0), (2, 0), (3, 0), (2, 0), (1, 0), (1, 1)],
                          [(0, 0), (1, 0), (0, 0), (0, 1), (1, 1)], [(1, -1), (1, 0), (2, 0), (1, 0), (0, 0)]):
                cells = [flip(*q) for q in cells]
                got = self.runs(cells)
                for k, (a, b) in enumerate(got):
                    for c, d in got[k + 2:]:                # no two pieces touch but one after the other
                        self.assertFalse(max(min(a[0], b[0]), min(c[0], d[0])) <= min(max(a[0], b[0]), max(c[0], d[0])) and
                                         max(min(a[1], b[1]), min(c[1], d[1])) <= min(max(a[1], b[1]), max(c[1], d[1])),
                                         (cells, got))
                for (_, b), (c, _) in zip(got, got[1:]):
                    self.assertEqual(b, c)
        self.assertEqual(route.hairpins([(0, 0), (1, 0), (1, 1), (0, 1)]), {})          # nothing gone twice in a row
        self.assertEqual(route.hairpins([(0, 0)]), {})

    def test_big_pink(self):
        """under its upper floor one goes right to the gap and back; above it, the line runs on to the door just once"""
        room, first = 0x9D19, set()
        for part in range(len(route.LINES[room]["at"])):
            way = route.line(room, part, "0")
            if way and way[0][1] in (1, 2, 3):
                self.assertEqual(way[-2:], [(2, 0), (3, 0)])
                self.assertEqual(way.count((3, 0)), 1, way)
                first.add(way[0])
        self.assertTrue({(2, 1), (2, 2), (3, 2)} <= first)


class Statue(unittest.TestCase):
    """the Bowling Alley's statue is the player's mark while it carries Samus"""
    def ask(self, step, kind=0xF0FF, room=0xC98E, state=8):
        ram = bytearray(0x20000)
        for at, v in ((0x998, state), (0x79B, room), (0xF78, kind), (0xF92, step), (0xAF6, 0x4AC), (0xAFA, 0x16A)):
            struct.pack_into("<H", ram, at, v)
        ram[0x79F] = 3
        e = types.SimpleNamespace(sram_parts=lambda at, n: [(0x1000000 + at, n)], read_all=lambda parts: {
            (at, n): b"\xff\xff" if at >= 0x1000000 else bytes(ram[at - 0x7E0000:at - 0x7E0000 + n]) for at, n in parts})
        return where.ask(e, game.GAME_FLAG)

    def test_when_it_has_her(self):
        """by its script, as it was seen in the running game: from her first moment in its hands to the last without control"""
        for step, ride in ((0xE45F, None), (0xE461, 1), (0xE46B, 1), (0xE4C1, 2), (0xE527, 2), (0xE559, 2), (0xE55B, 1),
                           (0xE57B, 1), (0xE57D, None)):
            self.assertEqual(self.ask(step).get("ride"), ride, hex(step))
        self.assertNotIn("ride", self.ask(0xE4C1, kind=0xE8FF))
        self.assertEqual(self.ask(0xE4C1, state=0x13), where.OVER)
        self.assertNotIn("ride", self.ask(0xE4C1, room=0xB1E5))         # (its brother in Lower Norfair only drains the acid)

    def test_the_mark_on_the_map(self):
        a, s, r = screen()
        a.players = True
        at = route.ROOMS[0xC98E]
        here = {"g": "s", "a": 3, "id": 0xC98E, "x": at["x"] + 2, "y": at["y"] + 1}

        def marks(zoom, **more):
            r.where = dict(here, **more)
            s.map.view = "s"
            s.map.set_zoom(zoom)
            a.dirty = True
            a.tick(0)
            return [o for o in a.canvas.over() if o[0] == "i" and o[1].startswith("me.")]
        with unittest.mock.patch.object(a.backend, "has_image", lambda name: True, create=True):
            for zoom, end in ((True, ""), (False, "-")):
                self.assertEqual([o[1] for o in marks(zoom)], ["me.s" + end])
                still, = marks(zoom, ride=1)
                self.assertEqual((still[1], still[3]), ("me.c" + end, 0))
                walks, = marks(zoom, ride=2)
                (w, h), _ = players.STATUE[not zoom]
                self.assertEqual((walks[1], walks[4:6], walks[8:10]), ("me.c" + end, (w, h), (w, h)))
                self.assertIn(walks[3] // h, range(1, 9))
                self.assertEqual([o[1] for o in marks(zoom)], ["me.s" + end])       # she is free again
        with unittest.mock.patch.object(a.backend, "has_image", lambda name: False, create=True):
            self.assertEqual([o[1] for o in marks(True, ride=2)], ["me.s"])         # no picture of it: as ever

    def test_its_steps(self):
        rows = [players.stride(n / 60 + .001) for n in range(66)]
        self.assertEqual([rows.count(n) for n in range(1, 9)], [8, 11, 8, 6, 8, 11, 8, 6])
        self.assertEqual(rows, sorted(rows))


class Eggs(unittest.TestCase):
    """what the panel does with the game: the boss over the map, the sleeper's place, the shaking, the prizes; and what a tap
    does in the game (hands.py)"""
    def game(self, zelda=True, rom=None):
        ram, wrote = bytearray(0x20000), []
        e = types.SimpleNamespace(quiet_until=0, find_memory=lambda: True, data=ram, running=True, paused=False, rom=rom,
                                  wrote=wrote)
        save = bytearray(0x8000)
        e.read = lambda at, n: bytes(save[at - 0x1000000:][:n] if at >= 0x1000000 else ram[at - 0x7E0000:at - 0x7E0000 + n])
        e.sram_parts = lambda off, n: iter([(0x1000000 + off, n)])
        e.read_sram = lambda off, n: bytes(save[off:off + n])
        e.read_all = lambda parts: {p: e.read(*p) for p in parts}
        e.memory = lambda: game.Memory(e.read, lambda at, n: (b"\0\0" if zelda else b"\xff\xff")[:n])

        def write_all(parts):
            wrote.append(parts)
            for at, d in parts:
                if at >= 0x1000000:
                    save[at - 0x1000000:at - 0x1000000 + len(d)] = d
                else:
                    ram[at - 0x7E0000:at - 0x7E0000 + len(d)] = d
        e.write_all = write_all
        waits, hands.WAITS = hands.WAITS, .1
        self.addCleanup(setattr, hands, "WAITS", waits)
        return e

    def link(self):
        e = self.game()
        e.data[0x10] = 9
        own = {0x40: 2, 0x41: 1, 0x42: 1, 0x43: 9, 0x44: 1, 0x4C: 3, 0x4F: 1, 0x50: 1, 0x51: 1, 0x52: 1, 0x53: 2, 0x5C: 3,
               0x5E: 4, 0x77: 30}
        own.update({k: 1 for k in (0x45, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x4B, 0x4D, 0x4E)})
        for k, v in own.items():
            e.data[0xF300 + k] = v
        e.data[0xF38C], e.data[0xF38E] = 0xF5, 0xC0
        return e

    def test_an_item_in_links_hand(self):
        e = self.link()
        for key, (place, button) in hands.SLOTS.items():
            self.assertEqual(hands.equip(e, key), "In your hand", key)
            self.assertEqual((e.data[0x202], e.data[0x303], e.data[0x16]), (place, button, 1), key)
            self.assertNotEqual(e.data[0xC74A:0xC74E], bytes(4))
        self.assertTrue(all(len(w) for w in e.wrote) and len(e.wrote) == len(hands.SLOTS))       # (each at one go)

    def test_a_tap_takes_the_other_of_two(self):
        e = self.link()
        got = []
        for key, at in (("boomerang", 0x41), ("boomerang", 0x41), ("bow", 0x40), ("bow", 0x40), ("powder", 0x44),
                        ("mushroom", 0x44), ("shovel", 0x4C), ("flute", 0x4C), ("bottle", 0x4F), ("bottle", 0x4F)):
            hands.equip(e, key)
            got.append(e.data[0xF300 + at])
        self.assertEqual(got, [1, 2, 2, 4, 2, 1, 1, 3, 1, 3])
        e.data[0xF377] = 0                                      # no arrows left
        hands.equip(e, "bow")
        self.assertEqual(struct.unpack_from("<H", e.data, 0xC74C)[0], hands.NONE_LEFT[1])

    def test_nothing_is_written_when_it_cannot_be(self):
        for at, v in ((0x10, 0x0E), (0x11, 5), (0x3A, 0x40), (0x5D, 2), (0x301, 1), (0x2E4, 1)):
            e = self.link()
            e.data[at] = v
            self.assertRaises(ValueError, hands.equip, e, "lamp")
            if at != 0x3A:                                      # (the button may be down as the flute is played)
                self.assertRaises(ValueError, hands.fly, e, 1)
            self.assertEqual(e.wrote, [], hex(at))
        e = self.link()
        e.data[0xF34A] = 0
        self.assertRaises(ValueError, hands.equip, e, "lamp")       # not theirs
        self.assertRaises(ValueError, hands.equip, e, "varia")      # not theirs either
        for at, v in ((0x1B, 1), (0x8A, 0x40), (0x8A, 0x80), (0x10, 7), (0x10, 0x0B)):      # where no bird comes
            e = self.link()
            e.data[at] = v
            with self.assertRaises(ValueError) as why:
                hands.fly(e, 1)
            self.assertEqual((str(why.exception), e.wrote), (hands.AWAY, []))
        e = self.link()
        e.data[0xF34C], e.data[0xF38C] = 2, 2                   # the bird still sleeps
        self.assertRaises(ValueError, hands.fly, e, 1)
        self.assertEqual(e.wrote, [])
        e = self.link()
        e.paused = True
        self.assertRaises(ValueError, hands.equip, e, "lamp")

    def test_the_bird_takes_them_there(self):
        e = self.link()
        real, steps = e.read_all, []

        def goes(parts):                                        # the game, once the bird has him
            if e.data[0xC4E] == hands.BIRD and len(parts) == 3:
                steps.append(1)
                if len(steps) > 2:
                    e.data[0x10:0x12] = b"\x0e\x0a"
                    e.data[0x200] = max(e.data[0x200], min(5, len(steps) - 3)) + (e.data[0x200] >= 6)
            return real(parts)
        e.read_all = goes
        hands.fly(e, 6)
        self.assertEqual((e.data[0x1AF0], len(e.wrote)), (6, 2))

    def kept(self, e, off, data=None):
        at = next(e.sram_parts(off, 1))[0]
        if data is None:
            return e.read(at, 8)
        e.write_all([(at, data)])
        e.wrote.clear()

    def test_the_other_games_things(self):
        e = self.link()                                         # Samus's, from Zelda
        self.kept(e, hands.SM_KEPT, struct.pack("<4H", 0xF32F, 0xF32F, 0x100B, 0x100F))
        look = lambda: struct.unpack("<4H", self.kept(e, hands.SM_KEPT))
        for key, (kind, bit) in hands.GEAR.items():
            if key not in ("spazer", "plasma"):
                was = look()
                self.assertEqual(hands.equip(e, key), "Turned off")
                self.assertEqual(look()[kind * 2], was[kind * 2] & ~bit)
                self.assertEqual(hands.equip(e, key), "Turned on")
                self.assertEqual(look(), was)
        hands.equip(e, "spazer")
        self.assertEqual(look(), (0xF32F, 0xF32F, 0x1007, 0x100F))
        e = self.samus()                                        # and Link's, from Super Metroid
        z = bytearray(0x50)
        z[1], z[0x0A], z[0x4C] = 1, 1, 0xC0
        self.kept(e, hands.Z3_KEPT, bytes(z))
        self.assertEqual((hands.equip(e, "lamp"), e.wrote), (hands.LATER, []))
        self.assertEqual(hands.equip(e, "boomerang", "lamp"), hands.LATER)
        self.assertEqual(self.kept(e, hands.Z3_KEPT)[1], 1)     # the first tap chooses it, the next takes the other
        hands.equip(e, "boomerang", "boomerang")
        self.assertEqual(self.kept(e, hands.Z3_KEPT)[1], 2)
        self.assertRaises(ValueError, hands.equip, e, "hammer")
        struct.pack_into("<H", e.data, 0x998, 0x0B)             # in a door
        self.assertRaises(ValueError, hands.equip, e, "lamp")

    def test_link_gets_it_once_he_is_back(self):
        a, s, r = screen()
        e = self.link()
        e.loads = 0
        r.hand = "boomerang", 0
        r._hand(e, {"game": "sm"})
        self.assertEqual((r.hand, e.wrote), (("boomerang", 0), []))
        e.data[0x5D], e.data[0x202] = 2, 2                      # he falls just now
        r._hand(e, {"game": "z3"})
        self.assertEqual((r.hand, e.wrote), (("boomerang", 0), []))
        e.data[0x5D] = 0
        r._hand(e, {"game": "z3"})
        self.assertEqual((r.hand, e.data[0x202], e.data[0xF341]), (None, 2, 1))    # that one, not the other
        r.hand = "lamp", 3                                      # another state was loaded since
        r._hand(e, {"game": "z3"})
        self.assertEqual((r.hand, e.data[0x202]), (None, 2))

    def samus(self):
        rom = tempfile.NamedTemporaryFile(delete=False)
        self.addCleanup(os.remove, rom.name)
        rom.truncate(0x600000)
        rom.close()
        e = self.game(False, rom.name)
        struct.pack_into("<H", e.data, 0x998, 8)
        struct.pack_into("<4H", e.data, 0x9A2, 0xF32F, 0xF32F, 0x100B, 0x100F)
        return e

    def test_what_samus_wears(self):
        e = self.samus()
        look = lambda: struct.unpack_from("<4H", e.data, 0x9A2)
        for key, (kind, bit) in hands.GEAR.items():
            if key not in ("spazer", "plasma"):
                was = look()
                self.assertEqual(hands.equip(e, key), "Turned off")
                self.assertEqual(look()[kind * 2], was[kind * 2] & ~bit)
                self.assertEqual(hands.equip(e, key), "Turned on")
                self.assertEqual(look(), was)
        self.assertEqual(hands.equip(e, "spazer"), "Turned on")
        self.assertEqual(look()[2], 0x1007)                     # never with the other
        struct.pack_into("<H", e.data, 0x330, 7)
        e.data[0xD0:0xD7] = b"abcdefg"                          # what the game waits to draw stays first
        hands.equip(e, "ice")
        self.assertEqual((e.data[0xD0:0xD7], e.data[0x330]), (b"abcdefg", 14))
        self.assertEqual(look()[1::2], (0xF32F, 0x100F))        # what is theirs stays theirs

    def test_samus_is_busy(self):
        for at, v in ((0x998, 0x0F), (0x795, 1), (0xA1F, 3), (0xA78, 1), (0xCD0, 9), (0xE18, 1)):
            e = self.samus()
            e.data[at] = v
            self.assertRaises(ValueError, hands.equip, e, "ice")
            self.assertEqual(e.wrote, [])
        e = self.samus()
        struct.pack_into("<H", e.data, 0x9A4, 0)
        self.assertRaises(ValueError, hands.equip, e, "varia")

    def tapped(self, key, side, view, **g):
        a, s, r = screen()
        r.g.update(g)
        r.items = {"game": "z3", "done": set(), "have": {"lamp": 1, "ice": 1, "wave": 1, "off": ["wave"]}}
        r._side = side
        s.page, s.view = s.PAGES.index("Items"), view
        a.dirty = True
        a.tick(0)
        asked = []
        equip, hands.equip = hands.equip, lambda e, k, held=None: (asked.append(k), "Turned off" if k in hands.GEAR else "In your hand" if side == "z" else hands.LATER)[1]
        self.addCleanup(setattr, hands, "equip", equip)
        s.use(key, "Lamp" if key == "lamp" else "Ice Beam")
        until(a, lambda: not s.using)
        return asked, s, r

    def test_a_tap_on_the_items(self):
        asked, s, r = self.tapped("lamp", "z", 0)
        self.assertEqual((asked, s.told), (["lamp"], "Lamp: In your hand"))
        asked, s, r = self.tapped("ice", "s", 1)
        self.assertEqual((asked, s.told, r.items["have"]["off"]), (["ice"], "Ice Beam: Turned off", ["ice", "wave"]))
        asked, s, r = self.tapped("ice", "z", 1)                # as well while the other game is on
        self.assertEqual((asked, s.told, r.hand), (["ice"], "Ice Beam: Turned off", None))
        asked, s, r = self.tapped("lamp", "s", 0)
        self.assertEqual((asked, s.told, r.hand), (["lamp"], "Lamp: " + hands.LATER, ("lamp", s.app.emu.loads)))
        asked, s, r = self.tapped("hammer", "z", 0)             # not theirs
        self.assertEqual(asked, [])
        self.assertNotIn(":", s.told)
        type(r).race, was = property(lambda self: True), type(r).__dict__["race"]
        try:
            self.assertEqual(self.tapped("lamp", "z", 0)[0], [])
        finally:
            type(r).race = was

    def test_each_game_counts_its_own(self):
        a, s, r = screen()
        z, m = [i for i in game.LOCATIONS if i >= 256], [i for i in game.LOCATIONS if i < 256]
        r.items = {"game": "z3", "done": set(z[:5] + m[:3]), "have": {}}
        s.page = s.PAGES.index("Items")
        for view, want in ((0, "5 of %d" % len(z)), (1, "3 of %d" % len(m))):
            s.view, a.dirty = view, True
            a.tick(0)
            self.assertIn(want, words(a))

    def test_an_open_chest_is_drawn_open(self):
        a, s, r = screen()
        a.backend.has_image = lambda k: True
        i, (room, x, y, big, row) = next((int(i), v) for i, v in mapmaker.PLACES["open"]["at"].items())
        place, floor = next((n, k) for n, p in mapmaker.PLACES["places"].items() for k, f in enumerate(p)
                            if any(q[2] == room for q in f["r"]) and any(i in t[3] for t in f["i"]))
        s.map.view, s.map.inside, s.map.floor, s.map.follow = "z", place, floor, False
        a.atlas.opened, a.atlas.room = True, lambda r, size, cave: "room"

        def drawn(done):
            r.items = {"game": "z3", "done": done, "have": {}}
            a.dirty = True
            a.tick(0)
            return sum("map.open." in str(o) for o in a.canvas.ops)
        self.assertEqual(drawn(set()), 0)
        self.assertGreater(drawn({i}), 0)

    def someone(self, *who):
        """the game's memory with these about: (kind, x, y, what shows of them: (dx, dy, tile))"""
        got = {p: bytearray(p[1]) for p in folk.PARTS}
        shown = got[folk.SHOWN[0]]
        shown[1::4] = b"\xf0" * 128
        n = 40
        for i, (kind, x, y, those) in enumerate(who):
            got[folk.KIND][i], got[folk.STATE][i] = kind, 9
            p = got[folk.PLACES]
            p[i], p[0x20 + i], p[0x10 + i], p[0x30 + i] = y & 255, y >> 8, x & 255, x >> 8
            for dx, dy, tile in those:
                shown[n * 4:n * 4 + 4] = bytes((x + dx & 255, y + dy & 255, tile & 255, tile >> 8 | 2))
                got[folk.SHOWN[1]][n >> 2] |= 2 << (n & 3) * 2
                n += 1
        struct.pack_into("<H", got[folk.LINK], 0, 0)
        return {p: bytes(v) for p, v in got.items()}

    def test_who_is_in_the_room(self):
        got = self.someone((0xE3, 100, 90, [(0, 0, 0xEA)]), (0x41, 140, 90, [(0, 0, 0x120)]), (0xBB, 60, 60, [(0, -8, 0x100), (0, 0, 0x102)]))
        who = folk.split(got)
        self.assertEqual({i: (v[0], v[1], v[2], len(v[3])) for i, v in who.items()}, {0: (0xE3, 100, 90, 1), 2: (0xBB, 60, 60, 2)})
        have = {}
        f = folk.Folk("none", lambda name, pic: have.update({name: pic}))
        f.tiles.tile = lambda t, sheets: [[1] * 8 for _ in range(8)]
        f.seen(who, bytes(4), bytes(256), 5, 1.0)
        self.assertEqual((sorted(f.rows), len(have)), ([0, 2], 2))
        (name, x, y, w, h), = f.rows[2][1]
        self.assertEqual((x, y, w, h, len(have[name][2])), (-1, -9, 18, 26, 18 * 26 * 4))
        f.seen(who, bytes(4), bytes(256), 5, 1.1)
        self.assertEqual(len(have), 2)                          # (kept)
        gone = {2: who[2][:3] + ((), False)}
        f.seen(gone, bytes(4), bytes(256), 5, 1.2)              # off the screen: as last seen
        self.assertEqual(f.rows[2][1][0][0], name)
        f.seen({2: who[2][:3] + ((), True)}, bytes(4), bytes(256), 5, 1.3)
        self.assertEqual(f.rows, {})                            # on it and nothing shows: not there

    def test_a_fairy_flies_in_one_picture(self):
        have = {}
        f = folk.Folk("none", lambda name, pic: have.update({name: pic}))
        f.tiles.tile = lambda t, sheets: [[1] * 8 for _ in range(8)]
        for up in range(30):                                    # her shadow stays on the ground
            who = {0: (0xE3, 100, 90, ((0, -up, 0xEA, 1, 0, 1), (0, 4, 0x6C, 1, 0, 1)), True)}
            f.seen(who, bytes(4), bytes(256), 5, 1 + up / 10)
            low, her = f.rows[0][1]
            self.assertEqual((low[1:3], her[1:3]), ((-1, 3), (-1, -up - 1)))
        self.assertEqual(len(have), 2)

    def test_the_great_fairys_stars_are_few_pictures(self):
        have, dice = {}, random.Random(3)
        f = folk.Folk("none", lambda name, pic: have.update({name: pic}))
        f.tiles.tile = lambda t, sheets: [[1] * 8 for _ in range(8)]
        for n in range(200):                                    # they are never twice in the same places
            stars = tuple((dice.randrange(-12, 19), dice.randrange(-36, 0), dice.choice(folk.SPARKS), 2, 0, 0) for _ in range(15))
            body = tuple((x, y, t + n % 3 * 2, 5, turned, 1) for x, y, t, turned in ((-4, -32, 0x18A, 0), (4, -32, 0x18A, 1)))
            f.seen({0: (folk.QUEEN, 100, 90, stars + body + ((0, 10, 0x6C, 4, 0, 1),), True)}, bytes(4), bytes(256), 5, 1 + n / 15)
            pics = f.rows[0][1]
            self.assertEqual(len(pics), 17)
            self.assertEqual({p[1:3] for p in pics[2:]}, {(x - 1, y - 1) for x, y, *_ in stars})
        self.assertEqual(len(have), 3 + 1 + len(folk.SPARKS))

    def test_fairies_that_pass_each_other_are_no_new_pictures(self):
        have, dice = {}, random.Random(5)
        f = folk.Folk("none", lambda name, pic: have.update({name: pic}))
        f.tiles.tile = lambda t, sheets: [[1] * 8 for _ in range(8)]
        for n in range(200):
            f.seen(folk.split(self.someone(*((folk.FAIRY, dice.randrange(90, 120), dice.randrange(90, 120),
                                              [(0, 0, dice.choice((0xEA, 0xEC))), (0, 9, 0x6C)]) for _ in range(4)))),
                   bytes(4), bytes(256), 5, 1 + n / 15)
            self.assertEqual(sum(len(q[1]) for q in f.rows.values()), 8)        # (all of them show)
        self.assertEqual(len([p for p in f.kept if len(p[0]) == 1 and p[0][0][2] in (0xEA, 0xEC)]), 2)
        self.assertFalse([p for p in f.kept if {0xEA, 0xEC} & {s[2] for s in p[0]} and len(p[0]) > 1])

    def test_who_is_there_is_read_at_the_same_go(self):
        e, asked = self.game(), []
        e.data[0x10], e.loads, e.held = 7, 0, set()
        read = e.read_all
        e.read_all = lambda parts: asked.append(len(parts)) or read(parts)
        a, s, r = screen()
        f = r.people = folk.Folk("none", lambda *q: None)
        r.watched = r.meets = True
        self.assertEqual(r.besides(), folk.PARTS)
        r.gates = next(iter(where.CRACKED)), 0, False
        self.assertEqual(len(r.besides()), len(folk.PARTS) + 1)
        where.ask(e, game.GAME_FLAG, lambda *now: r._cross(e, *now), r.besides())
        self.assertIsNotNone(r.glance)
        f.look(e, 0, r.glance)
        self.assertEqual(len(asked), 1)
        r.watched, r.gates = False, None
        self.assertEqual(r.besides(), ())

    def test_people_stay_where_they_are_as_the_map_slides(self):
        a, s, r = screen()
        a.game_up = a.players = True
        a.backend.image("me.z", 1, 1, b"")
        a.backend.image("folk.1", 1, 1, b"")
        s.map._shown = lambda: False                            # (at once)
        a.atlas.room = lambda r, size, cave: "room"
        a.backend.has_image = lambda k: True
        r.items = {"game": "z3", "done": set(), "have": {}}
        for zoom in (False, True):
            for x in (20., 24., 28.):
                r.where = {"g": "z", "room": 0x3C, "x": x, "y": 40.}
                m = s.map
                m.look()
                m.near = zoom
                m.trail.clear()
                a.dirty = True
                a.tick(0)
                r.people = types.SimpleNamespace(room=0x3C, rows={0: (0xE3, (("folk.1", 0, 0, 16, 16),), (round(x * 8) - 8, 312),
                                                                      (round(x * 8) - 8, 312), time.monotonic() - 1)})
                a.dirty = True
                a.tick(0)
                for slid in ((0, 0), (-60, 35)):                # (as slide() has it, a moment after the page was drawn)
                    m.drawn = m.drawn and (m.drawn[0], m.drawn[1] - slid[0] / 40, m.drawn[2] - slid[1] / 40)
                    mid = lambda name: next((o[6] + o[8] / 2, o[7] + o[9] / 2) for o in a.canvas.over() if o[0] == "i" and o[1] == name)
                    here, them = mid("me.z"), mid("folk.1")
                    self.assertLess(math.dist(here, them), 4, (zoom, x, slid, here, them))

    def test_a_new_picture_of_them_leaves_the_page(self):
        a, s, r = screen()
        a.tick(0)
        a.dirty, done = False, []
        a.quietly(lambda: done.append(1))
        drawn = a.draw
        a.draw = lambda: done.append("page") or drawn()
        a.tick(0)
        self.assertEqual(done, [1])

    def test_a_fairy_heals(self):
        a, s, r = screen()
        r.people = types.SimpleNamespace(fairies=lambda e: (1, 1, bytes(4)), rows={})
        for was, now, want in ((((0, 2, False, False), (48, 1, False, False), "small")),
                               ((0, 0, True, False), (152, 0, True, False), "great"),
                               ((0, 1, False, False), (48, 1, False, False), None),      # a potion
                               ((56, 1, False, False), (48, 0, False, False), None)):
            r.healed = None
            r._cross(a.emu, "h", None, was)
            r._cross(a.emu, "h", None, now)
            self.assertEqual(r.healed and r.healed[0], want)
        r.healed = "great", time.monotonic()
        a.tick(0)
        until = time.monotonic() + 3
        while not a.magic and time.monotonic() < until:
            a.tick(.01)
        self.assertTrue(a.magic and a.magic[0].great)
        for great in (False, True):
            m, c = folk.Magic(10, great, 1), ui.Canvas()
            self.assertTrue(all(m.draw(c, 10 + k / 10) for k in range(int(folk.LASTS[great] * 10))))
            self.assertTrue(c.ops)
            self.assertFalse(m.draw(c, 10.01 + folk.LASTS[great]))

    def test_doors_and_walls_open(self):
        gates = mapmaker.PLACES["gates"]
        sheet, high = mapmaker.gates()
        taken = set()                                       # each has a place of its own in the picture
        for r, those in gates.items():
            for which, x, y, w, h, twin in those:
                a, b = sheet[int(r), which]
                cells = {(a + i, b + j) for i in range(w) for j in range(h)}
                self.assertTrue(a + w <= 64 and b + h <= high and not cells & taken)
                taken |= cells
                if twin:                                    # and the same door from beside leads back
                    self.assertIn([int(r), which], [g[5] for g in gates[str(twin[0])] if g[0] == twin[1]])
        a, s, r = screen()
        m, a.room = s.map, r
        saved = bytearray(0x250)
        a.room.items = {**(a.room.items or {}), "rooms": saved}
        a.room.gates = None
        self.assertFalse(m.is_open(0x3A, 0) or m.is_open(0x65, 16) or m.is_open(0x3A, 99))
        struct.pack_into("<H", saved, 0x3A * 2, 0x8000)
        struct.pack_into("<H", saved, 0x65 * 2, 0x0100)
        self.assertTrue(m.is_open(0x3A, 0) and m.is_open(0x65, 16))
        self.assertFalse(m.is_open(0x3A, 99) or m.is_open(0x3A, 1))
        a.room.gates = 0x3A, 0x4000, True                   # where they are, the game says it itself: also what it shuts again
        self.assertTrue(m.is_open(0x3A, 99) and m.is_open(0x3A, 1) and not m.is_open(0x3A, 0))

    def test_the_game_tells_which_doors_are_open(self):
        e, told = self.game(), {}
        for at, v in ((0x10, 7), (0x11, 0), (0x1B, 1), (0xA0, 0x3A), (0x68D, 0xEF), (0x12000 + 23 * 64 + 15, 0x62)):
            e.data[at] = v
        ask = lambda: where.ask(e, game.GAME_FLAG, lambda side, world, more: told.update({side: more}))
        ask()
        self.assertEqual(told["d"], (0x3A, 0xEF00, False))
        e.data[0x12000 + 23 * 64 + 15] = 0x20
        ask()
        self.assertEqual(told["d"], (0x3A, 0xEF00, True))
        told.clear()
        e.data[0x11] = 2                                    # (on the way through a door: as it was)
        ask()
        self.assertNotIn("d", told)

    def test_the_catfish(self):
        """his clock and what he does are the game's own, sixty steps a second, from a stone thrown to him"""
        told = lambda f: [(13,) + (
            (0, 0, 0) if f < 15 else (1, 0, 270 - f) if f < 270 else (2, 2, 255 - f + 270) if f < 320 else
            (3, 7, 255 - f + 320) if f < 416 else (3, 7, 575 - f))] if f < 575 else [(15, 1, 0, 0)]
        p, c, at, faces = pond.Pond(0, 1), ui.Canvas(), {}, set()
        box = (12, 92, 616, 264)
        for f in range(900):
            now = 1 + f / 60
            p.step(now, True, told(f))
            if p.over:
                break
            x, y, face = p._place(now, p.level(now, box)[1], 356)
            at[f] = y
            if face:
                faces.add(f)
            p.draw(c, box, now)
        water = 92 + round(264 * .42)
        self.assertTrue(all(at[f] > water for f in range(60, 255)))         # he swims, and leaps as he does in the game
        self.assertLess(min(at[f] for f in range(270, 318)), 92)
        self.assertGreater(at[365], water + 40)                             # he dips under once more
        self.assertTrue(set(range(430, 560)) <= faces and not faces & set(range(0, 414)))
        self.assertTrue(p.over and p.gone and f < 800)                      # and is gone, with the water
        still = pond.Pond(0, 1)                                             # paused in the air: there he stays
        for now in (1, 5):
            still.step(now, True, [(13, 2, 3, 230)])
            self.assertAlmostEqual(still._place(now, 200, 356)[1], still._place(1, 200, 356)[1] if now == 1 else y0)
            y0 = still._place(now, 200, 356)[1]
        still.step(6, True, [(13, 3, 7, 100)])
        still.step(7, True, [(13, 1, 0, 200)])                              # an earlier moment is loaded
        self.assertEqual((still.does, still.gone), (1, None))
        still.step(8, True, None)
        still.step(9, True, None)
        self.assertTrue(still.over)

    def test_the_catfish_over_the_map(self):
        a, s, r = screen()
        r.people = types.SimpleNamespace(look_at=lambda e, make: (1, 1, bytes(4)), rows={})
        r.where = {"g": "z", "w": 1, "x": pond.SPOT[0] + 2, "y": pond.SPOT[1]}
        r.fish = [(13, 0, 0, 0)]
        for on in (False, True):
            a.settings["voyage"] = on
            until = time.monotonic() + (3 if on else .1)
            while not a.pond and time.monotonic() < until:
                a._pond(time.monotonic(), r)
                a.tick(.01)
            self.assertEqual(bool(a.pond), on)
        r.fish = None
        a._pond(a.pond.since + 1, r)
        a._pond(a.pond.since + 3, r)
        self.assertIsNone(a.pond)

    def test_where_they_may_start(self):
        e, told = self.game(), {}

        def ask(**at):
            for k, v in at.items():
                e.data[int(k[1:], 16)] = v
            where.ask(e, game.GAME_FLAG, lambda side, world, more: told.update({side: more}))
            return told.get("p")
        self.assertEqual(ask(a10=0x1B), where.STARTS[0])
        self.assertEqual(ask(a1CE8=1), where.STARTS[1])
        self.assertEqual(ask(a10=5), where.STARTS[1])           # on the way there
        self.assertIsNone(ask(a10=9))
        self.assertEqual(ask(a10=5, aF3CA=0x40), where.STARTS[3])
        a, s, r = screen(map_zoom=False)
        r.dark = True
        for n in (0, 1, 2):
            r._cross(a.emu, "p", None, where.STARTS[n])
            r.resting = where.PICK
            a.tick(0)
            m = s.map
            self.assertEqual((m.view, m.inside, m.zoom, (m.world, *m.cam)), ("z", None, True, where.STARTS[n]))
            self.assertFalse(a.dark)
        r._cross(a.emu, "p", None, None)
        r.resting = None
        a.tick(0)
        self.assertEqual((s.map.zoom, s.map.cam), (False, None))

    def test_the_mirrors_portal(self):
        e, told = self.game(), {}

        def ask(**at):
            for k, v in at.items():
                e.data[int(k[1:], 16)] = v
            where.ask(e, game.GAME_FLAG, lambda side, world, more: told.update({side: more}))
            return told.get("m")
        self.assertIsNone(ask(a10=9))
        self.assertEqual(ask(a1ABF=0xF0, a1ACF=7, a1ADF=0x75, a1AEF=7), (127.5, 0x775 / 16 + 1))
        self.assertIsNone(ask(aF3CA=0x40))
        a, s, r = screen()
        s.map.game("z")
        a.backend.has_image = lambda k: True
        a.ported, r.portal = r, (127.5, 120.3)
        a.dirty = True
        a.tick(0)
        self.assertIn("portal", [h["key"] for h in a.canvas.hits])
        self.assertIn("'portal'", str(a.canvas.over()))

    def test_which_warps_they_get_to(self):
        seed = types.SimpleNamespace(hard=False, keysanity=False, tower=7, tourian=4, keys={}, prizes={}, medallions=("Ether", "Quake"))

        def can(**have):
            state = logic.State(seed, have, {"Agahnim": have.pop("Agahnim", 0)})
            return {n for n in range(len(hands.WARPS)) if logic.warps(state, n)}
        self.assertEqual(can(), set())
        self.assertEqual(can(Agahnim=1), {8})
        self.assertEqual(can(Flute=1), {0})
        self.assertEqual(can(Glove=1, Hammer=1), {3, 4, 6})
        self.assertEqual(can(Glove=2, Mitt=1, Flippers=1), {3, 7})
        self.assertEqual(can(Glove=2, Mitt=1, Flute=1, Hookshot=1), {0, 2, 3, 5})
        self.assertEqual(can(Glove=2, Mitt=1, Flute=1, Hookshot=1, Hammer=1, Flippers=1), set(range(8)))

    def test_warps_and_birds_on_the_map(self):
        a, s, r = screen()
        a.backend.has_image = lambda k: True
        s.map.game("z")

        def look(**have):
            r.items = {"game": "z3", "done": set(), "have": have}
            a.dirty = True
            a.tick(0)
            keys = [h["key"] for h in a.canvas.hits]
            return sum(k.startswith("vortex:") for k in keys), sum(k.startswith("land:") for k in keys)
        self.assertEqual(look(), (9, 0))
        self.assertEqual(look(agahnim=1, flute=1), (9, 0))
        self.assertEqual(look(flute=1, bird=1), (9, 8))
        r.where = {"g": "z", "w": 1, "x": 50, "y": 120}         # no bird in the Dark World
        flew, fly = [], hands.fly
        hands.fly = lambda e, n: flew.append(n)
        self.addCleanup(setattr, hands, "fly", fly)
        a.fly(3)
        self.assertEqual((a.note_text, a.screen), (hands.AWAY, s))
        r.where, r.calls = {"g": "z", "w": 0, "x": 50, "y": 120}, True
        a.fly(3)
        self.assertIsInstance(a.screen, app.Ask)
        self.assertEqual(flew, [])                              # not before they say so
        a.dirty = True
        a.tick(0)
        tap(a, "yes")
        until(a, lambda: flew)
        self.assertEqual(flew, [3])

    def test_the_bird_is_gray_where_it_does_not_come(self):
        b = bytearray(0xE0)
        b[0] = 9
        self.assertTrue(hands.comes(b, 0))
        self.assertFalse(hands.comes(b, 1))
        for at, v in ((0, 7), (0, 0x0E), (0, 0x0F), (0, 0x0B), (1, 0x23), (0x0B, 1), (0x7A, 0x40), (0x7A, 0x80)):
            self.assertFalse(hands.comes(bytes(b[:at]) + bytes((v,)) + bytes(b[at + 1:]), 0), (at, v))
        a, s, r = screen()
        a.backend.has_image = lambda k: True
        s.map.game("z")
        r.items = {"game": "z3", "done": set(), "have": {"flute": 1, "bird": 1}}
        r.where = {"g": "z", "w": 0, "x": 50, "y": 120}
        drawn, image = [], ui.Canvas.image
        ui.Canvas.image = lambda c, name, *k, **o: (drawn.append(name), image(c, name, *k, **o))[1]
        self.addCleanup(setattr, ui.Canvas, "image", image)

        def look():
            drawn.clear()
            a.dirty = True
            a.tick(0)
            return drawn.count("bird"), drawn.count("bird.gray")
        a.emu.paused = False
        r._cross(a.emu, "y", None, True)
        self.assertEqual(look(), (8, 0))
        a.emu.paused = True
        self.assertEqual(look(), (0, 8))
        a.emu.paused = False
        r._cross(a.emu, "y", None, False)                       # the menu is open
        self.assertEqual(look(), (0, 8))
        a.fly(3)
        self.assertEqual((a.note_text, a.screen), (hands.NOT_NOW, s))

    def test_who_waits_in_the_dungeons(self):
        a, s, r = screen(map_show=1)
        a.atlas.foe = lambda n: True
        s.map.game("z")

        def look(place, floor, done=(), show=1, **have):
            """-> {who: (where in the picture, the middle on the panel, whether gray)}, and the marks' places"""
            r.items = {"game": "z3", "done": set(done), "have": have}
            a.settings["map_show"] = show
            s.map.open(place)
            s.map.floor, a.dirty = floor, True
            a.tick(0)
            names = list(foes.HEADS)
            return {names[o[2] // foes.HEAD]: (o[6] + o[8] / 2, o[7] + o[9] / 2, o[3] > 0)
                    for o in a.canvas.ops if o[:2] == ("i", "heads")}, {m[2]: m[:2] for m in s.map.marked}
        for place, rows in mapview.LAIRS.items():
            for floor, name, spot in rows:
                got, marks = look(place, floor)
                self.assertEqual(list(got), [name], place)
                self.assertFalse(got[name][2])
                if isinstance(spot, int):                       # beside the chest, on its floor, and not over it
                    chest = next(i[2] for i in where.floors(place)[floor]["i"] if spot in i[3])
                    self.assertTrue(20 <= abs(got[name][0] - marks[chest][0]) <= 32, place)
                    self.assertAlmostEqual(got[name][1], marks[chest][1], delta=1)
                    got, _ = look(place, floor, [spot])
                    self.assertTrue(got[name][2])               # beaten
        self.assertEqual(look("Eastern Palace", 0)[0], {})
        self.assertTrue(look("Castle Tower", 5, agahnim=1)[0]["aga1"][2])
        self.assertFalse(look("Ganon's Tower", 7, agahnim=1)[0]["aga1"][2])
        self.assertTrue(look("Ganon's Tower", 7, ganon2=1)[0]["aga1"][2])
        tap(a, "lair:aga1")
        self.assertEqual(a.note_text, "Agahnim, beaten")
        there = look("Ice Palace", 0)[0]["khold"][0]
        self.assertGreater(look("Ice Palace", 0, [424], 0)[0]["khold"][0], there)       # the chest doesn't show: in its place

    def test_the_torizos_walk(self):
        m = bytearray(0x3C)
        put = lambda at, v: struct.pack_into("<H", m, at, v)
        for kind, name, sits, wakes, fights, falls in ((0xEEFF, "torizo", 0xB885, 0xB88F, 0xB9C8, 0xB1D8),
                                                       (0xEF7F, "gold", 0xC9E0, 0xC9EA, 0xC134, 0xB1D8)):
            put(0, kind), put(bosses.PICTURE, sits)
            self.assertIsNone(bosses.foe(m, 0))                 # a statue yet
            for pic, does in (wakes, "wakes"), (fights, ""), (falls, "falls"):
                put(bosses.PICTURE, pic)
                self.assertEqual(bosses.foe(m, 0), (name, does))
            self.assertIsNone(bosses.foe(m, 4))                 # beaten
            self.assertEqual(len(foes.recipes()[name]["frames"]), 15)
            seen = set()
            for seed in range(6):
                f = foes.Strider(name, 100., seed)
                last, c = None, self.canvas()
                for i in range(60 * 40):
                    c.ops = []
                    f.draw(c, (8, 92, 624, 264), 100 + i / 60)
                    now = [(o[6], o[7], o[9]) for o in c.ops]
                    seen |= {o[2] // f.size[0] for o in c.ops}
                    if now and last:
                        self.assertLess(abs(now[0][0] - last[0][0]), 60)        # no jumps across the floor
                    for x, y, h in now:
                        self.assertLessEqual(y + h * foes.SOLE / f.size[1], 358)
                    last = now
                f.leave(150, True)
                c.ops = []
                f.draw(c, (8, 92, 624, 264), 150 + foes.GOES)
                self.assertEqual(c.ops, [])
            self.assertEqual(seen, set(range(15)))

    def test_a_metroid_has_samus(self):
        m = bytearray(latch.ENEMIES[1])
        put = lambda n, at, v: struct.pack_into("<H", m, n * 0x40 + at, v)
        self.assertFalse(latch.holds(m))
        put(5, 0, latch.METROID)
        for does, has in (0, False), (2, True), (3, False):
            put(5, 0x3A, does)
            self.assertEqual(latch.holds(m), has)
        put(0, 0, latch.GREAT), put(0, 0x30, 0xF21B)
        self.assertTrue(latch.holds(m))
        size = foes.recipes()[latch.FILE]["size"]
        one = latch.Latch(100.)
        draw = lambda now: (lambda c: (setattr(c, "ops", []), one.draw(c, now, size), c.ops)[1:])(self.canvas())
        self.assertTrue(draw(100.1)[0])
        for now in (101., 101.3, 102.2):                        # its edge is the panel's
            one.follow(True, now)
            _, ops = draw(now)
            self.assertTrue(ops[0][6] < -60 and ops[0][6] + ops[0][8] > 700)
        one.follow(False, 102.3)                                # a bomb: it bites again at once
        self.assertIsNone(one.left)
        one.follow(True, 102.4)
        one.follow(False, 102.8)
        self.assertEqual(one.left, 102.8)
        self.assertTrue(draw(103.)[0])
        self.assertFalse(draw(103.4)[0])

    def test_the_way_to_a_boss(self):
        a, r, room = screen()
        room.items = dict(room.items or {}, have={}, done=set())
        room.where = {"g": "s", "a": 1, "id": 0x9AD9, "x": 9.0, "y": 6.0}
        a.dirty = True
        a.tick(0)
        room.player = logic.now(logic.Seed(), room.items)
        tap(a, "boss:kraid")
        ids = (zebes.LAIRS["kraid"],)
        self.assertEqual((r.map.chosen, r.map.named(ids), a.note_text), (ids, "Kraid", "Kraid"))
        self.assertEqual(r.map.wanted(), ids)
        r.map.turn_route()
        self.assertEqual(r.map.going, ids)
        room.where = {"g": "s", "a": 1, "id": ids[0][0], "x": 55.0, "y": 20.0}     # there
        r.map.update()
        self.assertIsNone(r.map.going)
        flags = bytearray(where.FLAGS[1])
        flags[1] = 1
        room.g["flags"] = flags.hex()
        room.where = {"g": "s", "a": 1, "id": 0x9AD9, "x": 9.0, "y": 6.0}
        a.dirty = True
        a.tick(0)
        tap(a, "boss:kraid")
        self.assertEqual((a.note_text, r.map.wanted()), ("Kraid, beaten", None))
        for room_, point in zebes.LAIRS.values():               # each can be got to with all there is
            self.assertIn(int(point), range(len(route.ROOMS[room_]["d"])))

    def test_which_snake_is_under_the_ground(self):
        b = bytearray(0x140)
        put = lambda i, does, left, state=9, kind=bosses.LANMOLA: [b.__setitem__(at - 0xD80 + i, v) for at, v in (
            (0xD80, does), (0xDF0, left), (0xDD0, state), (0xE20, kind))]
        across = bytes(range(100, 116))
        self.assertIsNone(bosses.snakes(b, across))
        put(0, 0, 254), put(1, 1, 60), put(2, 4, 128)
        self.assertEqual(bosses.snakes(b, across), {0: (382, 100, False), 1: (60, 101, True), 2: (256, 102, False)})
        put(0, 2, 0), put(1, 3, 0), put(2, 5, 192, 6)           # two fly, one is dying
        self.assertEqual(bosses.snakes(b, across), {0: (None, 100, False), 1: (None, 101, False)})

    def snakes(self, speed=1, stop=None, dies=None, until_=9.):
        """three that dive in turn, as the game has them -> [(when, {number: its way's seconds left}, the ways' heads)]"""
        f, out, now, t = foes.Snakes("lanmo", 100., 3), [], 100., 0.
        c, seen = self.canvas(), None
        while now < 100 + until_:
            still = stop and stop[0] <= now - 100 < stop[1]
            t += 0 if still else speed / 60
            rows = {}
            for i in range(3):
                at = (t * 60 + i * 110) % 330                   # 256 pictures below, 74 above
                if not (dies and i == dies[0] and t > dies[1]):
                    rows[i] = (round(256 - at) if at < 256 else None, 90 + i * 30, 128 < at < 256)
            if not still and (seen is None or now - seen[1] > .09):
                seen = rows, now
            f.follow(seen, now)
            c.ops = []
            f.draw(c, (8, 92, 624, 264), now)
            out.append((now - 100, {i: w["left"] for i, w in f.there.items()}, rows))
            now += 1 / 60
        return f, out

    def canvas(self):
        a, s, r = screen()
        return a.canvas

    def test_snakes_below_are_out_as_they_come_up(self):
        for speed in (1, 3):
            f, out = self.snakes(speed)
            ups = 0
            for (_, _, was), (t, ways, rows) in zip(out, out[1:]):
                for i in rows:
                    if rows[i][0] is None and was[i][0] is not None and t > 5:
                        ups += 1
                        self.assertLess(abs(ways[i]), .13 * speed, (speed, t))
                    if t > 5 and rows[i][0] is None and i in ways:
                        self.assertLess(ways[i], .3)            # (only the end of it is still there)
            self.assertGreater(ups, 1)

    def test_snakes_wait_with_the_game(self):
        f, out = self.snakes(stop=(3, 6), until_=6)
        a, b = (next(w for t, w, _ in out if t > at) for at in (4, 5.9))
        self.assertTrue(a and a.keys() == b.keys())
        self.assertTrue(all(abs(a[i] - b[i]) < .02 for i in a), (a, b))

    def test_a_dead_snake_comes_no_more(self):
        f, out = self.snakes(dies=(1, 4))
        self.assertTrue(any(1 in w for t, w, _ in out if t < 4))
        self.assertFalse(any(1 in w for t, w, _ in out if t > 5))
        self.assertTrue(any(0 in w for t, w, _ in out if t > 5) and any(2 in w for t, w, _ in out if t > 5))

    def test_the_way_under_the_bridge(self):
        """the numbers are the game's own, from a swim there and back"""
        def under(sub, area, size, x, a0=0x181, main=0x0B, dark=0x0F):
            b = bytearray(0x92)
            for at, v in ((0x10, main), (0x11, sub), (0x13, dark), (0x8A, area), (0x95, size << 4), (0x22, x & 255),
                          (0x23, x >> 8), (0xA0, a0 & 255), (0xA1, a0 >> 8)):
                b[at - 0x10] = v
            return where.under(bytes(b), bytes(1000), 0)
        for args, want in (((23, 0x2D, 4, 2900), ("in", "shuts")), ((24, 0x80, 15, 496), ("in", "dark")),
                           ((28, 0x80, 9, 496), ("in", "opens")), ((36, 0x80, 3, 488, 256), ("out", "shuts")),
                           ((37, 0x2D, 15, 2888, 256), ("out", "dark")), ((0, 0x2D, 15, 2888, 256, 0x0B, 0x80), ("out", "dark")),
                           ((41, 0x2D, 9, 2888, 256), ("out", "opens"))):
            self.assertEqual(under(*args)[:2], want, args)
        self.assertEqual(under(0, 0x80, 0, 480), ("", "", 0))
        for args in ((23, 0, 4, 100, 0x180), (0, 0x80, 0, 100, 0x180), (36, 0x80, 2, 100, 0x180), (0, 0x2D, 0, 2900, 0, 9)):
            self.assertIsNone(under(*args), args)               # the grove, and out of doors

    def test_the_scene_there(self):
        c, now, snaps = camp.Camp(0), 0, []
        snap = lambda what: snaps.append(what) or [(1, 1, 1, b"")] * camp.SIZES
        for what, frames in (("shuts", 64), ("dark", 48), ("opens", 30)):
            for f in range(0, frames, 4):
                c.step(now + f / 60, ("in", what, 0, now) if what != "dark" else ("in", what, 0, now + f / 60), snap)
            now += frames / 60
        self.assertEqual(snaps, ["map", "camp"])
        c.step(now + 1, ("", "", 0, now + 1), snap)
        self.assertTrue(c.there and c.fade is None and not c.over)
        now += 2
        c.step(now, ("out", "shuts", 0, now), snap)
        c.step(now + 1, ("out", "dark", 0, now + 1), snap)
        c.step(now + 2, ("out", "opens", 0, now + 2), snap)
        self.assertEqual((snaps, c.there, c.over), (["map", "camp", "camp", "map"], False, False))
        c.step(now + 4, None, snap)
        self.assertTrue(c.over)

    def feats(self, a, r, side, most=.3):
        end, seen, a.atlas.foe = time.monotonic() + most, [], lambda n: True
        r._side = side
        while time.monotonic() < end:
            a._foes(time.monotonic(), r)
            if a.feat:
                seen.append((a.feat.foe, bool(a.feat.won), a.feat.metroid))
                a.feat = None
        return seen

    def test_what_a_boss_gave_is_told_once(self):
        a, s, r = screen()
        r.rules = None
        r.fallen = "kraid", time.monotonic() - 2
        self.assertEqual(self.feats(a, r, "s"), [("kraid", False, True)])
        r.prizes.append(("pendant", 2))                         # it comes a moment after its boss
        self.assertEqual(self.feats(a, r, "s"), [])
        r.prizes.append(("crystal", 4))
        self.assertEqual(self.feats(a, r, "z"), [(None, True, False)])
        r.fallen = "aga1", time.monotonic() - 2                 # who leaves nothing
        self.assertEqual(self.feats(a, r, "z"), [("aga1", False, False)])
        r.fallen = "armos", time.monotonic() - 2                # told as they take the prize
        self.assertEqual(self.feats(a, r, "z"), [])
        r.prizes.append(("pendant", 1))
        self.assertEqual(self.feats(a, r, "z"), [("armos", True, False)])
        a.settings["fanfare"] = 0
        r.fallen = "aga1", time.monotonic() - 2
        self.assertEqual(self.feats(a, r, "z"), [])

    def blades(self, a, r, *looks):
        """looks: Link's sword at each -> the scenes that came, and the heads over them"""
        seen, now = [], time.monotonic()
        a.atlas.foe = lambda n: True
        for n, which in enumerate(looks):
            r.items = {"have": {"sword": which}}
            for k in range(3):
                a._blades(now + n + k / 10, r)
                if a.feat:
                    seen.append((a.feat.kind, a.feat.head))
                    a.feat = None
        return seen

    def test_each_sword_has_its_scene(self):
        a, s, r = screen()
        now = time.monotonic()
        tell = lambda item, head: a.blades.append((sync.News(head, item, head), now))
        self.assertEqual(self.blades(a, r, 0, 1, 2), [])                    # none was announced
        a.sharper = []
        tell(swords.SWORD, "Mia found your")
        self.assertEqual(self.blades(a, r, 2, 2), [])                       # the game hasn't given it yet
        self.assertEqual(self.blades(a, r, 3, 3), [(3, "Mia found your")])
        self.assertEqual(self.blades(a, r, 4), [])                          # the step comes first, then the news
        tell(swords.SWORD, "You found")
        self.assertEqual(self.blades(a, r, 4), [(4, "You found")])
        tell(swords.SILVER, "You found")
        self.assertEqual(self.blades(a, r, 4), [(5, "You found")])
        r.loads += 1                                                        # a state was loaded
        self.assertEqual(self.blades(a, r, 1), [])
        r.loads += 1
        tell(swords.SWORD, "You found")
        self.assertEqual(self.blades(a, r, 3), [])
        self.assertEqual(self.blades(a, r, 4), [(4, "You found")])
        a.settings["fanfare"] = 0
        tell(swords.SWORD, "You found")
        self.assertEqual(self.blades(a, r, 1, 2), [])
        self.assertEqual(a.blades, [])

    def test_a_sword_without_pictures_gets_the_fanfare(self):
        a, s, r = screen()
        now = time.monotonic()
        a.atlas.foe = lambda n: False
        a.blades.append((sync.News("x", swords.SILVER, "You found"), now))
        a._blades(now + 1, r)
        self.assertIsNone(a.party)
        a._blades(now + 6, r)
        self.assertEqual((a.party[0].item, a.blades, a.feat), (swords.SILVER, [], None))

    def test_the_hand_takes_him_once(self):
        a, s, r = screen()
        a.atlas.foe = lambda n: True
        r._cross(None, "w", None, True)
        first = r.grabbed
        r._cross(None, "w", None, True)
        self.assertEqual(r.grabbed, first)
        a._hand(first + .1, r)
        self.assertIsInstance(a.grab, swords.Grab)
        self.assertIsNone(a.feat)                               # (only where the map is)
        a._hand(first + .2, r)
        self.assertIsNotNone(a.grab)
        a._hand(first + swords.Grab.LASTS + 1, r)
        self.assertIsNone(a.grab)
        a._hand(first + .3, r)
        self.assertIsNone(a.grab)
        r.grabbed, s.page = first + 9, 1                        # another page shows
        a._hand(first + 9.1, r)
        self.assertIsNone(a.grab)
        r._cross(None, "w", None, False)
        self.assertIsNone(r.grabbed)

    def test_the_game_tells_of_the_hand(self):
        e, told = self.game(), []
        e.data[0x10] = 7
        e.data[0xE20 + 4], e.data[0xDD0 + 4] = where.HAND, 9
        for does, held in ((0, 0), (1, 0), (0, 1), (1, 1), (2, 1)):
            e.data[0xD80 + 4], e.data[0x2E4] = does, held
            where.ask(e, game.GAME_FLAG, lambda side, *q: side == "w" and told.append(q[1]))
        self.assertEqual(told, [False, False, False, True, True])

    def test_the_scenes_draw_all_through(self):
        def check(c, own):
            for o in c.ops:
                if o[0] == "i" and o[1][:3] in ("sw.", "me."):
                    self.assertEqual(o[1][:3] == "me.", own is not None and o[1][3:] in swords.HIS)
                    what = swords.pack().get(o[1][3:])
                    if what:
                        self.assertLessEqual(o[2] + o[4], what["size"][0] * len(what["frames"]), o)
                        self.assertLessEqual(o[3] + o[5], what["size"][1] * (6 if o[1][:3] == "me." else 2), o)
        for own in (None, 0, 2):
            for kind in range(1, 6):
                f = swords.Scene(0, kind, "You found", own)
                for n in range(int((swords.LASTS + 1) * 15)):
                    c = ui.Canvas()
                    self.assertEqual(f.draw(c, n / 15, True, None), n / 15 < swords.LASTS + swords.OPENS)
                    check(c, own)
                f = swords.Scene(0, kind, "")
                f.close(1)
                self.assertFalse(f.draw(ui.Canvas(), 1 + swords.OPENS, True, None))
            for box in ((0, 92, 640, 336), (12, 92, 616, 264)):
                f = swords.Grab(0, own)
                for n in range(80):
                    c = ui.Canvas()
                    f.draw(c, box, n / 15)
                    check(c, own)
                    for o in c.ops:                             # nothing reaches over the bars and the tabs
                        if o[0] == "c":
                            self.assertTrue(box[1] <= o[2] and o[2] + o[4] <= box[1] + box[3], o)
                    self.assertTrue(not c.ops or c.ops[0][0] == "c")

    def test_prizes_from_a_state_are_no_news(self):
        a, s, r = screen()
        for bits, news in ((1, 0), (3, 1), (3, 1), (0, 1), (7, 1)):
            r._prized({"pendant_bits": bits})
            self.assertEqual(len(r.prizes), news)

    def test_the_ground_shakes(self):
        a, s, r = screen()
        r._cross(None, "q", None, (1, -1))
        self.assertEqual(r.shaking, (1, -1))
        r.shakes -= sync.STILL + 1                              # it stays there: no more shaking
        self.assertIsNone(r.shaking)
        r._cross(None, "q", None, (-1, 1))
        self.assertTrue(r.shaking)
        r._cross(None, "q", None, (0, 0))
        self.assertIsNone(r.shaking)

    def test_many_at_one_go(self):
        e, sent = emu.Emulator(), []
        e._ask = lambda line, words: (sent.append(line), [[str(len(x.split()) - 2)] for x in line.split("\n")])[1]
        e.write_all([(0x7E0202, b"\x01"), (0x7EC74A, b"\x01\x02\x03\x04")])
        self.assertEqual(sent, ["WRITE_CORE_MEMORY 7e0202 01\nWRITE_CORE_MEMORY 7ec74a 01 02 03 04"])
        e._ask = lambda line, words: [["-1"], ["4"]]
        self.assertRaises(emu.EmuError, e.write_all, [(0x7E0202, b"\x01"), (0x7EC74A, b"\x01\x02\x03\x04")])


class PowerBombs(unittest.TestCase):
    """five more for who is stuck: game.add_power_bombs() and its button"""
    def emu(self, have, most, state=8, side=b"\xff\xff"):
        ram = bytearray(0x20000)
        struct.pack_into("<2H", ram, 0x9CE, have, most)
        struct.pack_into("<H", ram, 0x998, state)
        e = types.SimpleNamespace(lock=threading.RLock(), quiet_until=0, find_memory=lambda: True, data=ram)
        e.read = lambda at, n: bytes(ram[at - 0x7E0000:at - 0x7E0000 + n])
        e.write = lambda at, d: ram.__setitem__(slice(at - 0x7E0000, at - 0x7E0000 + len(d)), d)
        e.memory = lambda: game.Memory(e.read, lambda at, n: side[:n])
        return e

    def test_adding(self):
        for most, want in ((5, 5), (30, 5), (3, 3)):
            e = self.emu(0, most)
            before = bytes(e.data)
            self.assertEqual(game.add_power_bombs(e), want)
            self.assertEqual(struct.unpack_from("<2H", e.data, 0x9CE), (want, most))
            e.data[0x9CE:0x9D0] = before[0x9CE:0x9D0]
            self.assertEqual(bytes(e.data), before)             # and nothing else

    def test_it_sees_when_there_are_none(self):
        save = bytearray(0x8000)
        save[game.GAME_FLAG:game.GAME_FLAG + 2], save[0x3E1:0x3E3] = b"\xff\xff", b"\xaa\x55"
        for have, most, out in ((0, 5, True), (1, 5, False), (0, 0, False)):
            it = game.read_items(game.Memory(self.emu(have, most).read, lambda at, n: bytes(save[at:at + n])))
            self.assertEqual((it["game"], it["have"]["pb"], it["out"]), ("sm", most, out))

    def test_not_now(self):
        busy = self.emu(0, 5)
        busy.quiet_until = time.monotonic() + 9                 # (a state is loading)
        for e in (self.emu(0, 5, 0x0F), self.emu(0, 5, 0x0B), self.emu(0, 5, side=b"\0\0"), self.emu(1, 5),
                  self.emu(5, 5), self.emu(0, 0), busy):
            before = bytes(e.data)
            self.assertRaises(ValueError, game.add_power_bombs, e)
            self.assertEqual(bytes(e.data), before)

    HELD, FREE = {"g": "s", "a": 1, "id": 0x9E11, "x": 14.8, "y": 9.3}, {"g": "s", "a": 1, "id": 0x9D19, "x": 17, "y": 9}

    def stand(self, a, r, there):
        """in Pink Brinstar's Power Bomb room, which holds who has none left, or beside it"""
        if not r.player:
            r.player = logic.now(logic.Seed(), {"game": "sm", "have": {"morph": 1, "pb": 5}, "done": set()})
            r.player.key = 1
        r.where = there
        a.shorts(r)
        for _ in range(500):
            a.tick(0)
            if a.lows[1]:
                return
            time.sleep(.01)

    def test_the_button(self):
        a, s, r = screen()
        s.page, s.view = s.PAGES.index("Items"), 1
        self.stand(a, r, self.HELD)

        def shows():
            a.dirty = True
            a.tick(0)
            return any(h["key"] == "bombs" for h in a.canvas.hits)
        out = {"game": "sm", "have": {"pb": 5}, "done": set(), "been": b"", "out": True}
        for items, want in ((None, False), (out, True), (dict(out, game="z3"), False), (dict(out, out=False), False),
                            (dict(out, have={"pb": 5, "bombs": 1}), False), (out, True)):
            r.items = items
            self.assertEqual(shows(), want, items)
        for there, want in ((self.FREE, False), (None, False), (dict(self.HELD, a=2), False),
                            ({"g": "z", "w": 0, "x": 15, "y": 9}, False), (self.HELD, True)):
            r.where = there                                     # only in a place that is yellow on the map
            self.assertEqual(shows(), want, there)
        a.dirty = False
        r.where = self.FREE
        a.canvas.hits.append({"key": "old"})
        a.tick(0)
        self.assertNotIn("old", [h["key"] for h in a.canvas.hits])       # it is drawn anew by itself as they leave
        r.where = self.HELD
        a.settings["traps"] = False                             # (whether the map shows them or not)
        self.assertTrue(shows())
        with unittest.mock.patch.object(game, "add_power_bombs", return_value=5) as add:
            s.more_bombs()
            self.assertFalse(add.called)                        # it asks first
            self.assertEqual(a.screen.body, "Whoops, stuck? Get 5 Power Bombs on the house.")
            a.screen.go()
            for _ in range(200):
                a.tick(0)
                if s.told:
                    break
                time.sleep(.01)
        self.assertEqual((add.call_count, s.told, shows()), (1, "You have 5 Power Bombs again", False))
        r.items, r.worlds = out, [dict(w, settings='{"race":"true"}') for w in r.worlds]
        self.assertFalse(shows())

    def test_it_says_so_when_they_run_out(self):
        a, _, r = screen()
        self.stand(a, r, self.HELD)
        have = {"game": "sm", "have": {"pb": 5, "mail": 0}, "done": set(), "been": b"", "out": False}
        out, e = dict(have, out=True), types.SimpleNamespace(memory=lambda: None, loads=0)

        def said(*steps):
            """what the panel says as the game is seen like this, one after the other"""
            a.toast_text, r.items = "", None
            for step in steps:
                if step == "load":
                    e.loads += 1
                    continue
                with unittest.mock.patch.object(game, "read_items", return_value=step), \
                        unittest.mock.patch.object(game, "beaten", return_value=[False, False]), \
                        unittest.mock.patch.object(sync.ending, "running", return_value=False):
                    r._look(e)
                a.tick(0)
            return a.toast_text
        text = "Get Power Bombs from the Item screen"
        self.assertEqual(said(have, out), text)
        self.assertEqual(said(out), "")                         # not as a game begins
        self.assertEqual(said(have, "load", out), "")           # nor with a state
        self.assertEqual(said(dict(have, game="z3"), out), "")  # nor on the way in from Zelda
        self.assertEqual(said(have, dict(out, game="z3")), "")
        bombs = {"pb": 5, "mail": 0, "bombs": 1}                # with Bombs they get on without
        self.assertEqual(said(dict(have, have=bombs), dict(out, have=bombs)), "")
        r.where = self.FREE
        self.assertEqual(said(have, out), "")                   # nor where they can get on
        r.where = self.HELD
        a.tick(0)
        self.assertEqual(a.toast_text, text)                    # but once they come to such a place
        r.where = self.FREE
        self.assertEqual(said(have, out, have), "")
        r.where = self.HELD
        a.tick(0)
        self.assertEqual(a.toast_text, "")                      # (they found some before)
        said(have, out)
        a.toast_text = ""
        r._look = lambda e: None
        a.tick(0)
        self.assertEqual(a.toast_text, "")                      # once
        del r._look
        r.worlds = [dict(w, settings='{"race":"true"}') for w in r.worlds]
        self.assertEqual(said(have, out), "")


class Route(unittest.TestCase):
    SHIP = 0x91F8, "1"

    def state(self, **have):
        return logic.State(logic.Seed(), dict({n: 0 for n in logic.NAMES}, **have))

    def test_it_agrees_with_the_rules(self):
        """what one gets to by the passages is what the randomizer's rules say one gets, for all sorts of players"""
        rnd, less, more, count = random.Random(5), 0, 0, 0
        have = ("Morph Bombs PowerBomb Missile Super Varia Gravity HiJump SpaceJump SpeedBooster ScrewAttack SpringBall "
                "Grapple Ice Wave Plasma Charge Flute Lamp MoonPearl Flippers Hammer").split()
        for k in range(400):
            seed = logic.Seed()
            seed.hard, seed.keysanity = k % 2 == 1, k // 2 % 2 == 1
            p = rnd.choice((0.3, 0.5, 0.7, 0.85, 0.95))
            inv = {n: int(rnd.random() < p) for n in have}
            glove = rnd.randrange(3)
            inv.update(Glove=glove, Mitt=glove >= 2, PowerBomb=inv["PowerBomb"] * 10, TwoPowerBombs=inv["PowerBomb"],
                       Energy=rnd.choice((0, 1, 2, 3, 5, 8)), Sword=2, MasterSword=1)
            inv.update({c: int(rnd.random() < p + 0.1) for c in logic.CARDS} if seed.keysanity else {})
            state = logic.State(seed, inv)
            at = route.Route(state).reach([self.SHIP, (0x9994, "0"), route.ZELDA])
            for i in logic.HOME:
                if route.home(i):
                    a, b = bool(state.get_(i)), route.home(i) in at
                    less, more, count = less + (a and not b), more + (b and not a), count + 1
        self.assertGreater(count, 39000)
        self.assertLess(less / count, 0.004)        # (dotted where one could: careful)
        self.assertLess(more / count, 0.002)        # (solid where the rules say no)

    def test_ways(self):
        def way(i, flags=b"", **have):
            r = route.Route(self.state(**have), flags)
            return route.legs(r, r.find({self.SHIP: 0}, route.home(i)), 0x91F8, (4, 4))
        legs, lack = way(53, Morph=1, Bombs=1, Missile=5, Super=5)      # the Hi-Jump Boots
        self.assertIsNone(lack)
        self.assertEqual([g.area for g in legs], [0, 1, 4, 1, 2])
        self.assertTrue(all(g.free and g.stop is None for g in legs))
        self.assertEqual(legs[-1].cells[-1], (7, 7))
        legs, lack = way(53, Morph=1)
        self.assertEqual((lack, [g.free for g in legs]), ("Power Bombs", [True, True, False, False, False]))
        self.assertTrue(legs[0].stop is None and legs[1].stop <= legs[1].mark < len(legs[1].cells))
        self.assertEqual(way(26)[1], None)                              # the ball: nothing needed

    def test_every_treasure_has_a_way(self):
        r = route.Route(self.state())
        for q in mapmaker.PLACES["s"]:
            for i in q[4]:
                room, point = route.home(i)
                at, x = route.spot(room, point), route.ROOMS[room]
                self.assertEqual((x["a"], x["x"] + at[0], x["y"] + at[1]), tuple(q[:3]), q[3])
                self.assertTrue(r.find({self.SHIP: 0}, (room, point)), q[3])

    def test_no_detour_from_the_ship_to_the_gauntlet(self):
        """from the ship up through the open sky, neither by the door at the bottom left nor along beneath the ledge"""
        for have in ({"Morph": 1, "Bombs": 1}, {"ScrewAttack": 1}):
            r = route.Route(self.state(**have))
            for square in ((4, 4), (6, 4), (2, 4)):
                way = r.find(r.start(self.SHIP[0], square), route.home(5))
                (leg,), _ = route.legs(r, way, self.SHIP[0], square)
                x, y = 23 + square[0], 1 + square[1]
                up = [(x, y), (x, y - 1), (x, y - 2)]
                self.assertEqual(leg.cells[:x - 23 + 3], up + [(n, 3) for n in range(x - 1, 22, -1)])
                self.assertEqual(len(leg.cells), len(set(leg.cells)))

    def test_solid_right_up_to_what_is_in_the_way(self):
        from smz3 import halts
        for (room, p, q), (_, high, blocks) in halts.HALTS.items():
            x = route.ROOMS[room]
            self.assertIn((p, q), route._links[room])
            self.assertLess(high, 1 << x["w"] * x["h"])
            self.assertTrue(all(0 <= i < x["w"] * 16 and 0 <= j < x["h"] * 16 for _, i, j in blocks))
        r = route.Route(self.state(SpaceJump=1))                # up to the Gauntlet, but not through the wall before it
        spots = set()
        for square in ((4, 4), (6, 4), (2, 4), (2, 2), (2, 1)):
            (leg,), lack = route.legs(r, r.find(r.start(self.SHIP[0], square, True), route.home(5)), self.SHIP[0], square)
            self.assertTrue(lack)
            spots.add((round(leg.at[0], 2), round(leg.at[1], 2), leg.cells[leg.stop]))
        self.assertEqual(len(spots), 1, spots)                  # the same from everywhere
        x, y, last = spots.pop()
        self.assertEqual((last, y), ((25, 3), 3))
        self.assertTrue(24.8 < x <= 25, x)
        r = route.Route(self.state())                           # who can't even get up there: from the ground on
        (leg,), _ = route.legs(r, r.find(r.start(self.SHIP[0], (4, 4)), route.home(5)), self.SHIP[0], (4, 4))
        self.assertEqual((leg.stop, leg.at), (0, (27, 5)))

    def test_no_way_leaves_the_rooms(self):
        """square by square, from several rooms to all treasures, with nothing and with everything"""
        at = {(x["a"], x["x"] + i, x["y"] + j) for x in route.ROOMS.values() for i in range(x["w"]) for j in range(x["h"])}
        targets = [i for q in mapmaker.PLACES["s"] for i in q[4]]
        for have in ({}, {n: 10 for n in logic.NAMES}):
            r = route.Route(self.state(**have))
            for room, square in ((0x91F8, (4, 4)), (0xA7DE, (0, 3)), (0xCFC9, (1, 7)), (0x9AD9, (0, 6))):
                for i in targets:
                    legs, _ = route.legs(r, r.find(r.start(room, square), route.home(i)), room, square)
                    for g in legs:
                        self.assertTrue(all((g.area, x, y) in at for x, y in g.cells), (i, g.cells))
                        for (x, y), (p, q) in zip(g.cells, g.cells[1:]):
                            self.assertEqual(abs(x - p) + abs(y - q), 1, (hex(room), i, g.area, (x, y), (p, q)))

    def test_down_the_shaft_to_brinstar(self):
        r = route.Route(self.state(**{n: 10 for n in logic.NAMES}))
        way = r.find({self.SHIP: 9, (0x91F8, "0"): 0}, route.home(35))  # Energy Tank, Brinstar Gate, from the ship
        cells = route.legs(r, way, 0x91F8, (4, 3))[0][-1].cells
        self.assertEqual(cells[:4], [(26, 9), (26, 10), (26, 11), (25, 11)])
        self.assertEqual(cells[-1], (21, 9))

    def test_the_line_goes_where_the_openings_are(self):
        """from where Samus stands, not by way of the nearest door; down through a floor only where it is open"""
        r = route.Route(self.state(Morph=1, Bombs=1, PowerBomb=20, Super=20, Missile=50, Varia=1))
        for room, x, y, want in (
                (0x93FE, 6.1, 1.1, [(6, 1), (5, 1), (4, 1), (3, 1), (2, 1), (1, 1), (1, 2), (2, 2), (3, 2), (4, 2), (5, 2)]),
                (0xC98E, .1, 1.1, [(0, 1), (1, 1), (1, 2), (2, 2), (3, 2)])):
            at = route.ROOMS[room]
            square, part = (math.floor(x + .5), math.floor(y + .5)), route.part_at(room, x, y)
            starts = r.start(room, square, route.falls_short(room, x, y), route.above(room, x, y))
            legs, _ = route.legs(r, r.find(starts, (0xC98E, "i130")), room, square, part)
            self.assertEqual(legs[0].cells, [(at["x"] + a, at["y"] + b) for a, b in want])

    def test_the_lines_of_all_rooms(self):
        """square by square, from a point's own square to the other's"""
        route.Route(self.state())
        self.assertEqual(set(route.LINES), set(route.ROOMS))
        known = 0
        for room, m in route.LINES.items():
            r = route.ROOMS[room]
            self.assertTrue(all(len(way.split(" ")) == len(m["at"]) == len(m["in"]) for way in m["to"].values()))
            for p in m["to"]:
                for part, q in enumerate(m["at"]):
                    way = route.line(room, part, p)
                    if way:
                        known += 1
                        self.assertEqual((way[0], way[-1]), ((q % r["w"], q // r["w"]), route.spot(room, p)))
                        self.assertTrue(all(0 <= x < r["w"] and 0 <= y < r["h"] for x, y in way))
                        self.assertTrue(all(abs(a - c) + abs(b - d) == 1 for (a, b), (c, d) in zip(way, way[1:])))
        self.assertGreater(known, 5000)
        self.assertEqual([route.part_at(0x93FE, *at) for at in ((-3, 0), (0, 99))], [None, None])

    def test_another_mark_lets_go_of_the_treasure(self):
        a, r, room = screen()
        look = lambda: (setattr(a, "dirty", True), a.tick(0), {h["key"]: h for h in a.canvas.hits})[2]
        room.where, room.items = {"g": "s", "a": 0, "id": 0x91F8, "x": 27, "y": 4}, {"have": {"morph": 1}, "done": set()}
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key, room.linked, m = 1, True, r.map
        m.game("s")
        look()                                                          # (it goes to where they stand first)
        m.pick_area(2)
        marks = [k for k in look() if k.split(":")[0] in ("station", "boss", "prize", "trap")]
        self.assertTrue({"station", "boss"} <= {k.split(":")[0] for k in marks})
        for k in marks:
            look()["m:Hi-Jump Boots"]["fn"]()
            self.assertEqual(m.wanted(), (53,))
            look()[k]["fn"]()
            if k.startswith(("station", "boss")):                       # (a way leads there too)
                self.assertEqual(m.wanted(), m.chosen)
                self.assertNotEqual(m.chosen, (53,))
            else:
                self.assertNotIn("route", look(), k)
        look()["m:Hi-Jump Boots"]["fn"]()                               # a way that is shown stays, to be turned off
        look()["route"]["fn"]()
        look()[next(k for k in marks if k.startswith("trap"))]["fn"]()
        self.assertEqual((m.wanted(), "route" in look()), ((53,), True))
        look()["route"]["fn"]()
        self.assertNotIn("route", look())

    def test_the_button(self):
        a, r, room = screen()
        look = lambda: (setattr(a, "dirty", True), a.tick(0), {h["key"]: h for h in a.canvas.hits})[2]
        ship = {"g": "s", "a": 0, "id": 0x91F8, "x": 27, "y": 4}
        room.where, room.items = ship, {"have": {"morph": 1}, "done": set()}
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key = 1
        room.linked, m = True, r.map
        self.assertNotIn("route", look())
        m.game("s")
        m.pick_area(2)
        look()["m:Hi-Jump Boots"]["fn"]()
        look()["route"]["fn"]()
        look()
        self.assertEqual(m.going, (53,))
        self.assertEqual(m.directions(), "1 of 5: down to Blue Brinstar\nNeeds Power Bombs later on")
        self.assertIn("Needs Power Bombs later on", words(a))
        for k in range(40):                                             # wherever in the room they stand
            room.where = dict(ship, x=22.6 + k * 0.21, y=0.55 + k * 0.119)
            look()
            self.assertEqual(m.trip()[0][0].cells[0], (round(room.where["x"]), round(room.where["y"])))
        room.where = {"g": "s", "a": 1, "id": 0x9E9F, "x": 26, "y": 11}
        self.assertTrue(m.update())
        look()
        self.assertEqual((m.directions(), m.legs_done), ("Needs Power Bombs", 1))
        room.items["have"].update(pb=5, missile=5, super=5, bombs=1)
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key = 2
        self.assertEqual(m.directions(), "2 of 5: on to Maridia")
        room.where = {"g": "z", "w": 0, "x": 120, "y": 150}             # it stays, in the other game too
        self.assertIn("route", look())
        self.assertIn("warp 1 to Crateria", m.directions())
        room.where = None
        self.assertIn("route", look())
        look()["route"]["fn"]()
        self.assertIsNone(m.going)
        self.assertNotIn("route", look())
        m.going, m.done, room.where = (53,), {53}, ship                 # once they have it, it is over
        m.update()
        self.assertIsNone(m.going)

    def test_the_moat_is_not_crossed_by_swimming(self):
        """right of the pillar is still in the water: only the far ledge is across"""
        a, r, room = screen()
        have = {k: 1 for k in ("morph", "ice", "wave", "plasma", "gravity", "screw", "charge", "pearl", "flippers", "hammer")}
        m, moat, x = r.map, 0x95FF, route.ROOMS[0x95FF]
        m.going, room.g["flags"] = (1,), bytes(0xA8).hex()
        def way(px, py, **more):
            room.items = {"have": dict(have, missile=50, super=20, pb=20, etank=3, **more), "done": set()}
            room.player = logic.now(logic.Seed(), room.items)
            room.player.key = tuple(more)
            room.where = {"g": "s", "a": 0, "id": moat, "x": x["x"] + px / 256 - .5, "y": x["y"] + py / 256 - .5}
            m.trip()
            return next(p[0] for p, _ in m.paths[3] if p[0] != moat)
        left = way(80, 140)
        self.assertEqual({way(px, py) for px in (120, 200, 250, 262, 330, 400) for py in (120, 170, 300, 400)} |
                         {way(440, 300)}, {left})
        self.assertNotEqual(left, 0x93FE)
        self.assertEqual({way(440, 139), way(470, 100)}, {0x93FE})                      # on the ledge by the door
        self.assertEqual({way(px, 300, hijump=1) for px in (120, 300)}, {0x93FE})       # and who can get up there

    def test_the_top_of_west_ocean_is_not_its_bottom(self):
        """the nearest door can be one beneath the floor they stand on"""
        a, r, room = screen()
        m, x = r.map, route.ROOMS[0x93FE]
        m.going, room.g["flags"] = (2,), (b"\xff" * 0xA8).hex()
        room.items = {"have": {"morph": 1, "bombs": 1, "missile": 50, "super": 20, "pb": 20, "etank": 3}, "done": set()}
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key = ()
        def rooms(bx, by):          # (in blocks)
            room.where = {"g": "s", "a": 0, "id": 0x93FE, "x": x["x"] + bx / 16 - .5, "y": x["y"] + by / 16 - .5}
            m.trip()
            return {p[0] for p, _ in m.paths[3]}
        for at in ((124, 8), (123, 24), (101, 26), (88, 27), (88, 35), (73, 26), (56, 28), (41, 28), (27, 27), (14, 34), (8, 36), (5, 35)):
            self.assertEqual(rooms(*at), {0x93FE}, at)
        sea = (5, 71), (20, 60), (30, 48), (45, 50), (60, 60), (60, 71), (60, 89), (120, 71), (90, 56)
        for at in sea:
            self.assertNotEqual(rooms(*at), {0x93FE}, at)
        self.assertEqual(rooms(40, 40), {0x93FE})               # by the door to the Bowling Alley's path: the tunnel, up
        # no way from the sea to that door: to the Gravity Suit it is through the ship, out at its top and down by there
        m.going = (135,)
        for at in sea:
            way = rooms(*at)
            self.assertTrue({0xCA08, 0xCA52, 0x9461, 0x968F, 0xC98E, 0xCE40} <= way, (at, way))
        self.assertNotIn(0xCA08, rooms(56, 28))
        # the corridor behind the door at the top right leads nowhere: out again, and down through West Ocean's floor
        def alley(bx, by):
            y = route.ROOMS[0xC98E]
            room.where = {"g": "s", "a": 0, "id": 0xC98E, "x": y["x"] + bx / 16 - .5, "y": y["y"] + by / 16 - .5}
            m.trip()
            return {p[0] for p, _ in m.paths[3]}
        for at in ((40, 8), (60, 8), (80, 4)):
            self.assertTrue({0x93FE, 0x9461, 0x968F, 0xCE40} <= alley(*at), at)
        for at in ((10, 25), (50, 25), (74, 25), (24, 40)):             # in the hall, by the statue, and by the door
            self.assertFalse({0x93FE, 0x9461, 0x968F} & alley(*at), at)

    def test_the_door_nearest_by_can_be_behind_a_wall(self):
        """places in all the rooms where the nearest door or treasure isn't one they can walk to: (in blocks)"""
        route._index()
        for room, bx, by, near in (
                (0x96BA, 24, 90, "3"), (0x99BD, 8, 40, "0"), (0x9AD9, 8, 110, "6"), (0x9B9D, 20, 5, "1"),
                (0x9BC8, 14, 26, "i15"), (0x9D19, 40, 55, "7"), (0x9D19, 45, 108, "i23"), (0x9D19, 24, 121, "6"),
                (0x9E11, 8, 28, "1"), (0x9E9F, 49, 40, "i27"), (0xA011, 38, 26, "3"), (0xA0D2, 30, 7, "0"),
                (0xA253, 9, 103, "1"), (0xA253, 8, 118, "3"), (0xA37C, 10, 13, "i39"), (0xA408, 22, 15, "0"),
                (0xA471, 10, 25, "2"), (0xA4DA, 38, 9, "1"), (0xA6A1, 20, 12, "1"), (0xA815, 50, 53, "3"),
                (0xA923, 120, 40, "0"), (0xAA41, 20, 11, "1"), (0xACB3, 6, 46, "2"), (0xB283, 6, 20, "1"),
                (0xB3A5, 7, 30, "3"), (0xB40A, 55, 30, "0"), (0xB4AD, 8, 62, "2"), (0xB5D5, 23, 15, "0"),
                (0xB656, 24, 40, "1"), (0xB6C1, 8, 14, "1"), (0xCAF6, 56, 88, "i128"), (0xCDF1, 38, 9, "0"),
                (0xC98E, 75, 7, "0"), (0xC98E, 70, 26, "1"), (0xC98E, 37, 40, "i130"),
                (0xCEFB, 8, 19, "0"), (0xCFC9, 10, 44, "3"), (0xD1DD, 48, 12, "i142"), (0xD48E, 8, 19, "2"),
                (0xD5A7, 62, 10, "2"), (0xD5A7, 30, 25, "1"), (0xD646, 24, 45, "3"), (0xD69A, 8, 29, "0")):
            x, y = bx / 16 - .47, (by * 16 - 5) / 256 - .5
            by_it = route.above(room, x, y)
            self.assertIsNotNone(by_it, (hex(room), bx, by))
            self.assertEqual(route._parts[room, by_it], route._parts[room, near], (hex(room), bx, by))
        # and what the tables name is there
        for room, boxes in ways.ABOVE.items():
            for p, x0, y0, x1, y1 in boxes:
                self.assertIn((room, p), route._parts)
                self.assertTrue(x0 < x1 and y0 < y1, (hex(room), p))
        for room, (parts, rules) in ways.WAYS.items():
            n = len(parts.split("|"))
            self.assertTrue(all(int(c) < n for k in rules for c in k), hex(room))
            self.assertTrue(all(k < n for k in ways.FOES.get(room, ())), hex(room))

    def test_ways_through_rooms_as_the_game_has_them(self):
        """which doors and treasures of a room one gets to from one of them, inside of it"""
        route._index()
        every = {"morph": 1, "bombs": 1, "missile": 50, "super": 20, "pb": 20, "etank": 14, "screw": 1, "speed": 1, "space": 1,
                 "grapple": 1, "gravity": 1, "varia": 1, "hijump": 1, "spring": 1, "ice": 1, "wave": 1, "charge": 1, "plasma": 1}
        def way(room, a, b, *without):
            r = route.Route(logic.now(logic.Seed(), {"have": {k: v for k, v in every.items() if k not in without}, "done": set()}))
            seen, todo = {route._parts[room, a]}, [route._parts[room, a]]
            while todo:
                p = todo.pop()
                for (x, y), rule in route._links[room].items():
                    if x == p and y not in seen and r.ok(rule):
                        seen.add(y)
                        todo.append(y)
            return route._parts[room, b] in seen
        for room, a, b, without, there in (
                (0x9D19, "0", "2", (), False), (0x9D19, "2", "0", (), True),            # up through blocks that crumble
                (0x9D19, "0", "5", (), True), (0x9D19, "0", "5", ("pb",), False), (0x9D19, "5", "0", ("pb",), True),
                (0xA011, "0", "2", (), True), (0xA011, "2", "0", (), False),
                (0xA815, "2", "0", (), False), (0xA815, "0", "1", ("speed",), True), (0xA815, "1", "3", ("pb",), False),
                (0xAA0E, "i54", "1", ("super",), True), (0xAA0E, "i54", "0", ("super", "grapple"), False),
                (0x9CB3, "1", "0", ("speed", "space"), True), (0x9CB3, "2", "0", ("speed", "space", "bombs"), False),
                (0x9CB3, "1", "2", ("speed",), False), (0x9CB3, "1", "2", (), True), (0x99BD, "3", "i9", ("morph",), True), (0x99BD, "0", "i9", (), False),
                (0xB510, "2", "0", (), False), (0xB510, "0", "2", (), True), (0xD617, "1", "0", ("speed",), False),
                (0xD5A7, "0", "1", ("pb",), False), (0xD646, "3", "2", (), False), (0xD646, "0", "3", (), True),
                (0xD69A, "0", "1", (), False), (0xD69A, "1", "0", (), True), (0x9E11, "1", "i24", (), False),
                (0xC98E, "0", "2", (), False), (0xC98E, "0", "1", (), False), (0xC98E, "1", "2", (), True)):
            self.assertEqual(way(room, a, b, *without), there, (hex(room), a, b, without))

    def test_no_climb_beyond_a_wall_jump_or_two(self):
        """a route is for beginners: up a sheer shaft only with what lifts one, or where the game itself teaches it"""
        have = {"morph": 1, "missile": 50, "super": 20, "pb": 20, "etank": 6, "screw": 1, "varia": 1, "gravity": 1}
        def way(room, a, b, hard=False, square=None, **more):
            seed = logic.Seed()
            seed.hard = hard
            r = route.Route(logic.now(seed, {"have": dict(have, **more), "done": set()}), b"\xff" * 0xA8)
            start = r.start(room, square, by=route.above(room, *square)) if square else {(room, a): 0}
            seen, todo = set(start), list(start)
            while todo:                                         # (inside the room only)
                for to, _, rules in r.out(todo.pop()):
                    if to not in seen and to[0] == room and all(map(r.ok, rules)):
                        seen.add(to)
                        todo.append(to)
            return (room, b) in seen
        for hard in (False, True):
            for room, a, b, lifts in (
                    (0x9E52, "0", "1", ("hijump", "space", "bombs")), (0x9E52, "i25", "1", ("hijump", "space")),
                    (0xA253, "1", "0", ("ice", "space", "bombs")), (0xAB07, "2", "1", ("space", "bombs")),
                    (0xAB07, "3", "0", ("space",)), (0xADAD, "1", "0", ("hijump", "space")), (0xB4E5, "1", "0", ("space",)),
                    (0xB6C1, "1", "0", ("hijump", "space")), (0xB6C1, "2", "0", ("hijump", "space")),
                    (0xAA82, "2", "0", ("hijump", "grapple", "space")), (0xD0B9, "0", "5", ("space", "grapple")),
                    (0xD21C, "2", "0", ("hijump", "space"))):
                if (room, hard) == (0xD0B9, True):
                    continue                                    # (Hard's own rule for that sea asks for less)
                self.assertFalse(way(room, a, b, hard), (hex(room), a, b, hard))
                for lift in lifts:
                    self.assertTrue(way(room, a, b, hard, **{lift: 1}), (hex(room), a, b, hard, lift))
            for room, a, b in ((0x9E52, "1", "0"), (0xA253, "0", "1"), (0xAB07, "0", "3"), (0xADAD, "0", "1"),
                               (0xAA82, "0", "3"), (0xD0B9, "5", "0") if hard else (0xD0B9, "5", "2"), 
                               (0xA322, "0", "1"), (0xAD5E, "3", "0"), (0xB3A5, "4", "0"),      # played: these can be done
                               (0x9AD9, "7", "2"), (0x9AD9, "i13", "2"), (0x9AD9, "8", "2")):   # the lesson in wall jumps
                self.assertTrue(way(room, a, b, hard), (hex(room), a, b, hard))
        # who stands below a ledge isn't on it, though its door is the nearest
        for room, low, high, door in ((0x9E52, (1, .6), (.9, .07), "1"), (0xADAD, (1.2, 1.3), (1, .07), "0"),
                                      (0xD0B9, (5, 1.3), (5.4, .07), "5")):
            self.assertFalse(way(room, None, door, square=low), hex(room))
            self.assertTrue(way(room, None, door, square=high), hex(room))

    def test_to_the_power_bomb_in_blue_brinstar_without_a_way_up(self):
        """not over Green Hill Zone's ledge nor up Red Tower, but down Crateria's elevator, and in from the right"""
        have = {"morph": 1, "missile": 65, "super": 44, "pb": 5, "etank": 6, "screw": 1}
        for hard in (False, True):
            seed = logic.Seed()
            seed.hard = hard
            def player(**more):
                return route.Route(logic.now(seed, {"have": dict(have, **more), "done": set()}), b"\xff" * 0xA8)
            for more, ledge in (({}, False), ({"hijump": 1}, True)):
                r = player(**more)
                for at in ((0x9E52, "0"), (0x9D19, "0")):
                    way = r.find({at: 0}, route.home(27))
                    self.assertTrue(all(r.ok(x) for _, rules in way for x in rules), (at, more))
                    self.assertEqual((0x9E52, "1") in [p for p, _ in way], ledge, (at, more))
                    if not ledge:
                        self.assertIn((0x97B5, "1"), [p for p, _ in way])
            # in the middle of Red Tower nothing leads up or out: it says what is missing, and no more than that
            r, at = player(), (0xA253, "1")
            if not hard:
                self.assertNotIn(route.home(27), r.reach([at]))
            self.assertNotIn((0xA253, "0"), {to for to, _, rules in r.out(at) if all(map(r.ok, rules))})
            self.assertTrue(r.missing([x for _, rules in r.find({at: 0}, (0xA253, "0")) for x in rules]) or hard)
            self.assertIn(route.home(27), player(ice=1).reach([at]))

    def test_no_line_goes_past_what_is_in_the_way_and_back(self):
        """a point one only comes by is no detour: within a room the line goes straight to where it stops"""
        have, back = dict(Morph=1, ScrewAttack=1, PowerBomb=5, Missile=20, Super=10), []
        r = route.Route(logic.State(logic.Seed(), have), bytes(64))
        for room, q in route.ROOMS.items():
            seen = {c[:2] for c in route.cells(room)}
            for x, y in [(x, y) for y in range(q["h"]) for x in range(q["w"]) if (q["x"] + x, q["y"] + y) in seen]:
                for to in route.LINES.get(room, {"of": ()})["of"]:
                    way = r.plan(r.start(room, (x, y)), (room, to))
                    if not way or any(at[0] != room for at, _ in way):
                        continue
                    leg = route.legs(r, way, room, (x, y), route.part_at(room, x, y + .28))[0][0]
                    cells = leg.cells[:(leg.stop or 0) + 1]
                    twice = lambda c: any(a == b for a, b in zip(c, c[2:]))
                    if twice(cells) and not twice(route.line(room, route.part_at(room, x, y + .28), to) or ()):
                        back.append((room, x, y, to))       # (else the walls lead there and back)
                    if (room, y, to) == (0x9CB3, 0, "2"):       # Dachora Room: to the floor, from either side
                        self.assertEqual(leg.stop, abs(4 - x))
                        self.assertEqual(cells[-1], (q["x"] + 4, q["y"]))
        self.assertEqual(back, [])

    def test_only_the_speed_booster_opens_the_floor_of_dachora_room(self):
        """to the station below: the line stops on that floor, coming from either side, and says what is missing"""
        have, q = {"morph": 1, "bombs": 1, "missile": 50, "super": 20, "pb": 20, "etank": 6, "screw": 1, "space": 1}, route.ROOMS[0x9CB3]
        for hard in (False, True):
            seed = logic.Seed()
            seed.hard = hard
            for door in "01":
                for more in ({}, {"speed": 1}):
                    r = route.Route(logic.now(seed, {"have": dict(have, **more), "done": set()}), b"\xff" * 0xA8)
                    at = route.spot(0x9CB3, door)
                    legs, lack = route.legs(r, r.find({(0x9CB3, door): 0}, (0xA07B, "0")), 0x9CB3, at)
                    self.assertEqual(lack, None if more else "Speed Booster", (door, hard))
                    if not more:
                        self.assertEqual(legs[0].cells[legs[0].stop], (q["x"] + 4, q["y"]))
                        self.assertLess(legs[0].at[1], q["y"] + .5)

    def test_a_tap_on_a_room_tells_its_name(self):
        """beside every mark: it is outlined as long as its name shows"""
        a, r, room = screen()
        m = r.map
        room.where = None
        def look(area, zoom, cam=None):
            m.look()
            m.view, m.area, m.follow, m.cam = "s", area, False, list(cam) if cam else None
            m.set_zoom(zoom)
            a.note_text, a.dirty = "", True
            a.tick(0)
        def free(area, x, y):
            return next(((i, j) for i in range(14, 626, 2) for j in range(100, 350, 2)
                         if m.square(i, j) == (x, y) and a._under(i, j) is None), None)
        def tap(at):
            a.on_touch("down", *at), a.on_touch("up", *at)
            a.tick(0)
            return a.note_text
        def lines():
            c = ui.Canvas()
            m._outline(c, lambda x, y: (x * 24, y * 24), 3)
            for _, _, fn, _ in c.tops:
                fn(c)
            return len(c.ops)
        for id, x, y, zoom in ((0x9CB3, 4, 3, True), (0x9CB3, 1, 0, False), (0x93FE, 3, 4, True), (0x9461, 0, 0, True), (0xCFC9, 1, 3, True)):
            q = route.ROOMS[id]
            x, y = q["x"] + x, q["y"] + y
            look(q["a"], zoom, (x, y))
            self.assertEqual(lines(), 0)
            self.assertEqual(tap(free(q["a"], x, y)), names.ROOMS[id])
            self.assertGreater(lines(), 0)
        a.note_until = m.app.now - 1                        # it goes with the name
        a.tick(0)
        self.assertEqual((a.note_text, lines()), ("", 0))
        # one that is dragged: the room beneath the finger all the same
        q = route.ROOMS[0x93FE]
        look(0, True, (q["x"] + 2, q["y"] + 3))
        a.on_touch("down", 300, 220), a.on_touch("move", 240, 200), a.on_touch("up", 240, 200)
        a.tick(0)
        self.assertEqual(a.note_text, "")
        self.assertEqual(tap(free(0, q["x"] + 3, q["y"] + 4)), "West Ocean")
        # where there is no room: nothing, and what was chosen is let go
        m.chosen = (1,)
        x, y = next((i, j) for i in range(14, 626, 2) for j in range(100, 350, 2)
                    if route.room_at(0, *m.square(i, j)) is None and a._under(i, j) is None)
        self.assertEqual((tap((x, y)), m.chosen, lines()), ("", None, 0))
        # a mark goes before the room it lies in
        q = next(q for q in mapview.PLACES["s"] if q[0] == 1 and len(q[4]) == 1)
        look(1, True, q[1:3])
        h = next(h for h in a.canvas.hits if h["key"] == "m:" + q[3])
        x, y, w, hh = a.canvas.box(h)
        self.assertTrue(tap((round(x + w / 2), round(y + hh / 2))).startswith(q[3]))
        self.assertEqual((m.chosen, lines()), (tuple(q[4]), 0))

    def test_the_squares_of_rooms(self):
        self.assertEqual(route.room_at(0, 40, 2), 0x93FE)
        for id, q in route.ROOMS.items():
            self.assertTrue(route.shape(id), hex(id))
            for x, y in route.shape(id):                    # (each can be found, but for those that lie in a smaller one)
                got = route.room_at(q["a"], q["x"] + x, q["y"] + y)
                self.assertTrue(got == id or len(route.shape(got)) <= len(route.shape(id)), hex(id))
            self.assertTrue(any(route.room_at(q["a"], q["x"] + x, q["y"] + y) == id for x, y in route.shape(id)), names.ROOMS[id])
        self.assertIsNone(route.room_at(0, 0, 0))

    def test_what_is_chosen_stays_in_the_status_line(self):
        a, r, room = screen()
        q = next(q for q in mapview.PLACES["s"] if len(q[4]) == 1)
        room.where = {"g": "s", "a": q[0], "id": 0x91F8, "x": q[1], "y": q[2]}
        room.items = {"have": {"morph": 1}, "done": set()}
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key = 1
        look = lambda: (setattr(a, "dirty", True), a.tick(0), " ".join(words(a)))[2]
        look()
        m = r.map
        m.spot(q[3], q[4], None, True)
        a.note_text = ""                                        # (its time is over)
        self.assertIn(q[3], look())
        m.turn_route()
        look()
        m.turn_route()
        self.assertEqual((m.going, m.chosen, a.note_text), (None, tuple(q[4]), ""))
        self.assertIn(q[3] + ": not found", look())
        def blank():                                            # a tap on the map where nothing is
            box = a.canvas.pans[0][0]
            at = next((x, y) for y in range(int(box[1]) + 20, int(box[1] + box[3]) - 20, 6)
                      for x in range(int(box[0]) + 20, int(box[0] + box[2]) - 20, 6) if not a._under(x, y))
            a.on_touch("down", *at)
            a.on_touch("up", *at)
            return look()
        self.assertIn("route", [h["key"] for h in a.canvas.hits])
        self.assertNotIn(q[3], blank())
        self.assertIsNone(m.chosen)
        self.assertNotIn("route", [h["key"] for h in a.canvas.hits])
        m.spot(q[3], q[4], None, True)                          # a way that shows goes on, and so does its button
        m.turn_route()
        look()
        blank()
        self.assertEqual((m.chosen, m.going), (None, tuple(q[4])))
        self.assertIn("route", [h["key"] for h in a.canvas.hits])

    def test_ways_to_stations_and_warps(self):
        a, r, room = screen()
        a.sheets.add("icons")
        room.items = {"have": {k: 1 for k in ("morph", "bombs", "varia", "gravity", "space", "hijump", "speed", "grapple", "wave",
                                              "pearl", "flippers", "hammer", "mirror", "boots", "hookshot", "flute", "lamp")}, "done": set()}
        room.items["have"].update(missile=50, super=20, pb=20, etank=9, glove=2, sword=4)
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key, room.g["flags"] = 1, (b"\1" * 0xA8).hex()
        far = {"g": "s", "a": 0, "id": 0x92FD, "x": 20.0, "y": 5.0}
        look = lambda: (setattr(a, "dirty", True), a.tick(0), {h["key"]: h for h in a.canvas.hits})[2]
        a.settings["map_zoom"], m = False, r.map
        for n, s in enumerate(zebes.STATIONS):
            (point,), room.where = mapview.station(s), dict(far)
            x = route.ROOMS[point[0]]
            look()                                              # (it goes to where they stand first)
            self.assertEqual((x["a"], [x["x"] + route.spot(*point)[0], x["y"] + route.spot(*point)[1]]), (s[1], list(s[2:4])))
            m.pick_area(s[1])
            look()["station:%d" % n]["fn"]()
            self.assertEqual(a.note_text, s[4])
            a.note_text = ""
            self.assertIn(m.named(m.chosen).split()[0], " ".join(words(a)) if look() else "")
            look()["route"]["fn"]()
            self.assertEqual(m.going, (point,))
            if s[1] != 5:                                       # (Tourian asks for all the bosses)
                self.assertEqual(m.trip()[1], None, s)
                last = m.trip()[0][-1]
                self.assertEqual((last.area, last.cells[-1]), (s[1], tuple(s[2:4])))
            room.where = {"g": "s", "a": s[1], "id": point[0], "x": s[2], "y": s[3]}
            m.update()
            self.assertIsNone(m.going)                          # there: it is over, and there is nothing to route to
            m.chosen = (point,)
            self.assertIsNone(m.wanted())
        for n, w in enumerate(mapview.WARPS):
            for side in (0, 1):
                room.where = dict(far)
                look()
                m.warp(n, side)
                a.note_text = ""
                self.assertIn("Warp %d: %s" % (n + 1, w[1 - side][0]), " ".join(words(a)) if look() else "")
                look()["route"]["fn"]()
                self.assertEqual((m.going, m.trip()[1]), (((mapview.WARP_ROOMS[n], "0"),), None))
                m.turn_route()
                self.assertIsNone(m.going)
        zelda = {"g": "z", "w": 0, "x": 166, "y": 205}
        for n, before in enumerate(mapview.BEFORE):             # each ends as they go through it, from either side
            behind = mapview.WARP_ROOMS[n] if n else 0x98E2     # (the first has a corridor before its room)
            self.assertIn(behind, [d[0] for d in route.ROOMS[before]["d"]])
            self.assertIn(mapview.BEYOND[n][:3], [tuple(route.ROOMS[behind][k] for k in "axy")])
            q = route.ROOMS[before]
            there = {"g": "s", "a": q["a"], "id": before, "x": q["x"], "y": q["y"]}
            for one, two in ((there, zelda), (zelda, there)):
                room.where = dict(one)
                m.update()
                m.going = ((mapview.WARP_ROOMS[n], "0"),)
                m.update()
                self.assertTrue(m.going)
                room.where = dict(two)
                room.emu = type("Emu", (), {"loads": (m.loads or 0) + 1})()     # by a loaded state it goes on
                m.update()
                self.assertTrue(m.going)
                room.where = dict(one)
                m.update()
                room.where = dict(two)
                m.update()
                self.assertIsNone(m.going, n)
                room.emu = None
            m.going = ((mapview.WARP_ROOMS[(n + 1) % 4], "0"),)     # not another one
            room.where = dict(there)
            m.update()
            room.where = dict(zelda)
            m.update()
            self.assertTrue(m.going)
        flags = bytes(0xA8)                                     # the ship's stations are off until Phantoon is beaten
        go = route.Route(room.player, flags)
        go.plan(go.start(0x91F8, (4, 4)), (0xCE8A, "0"))
        self.assertEqual(go.first, "Phantoon")

    def test_the_line_moves_without_a_new_page(self):
        """a step doesn't draw the page again while a way shows, only the line"""
        others = set(threading.enumerate())
        a, r, room = screen()
        a.sheets.add("icons")
        m, x, real, pages = r.map, route.ROOMS[0x91F8], a.draw, []
        room.items = {"have": {"morph": 1, "bombs": 1}, "done": set()}
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key, room.g["flags"] = 1, bytes(0xA8).hex()
        a.settings["map_zoom"], a.game_up, m.going = True, True, (5,)
        def at(to):
            room.where = {"g": "s", "a": 0, "id": 0x91F8, "x": x["x"] + to, "y": x["y"] + 4}
        at(2)
        m.track()
        a.dirty = True
        for _ in range(3):
            a.tick(0)
            for t in set(threading.enumerate()) - others:       # (what it does aside at its start asks for a page, too)
                t.join(2)
        a.tick(0)
        a.draw = lambda: (pages.append(1), real())[1]
        lines = []
        for to in (2.1, 2.3, 2.6, 3, 3.4, 4):
            at(to)
            a.over_due = 0
            a.tick(0)
            lines.append([o[3:] for o in a.canvas.over() if o[0] == "r" and o[5] == ui.GOLD])
        self.assertEqual(pages, [])
        self.assertEqual(lines[0], lines[1])
        self.assertNotEqual(lines[0], lines[-1])                    # it is longer from there
        m.going = (1,)                                              # other words above it: a new page
        a.tick(0)
        at(4.2)
        a.tick(0)
        self.assertTrue(pages)

    def test_the_way_is_planned_anew_from_every_square(self):
        a, r, room = screen()
        m, room.g["flags"], turns = r.map, bytes(0xA8).hex(), 0
        room.items = {"have": {"morph": 1, "bombs": 1, "missile": 10, "super": 10}, "done": set()}
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key = 1
        for name, goal in (("Bowling Alley", 147), ("Dachora Room", 4), ("Ice Beam Snake Room", 135),
                           ("Botwoon Energy Tank Room", 48)):
            id = next(k for k, n in names.ROOMS.items() if n == name)
            x, m.going, ways_, parts = route.ROOMS[id], (goal,), [], []
            for sq in [(i, j) for i in range(x["w"]) for j in range(x["h"])]:
                room.where = {"g": "s", "a": x["a"], "id": id, "x": x["x"] + sq[0], "y": x["y"] + sq[1]}
                m.trip()
                go = route.Route(room.player, bytes(0xA8))
                fresh = go.plan(go.start(id, sq, False, route.above(id, *sq)), route.home(goal))
                self.assertEqual(m.paths[3], fresh, (name, sq))         # just as if one had only now asked for it
                ways_.append(str(fresh and [p for p, _ in fresh][1:]))
                parts.append(set(go.start(id, sq)))
            turns += any(p == q and v != w for p, v in zip(parts, ways_) for q, w in zip(parts, ways_))
        self.assertTrue(turns)                                          # (and it does make a difference)

    def test_the_ship_has_no_power_before_phantoon(self):
        a, r, room = screen()
        have = {k: 1 for k in ("morph", "bombs", "varia", "gravity", "space", "hijump", "speed", "grapple", "charge")}
        room.items = {"have": dict(have, missile=50, super=20, pb=20, etank=5), "done": set()}
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key = 1
        alive, dead = bytes(0xA8), bytes(3) + b"\1" + bytes(0xA4)
        spots = [(0x91F8, (4, 4)), (0xCAF6, (4, 3)), (0xCA08, (1, 0)), (0xCD13, (0, 0)), (0x93FE, (2, 4))]
        for flags in (alive, dead):
            for at, square in spots:
                for i in list(range(128, 136)) + [1, 2, 3, 4]:
                    go = route.Route(room.player, flags)
                    way = go.plan(go.start(at, square), route.home(i))
                    legs, lack = route.legs(go, way, at, square)
                    self.assertIsNone(lack, (at, i))
                    self.assertEqual(way[-1][0], route.home(i))
                    first = flags is alive and i not in (128, 1, 4)
                    self.assertEqual(go.first, "Phantoon" if first else "", (at, i))
                    if first:                                       # and no shut door before it
                        rooms = [p[0] for p, _ in way]
                        cut = rooms.index(0xCD13)
                        self.assertFalse(set(rooms[:cut]) & {0xCA52, 0xCD5C, 0xCDA8, 0xC98E}, (at, i))
        go = route.Route(room.player)                               # (nothing known of the game's flags: the plain way)
        go.plan(go.start(0x91F8, (4, 4)), route.home(131))
        self.assertEqual(go.first, "")
        m, room.where = r.map, {"g": "s", "a": 0, "id": 0x91F8, "x": 27, "y": 5}
        m.going, room.g["flags"] = (131,), alive.hex()
        self.assertEqual(m.directions(), "1 of 2: on to Wrecked Ship\nBeat Phantoon first")
        room.where = {"g": "s", "a": 3, "id": 0xCAF6, "x": 16, "y": 15}
        name = m.named((131,))
        self.assertTrue(name)
        self.assertEqual(m.directions(), "Beat Phantoon first, then: " + name)
        room.g["flags"] = dead.hex()
        self.assertEqual(m.directions(), name)                      # on this map: just what it is

    def test_every_room(self):
        """a real place in each room, where the game says it is, to somewhere far off"""
        a, r, room = screen()
        room.items = {"have": {"morph": 1, "missile": 5}, "done": set()}
        room.player = logic.now(logic.Seed(), room.items)
        room.player.key = 1
        rnd, r.map.going = random.Random(3), (53,)
        for at, k in route.ROOMS.items():
            room.where = {"g": "s", "a": k["a"], "id": at, "x": k["x"] + rnd.uniform(-0.5, k["w"] - 0.5),
                          "y": k["y"] + rnd.uniform(-0.5, k["h"] - 0.5)}
            r.map.update()
            a.dirty = True
            a.tick(0)

    def test_a_mistake_on_the_panel_leaves_the_game_running(self):
        from smz3 import __main__ as main_
        a, r, room = screen()
        count, closed = [0], []

        def draw(c):
            count[0] += 1
            raise ValueError("a mistake")
        r.draw, a.shutdown = draw, lambda: closed.append(count[0])
        a.emu.proc = type("P", (), {"poll": lambda s: None})()
        tick, ticks = a.tick, [0]

        def one():
            ticks[0] += 1
            a.quit = ticks[0] > 12
            tick(0)
        a.tick, a.dirty = one, True
        real = main_.app.App, main_.device.Backend, main_.traceback.print_exc, main_.signal.signal
        main_.app.App, main_.device.Backend = lambda *k: a, lambda: type("B", (), {"close": lambda s: 0, "wake": 0})()
        main_.traceback.print_exc = main_.signal.signal = lambda *k: None
        try:
            os.environ["SMZ3_DATA"] = tempfile.mkdtemp()
            self.assertEqual(main_.main(), 0)
        finally:
            main_.app.App, main_.device.Backend, main_.traceback.print_exc, main_.signal.signal = real
        self.assertEqual((count, ticks[0]), ([3], 13))                  # its page was made anew, and all went on
        self.assertIsNot(a.screen, r)


class Soak(unittest.TestCase):
    def test_random_input(self):
        rnd = random.Random(PLAYS)
        worlds = [{"id": w["id"], "guid": w["guid"], "world": w["worldId"], "name": w["player"],
                   "settings": w["settings"], "state": rnd.randrange(8)} for w in SEED["worlds"]]
        events = []

        def flaky(fn):
            def f(*a, **k):
                time.sleep(0.002)
                if rnd.random() < 0.05:
                    raise net.NetError("samus.link can't be reached. Check Wi-Fi.")
                return fn(*a, **k)
            return f

        def send(token, kind, frm, to, item=0, location=0, seq=-1, message="", confirmed=False):
            events.append({"id": len(events) + 1, "seq": seq, "from": frm, "to": to, "item": item, "location": location,
                           "type": kind, "time": "12/28/2026 16:08:10", "message": message, "confirmed": confirmed})
            return events[-1]
        for i in range(60):
            send("", rnd.choice((0, 0, 0, 2, 3, 4, 5, 6, 7)), rnd.randrange(-1, 2), rnd.randrange(-1, 2),
                 rnd.choice(list(game.ITEMS)), rnd.choice((-1, 0, 8, 0x8000, 0x8008, 99999)), message=rnd.choice(
                     ("", "hello", "<itemId> was " + "very " * 40 + "far", "日本語 ✓")))

        def sprite(path):
            if path.endswith(".png"):
                raise net.NetError("no")
            return b"RETRODATACONTAINER\1" + bytes(4) + b"Somebody\0"      # a sprite file with only its author
        me = {"client_guid": "c", "token": "t", "name": "TESTA", "world": 0}
        fake = dict(
            randomizer=lambda: {"version": "11.3.2", "options": json.load(open(HERE + "/options.json"))},
            generate=lambda o: {"guid": GUID}, seed=lambda g: SEED,
            spoiler=lambda g, k="": json.load(open(HERE + "/spoiler.json")),
            get_session=lambda g: {"seed": {"id": 1, "guid": GUID, "number": "1304148359", "hash": SEED["hash"],
                                            "players": 2, "mode": "multiworld", "game": "", "version": "11.3.2",
                                            "worlds": worlds}},
            register=lambda g, w: dict(me), login=lambda g, c: dict(me), unregister=lambda t: True,
            update_player=lambda *a: True, get_patch=lambda t: base64.b64decode(SEED["worlds"][0]["patch"]),
            get_report=lambda t, s, frm, w, types=(): (worlds, [dict(e) for e in events if e["id"] >= frm]),
            send_event=send, confirm=lambda t, ids: ids, sprite=sprite)
        keep = {k: getattr(net, k) for k in fake}
        for k, f in fake.items():
            setattr(net, k, flaky(f))
        blank = {"sm": bytes(rom.SM_SIZE), "z3": bytes(rom.Z3_SIZE)}
        old = rom.find_games, rom.read_game
        rom.find_games = lambda *a, **_: {"sm": ["sm"], "z3": ["z3"]}
        rom.read_game = lambda k: (k, blank[k])
        emu.shaders = lambda: [("None", ""), ("LCD", "/lcd"), ("CRT", "/crt")]
        d = tempfile.mkdtemp()
        fake_ra = os.path.join(os.path.dirname(HERE), "tools", "fake_retroarch.py")
        n, a = Null(), None
        seen, played, starts, reached = {}, 0, 0, 0
        errors = []
        real = app.traceback.print_exc
        app.traceback.print_exc = lambda *x: (errors.append(sys.exc_info()[1]), real())
        try:
            script = open(os.path.join(d, "script"), "w", buffering=1)
            a = app.App(store.Store(d), n, emu.Emulator([sys.executable, fake_ra, "--find", "1", "--script",
                                                         script.name]), [])
            if os.environ.get("SMZ3_MAPS"):         # a folder the map maker filled
                a.atlas.folder = os.environ["SMZ3_MAPS"]
                a.atlas.start = lambda: None
                a.atlas.jobs.put(None)
                threading.Thread(target=a.atlas._load, daemon=True).start()
            end, steps, roomed, toured = time.monotonic() + SOAK, 0, time.monotonic(), 0
            while time.monotonic() < end:
                if a.room:
                    roomed = time.monotonic()
                elif time.monotonic() - roomed > 4:     # lost among the settings: back to a game
                    while len(a.stack) > 1:
                        a.pop()
                    a.open_room(GUID)
                    roomed = time.monotonic()
                toured += any(getattr(q, "tour", None) is not None for q in a.stack)
                hits = a.canvas.hits
                room = a.screen if isinstance(a.screen, app.RoomScreen) else None
                if room and room.room.joined and a.game_up and rnd.random() < 0.01:         # the credits, or on again
                    q = room.room
                    q.g["end"] = dict(ending.read(game.Memory(None, lambda at, n: rnd.randbytes(n) if hasattr(
                        rnd, "randbytes") else bytes(rnd.randrange(256) for _ in range(n)))), at=time.time(), mail=2,
                        places=["0/216", "100/100"])
                    q.credits = None if q.credits else q.g["end"]
                if room and a.game_up and not toured and rnd.random() < 0.05:       # (not left to chance)
                    room.gear = True
                    room.start_tour()
                if room and room.room.seed and rnd.random() < 0.05 and not any(k[0] is app.Share for k in seen):
                    a.push(app.Share(a, room.room))
                    room = None
                if room and room.room.joined and room.room.seed and not a.game_up and rnd.random() < 0.3:
                    room.page = 0               # start the game and give it a moment
                    room.play()
                    wait = time.monotonic() + 4
                    while time.monotonic() < wait and room.busy and not a.game_up:
                        a.tick(0.02)
                    starts += a.game_up
                if a.game_up and rnd.random() < 0.1:
                    how = rnd.choice(("outdoors", "room", "samus"))
                    script.write("%s %d %d %d\n" % (how, *(rnd.randrange(k) for k in {
                        "outdoors": (130, 4096, 4096), "room": (296, 512, 512), "samus": (7, 64, 32)}[how])))
                if a.game_up and rnd.random() < 0.1:
                    x, y = rnd.randrange(12, 628), rnd.randrange(92, 356)
                    n.next += [("touch", "down", x, y)] + [("touch", "move", x + rnd.randrange(-400, 400),
                                                            y + rnd.randrange(-300, 300)) for _ in range(3)]
                    n.next += [("touch", "up", x, y)]
                if a.game_up and a.room and (not a.room.reach or rnd.random() < 0.02):     # (too short for its memory)
                    some = lambda n: set(rnd.sample(sorted(logic.HOME), n))
                    a.room.items = {"have": {k: rnd.randrange(3) for k in logic.HAVE.values()}, "done": some(90),
                                    "game": rnd.choice(("z3", "sm"))}
                    a.room.reach, a.dirty = (some(90), some(40)), True
                    a.settings["map_show"] = rnd.randrange(5) if reached else mapview.CAN
                reached += bool(a.room and a.room.reach and a.settings["map_show"] == mapview.CAN)
                if rnd.random() < 0.7 and hits:
                    # the less visited buttons first, or it would live in the keyboards
                    h = min(rnd.sample(hits, min(4, len(hits))), key=lambda h: seen.get((type(a.screen), h["key"]), 0))
                    seen[type(a.screen), h["key"]] = seen.get((type(a.screen), h["key"]), 0) + 1
                    x, y, w, hh = h["box"]
                    x, y = x + w / 2, y + hh / 2
                    n.next += [("touch", "down", x, y), ("touch", "up", x, y)]
                    if rnd.random() < .1:
                        n.next += [("touch", "down", x, y)] + [("touch", "two", x, y, rnd.randrange(640), rnd.randrange(480))
                                                               for _ in range(4)] + [("touch", "two"), ("touch", "up", x, y)]
                elif rnd.random() < 0.3:
                    x, y = rnd.randrange(640), rnd.randrange(480)
                    n.next += [("touch", "down", x, y), ("touch", "move", x, y - rnd.randrange(-300, 300)),
                               ("touch", "up", x, y)]
                else:
                    c = rnd.choice(list(hotkeys.BUTTONS))
                    n.next += [("key", c, True), ("key", c, False)]
                a.tick(0.01)
                a.quit = False
                played += a.game_up
                steps += 1
                time.sleep(0.001)
        finally:
            if a:
                a.shutdown()
            time.sleep(0.3)
            for k, f in keep.items():
                setattr(net, k, f)
            rom.find_games, rom.read_game = old
            app.traceback.print_exc = real
        self.assertEqual(errors, [])
        kinds = {k[0].__name__ for k in seen}
        print("%d steps, %d with a game running (%d starts), screens: %s" % (steps, played, starts, ", ".join(sorted(kinds))))
        self.assertTrue(played and reached and toured, (played, reached, toured))
        self.assertGreaterEqual(kinds, {"Home", "RoomScreen", "NewGame", "Keyboard", "Choose", "Keys", "Look", "Emu",
                                        "Ask", "Share", "Settings"})
        store.Store(d)          # what it left on the card reads back


if __name__ == "__main__":
    unittest.main(verbosity=1)
