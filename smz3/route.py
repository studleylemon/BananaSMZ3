"""The way to a treasure of Super Metroid's, room by room, and how far along it the player gets with what they have."""
import ast
import functools
import heapq
import json
import math
import os

from . import game, halts, logic, ways

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "rooms.json"), encoding="utf-8") as _f:
    ROOMS = {int(k, 16): v for k, v in json.load(_f).items()}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "lines.json"), encoding="utf-8") as _f:
    LINES = {int(k): v for k, v in json.load(_f).items()}
LATER = 5000                    # squares: a way with something in it one can't do is this much longer for each
RIDE, WARP = 4, 40              # and what an elevator and a warp count for
CAPS = {"red": "RedDoors", "green": "Super", "yellow": "UsePB"}
OPEN = {0x05, 0x10, 0x32, 0x4C}  # the doors a new game has open already
ZELDA = "zelda"                 # the one place all that lies between the warps is here
_rules, _wants = {}, {}
_links, _parts, _homes = {}, {}, {}


def _index():
    ROOMS[SHIP]["i"]["ship"] = 4, 4             # (the ship itself, as a point like a treasure's)
    for room, r in ROOMS.items():
        here = ["%d" % n for n in range(len(r["d"]))] + ["i" + k for k in r["i"]]
        names_, rules = ways.WAYS.get(room, (" ".join(here), {}))
        for part, points in enumerate(names_.split("|")):
            for p in points.split():
                _parts[room, p] = part
        _links[room] = {(int(k[0]), int(k[1])): v for k, v in rules.items() if v != "False"}
        for k in r["i"]:
            if k != "ship":
                _homes[int(k)] = room, "i" + k


def home(i):
    """a treasure's point, or None for one of Zelda's; and such a point itself"""
    if isinstance(i, tuple):
        return i
    if not _links:
        _index()
    return _homes.get(i)


def spot(room, point):
    """a door's or a treasure's square in its room; None for a door that is only a way in"""
    r = ROOMS[room]
    at = r["i"][point[1:]] if point[0] == "i" else r["d"][int(point)][1:3]
    return tuple(at) if at[0] >= 0 else None


def falls_short(room, x, y):
    """whether who is just there, in squares from the room's corner, hasn't got to the door that ways.SHORT tells of"""
    _, _, x0, y0, x1, y1 = ways.SHORT.get(room, (0, 0, -9, -9, 99, 99))
    return not (x0 <= x <= x1 and y0 <= y <= y1)


def above(room, x, y):
    """the point that ways.ABOVE tells of for who is just there, in squares from the room's corner, or None"""
    return next((p for p, x0, y0, x1, y1 in ways.ABOVE.get(room, ()) if x0 <= x <= x1 and y0 <= y <= y1), None)


@functools.lru_cache(None)
def shape(room):
    """the squares of a room one can be in, from its corner: a room is seldom all of its box"""
    r = ROOMS[room]
    w, h, links = r["w"], r["h"], r["l"]
    on = {(x, y) for x in range(w) for y in range(h)
          if links[y] >> x & 1 or links[h + y] >> x & 1 or x and links[y] >> x - 1 & 1 or y and links[h + y - 1] >> x & 1}
    on |= {tuple(d[1:3]) for d in r["d"]} | {tuple(q) for q in r["i"].values()}
    return frozenset((x, y) for x, y in on if 0 <= x < w and 0 <= y < h)


def room_at(area, x, y):
    """the room on that square of an area's map, or None; the smallest where several share it"""
    there = [k for k, r in ROOMS.items() if r["a"] == area and (x - r["x"], y - r["y"]) in shape(k)]
    return min(there, key=lambda k: (len(shape(k)), k)) if there else None


