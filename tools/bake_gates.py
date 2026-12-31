#!/usr/bin/env python3
"""Adds "gates" to smz3/data/places.json: which tiles of A Link to the Past's rooms change as a door or a wall in them opens.
Positions only. After tools/bake_maps.py:
    python3 tools/bake_gates.py Z3_ROM
room -> [[which, x, y, w, h, the same door from the room beside it: [room, which] or None]]. which: 0 to 7 a door, by the game's
count; 8 and more a wall or floor, by its bit in what the save says of the room, + 8; FLOOR one that can be bombed"""
import json
import multiprocessing
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from smz3 import mapmaker  # noqa: E402
from smz3.z3cpu import I, M, X  # noqa: E402

Z = open(sys.argv[1], "rb").read()
Z = Z[len(Z) % 1024:]
ROOMS = mapmaker.Rooms(Z)
WALLS = {0x1B: 7, 0x43: 7, 0x65: 8, 0x97: 8}         # the statue's, the two that torches move, and the attic's floor
CRACKED = 0x62                                       # what such a floor's tiles do
layers = lambda c: (bytes(c.w[0x2000:0x4000]), bytes(c.w[0x4000:0x6000]))


def one(r):
    main = mapmaker.PLACES["main"][r]
    c = ROOMS.load(r, main)
    base = layers(c)
    doors = [(i, p, c.w[0x19C0 + 2 * i]) for i, p in enumerate(struct.unpack_from("<16H", c.w, 0x19A0)) if p]
    for bank, routine in ((0, 0x0FFD2A), (0, 0x0FFD65), (1, 0x01B8BF)):
        c.p, c.db = M | X | I, bank
        c.call(routine)
    floor = [(i % 64, i // 64 % 64) for i in range(8192) if c.w[0x12000 + i] == CRACKED]

    def box(which, **state):
        there = layers(ROOMS.load(r, main, **state))
        d = [(i % 64, i // 64) for a, b in zip(there, base) for i in range(4096) if a[i * 2:i * 2 + 2] != b[i * 2:i * 2 + 2]]
        if not d:
            return []
        x, y = min(x for x, _ in d), min(y for _, y in d)
        return [[which, x, y, max(x for x, _ in d) + 1 - x, max(y for _, y in d) + 1 - y, None]]
    out = [q for n in sorted({i & 7 for i, *_ in doors}) for q in box(n, doors=0x8000 >> n)]
    if r in WALLS:
        out += box(WALLS[r] + 8, flags=1 << WALLS[r])
    elif floor:
        x, y = min(floor)
        out.append([mapmaker.FLOOR, x - 1, y - 1, 4, 4, None])
    return r, out


def main():
    rooms = sorted({r for p in mapmaker.PLACES["places"].values() for f in p for _, _, r in f["r"]})
    with multiprocessing.Pool(6) as pool:
        gates = {r: g for r, g in pool.map(one, rooms, chunksize=4) if g}
    edge = lambda g: "l" if g[1] < 8 and g[3] < 5 else "r" if g[1] > 56 else "u" if g[2] < 8 and g[4] < 5 else "d" if g[2] > 56 else ""
    for r, those in gates.items():
        for g in those:
            way = edge(g) if g[0] < 8 else ""
            if way:
                other, back = {"l": (r - 1, "r"), "r": (r + 1, "l"), "u": (r - 16, "d"), "d": (r + 16, "u")}[way]
                k = 1 if way in "ud" else 2
                g[5] = next(([other, h[0]] for h in gates.get(other, ()) if h[0] < 8 and edge(h) == back and h[k] == g[k]), None)
    path = os.path.join(ROOT, "smz3", "data", "places.json")
    places = json.load(open(path))
    places["gates"] = {str(r): g for r, g in gates.items()}
    json.dump(places, open(path, "w"), separators=(",", ":"))
    print(len(gates), "rooms,", sum(map(len, gates.values())), "of them,", sum(g[5] is not None for v in gates.values() for g in v), "from two sides")


if __name__ == "__main__":
    main()
