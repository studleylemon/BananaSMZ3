"""Who should look where next: the places a player can get to now, with what samus.link's playthrough takes in the step
they are at, and nothing of a later one. By the spoiler log and what samus.link and the running game tell of what is taken."""
import collections
import json

from . import game, logic, net

Hint = collections.namedtuple("Hint", "world place owner sure step")      # a player, a location's id, whose item lies
#   there; sure: it is known that it is still there; step: which of the playthrough's takes it
_KINDS = {"CrystalBlue": "Crystal", "PendantNonGreen": "Pendant"}
_KEYS = {"Missile": 5, "Super": 5, "PowerBomb": 5}


def held(count):
    """items, counted by game.ITEM_KEYS' names -> what logic.State asks for"""
    c = count
    out = dict(c, Energy=c["ETank"] + c["ReserveTank"], Glove=c["ProgressiveGlove"], Mitt=c["ProgressiveGlove"] > 1,
               Sword=c["ProgressiveSword"], MasterSword=c["ProgressiveSword"] > 1, Shield=c["ProgressiveShield"],
               TwoPowerBombs=c["PowerBomb"] > 1)
    return out


def more(have, name):
    """an inventory() with one more item in it"""
    to = {"ETank": "Energy", "ReserveTank": "Energy", "ProgressiveGlove": "Glove", "ProgressiveSword": "Sword",
          "ProgressiveShield": "Shield"}.get(name, name)
    out = dict(have)
    out[to] = out.get(to, 0) + _KEYS.get(to, 1)
    out.update(Mitt=out.get("Glove", 0) > 1, MasterSword=out.get("Sword", 0) > 1,
               TwoPowerBombs=out.get("PowerBomb", 0) > 5)
    return out


def seed_of(world, state, settings):
    """a player's logic.Seed, from samus.link's worldState and settings"""
    s = logic.Seed()
    try:
        options = json.loads(settings or "{}")
    except ValueError:
        options = {}
    s.hard, s.keysanity = options.get("smlogic") == "hard", options.get("keyshuffle") == "keysanity"
    s.medallions, s.tower = tuple(state["medallions"]), state["towerCrystals"]
    s.tourian = state["tourianBossTokens"]
    s.prizes = {r: "Token" if p.startswith("Boss") else _KINDS.get(p, p)
                for r, p in zip(logic.BOSSES, state["rewards"])}
    return s


class _World:
    """a player as far as one can tell"""
    def __init__(self, seed, own, got):
        """own: location -> the item's name, for what lies there for themselves; got: what others sent them"""
        self.seed, self.own, self.got, self.known = seed, own, got, {}
        self.can, self.have = self.reach()          # with all of their own that they can get to
        self.sure = self.can                        # and with what they have without a doubt
        self.has = set()                            # their own that is

    def prove(self, sent, ids):
        """which of these of their own they must have: they were where one only gets with it"""
        sent = {i for i in sent if i in self.can}
        self.has = {i for i in ids if sent - self.reach(lambda n: n != i, sent)[0]} if sent else set()
        self.sure = self.reach(self.has.__contains__)[0]

    def suppose(self, sent, when, mine):
        """who sent things from a later step has most likely been through the earlier ones: their own there count as
        found. when: a location of theirs -> its step; mine: (step, name) of all that is for them"""
        left, far, had = {i for i in sent if i in self.can}, 0, None
        for n in range(max((n for n, _ in mine), default=-1) + 2):
            if not left:
                break
            have = [k for step, k in mine if step < n]
            if len(have) == had:
                continue
            had = len(have)
            # (with the keys the playthrough doesn't speak of)
            now = _World(self.seed, {i: k for i, k in self.own.items() if "Key" in k and when[i] is None},
                         collections.Counter(have)).can
            if left & now:
                left, far = left - now, n
        self.has |= {i for i in self.own if when[i] is not None and when[i] < far}
        self.sure = self.reach(self.has.__contains__)[0]

    def reach(self, takes=lambda i: True, enough=None):
        """takes: whether they take what lies there for them; enough: no need to look on once they get to all of these
        -> (locations, inventory)"""
        have, seen = collections.Counter(self.got), set()
        while True:
            key = frozenset(have.items())           # (many a time it is the same they have)
            if key not in self.known:
                self.known[key] = logic.State(self.seed, held(have)).all()
            can = self.known[key]
            new = [i for i in can - seen if i in self.own and takes(i)]
            seen |= can
            if not new or enough and enough <= can:
                return can, held(have)
            have.update(self.own[i] for i in new)

    def gain(self, name):
        return len(logic.State(self.seed, more(self.have, name)).all() - self.can)


def steps_of(locations, spheres, worlds):
    """(world, location) -> when samus.link's own playthrough takes it, or None"""
    names = {w["world"]: w["name"] for w in worlds}
    step = {}
    for n, sphere in enumerate(spheres):
        for k in sphere:
            step.setdefault(k, n)
    # (a one-player seed's names nobody)
    return {(l["worldId"], l["locationId"]): step.get("%s (%s)" % (l["locationName"], names.get(l["worldId"])),
                                                      step.get(l["locationName"]) if len(names) < 2 else None)
            for l in locations}


