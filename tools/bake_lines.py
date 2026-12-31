#!/usr/bin/env python3
"""Makes smz3/data/lines.json: how one goes through each room of Super Metroid, for the line of a route. Squares only,
no picture and no layout: which parts a square of the map has (above a floor and beneath it, say) and from each of them
the squares on the way to every door and treasure.
    python3 tools/bake_lines.py SUPER_METROID_ROM"""
import heapq
import json
import multiprocessing
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from smz3 import icons, route  # noqa: E402

DOOR = 9
# what a step into a block costs more: one goes around what has to be broken, where one can
BREAK = {"shot": 2, "crumble": 6, "bomb": 12, "super": 25, "pb": 30, "speed": 40}


def word(i):
    return D[i] | D[i + 1] << 8


def at(a):
    return (a >> 16 & 0x7F) << 15 | a & 0x7FFF


def states(room):
    """-> its header, and where its states are, the last of them the usual one"""
    s, out = at(0x8F0000 | room) + 11, []
    while word(s) != 0xE5E6:
        n = {0xE5EB: 6, 0xE612: 5, 0xE629: 5}.get(word(s), 4)
        out.append(at(0x8F0000 | word(s + n - 2)))
        s += n
    return at(0x8F0000 | room), out + [s + 2]


def layout(room):
    """-> (how wide it is in blocks, what each block is: "" open, None solid, else what breaks it, the kinds, what
    they are told, where treasures lie)"""
    head, all_ = states(room)
    w, h, s = D[head + 4] * 16, D[head + 5] * 16, all_[-1]
    lv = icons.unpack(D, at(word(s) | D[s + 2] << 16))
    n, own = w * h, lv[0] | lv[1] << 8
    kinds, told, items = [lv[3 + 2 * i] >> 4 for i in range(n)], [lv[2 + own + i] for i in range(n)], set()
    for s in all_:
        p = at(0x8F0000 | word(s + 20))
        while word(p):
            if 0xEED7 <= word(p) <= 0xEFCF:
                items.add(D[p + 3] * w + D[p + 2])
            p += 6

    def what(i):
        x, y, t, b = i % w, i // w, kinds[i], told[i]
        near = any(0 <= i + o < n and kinds[i + o] == DOOR for o in (-1, 1, -w, w))
        if i in items or near and t in (12, 13, 5):
            return ""
        for _ in range(5):                          # (one that is part of the block beside it, or above)
            if t not in (5, 13) or not b:
                break
            x, y = x + (t == 5) * (b - (b > 127) * 256), y + (t == 13) * (b - (b > 127) * 256)
            if not (0 <= x < w and 0 <= y < h):
                return None
            t, b = kinds[y * w + x], told[y * w + x]
        if t in (8, 10, 14):
            return None
        if t == 12:
            return "pb" if b in (8, 9) else "super" if b in (10, 11) else "shot"
        return {15: "bomb", 11: "speed" if b in (14, 15) else "crumble"}.get(t, "")
    return w, [what(i) for i in range(n)], kinds, told, items