def squares(room, a, b):
    """from one square of a room to another, by the squares a body can pass between; where something is in between (an
    elevator's platform, blocks to break), through it, but never out of the room. Of ways as short, the one that goes across as high up as it can: up at once,
    and down late, not along the ground below a ledge"""
    r = ROOMS[room]
    w, h, links = r["w"], r["h"], r["l"]
    a, b = ((min(max(x, 0), w - 1), min(max(y, 0), h - 1)) for x, y in (a, b))
    right = lambda x, y: links[y] >> x & 1
    down = lambda x, y: links[h + y] >> x & 1
    used = lambda x, y: right(x, y) or down(x, y) or x and right(x - 1, y) or y and down(x, y - 1)
    back, best, todo, n = {}, {a: 0}, [(0, 0, a, None)], 0
    while b not in back:
        cost, _, at, last = heapq.heappop(todo)
        if at in back:
            continue
        back[at], (x, y) = last, at
        for q, on in (((x + 1, y), right(x, y)), ((x - 1, y), x and right(x - 1, y)),
                      ((x, y + 1), down(x, y)), ((x, y - 1), y and down(x, y - 1))):
            if 0 <= q[0] < w and 0 <= q[1] < h and q not in back:
                far = cost + (1 if on else 50 if used(*q) else 200) + (y / 4096 if q[1] == y else 0)
                if far < best.get(q, 1e9):
                    best[q], n = far, n + 1         # (n: of two as good the first, as they were found)
                    heapq.heappush(todo, (far, n, q, at))
    out = [b]
    while back[out[-1]]:
        out.append(back[out[-1]])
    return out[::-1]


def part_at(room, x, y):
    """the part of its square, in lines.json, that who is just there is in, in squares from the room's corner; or None"""
    r, m = ROOMS[room], LINES.get(room)
    a, b = math.floor(x + .5), math.floor(y + .5)
    if not m or not (0 <= a < r["w"] and 0 <= b < r["h"]):
        return None
    return _part(room, b * r["w"] + a, min(15, int((x + .5 - a) * 16)), min(15, int((y + .5 - b) * 16)))