def needed(locations, spheres, states, worlds):
    """the playthrough takes all that can help; of that, what it can't do without: from its end on, whatever all the
    later steps and bosses go without is left out -> {(world, location)}"""
    when, by = steps_of(locations, spheres, worlds), {}
    for l in locations:                             # by whom it is for
        name = game.ITEM_KEYS.get(l["itemId"], "")
        if name:
            by.setdefault(l["itemWorldId"], []).append(((l["worldId"], l["locationId"]), name))
    seeds = {w["world"]: seed_of(w["world"], states[w["world"]], w["settings"]) for w in worlds if w["world"] in states}
    for w, seed in seeds.items():
        seed.keys = {k[1]: name for k, name in by.get(w, ()) if k[0] == w and "Key" in name}
    keep, end = {k for k, n in when.items() if n is not None}, len(spheres)

    def state(w, step):
        """what w can do before that step, with the keys in reach that it doesn't speak of"""
        have = collections.Counter(name for k, name in by.get(w, ()) if when[k] is not None and when[k] < step and
                                   k in keep)
        keys = {k[1]: name for k, name in by.get(w, ()) if k[0] == w and when[k] is None and "Key" in name}
        while True:
            s = logic.State(seeds[w], held(have))
            new = [i for i in keys if s.get_(i)]
            if not new:
                return s
            have.update(keys.pop(i) for i in new)

    def does(s, what):
        return s.get_(what) if isinstance(what, int) else s.beat(what)
    goals = {}                                      # (world, step) -> what one must get at by then
    for w in seeds:
        s = state(w, end)
        goals[w, end] = [b for b in logic.BOSSES if s.beat(b)]
    for step in range(end - 1, -1, -1):
        for w in seeds:
            for k, _ in by.get(w, ()):
                if when[k] == step:
                    keep.discard(k)
                    if any(not does(s, what) for t in range(step + 1, end + 1) if goals.get((w, t))
                           for s in (state(w, t),) for what in goals[w, t]):
                        keep.add(k)
        for w in seeds:
            s = state(w, step)
            goals[w, step] = [i for v, i in keep if v == w and when[v, i] == step and s.get_(i)]
    return keep


def find(locations, spheres, states, worlds, events, me, inv=None, can=None, done=(), need=None, suppose=True):
    """-> the Hints for the step they are at, the best first. locations, spheres, states: the spoiler log's; worlds: a
    Room's; events: all the ITEM_FOUND ones; me: this player's world, with their inventory(), what they can get now and what they have; need: needed();
    suppose: what the others found for themselves in steps they are past counts as taken, while there is better to say"""
    items = {(l["worldId"], l["locationId"]): (l["itemWorldId"], game.ITEM_KEYS.get(l["itemId"], ""))
             for l in locations}
    names = {w["world"]: w["name"] for w in worlds}
    when = steps_of(locations, spheres, worlds)
    if need is None:
        need = needed(locations, spheres, states, worlds)
    taken = {(me, i) for i in done}
    got = {w: collections.Counter() for w in names}
    for e in events:
        if e["type"] != net.ITEM_FOUND or e["location"] < 0 or e["from"] not in names:
            continue                                # (-1: one sent a second time)
        i = e["location"]
        at = e["from"], (i - 0x8000) // 8 + 256 if i >= 0x8000 else i // 8
        if at in items and at not in taken or at[0] == me:
            taken.add(at)
        if e["to"] in got and e["to"] != e["from"]:
            got[e["to"]][game.ITEM_KEYS.get(e["item"], "")] += 1
    players = {}
    for w in names:
        if w not in states:
            continue
        seed = seed_of(w, states[w], next(q["settings"] for q in worlds if q["world"] == w))
        own = {i: k for (v, i), (o, k) in items.items() if v == o == w}
        seed.keys = {i: k for i, k in own.items() if "Key" in k}
        p = players[w] = _World(seed, own, got[w])
        if w == me and inv is not None:             # (of this one the game tells)
            p.have = dict(inv)
            p.can = p.sure = logic.State(seed, p.have).all() | set(can or ())
        else:
            p.prove({i for v, i in taken if v == w}, [i for i in own if when[w, i] is not None])
            if suppose:
                p.suppose({i for v, i in taken if v == w}, {i: when[w, i] for i in own},
                          [(when[k], name) for k, (o, name) in items.items() if o == w and name and when[k] is not None])
    # what of the playthrough is still to be taken, and the step they are at: the first with such in it
    known = lambda w, owner: w != owner or w == me  # (what they found for themselves nobody is told)
    left = [(when[k], k) for k, (owner, name) in items.items() if k in need and k not in taken and name and
            k[0] in players and owner in players and (known(k[0], owner) or k[1] not in players[k[0]].has)]
    there = [(n, k) for n, k in left if k[1] in players[k[0]].can]
    firm = [n for n, k in there if known(k[0], items[k][0])]
    now = min(firm or [n for n, _ in there], default=None)
    # one who may not have got as far may lack something of their own from before
    behind = {k[0] for n, k in there if n == now and k[1] not in players[k[0]].sure}
    gains, out = {}, []
    for n, (w, i) in there:
        p, (owner, name) = players[w], items[w, i]
        if n != now and not (n < now and w in behind and i in p.sure):
            continue
        sure = known(w, owner)
        if not sure:
            gain = len(p.can - p.reach(lambda k: k != i)[0])
        else:
            if (owner, name) not in gains:
                gains[owner, name] = players[owner].gain(name)
            gain = gains[owner, name]
        # first what is there and in reach for certain, then what is if they have all of their own, then that
        out.append(((not sure, i not in p.sure, not gain, owner != me, -gain, n, w, i), Hint(w, i, owner, sure, n)))
    out = [h for _, h in sorted(out)]
    if suppose and not any(h.sure for h in out):    # nothing for certain: they may have missed something after all
        out += [h for h in find(locations, spheres, states, worlds, events, me, inv, can, done, need, False)
                if h not in out]
    return out