def one(room):
    w, block, kinds, told, items = layout(room)
    n, r, big = len(block), route.ROOMS[room], w // 16
    clear, high = [0] * n, [99] * n                 # how much room there is up and down; how far down the ground is
    for x in range(w):
        y = 0
        while y * w < n:
            e = y
            while e * w < n and block[e * w + x] is not None:
                e += 1
            for q in range(y, e):
                clear[q * w + x], high[q * w + x] = e - y, e - q if e * w < n else 99
            y = max(y + 1, e)

    def step(a, b):
        """what it costs to go from one block to the next, or None"""
        if block[b] is None or kinds[b] == DOOR and kinds[a] == DOOR and abs(a - b) != w:
            return None
        if block[b] == "crumble" and b != a + w and block[a] != "crumble" or b == a - w and block[b] == "crumble":
            return 90                               # (it only gives under one's feet, but may be broken by then)
        return 1 + BREAK.get(block[b], 0) + (.7 if clear[b] < 3 and kinds[b] != DOOR else 0) + (
            (2 if high[b] > 7 else .3) if b == a - w else 0)

    square = lambda i: (i % w // 16, i // w // 16)
    spots = {}
    for p in ["%d" % k for k in range(len(r["d"]))] + ["i" + k for k in r["i"] if k.isdigit()]:
        sq = route.spot(room, p)
        if sq:
            all_ = [i for i in items if square(i) == sq] if p[0] == "i" else \
                [i for i in range(n) if kinds[i] == DOOR and square(i) == sq and told[i] & 127 == int(p)] or \
                [i for i in range(n) if kinds[i] == DOOR and square(i) == sq] or \
                [i for i in range(n) if block[i] == "" and square(i) == sq]     # (an elevator)
            if all_:
                spots[p] = all_
    # from each of them back
    def back(ends, walls=()):
        """from the ends to all blocks one gets there from. walls: squares where solid blocks count as the last resort"""
        best, on, todo = {i: 0 for i in ends}, {}, [(0, i) for i in ends]
        while todo:
            cost, i = heapq.heappop(todo)
            if cost > best[i] or kinds[i] == DOOR and i not in ends:
                continue
            for q in (i - 1 if i % w else -1, i + 1 if i % w < w - 1 else -1, i - w, i + w):
                if 0 <= q < n and (block[q] is not None or square(q) in walls):
                    more = 500 if walls and (block[q] is None or block[i] is None) else step(q, i)
                    if more is not None and cost + more < best.get(q, 1e9):
                        best[q], on[q] = cost + more, i
                        heapq.heappush(todo, (cost + more, q))
        return best, on

    far = {p: back(ends) for p, ends in spots.items()}
    live = set().union(*[best for best, _ in far.values()]) if far else set()
    # the parts of each square: what one can go about in without breaking anything
    parts, of = [], {}
    for i in sorted(live):
        if i in of or block[i]:
            continue
        of[i], todo, all_ = len(parts), [i], [i]
        while todo:
            a = todo.pop()
            for q in (a - 1 if a % w else -1, a + 1 if a % w < w - 1 else -1, a - w, a + w):
                if q in live and q not in of and not block[q] and square(q) == square(i):
                    of[q] = len(parts)
                    todo.append(q)
                    all_.append(q)
        parts.append(all_)
    on_map = {square(i) for i in live}

    # what only opens later (an elevator's platform, a statue, a wall that a boss leaves broken): straight through that
    for p, ends in spots.items():
        if any(not any(i in far[p][0] for i in all_) for all_ in parts):
            far[p] = back(ends, on_map)

    def way(start, p):
        """the squares from a block on to a point"""
        _, on = far[p]
        runs, i = [[square(start), 1]], start
        while i in on:
            i = on[i]
            if square(i) == runs[-1][0]:
                runs[-1][1] += 1
            else:
                runs.append([square(i), 1])
        beside = lambda a, b: abs(a[0] - b[0]) + abs(a[1] - b[1]) <= 1
        k = 1
        while k < len(runs) - 1:                    # (a corner cut)
            if runs[k][1] <= (16 if runs[k - 1][0] == runs[k + 1][0] else 4) and beside(runs[k - 1][0], runs[k + 1][0]):
                del runs[k]
                if runs[k - 1][0] == runs[k][0]:
                    runs[k - 1][1] += runs.pop(k)[1]
                k = max(1, k - 1)
            else:
                k += 1
        out = [q for q, _ in runs]

        def around(out, k, taken):
            """where one comes through a square twice, once by its corner only: then the other way around that corner"""
            (a, b), (c, d) = out[k - 1], out[k + 1]
            other = (a, d) if out[k] == (c, b) else (c, b)
            fits = a != c and b != d and out[k] in out[k + 1:] and other in on_map and other not in taken
            return out[:k] + [other] + out[k + 1:] if fits else out

        for k in range(1, len(out) - 1):
            out = around(out, k, out)
        # and where one was there before, if no more of the way is then gone twice. (The last first: that can free another)
        twice = lambda out: (len(out) - 1 - len({frozenset(e) for e in zip(out, out[1:])}), sum(a == c for a, c in zip(out, out[2:])))
        new = out
        for k in reversed(range(1, len(out) - 1)):
            new = around(new, k, new[k:])
        if twice(new) <= twice(out):
            out = new
        return out

    text = {}
    for p, (best, on) in far.items():
        text[p] = []
        for all_ in parts:
            there = [i for i in all_ if i in best]
            if not there:
                text[p].append("!")
                continue
            stand = [i for i in there if i + w < n and block[i + w] != ""] or there
            stand.sort(key=lambda i: (best[i], i))
            sq = way(stand[len(stand) // 2], p)
            text[p].append("".join({(1, 0): "r", (-1, 0): "l", (0, 1): "d", (0, -1): "u"}[c - a, d - b]
                                   for (a, b), (c, d) in zip(sq, sq[1:])) or "-")
    many = {}
    for k, all_ in enumerate(parts):
        many.setdefault(square(all_[0]), []).append(k)
    # (which blocks are whose is only told where a square has several)
    mask = lambda k: "%x" % sum(1 << (i // w % 16 * 16 + i % 16) for i in parts[k]) if len(many[square(parts[k][0])]) > 1 else ""
    # a point's own part
    home = {}
    for p, ends in spots.items():
        by = [of[i] for i in ends if i in of]
        if by:
            home[p] = max(set(by), key=lambda k: (by.count(k), len(parts[k])))
    return room, {"at": [square(a[0])[1] * big + square(a[0])[0] for a in parts], "in": [mask(k) for k in range(len(parts))],
                  "of": home, "to": {p: " ".join(t) for p, t in text.items()}}


D = open(sys.argv[1], "rb").read()
D = D[len(D) % 1024:]
if __name__ == "__main__":
    with multiprocessing.get_context("fork").Pool(max(1, (os.cpu_count() or 2) - 1)) as pool:
        made = dict(pool.imap_unordered(one, sorted(route.ROOMS, key=lambda k: -route.ROOMS[k]["w"] * route.ROOMS[k]["h"])))
    with open(os.path.join(ROOT, "smz3", "data", "lines.json"), "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join('"%d": %s' % (k, json.dumps(made[k], separators=(",", ":"))) for k in sorted(made)) + "\n}\n")
    print(len(made), "rooms", sum(len(m["at"]) for m in made.values()), "parts")
