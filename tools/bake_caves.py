"""Makes one place of a cave that goes over several floors, as a dungeon is one: smz3/data/places.json, after
bake_maps.py and bake_doors.py. Every cave of a room is by itself there, whatever stairs lead on. Run again, it changes nothing."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from smz3 import names, where  # noqa: E402

PATH = os.path.join(ROOT, "smz3", "data", "places.json")
CALLED = {"Paradox Cave Upper": "Paradox Cave", "Paradox Cave Lower": "Paradox Cave"}


def caves():
    """all caves that hang together by stairs and holes: [{room: its caves, ...}, how high each room lies]"""
    todo, links = [n for n, f in where.PLACES["places"].items() if "c" in f[0]], {}
    todo += [where.find({"room": r, "x": x, "y": y})[0] for _, _, _, r, x, y, _ in where.ENTRANCES]
    while todo:
        p = todo.pop()
        if p in links or "c" not in where.floors(p)[0]:
            continue
        links[p] = [(kind, to[0]) for f in where.floors(p) for _, _, kind, to in where.ways(f) if kind != "out"]
        todo += [to for _, to in links[p]]
    room, seen = lambda p: where.floors(p)[0]["r"][0][2], set()
    for p in sorted(links, key=str):
        if p in seen:
            continue
        group, high = {p}, {room(p): 0}
        more = True
        while more:
            more = False
            for a in links:
                for kind, b in links[a]:
                    if b not in links or (a in group) == (b in group) and room(a) in high and room(b) in high:
                        continue
                    if a not in group and b not in group:
                        continue
                    step = {"up": 1, "down": -1, "hole": -1}.get(kind, 0)
                    if room(a) in high:
                        high.setdefault(room(b), high[room(a)] + step)
                    else:
                        high[room(a)] = high[room(b)] - step
                    group |= {a, b}
                    more = True
        seen |= group
        yield group, high


def main():
    places, out, new = where.PLACES, {room for _, _, _, room, _, _, _ in where.ENTRANCES}, {}
    for group, high in caves():
        if len(set(high.values())) < 2:
            continue
        assert len(set(high.values())) == len(high), high           # (a room for each floor)
        old = sorted(p for p in group if isinstance(p, str))
        name = CALLED.get(old[0], old[0]) if old else names.title(min(group))
        ground, floors = min(h for r, h in high.items() if r in out), []
        for r in sorted(high, key=high.get):
            parts = [p for p in group if where.floors(p)[0]["r"][0][2] == r]
            fs = [where.floors(p)[0] for p in parts]
            seeds = sorted(s for f in fs for s in map(list, f["c"]))
            n = high[r] - ground
            floors.append({"l": "%dF" % (n + 1) if n >= 0 else "B%d" % -n, "r": [[0, 0, r]], "c": seeds,
                           "b": where.box(frozenset().union(*map(where.cells, fs))), "i": [q for f in fs for q in f["i"]]})
        new[name] = old, floors
    for name, (old, floors) in new.items():
        print(name, [(f["l"], f["r"][0][2], len(f["c"])) for f in floors])
        for p in old:
            places["places"].pop(p)
        places["places"][name] = floors
        for z in places["z"]:
            if z[5] in old:
                z[5] = name
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(places, f, separators=(",", ":"), ensure_ascii=False)


if __name__ == "__main__":
    main()