@functools.lru_cache(512)
def _part(room, square, i, j):
    """the same, by the square's number and the block in it"""
    m, far = LINES[room], {}
    all_ = [k for k, q in enumerate(m["at"]) if q == square]
    if len(all_) < 2:
        return all_[0] if all_ else None
    for k in all_:
        bits = int(m["in"][k], 16)
        far[k] = min(abs(n // 16 - j) + abs(n % 16 - i) for n in range(256) if bits >> n & 1)
    return min(all_, key=far.get)


def line(room, part, point):
    """the squares from a part of a room to a door or a treasure there, as one really goes, or None where that isn't known"""
    m, to = LINES.get(room), spot(room, point)
    way = m["to"].get(point) if m and part is not None else None
    way = way.split(" ")[part] if way else "!"
    if way == "!":
        return None
    w = ROOMS[room]["w"]
    y, x = divmod(m["at"][part], w)
    out = [(x, y)]
    for c in way.strip("-"):
        x, y = x + (c == "r") - (c == "l"), y + (c == "d") - (c == "u")
        out.append((x, y))
    return out if out[-1] == to else None


class Route:
    """what holds for one player just now. state: logic.State with what they have; flags: the bytes at where.FLAGS,
    or nothing"""
    def __init__(self, state, flags=b""):
        if not _links:
            _index()
        self.state, self.flags, self.known = state, flags, {}
        self.steps, self.later = {}, {}     # for find(): on from a point; for plan(): from Phantoon on to a treasure
        self.first = ""             # who has to be beaten on the way plan() found

    def ok(self, rule):
        if rule == "True":
            return True
        if rule not in self.known:
            if rule not in _rules:
                _rules[rule] = logic._code(rule)
            self.known[rule] = bool(self.state.ask(_rules[rule]))
        return self.known[rule]

    def _door(self, room, n):
        """what it takes to open a door from inside this room: rules"""
        _, _, _, _, _, cap, bit, kind, card = ROOMS[room]["d"][n]
        if (room, n) in ways.SHUT:
            return None
        if card and self.state["Keysanity"]:
            return [card]
        at = 0x88 + (bit >> 3)
        if not cap or bit in OPEN or at < len(self.flags) and self.flags[at] >> (bit & 7) & 1:
            return []
        if cap in CAPS:
            return [CAPS[cap]]
        if room in ways.AFTER and kind == 0:
            rule, (area, flag), _ = ways.AFTER[room]
            return [] if len(self.flags) > area and self.flags[area] & flag else [rule]
        return []

    def _air(self, room):
        """what being in the room takes"""
        return ways.WARM.get(room, ways.HOT) if ROOMS[room]["hot"] else ways.WET.get(room, "True")

    def out(self, at):
        """from a point of a room, or ZELDA, on: (the next, squares, the rules it takes)"""
        if at == ZELDA:
            return [((room, "0"), WARP, [rule]) for room, rule in ways.ENDS.items()]
        room, point = at
        found, here, part = [], spot(room, point), _parts.get(at)
        links, air = _links[room], self._air(room)
        r = ROOMS[room]
        for other in ["%d" % n for n in range(len(r["d"]))] + ["i" + k for k in r["i"]]:
            there = _parts.get((room, other))
            if other == point or there is None or part is None:
                continue
            rule = "True" if there == part else links.get((part, there))
            if rule and rule != ("False", "False"):
                a, b = here or spot(room, other) or (0, 0), spot(room, other) or here or (0, 0)
                far = abs(a[0] - b[0]) + abs(a[1] - b[1]) + 0.3
                found.append(((room, other), far, [x for x in (rule, air) if x != "True"]))
        if point[0] != "i":
            n = int(point)
            to = r["d"][n][0]
            if to:
                rules = self._door(room, n)
                if rules is not None:
                    lift = r["a"] != ROOMS[to]["a"]
                    found.append(((to, self._other(room, n)), RIDE if lift else 0.7, rules))
            if room in ways.ENDS:
                found.append((ZELDA, WARP, [ways.ENDS[room]]))
        return found

    def _other(self, room, n):
        """the door one comes out of"""
        to, _, _, x, y = ROOMS[room]["d"][n][:5]
        doors = [(k, d) for k, d in enumerate(ROOMS[to]["d"]) if d[0] == room and (to, k) != (room, n)]
        if not doors:                   # a drop: by the door that is nearest
            doors = [(k, d) for k, d in enumerate(ROOMS[to]["d"]) if (to, k) != (room, n)]
        return "%d" % min(doors, key=lambda kd: abs(kd[1][1] - x) + abs(kd[1][2] - y))[0]

    def reach(self, starts):
        """all the points one gets to from these"""
        seen, todo = set(starts), list(starts)
        while todo:
            for to, _, rules in self.out(todo.pop()):
                if to not in seen and all(map(self.ok, rules)):
                    seen.add(to)
                    todo.append(to)
        return seen

    def missing(self, rules):
        """what one lacks for these, in words: the least of it"""
        need = []
        for rule in rules:
            if not self.ok(rule):
                need += [n for n in self._need(ast.parse(rule[self.state.n] if isinstance(rule, tuple) else rule,
                                                         mode="eval").body) or () if n not in need]
        return need

    def _need(self, t):
        """the least that makes this part of a rule hold, as names; None: nothing does"""
        if isinstance(t, ast.BoolOp):
            each = [self._need(v) for v in t.values]
            if isinstance(t.op, ast.And):
                return None if None in each else list(dict.fromkeys(n for e in each for n in e))
            return min((e for e in each if e is not None), key=lambda e: (sum(map(_weight, e)), len(e)), default=None)
        if isinstance(t, ast.IfExp):
            return self._need(t.body if self._need(t.test) == [] else t.orelse)
        if isinstance(t, ast.Compare):
            left, right = t.left, t.comparators[0]
            have, want = self.state[left.id], right.value if isinstance(right, ast.Constant) else self.state[right.id]
            return [] if have >= want else ["%s %d" % (left.id, want)]
        if isinstance(t, ast.Call):
            what, k = t.func.id, t.args[0].value
            if self.state[what](k):
                return []
            if what == "Get":
                a, b = logic.REGIONS[logic.HOME[k]][1], logic.REGIONS[logic.HOME[k]][2][k]
            elif what == "Enter":
                a, b = logic.REGIONS[k][1], "True"
            else:
                return [k]
            out = [self._need(ast.parse(x[self.state.n] if isinstance(x, tuple) else x, mode="eval").body)
                   for x in (a, b)]
            return None if None in out else list(dict.fromkeys(out[0] + out[1]))
        if isinstance(t, ast.Constant):
            return [] if t.value else None
        if t.id in logic.WORDS:
            word = logic.WORDS[t.id]
            return self._need(ast.parse(word[self.state.n] if isinstance(word, tuple) else word, mode="eval").body)
        return [] if self.state[t.id] else [t.id]

    def find(self, starts, target):
        """the way to a treasure's point, with as little in it as can be that one can't do yet, then the shortest:
        [(point, the rules to get on to the next)], or None. starts: {point: how far off it is}"""
        best, back, todo = {}, {}, []
        for at, far in starts.items():
            best[at] = far
            heapq.heappush(todo, (far, at if at == ZELDA else "%d %s" % at, at))
        done = set()
        while todo:
            cost, _, at = heapq.heappop(todo)
            if at in done:
                continue
            done.add(at)
            if at == target:
                break
            if at not in self.steps:                # (once: it is asked again from every square they come to)
                self.steps[at] = on = []
                for to, far, rules in self.out(at):
                    lack = tuple(x for x in rules if not self.ok(x))
                    on.append((to, far + (LATER * self._price(lack) if lack else 0), rules))
            for to, far, rules in self.steps[at]:
                far += cost
                if to not in done and far < best.get(to, 1e9):
                    best[to], back[to] = far, (at, rules)
                    heapq.heappush(todo, (far, to if to == ZELDA else "%d %s" % to, to))
        if target not in done:
            return None
        out = [(target, [])]
        while out[-1][0] in back:
            out.append(back[out[-1][0]])
        return out[::-1]

    def plan(self, starts, target):
        """find(), but by way of Phantoon where the ship is still without power: until it is beaten most of its doors stay
        shut, and what lies in its rooms isn't there"""
        way, self.first = self.find(starts, target), ""
        (area, flag), name = ways.PHANTOON[1:]
        if not way or len(self.flags) <= area or self.flags[area] & flag:
            return way
        if not (target[0] in ways.DEAD and target != ways.THERE or any(
                rule == "Ship" or "Ship and" in str(rule) or rule == ways.PHANTOON[0] for _, rules in way for rule in rules)):
            return way
        if target not in self.later:
            flags = bytearray(self.flags)
            flags[area] |= flag
            self.later[target] = Route(self.state, bytes(flags)).find({ways.LAIR: 0}, target)
        there, on = self.find(starts, ways.LAIR), self.later[target]
        if not there or not on:
            return way
        self.first = name
        return there[:-1] + on

    def halt(self, a, b, here, to, path=None):
        """from one point of a room on to the next, with something in the way that one can't do yet -> (the squares from here
        to there, by path if that is known, (the last of them before it, exactly where it is), or None where that isn't known)"""
        room = a[0]
        climb, high, blocks = halts.HALTS.get((room, _parts[a], _parts[b]), ("", 0, ()))
        known, stop = path, None
        path = path or squares(room, here, to)
        for rule, x, y in blocks:
            if not self.ok(rule):
                at, sq = (x / 16 - .47, y / 16 - .47), (x // 16, y // 16)
                if known and sq in path:
                    k = path.index(sq)
                else:
                    path = squares(room, here, sq)
                    k = len(path) - 1
                    path += squares(room, sq, to)[1:]
                stop = k, sq
                for j in (k, k - 1):                        # (in that square: on the way out of it, or into it)
                    if 0 <= j < len(path) - 1:
                        (x0, y0), (x1, y1) = path[j:j + 2]
                        far = (at[0] - x0) * (x1 - x0) + (at[1] - y0) * (y1 - y0)
                        if (j == k and far > 0) or (j < k and far < 1):
                            stop = j, (x0 + (x1 - x0) * far, y0 + (y1 - y0) * far)
                            break
                break
        if climb and not self.ok(climb):
            n = next((n for n, (x, y) in enumerate(path) if not high >> y * ROOMS[room]["w"] + x & 1), len(path))
            if n < len(path) and (not stop or n <= stop[0]):
                stop = max(0, n - 1), path[max(0, n - 1)]
        return path, stop

    def _price(self, rules):
        if rules not in self.known:
            self.known[rules] = max(1, sum(map(_weight, self.missing(rules))))
        return self.known[rules]

    def start(self, room, square, falls=False, by=None):
        """for find(): the points nearest to a square of a room, and those one can walk to from there. falls: falls_short(),
        by: above()"""
        found = {}
        for (r, point), part in _parts.items():
            if r == room:
                at = spot(room, point)
                if at:
                    found[r, point] = abs(at[0] - square[0]) + abs(at[1] - square[1])
        near = _parts[min(found, key=lambda k: (found[k], k[1]))] if found else None
        if falls and near == _parts[room, ways.SHORT[room][0]]:
            near = _parts[room, ways.SHORT[room][1]]
        if by:
            near = _parts[room, by]
        return {k: far for k, far in found.items() if _parts[k] == near}


# nooks with a treasure whose blocks stay broken once one is in, so that they let one out again; these two don't
SPENT = {(0x9E11, "i24"), (0xC98E, "i130")}
# rooms where a rule asks for Power Bombs and no such block is in the way: a tunnel whose glass stays broken for good,
# and two of Norfair's, where it stands for a way around; and two where Bombs do too, as only the rule for Hard has it,
# and Red Tower, where who can fly gets up without any
SHIP = 0x91F8
CLEAR, HARD = {0xCEFB, 0xAF72, 0xAE74}, {0xB4AD, 0xB40A, 0xA253}
BLAST = {(0xA253, "2")}         # Red Tower's yellow door: the Power Bomb for the blocks beside it opens it too


def short(state, flags=b""):
    """the places that hold for good who has these items and runs out of Power Bombs: nothing else opens the way to the
    ship or a warp from there, and no enemy there brings new ones. [(the room to put the sign on, its square on the
    map, the squares of it all: {(area, x, y), ...})]"""
    if not state["PowerBomb"] or not state["Morph"]:
        return []
    none = logic.State(state.seed, {k: v for k, v in state.items() if k in logic.NAMES}, state.won)
    none.update(PowerBomb=0, TwoPowerBombs=0)
    full, empty = Route(state, flags), Route(none, flags)
    beaten = {rule for rule, _, _ in ways.AFTER.values()}       # (how a boss is beaten is not what is asked)
    on, back = {}, {}                                           # point -> [(the next, 1 if it takes one)], and back
    for at in list(_parts) + [ZELDA]:
        for to, _, rules in full.out(at):
            more = 0                                            # (who came by a warp can go by it)
            if at != ZELDA and to != ZELDA:
                if not all(map(full.ok, rules)):
                    continue
                if at[0] in HARD:
                    rules = [x[1] if isinstance(x, tuple) else x for x in rules]
                free = at[0] in CLEAR if at[0] == to[0] else at in BLAST
                more = int(not (free or all(empty.ok(x) for x in rules if x not in beaten)))
            on.setdefault(at, []).append((to, more))
            back.setdefault(to, []).append((at, more))
    cost, todo = {(SHIP, "0"): 0}, [((SHIP, "0"), 0)]
    while todo:                                                 # how many such things there are from each point on
        later = []
        for at, n in todo:
            if cost[at] == n:
                for was, more in back.get(at, ()):
                    if n + more < cost.get(was, 99):
                        cost[was] = n + more
                        (later if more else todo).append((was, n + more))
        todo = later

    def steps(at):
        """on from there with none left"""
        return [to for to, more in on.get(at, ()) if not more]

    def reach(at):
        seen, todo = {at}, [at]
        while todo:
            for to in steps(todo.pop()):
                if to not in seen:
                    seen.add(to)
                    todo.append(to)
        return seen
    out, known = [], set()
    for at in sorted(p for p in on if p != ZELDA):
        if at in known or not any(more and cost.get(at, 0) > cost.get(to, 99) for to, more in on[at]):
            continue
        here = {p for p in _parts if p[0] == at[0] and _parts[p] == _parts[at]}
        known |= here
        if at not in SPENT and all(p[1][0] == "i" for p in here):
            continue
        held = reach(at)
        if not any(_feeds(empty, p, steps, reach) for p in held if p != ZELDA):
            out.append((at[0], _square(at), {q for p in held if p != ZELDA for q in _squares(p, held)}))
    return out


def _feeds(route, at, steps, reach):
    """whether enemies by this point bring Power Bombs time and again: out of a pipe, or as one goes out and in again"""
    foes = ways.FOES.get(at[0], {}).get(int(_parts[at]))
    if not foes:
        return False
    if foes[1:] and route.ok(foes[1]):
        return True
    return route.ok(foes[0]) and any(to != ZELDA and to[0] != at[0] and at in reach(to) for to in steps(at))


def _square(at):
    """a point's place on its area's map: (area, x, y)"""
    r, q = ROOMS[at[0]], spot(*at)
    return (r["a"], r["x"] + q[0], r["y"] + q[1]) if q else None


def _squares(at, held):
    """what of its room is held with this point: all of it, or where not all of it is, just there"""
    if all(p in held for p in _parts if p[0] == at[0]):
        return [(ROOMS[at[0]]["a"], x + i, y) for x, y, n in cells(at[0]) for i in range(n)]
    return [q for q in (_square(at),) if q]


def cells(room):
    """the squares of its area's map a room has, in rows: [(x, y, how many)]"""
    r = ROOMS[room]
    w, h, links = r["w"], r["h"], r["l"]
    on = {tuple(at) for at in list(r["i"].values()) + [d[1:3] for d in r["d"]] if at[0] >= 0}
    for y in range(h):
        for x in range(w):
            if links[y] >> x & 1:
                on |= {(x, y), (x + 1, y)}
            if links[h + y] >> x & 1:
                on |= {(x, y), (x, y + 1)}
    out = []
    for y in range(h):
        x = 0
        while x < w:
            n = 0
            while x + n < w and (x + n, y) in on:
                n += 1
            if n:
                out.append((r["x"] + x, r["y"] + y, n))
            x += n + 1
    return out


ASIDE = .2                                          # how far from a square's middle a line lies that has another beside it
# the rooms that the game's map draws as slopes: the middle of each, in squares of the room, from where it starts to its end
SLOPES = {0x990D: ((4.5, 0), (.5, 2)), 0xA923: ((2.5, 0), (6.5, 2))}
_slopes = {}


def slope(area, x, y):
    """the slope a square of an area's map lies on, as its two ends there, or None"""
    if not _slopes:
        for key, ends in SLOPES.items():
            r = ROOMS[key]
            a, b = sorted(q[0] for q in ends)
            for sx, sy in shape(key):
                if a < sx < b:
                    _slopes[r["a"], r["x"] + sx, r["y"] + sy] = tuple((r["x"] + u, r["y"] + v) for u, v in ends)
    return _slopes.get((area, x, y))


def middle(area, x, y):
    """where a way goes through that square: its middle, or the slope's"""
    ends = slope(area, x, y)
    if not ends:
        return x, y
    (x0, y0), (x1, y1) = ends
    return x, y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def hairpins(cells):
    """where a way turns round and goes back over the squares it came by, in a row -> {the step from square k to the next:
    how far aside its line is drawn (x, y)}: so one sees two lines there, out and back, that don't cross where they part"""
    aside = {}
    go = [(c - a, d - b) for (a, b), (c, d) in zip(cells, cells[1:])]
    for k in range(1, len(go)):
        x, y = go[k]
        if go[k - 1] != (-x, -y) or not x and not y:
            continue
        n = 1                                       # how many steps are gone out and back
        while k - n - 1 >= 0 and k + n < len(go) and go[k + n] == (x, y) and go[k - n - 1] == (-x, -y):
            n += 1
        on, off = go[k + n] if k + n < len(go) else (0, 0), go[k - n - 1] if k - n > 0 else (0, 0)
        # (back on the side it leaves to, or not on the one it came from)
        side = on[1] + on[0] if (on[0] == 0) != (x == 0) and on != (0, 0) else 0
        side = side or (off[1] + off[0] if (off[0] == 0) != (x == 0) and off != (0, 0) else 0) or -1
        for j in range(n):
            for step, far in ((k + j, side * ASIDE), (k - 1 - j, -side * ASIDE)):
                aside[step] = (0, far) if x else (far, 0)
    return aside


def course(area, cells):
    """a way through these squares -> for each of them its points: those on a slope have a third part, and between two
    such it goes straight"""
    out, last, aside = [], None, hairpins(cells)
    for k, (x, y) in enumerate(cells):
        ends, now = slope(area, x, y), []
        if k and ends != last:                      # onto it or off it, at the nearer end
            now += [min(e, key=lambda q: abs(q[0] - (x if e is last else cells[k - 1][0]))) + (1,) for e in (last, ends) if e]
        if ends:
            now.append(middle(area, x, y) + (1,))
        else:
            by, to = aside.get(k - 1, (0, 0)), aside.get(k, (0, 0))
            if 0 < k < len(cells) - 1 and (cells[k - 1][0] == x) != (cells[k + 1][0] == x):     # (a corner: one point)
                by = to = by[0] + to[0], by[1] + to[1]
            for dx, dy in (by, to):
                if (x + dx, y + dy) not in now:
                    now.append((x + dx, y + dy))
        out.append(now)
        last = ends
    return out


class Leg:
    """what of a way lies on one map. area: None in Zelda's worlds; cells: the squares of the area's map one goes
    through; stop: which of them one gets no further than, or None, and mark, about where what is in the way lies;
    free: whether one gets here at all; room, to: where it leaves the map, and the room it comes to (0: Zelda's
    worlds), or None, None at its end"""
    def __init__(self, area, free):
        self.area, self.free, self.cells = area, free, []
        self.stop = self.mark = self.room = self.to = None
        self.at = None              # exactly where that is, between this square and the next, where it is known


def _straight(route, way):
    """a way without the points of a room that one only comes by, where nothing is missing between them"""
    out = []
    for k, (at, rules) in enumerate(way):
        if out and at != ZELDA and out[-1][0] != ZELDA and k + 1 < len(way) and out[-1][0][0] == at[0] == way[k + 1][0][0] and \
                all(map(route.ok, list(out[-1][1]) + list(rules))):
            out[-1] = out[-1][0], list(out[-1][1]) + list(rules)
        else:
            out.append((at, rules))
    return out


def legs(route, way, room=0, square=None, part=None):
    """-> (the Legs of a way that find() found, what is missing where it stops, in words, or None).
    room, square, part: where the player is, in Super Metroid, and part_at()"""
    out, lack, way = [], None, _straight(route, way)
    here, there = room and tuple(square), False
    if here and way[1:] and way[0][0][0] == way[1][0][0] == room and not \
            [x for x in way[0][1] if not route.ok(x)]:
        way = way[1:]                               # (straight to the first way out)
    elif here and way[1:]:
        there = way[0][0][0] == way[1][0][0] == room    # (something is in the way to it, but no other point is on it)
    for k, (at, rules) in enumerate(way):
        last = way[k - 1][0] if k else None
        area = None if at == ZELDA else ROOMS[at[0]]["a"]
        if not out or area != out[-1].area:
            if out:
                out[-1].room, out[-1].to = (None if last == ZELDA else last[0]), (0 if at == ZELDA else at[0])
            out.append(Leg(area, lack is None))
        leg = out[-1]
        if at != ZELDA:
            r = ROOMS[at[0]]
            to = spot(*at)
            path = [to] if to else []
            if last not in (None, ZELDA) and last[0] != at[0]:      # through a door, to where it lets one out
                x, y = ROOMS[last[0]]["d"][int(last[1])][3:5]
                here, room = (min(max(x, 0), r["w"] - 1), min(max(y, 0), r["h"] - 1)), at[0]
            start, known = here, None
            if last not in (None, ZELDA) and not (there and k == 1):    # (from the point before, or the door they come out of)
                part = LINES.get(at[0], {"of": {}})["of"].get((last if last[0] == at[0] else at)[1])
            elif last == ZELDA:
                part = None
            if there and not k:
                path = [here]
            elif here and at[0] == room:            # from where they stand, or the last point in this room
                known = line(room, part, at[1]) if to else None
                if known and known[0] != here:      # (a door can lie a square from where one comes out of it)
                    known = squares(room, here, known[0])[:-1] + known
                path = known or (squares(room, here, to) if to else [here])
            here, room = path[-1] if path else None, at[0]
            halt = None
            if here and to and leg.stop is not None and leg.mark is None and last != ZELDA and last[0] == at[0]:
                path, halt = route.halt(last, at, start, to, known)
            if halt and (k == 1 or way[k - 2][0] != ZELDA and way[k - 2][0][0] == at[0]):
                n, most = 0, min(halt[0], len(leg.cells) - 1)   # (the point before was only one to come by: not there and back)
                while n < most and (r["x"] + path[n + 1][0], r["y"] + path[n + 1][1]) == leg.cells[-2 - n]:
                    n += 1
                if n:
                    del leg.cells[-n:]
                    path, halt = path[n:], (halt[0] - n, halt[1])
            if halt:
                leg.stop, leg.at = len(leg.cells) - 1 + halt[0], (r["x"] + halt[1][0], r["y"] + halt[1][1])
                leg.mark = leg.stop
            if leg.stop is not None and leg.mark is None:       # (what is in the way there is somewhere between)
                leg.mark = leg.stop + (len(path) if last != ZELDA and last[0] == at[0] else 0) // 2
            path = [(r["x"] + x, r["y"] + y) for x, y in path]
            leg.cells += path[1:] if leg.cells and path and path[0] == leg.cells[-1] else path
        if lack is None:
            bad = [x for x in rules if not route.ok(x)]
            if bad:
                lack, leg.stop = words(route.missing(bad)), max(0, len(leg.cells) - 1)
                if at != ZELDA and route._air(at[0]) in bad:
                    leg.mark = leg.stop             # (not a step into the heat)
    for leg in out:
        if leg.stop is not None:
            leg.mark = min(len(leg.cells) - 1, leg.stop if leg.mark is None else leg.mark)
    return out, lack


def _weight(name):
    """how much one would rather look for something else: many tanks, and what is not Metroid's, are far"""
    word, _, n = name.partition(" ")
    return int(n or 1) if word in ("Energy", "Tokens") else 1 if word in WORDS else 3


# what the rules' names are called on the panel
WORDS = {"PowerBomb": "Power Bombs", "Missile": "Missiles", "Super": "Super Missiles", "Morph": "Morph Ball",
         "Bombs": "Bombs", "SpeedBooster": "Speed Booster", "HiJump": "Hi-Jump Boots", "SpaceJump": "Space Jump",
         "ScrewAttack": "Screw Attack", "SpringBall": "Spring Ball", "Varia": "Varia Suit", "Gravity": "Gravity Suit",
         "Grapple": "Grappling Beam", "Ice": "Ice Beam", "Wave": "Wave Beam", "Plasma": "Plasma Beam",
         "Charge": "Charge Beam", "TwoPowerBombs": "10 Power Bombs"}


def words(need):
    """what one lacks, as a list in a sentence"""
    out = []
    for name in need:
        word, _, n = name.partition(" ")
        if word == "Energy":
            out.append("%s Energy Tank%s" % (n, "s" * (n != "1")))
        elif word == "Tokens":
            out.append("%s bosses beaten" % n)
        elif word.startswith("Card"):
            out.append(game.ITEMS[0xD0 + logic.CARDS.index(word)])
        else:
            out.append(WORDS.get(word, word))
    return ", ".join(out[:-1]) + (" and " if out[1:] else "") + out[-1] if out else ""
