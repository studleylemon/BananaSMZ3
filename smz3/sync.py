"""One seed: its players, its events, and the mailbox between the running game and samus.link.

The rule that keeps save states and rewind safe: the game's own save RAM says how many items
it has been given (RECV_WPTR), and the session's list says how many it is owed. Going back to
an older state lowers the first, and the missing items are simply written again. The other way
round, an item sent twice after a rewind is refused by the server, which knows its place."""
import calendar
import collections
import functools
import json
import struct
import threading
import time

from . import camp, ending, game, hands, logic, net, where, zebes

POLL = 3.0          # seconds between looks at the session
TICK = 0.25         # and at the game's memory
AT_ONCE = 4         # items one may take between two looks; more are a save that was loaded
ALARM = 1.2         # a boss's word holds that long, should the next one not come
FOE = 1.0           # so long a boss may be out of sight
STILL = 2.0         # so long the ground may seem to stay where it is while it shakes
WALK = 0.06         # and at where the player is, while the map shows


STAMP = "%m/%d/%Y %H:%M:%S"     # the service's times, in UTC


@functools.lru_cache(4096)
def moment(stamp):
    """one of them in seconds; None: it isn't one"""
    try:
        return calendar.timegm(time.strptime(stamp[:19], STAMP))
    except ValueError:
        return None


def whose(name):
    return name + ("'" if name[-1:] in "sS" else "'s")


class News(str):
    """an item on its way, as the status line has it. item: its number; head: what the fanfare says above its name;
    mine: it is for this player"""
    def __new__(cls, text, item, head, mine=True):
        self = super().__new__(cls, text)
        self.item, self.head, self.mine = item, head, mine
        return self


def progress(g):
    """-> (how much of a kept game is found, in percent, or None where that isn't known;
    whether each of [Super Metroid, A Link to the Past] is beaten)"""
    end, got = g.get("end"), g.get("got")
    if got is None and end:                         # (games from before that was kept)
        got = sum(int(p.split("/")[0]) for p in end["places"])
    elif got is None and "own" in g and g["seed"].get("mode") != "multiworld":
        got = len({o[1] for o in g["own"]})
    return None if got is None else min(100, 100 * got // len(game.LOCATIONS)), \
        [True, True] if end else g.get("beat") or [False, False]


class Room:
    def __init__(self, store, guid, changed=lambda: None):
        self.store, self.guid, self.changed = store, guid, changed
        self.g = store.games.setdefault(guid, {})
        self.token = None
        self.world = self.g.get("world")
        self.worlds = self.g.get("worlds", [])
        self.seed = self.g.get("seed", {})
        self.events = {}
        self.others = {}                    # items between other players, for the Activity page
        self.owed = [e for e in self.g.get("owed", [])]     # [event id, from world, item id], in delivery order
        self.owed_ids = {o[0] for o in self.owed}
        self.online = False
        self.error = ""
        self.game_error = ""
        self.new_chat = 0
        self.items = None                   # game.read_items()'s answer
        self.checks = None
        self.rules = None                   # logic.read_seed()'s answer, for the running game
        self.reach = None                   # logic.reach()'s: what they can get now, and after a boss
        self.player = None                  # logic.now()'s, for the ways there
        self.counted = None
        self.quarter = None                 # of a room of Zelda's, the one they stand in: (room, its bit in "been")
        self.stepped = threading.Event()    # they went into another one
        self.crossing = None                # another world they are on their way to: "s", "z", "light", "dark" or, by
        # elevator or tunnel, a key of zebes.RIDES, or voyage.STARTS'; "bird": by the flute; "": to none after all
        self._race = None, False            # (the worlds it was looked up in, race's answer)
        self.flies, self.flown = False, None    # the flute's bird takes them; from where
        self.calls = False                  # it would come if it was called now
        self.glass = "", 0, 0               # of the Glass Tunnel's glass, what glass.look() says; since when
        self.shuts = None                   # leaving a place: since when, and the next room, or None: in a circle
        self.dark = False                   # Link is in the Dark World, or was when he was last seen
        self.ride = None                    # the elevator's room or the door they are leaving by
        self.place = None                   # the world or area they were seen in last, as crossing has it
        self.leap, self.leapt = False, None     # a state or a new start may have moved them; the loads of the last told
        self.flag = False                   # the game's own word for the Dark World
        self.about = None                   # (states loaded, the game, Zelda's world) when last looked
        self.credits = None                 # while they roll: this game's g["end"]
        self.mail = None
        self.trouble_at = 0.0               # since when the game hasn't answered
        self.moved = self.changed           # called when only the player did
        self.where_at, self.asking = 0, 0.0     # when they were seen there; the seconds an answer takes
        self.square, self.again = None, 0   # of Metroid's map: the last one, and how often to ask what they have seen
        self.strolled = False               # there is more of that than the disk has
        self.saved_at = 0.0
        self.menu_at = None                 # since when the game is at its own menu, or before it: nobody plays there
        self.idles, self.entered = False, 0     # nobody plays since that menu showed; when last they went from it into the game
        self.resting = None                 # where.OVER or PICK, while the game is at that screen
        self.rests_at = 0.0                 # since when that is so, or isn't
        self.where = None                   # where.read()'s answer; the last one while there is none
        self.outdoors = None                # the last one on the world's map
        self._side = None                   # (not known yet: g["side"] is the one they were in when last seen)
        self.watched = False                # the map shows
        self.alarm = None                   # when last a boss kept them waiting
        self.foe = None                     # the great one they are up against: [name, what it does, since when, last seen]
        self.people = None                  # folk.Folk, once the game's file is read
        self.glance = None                  # all that was read at the last look, if it was more than where they are
        self.meets = False                  # somebody is in the room
        self.hearts, self.healed = None, None       # as where.ask() tells it; the fairy that healed them, and when
        self.gates = None                   # the doors of the room they are in: (which, those open, whether its floor is bombed)
        self.grabbed = None                 # since when the hand from the ceiling has them
        self.fish = None                    # the catfish, as where.ask() tells it
        self.portal = None                  # where the mirror's portal is on the Light World
        self.starts = None                  # where they are about to begin in Zelda: (world, x, y), one of where.STARTS
        self.hand = None                    # what Link is to hold once they are back in Zelda: (item, emu.loads as it was told)
        self.latched = False                # a Metroid has Samus
        self.snakes = None                  # bosses.snakes()'s answer, and when
        self.fallen = None                  # the last one that went down: (name, when)
        self.shakes, self.still = 0.0, (0, 0)       # when last the ground moved; how far it is off
        self.handed = None                  # what the sleeper under the bridge gave them, as they got it: (its number, when)
        self.under = None                   # where.under()'s answer, and when: the sleeper's place, and the way there
        self.prized = None                  # the bosses' prizes they had at the last look
        self.prizes = collections.deque(maxlen=8)       # and new ones: "pendant", "crystal" or "token", and its bit
        self.unanswered = ""                # the last thing that went wrong with asking where they are
        self.news = collections.deque(maxlen=200)       # items found, said once each on the panel
        self.told = set()
        self.seen = self.had = None         # what is taken in the game: at the last look, and at the last two
        self.ran_out = False                # they have just used their last Power Bomb: for the panel to say so once,
                                            # where they need one
        self.loads = 0                      # states loaded, at the last look
        self.polled = False
        self.linked = False                 # the running game is this seed and this player
        self.emu = None
        self.on_message = lambda text: None
        self.wake = threading.Event()
        self.closed = False
        self.loops = set()
        self.login_lock = threading.Lock()
        self.mail_lock = threading.Lock()

    @property
    def waking(self):
        """a boss comes, changes or goes down just now, and they have to wait for it"""
        at = self.alarm                     # (another thread sets it)
        return at is not None and time.monotonic() - at < ALARM

    @property
    def shaking(self):
        """the ground rumbles: how far, to the side and down. (It goes to and fro all the time: what stays isn't that)"""
        return self.still if self.still != (0, 0) and time.monotonic() - self.shakes < STILL else None

    @property
    def side(self):
        """the game the player is in, "z" or "s"; the last one while they are on their way; None: not known"""
        if self.where:
            self._side = self.where["g"]
        return self._side

    @property
    def race(self):
        """whether it is a race seed: then the app helps with nothing the others wouldn't have"""
        if self._race[0] is not self.worlds:
            self._race = self.worlds, any('"race":"true"' in (w.get("settings") or "").replace(" ", "").lower()
                                          for w in self.worlds)
        return self._race[1]

    @property
    def spent(self):
        """whether they are in Super Metroid with none left of the Power Bombs they found, and no Bombs either: the app has
        more, but not in a race"""
        it = self.items
        return bool(it and it.get("game") == "sm" and it.get("out") and not it["have"].get("bombs") and not self.race)

    @property
    def multiworld(self):
        return self.seed.get("mode", "multiworld") == "multiworld"

    @property
    def joined(self):
        return bool(self.g.get("client")) if self.multiworld else True

    def name(self, world):
        if world == -1:
            return "samus.link"
        for w in self.worlds:
            if w["world"] == world:
                return w["name"]
        return "Player %d" % (world + 1)

    def _keep(self):
        self.g.update(world=self.world, worlds=self.worlds, seed=self.seed, owed=self.owed)
        self.store.save()

    # -- joining ---------------------------------------------------------

    def refresh(self):
        """The seed and its players, without joining."""
        if self.multiworld:
            try:
                s = net.get_session(self.guid)
                self.seed = {k: v for k, v in s["seed"].items() if k != "worlds"}
                self.worlds = s["seed"]["worlds"]
                self.error = ""
                self._keep()
                self.changed()
                return
            except net.NetError as e:
                # a one-player seed has no session
                if e.code is None or "mode" in self.seed:
                    raise
        d = net.seed(self.guid)
        if d.get("gameId") != "smz3":
            raise net.NetError("That seed isn't an SMZ3 game")
        self.seed = {"id": d.get("id", 0), "guid": d["guid"], "number": d["seedNumber"], "hash": d["hash"],
                     "players": d["players"], "mode": d["mode"], "game": d.get("gameName", ""),
                     "version": d["gameVersion"]}
        self.worlds = [{"id": w["id"], "guid": w["guid"], "world": w["worldId"], "name": w["player"],
                        "settings": w["settings"], "state": 0} for w in d["worlds"]]
        if not self.multiworld:
            self.world = 0
        self._keep()
        self.changed()

    def join(self, world):
        p = net.register(self.guid, world)
        self.token, self.world = p["token"], p["world"]
        self.g["client"] = p["client_guid"]
        self._keep()
        self.changed()

    def login(self, stale=None):
        with self.login_lock:
            if self.token and self.token != stale:
                return self.token
            client = self.g.get("client")
            if not client:
                raise net.NetError("You aren't in this game any more")
            p = net.login(self.guid, client)
            self.token, self.world = p["token"], p["world"]
            return self.token

    def ask(self, fn, *args):
        """fn(token, *args); a token replaced since (another login) is renewed once."""
        token = self.token or self.login()
        try:
            return fn(token, *args)
        except net.NetError as e:
            if "not registered" not in str(e):
                raise
            return fn(self.login(stale=token), *args)

    def leave(self):
        self.ask(net.unregister)
        self.token = None
        self.g.pop("client", None)
        self._keep()

    def patch(self):
        if self.multiworld:
            data = self.ask(net.get_patch)
        else:
            import base64
            d = net.seed(self.guid)
            data = base64.b64decode(d["worlds"][0]["patch"])
        if not data:
            raise net.NetError("samus.link sent an empty patch")
        return data

    # -- the session's side ----------------------------------------------

    def start(self):
        # (once each: the player may leave and join again)
        for loop in (self._net_loop, self._game_loop, self._where_loop):
            if loop.__name__ not in self.loops and (loop != self._net_loop or self.multiworld and self.joined):
                self.loops.add(loop.__name__)
                threading.Thread(target=loop, daemon=True).start()

    def close(self):
        self.closed = True
        self.wake.set()
        if self.multiworld and self.token:
            try:
                net.update_player(self.token, net.DISCONNECTED)
            except net.NetError:
                pass

    def _net_loop(self):
        wait = POLL
        while not self.closed:
            if not self.joined:
                self.wake.wait(wait)
                self.wake.clear()
                continue
            try:
                self.poll()
                wait = POLL
                if not self.online or self.error:
                    self.online, self.error = True, ""
                    self.changed()
            except net.NetError as e:
                if self.online or str(e) != self.error:
                    self.online, self.error = False, str(e)
                    self.changed()
                wait = min(wait * 1.6, 30)
            except Exception as e:      # (one bad answer must not end the item exchange)
                self.online, self.error = False, "Unexpected answer (%s)" % type(e).__name__
                self.changed()
            self.wake.wait(wait)
            self.wake.clear()

    def state(self):
        return net.PLAYING if self.linked else net.READY

    def poll(self):
        # the oldest unconfirmed event on: its confirmation shows up too
        open_ids = [e["id"] for e in self.events.values() if not e["confirmed"]]
        after = min(open_ids) if open_ids else max(self.events) + 1 if self.events else 0
        first, back = not self.polled, self.g.get("polled")     # (back: played before, items may have come since)
        state = self.state()
        if state != getattr(self, "_told", None) or time.monotonic() - getattr(self, "_told_at", 0) > 60:
            self.ask(net.update_player, state)
            self._told, self._told_at = state, time.monotonic()
        worlds, events = self.ask(net.get_report, self.seed["id"], after, self.world)
        dirty = False
        if worlds and worlds != self.worlds:
            self.worlds = worlds
            dirty = True
        for e in sorted(events, key=lambda e: e["id"]):
            old = self.events.get(e["id"])
            if old == e:
                continue
            self.events[e["id"]] = e
            dirty = True
            if old is None and not first:
                if e["type"] == net.CHAT and e["from"] != self.world:
                    self.new_chat += 1
                    self.on_message("%s: %s" % (self.name(e["from"]), e["message"]))
            if old is None:
                self.tell(e, first and not (back and e["to"] == self.world and e["id"] not in self.owed_ids))
        self.polled = True
        if not back:
            self.g["polled"] = dirty = True
        if self._owe():
            dirty = True
        if dirty:
            self._keep()
            self.changed()

    def tell(self, e, quiet=False):
        """An item found by or for this player, for the panel's status line"""
        if e["type"] != net.ITEM_FOUND or e["id"] in self.told or self.world not in (e["to"], e["from"]):
            return
        self.told.add(e["id"])
        if quiet or e["to"] == e["from"]:
            return
        if e["from"] == self.world and "location" in e and game.index_location(e["location"]) == camp.LOCATION:
            self.handed = e["item"], time.monotonic()
        item = game.item_name(e["item"])
        if e["to"] == self.world:
            text, head = "%s found your %s" % (self.name(e["from"]), item), self.name(e["from"]) + " found your"
        else:
            text, head = "You found %s %s" % (whose(self.name(e["to"])), item), "Sent to " + self.name(e["to"])
        self.news.append(News(text, e["item"], head, e["to"] == self.world))

    def _owe(self):
        """New items for this player onto the end of the delivery list, whose order never changes."""
        new = [e for i, e in sorted(self.events.items())
               if e["type"] == net.ITEM_FOUND and e["to"] == self.world and i not in self.owed_ids]
        with self.mail_lock:
            for e in new:
                self.owed.append([e["id"], e["from"], e["item"]])
                self.owed_ids.add(e["id"])
        return bool(new)

    def poll_others(self):
        """What the other players found for each other (the report covers one player at a time)."""
        for w in self.worlds:
            if w["world"] == self.world:
                continue
            got = self.others.get(w["world"], {})
            open_ids = [i for i, e in got.items() if not e["confirmed"]]        # (looked at again till they arrived)
            after = min(open_ids) if open_ids else max(got) + 1 if got else 0
            _, events = self.ask(net.get_report, self.seed["id"], after, w["world"], (net.ITEM_FOUND,))
            got.update({e["id"]: e for e in events})
            self.others[w["world"]] = got
        self.changed()

    def activity(self):
        """all there is to tell, the latest first: the session's events, what the others found for each other, and
        what this player found for themselves"""
        ev = {}
        for got in list(self.others.values()):
            ev.update(got)
        ev.update(self.events)                  # (the fresher ones)
        rows, last = [], 0
        for i in sorted(ev):                    # (in the server's order, whatever their times say)
            last = max(last, moment(ev[i]["time"]) or 0)
            rows.append((last, ev[i]))
        rows += [(int(at), {"id": -1 - n, "type": net.ITEM_FOUND, "from": self.world, "to": self.world, "item": item,
                            "location": game.location_index(loc), "message": "", "confirmed": True,
                            "time": time.strftime(STAMP, time.gmtime(at)) if at else ""})
                 for n, (at, loc, item) in enumerate(self.g.get("own", ()))]
        return [e for _, e in sorted(rows, key=lambda r: r[0])][::-1]

    def chat(self, text):
        e = self.ask(net.send_event, net.CHAT, self.world, -1, 0, 0, -1, text, True)
        if e["id"]:
            self.events[e["id"]] = e
        self.changed()
        self.wake.set()

    def resend(self, event):
        self.ask(net.send_event, net.ITEM_FOUND, self.world, event["to"], event["item"], -1, -1,
                 "RESENT: " + game.item_name(event["item"]), False)
        self.wake.set()

    def vote(self, world):
        self.ask(net.send_event, net.FORFEIT_VOTE, self.world, world, -1, -1, -1, "", True)
        self.wake.set()

    # -- the game's side -------------------------------------------------

    def attach(self, emu, chest_table, rules=None):
        self.checks = game.checks_for(chest_table)
        self.rules = rules
        self.seen = self.had = None
        self.items = self.reach = self.player = self.counted = self.quarter = self.mail = self.where = self.outdoors = self._side = None
        self.resting = self.crossing = self.about = self.place = self.ride = self.leapt = None
        self.leap, self.menu_at, self.idles, self.entered = False, None, False, 0
        self.flies = self.calls = self.meets = False
        self.hearts = self.healed = self.starts = self.portal = self.fish = self.grabbed = self.gates = None
        self.hand = None
        self.game_error = ""
        self.trouble_at = 0.0
        self.linked = self.ran_out = False
        self.credits = None
        self.latched = False
        self.alarm = self.foe = self.snakes = self.fallen = self.under = self.prized = self.handed = None
        self.still = 0, 0
        self.prizes.clear()
        self.emu = emu

    def _game_loop(self):
        look = 0
        while not self.closed:
            if self.stepped.wait(TICK):         # (told at once, not with the next look at what they have)
                self.stepped.clear()
                try:
                    if self.items and self.counted:
                        self._reckon(self.items, self.counted[1])
                except Exception:               # (the next look tells of it)
                    pass
                continue
            emu = self.emu
            if emu is None:
                continue
            if not emu.running:
                self.emu = None
                if self.strolled:
                    self.strolled = False
                    self.store.save()
                if self.linked:
                    self.linked = False
                    self.wake.set()
                self.changed()
                continue
            if emu.fresh and emu.sram is not None:
                try:
                    self._look(emu)
                except Exception:       # (it is still loading)
                    pass
            if emu.paused or time.monotonic() < emu.quiet_until:
                continue
            try:
                if not emu.find_memory():
                    continue
                if emu.tuner:
                    emu.tuner.look(emu)
                if self.multiworld:
                    with self.mail_lock:
                        self.exchange(emu)
                look += 1
                if look % (2 if self.seen != self.had else 4) == 0:     # (soon again when something was taken)
                    self._look(emu)
                if self.game_error:
                    self.game_error = ""
                    self.changed()
            except net.NetError as e:
                self._trouble(str(e))           # tried again on the next tick
                time.sleep(1.0)
            except Exception as e:
                # (no answer: RetroArch's menu is open, a state is loading, the game is closing)
                self._trouble(str(e))

    def _look(self, emu):
        """at what the player has"""
        if self.linked or not self.multiworld:
            if ending.running(emu.memory(), game.GAME_FLAG):        # (no game's items are in the memory then)
                if not self.credits:
                    self._end(emu.memory())
                return
            self.credits = None
            items = game.read_items(emu.memory(), self.checks)
            if items is None:
                self._taken(None)
                return
            beat = game.beaten(emu.memory())
            if beat != self.g.get("beat", [False, False]):
                self.g["beat"] = beat                   # (for the main menu)
                self.store.save()
            sent = self.owed[:self.mail["rptr"]] if self.multiworld and self.mail else []
            self._reckon(items, [o[2] for o in sent])
            was = self.items if self.loads == emu.loads else None
            if self.loads != emu.loads:
                self.loads, self.seen, self.had, self.ran_out, self.prized = emu.loads, None, None, False, None
                self.fallen = None
                self.prizes.clear()
            self._prized(items["have"])
            if self.rules:
                self._taken(items["done"])
            if items != self.items:
                self.items = items
                if was and was.get("game") == "sm" and not was.get("out") and self.spent:      # (not as a game or a state begins)
                    self.ran_out = True
                self.changed()
            if self.strolled and time.monotonic() - self.saved_at > 60:
                self.strolled, self.saved_at = False, time.monotonic()
                self.store.save()

            self._hand(emu, items)

    def _hand(self, emu, items):
        """gives Link what was tapped while they played Super Metroid"""
        hand = self.hand
        if not hand or hand[1] == emu.loads and items["game"] != "z3":
            return
        word = None
        try:
            if hand[1] == emu.loads:            # (else it was before another state)
                hands.equip(emu, hand[0], hand[0], 0)
        except ValueError as e:
            word = str(e)
        if self.hand is hand and word in (None, hands.NONE):       # (else at the next look)
            self.hand = None

    def _reckon(self, items, sent):
        """what is within reach with that"""
        at, been = self.quarter, items.get("been", b"")
        if at and at[0] < len(been) and not been[at[0]] & at[1]:        # (the game notes it a little later)
            items = dict(items, been=been[:at[0]] + bytes((been[at[0]] | at[1],)) + been[at[0] + 1:])
        count = items, sent
        if self.rules and count != self.counted:
            self.reach, self.counted = logic.reach(self.rules, *count), count
            player = logic.now(self.rules, *count)
            player.key = time.monotonic()           # (which one this is, for who keeps an answer)
            self.player = player                    # (whole at once: the map is drawn meanwhile)
            self.changed()

    def _prized(self, have):
        """what the bosses gave: said once each, but not what a state or a save brings"""
        now = {(k, bit) for k, word in (("pendant", have.get("pendant_bits", 0)), ("crystal", have.get("crystal_bits", 0)),
                                        ("token", sum(1 << i for i, (b, _) in enumerate(game.BOSSES) if have.get(b))))
               for bit in (1, 2, 4, 8, 16, 32, 64) if word & bit}
        if self.prized is not None and len(now - self.prized) == 1:
            self.prizes.extend(now - self.prized)
            self.changed()
        self.prized = now

    def _taken(self, done):
        """what is taken now, or None. It counts, or counts no more, once seen twice: not a slip while the game
        changes rooms or sides"""
        seen, self.seen = self.seen, done
        if done is None:
            self.had = None
        elif seen is not None:
            both, had = done & seen, self.had
            self.had = both if had is None else had & (done | seen) | both
            self._found(both)
            new = sorted(self.had - had) if had is not None else ()     # (else only a state or a save that was loaded)
            if len(new) <= AT_ONCE:
                own = [self.rules.own[i] for i in new if i in self.rules.own]
                if camp.LOCATION in new and camp.LOCATION in self.rules.own:
                    self.handed = self.rules.own[camp.LOCATION], time.monotonic()
                self.news.extend(News("You found " + game.item_name(k), k, "You found") for k in own)
                self.changed()

    def _found(self, done):
        """what this player found for themselves, which samus.link is never told: [when, location, item]; when 0:
        before the app kept count"""
        own, at = self.g.get("own"), time.time() if "own" in self.g else 0
        if not self.g.get("own_right"):             # up to 1.0.12 what the RAM held before a save was loaded counted, all
            self.g["own_right"] = True              # of it at once: what isn't taken goes
            if own:
                many = collections.Counter(o[0] for o in own)
                own = self.g["own"] = [o for o in own if many[o[0]] <= AT_ONCE or o[1] in done]
                self.store.save()
                self.changed()
        known = {o[1] for o in own or ()}
        new = [[at, i, self.rules.own[i]] for i in sorted(done - known) if i in self.rules.own]
        if new or own is None:
            self.g["own"] = (own or []) + new
        if new or own is None or self.g.get("got") != len(done):
            self.g["got"] = len(done)               # (for the main menu)
            self.store.save()
            self.changed()

    def _end(self, mem):
        old, now = self.g.get("end") or {}, ending.read(mem)
        items = self.items or game.read_items(mem, self.checks, True)
        same = all(old.get(k) == v for k, v in now.items())         # (a state from the credits: not another end)
        self.g["end"] = dict(now, at=old["at"] if same else time.time(), mail=items["have"]["mail"],
                             places=ending.places(items["done"]))
        self.where, self.resting, self.credits = None, None, self.g["end"]
        self.store.save()
        self.changed()

    def _trouble(self, text):
        if not self.game_error:
            self.trouble_at = time.monotonic()
        self.game_error = text

    def _where_loop(self):
        late = 0
        while not self.closed:
            late = 1 / 60 - late if self.still != (0, 0) else 0     # (it swings every other frame: not always the same one)
            for _ in range(1 if self.watched or self.shaking else 6):
                time.sleep(WALK + late)
                if self.emu and self.emu.fresh:
                    break
            emu = self.emu
            if emu is None or emu.sram is None or not emu.running or emu.paused and not emu.fresh:
                continue
            try:
                start = time.monotonic()
                self.glance = None
                p = where.ask(emu, game.GAME_FLAG, lambda *now: self._cross(emu, *now), self.besides())
                end = time.monotonic()
                self.asking += (end - start - self.asking) / 16
            except Exception as e:      # (no answer now)
                if repr(e) != self.unanswered:
                    self.unanswered = repr(e)
                    print("where:", self.unanswered, flush=True)
                time.sleep(0.05 if emu.fresh else 0.5)
                continue
            if p is None or isinstance(p, str):         # (from there they may start anywhere)
                self.about, self.leap = None, True
            if emu is not self.emu:
                continue
            if p is not False and p != where.BEGINS:
                self.shuts = None
            self.menu_at = None if p is not None else self.menu_at or end
            if p is None:
                self.idles = True
            elif self.idles and (p == where.BEGINS or isinstance(p, dict)):
                self.idles, self.entered = False, end
                self.changed()
            if p is False or p == where.BEGINS:
                continue
            rests = p if isinstance(p, str) else None
            if rests != self.resting:
                self.resting, self.rests_at = rests, end
                self.changed()
            if rests:
                continue
            if p:
                self._land(emu, p)
            self._walk(emu, p)
            self.where_at = (start + end) / 2
            self._meet(emu, p)
            if p == self.where:
                continue
            self.where = p
            if not (p and p.get("moves")):          # (on the way through a door they are in neither)
                at = logic.quarter(p["room"], p["x"], p["y"]) if p and "room" in p else None
                if at != self.quarter:
                    self.quarter = at
                    self.stepped.set()
            self.outdoors = p if p and "w" in p else self.outdoors if p else None
            if self.watched:
                self.moved()

    def besides(self):
        """what is read along with where they are: who is about, and whether the floor there is bombed"""
        folk, gates = self.people, self.gates
        out = where.folk.PARTS if folk and not folk.bad and self.meets and self.watched else ()
        return out + ((where.CRACKED[gates[0]],) if gates and gates[0] in where.CRACKED else ())

    def _meet(self, emu, p):
        """looks at who else is in the room, while its map shows"""
        folk = self.people
        if not folk or folk.bad:
            return
        if not (p and "room" in p and self.meets and self.watched) or p.get("moves"):
            if folk.rows and (not p or p.get("room") != folk.room or not self.meets):
                folk.leave()
            return
        try:
            there = bool(folk.rows)
            folk.look(emu, p["room"], self.glance)
            if bool(folk.rows) != there:
                self.changed()
        except (OSError, ValueError, IndexError) as e:
            print("folk:", repr(e), flush=True)
            folk.bad = isinstance(e, OSError)           # (the file is gone)

    def _cross(self, emu, side, world, more=None):
        """tells when they leave for another world or area by themselves; by a state or a new start _land() does. more:
        as where.ask() tells it"""
        if side == "b":
            new = more and not self.waking
            if new or self.alarm is not None and not more:
                print("boss warning", "on" if more else "off", flush=True)
            self.alarm = time.monotonic() if more else None
            if new:
                self.changed()
            return
        if side == "e":
            now, was = time.monotonic(), self.foe
            if more:
                same = was and was[:2] == list(more)
                self.foe = [*more, was[2] if same else now, now]
                if not same:
                    if more[1] == "falls":
                        self.fallen = more[0], now
                    self.changed()
            elif was and now - was[3] > FOE:        # (a slip, or a menu)
                self.foe = None
                self.changed()
            return
        if side == "l":
            self.snakes = more and (more, time.monotonic())
            return
        if side == "n":
            self.meets = more
            return
        if side == "d":
            if more != self.gates:
                self.gates = more
                self.changed()
            return
        if side == "x":
            self.glance = more
            return
        if side == "w":
            self.grabbed = more and (self.grabbed or time.monotonic()) or None
            return
        if side == "c":
            self.fish = more
            return
        if side == "m":
            if more != self.portal:
                self.portal = more
                self.changed()
            return
        if side == "p":
            if more != self.starts:
                self.starts = more
                if more:
                    self._shade(bool(more[0]))
                self.changed()
            return
        if side == "h":
            was, self.hearts = self.hearts, more
            if more and was and more[0] > was[0] + 8:       # (a potion does it too: without a fairy)
                if more[2] or more[1] < was[1] or more[3]:
                    self.healed = "great" if more[2] else "small", time.monotonic()
                    self.changed()
            return
        if side == "y":
            if more != self.calls:
                self.calls = more
                self.changed()
            return
        if side == "q":
            if more != self.still:
                was, self.still = self.still, more
                self.shakes = time.monotonic()
                if was == (0, 0):
                    self.moved()
            return
        if side == "u":
            was, self.under = self.under, more and (*more, time.monotonic())
            if (was and was[:2]) != (more and more[:2]) or more and not more[0] and was[2] != more[2]:
                self.moved()
            return
        if side == "i":
            if more is not None and self.shuts is None and "REWIND" not in emu.held:
                self.shuts = time.monotonic() - more[0], more[1]
                self.moved()
            return
        if side == "t":
            if more != self.latched:
                self.latched = more
                self.moved()
            return
        if side == "g":
            if more[:1] != self.glass[:1]:
                self.glass = more[:2] + (time.monotonic() - more[2],)
                self.moved()
            return
        if side == "f":
            was, self.flies = self.flies, more
            if more and not was and "REWIND" not in emu.held and time.monotonic() >= emu.quiet_until:
                self.flown, self.crossing = self.where, "bird"
                self.moved()
            return
        self._way(emu, side, world, more)
        if side == "z" and more is not None and world in (None, int(more)):     # (outdoors the two must agree)
            self.flag = more
            if not self.leap:
                self._shade(more)           # (after the word that they leave)

    def _shade(self, dark):
        if dark != self.dark:
            self.dark = dark
            self.changed()

    def _way(self, emu, side, world, more):
        ride, self.ride = self.ride, more if side == "s" else None
        was, now = self.about, [emu.loads, side, world]
        back = "REWIND" in emu.held
        if back or time.monotonic() < emu.quiet_until or was and was[0] != emu.loads:
            self.leap = not back
            if back or self.leapt != emu.loads:
                self.crossing = ""          # (one that is shown is over, too)
        elif was:
            if was[1] != side:
                if was[-1] != side:         # (once more: it must not be a slip)
                    self.about = was[:3] + [side]
                    return
                self.crossing = side
            elif self.ride != ride and self.ride in zebes.RIDES:
                self.crossing = self.ride
            elif world is None:
                now[2] = was[2]
            elif was[2] not in (None, world):
                self.crossing = ("light", "dark")[world]
            if self.crossing:
                self.leap = False           # (that is told, then)
                self.moved()
        self.about = now + [side]

    def _land(self, emu, p):
        """they are seen. After a state was loaded, or a new start: tells of it if that is in another world or area"""
        place = "area:%d" % p["a"] if p["g"] == "s" else ("light", "dark")[p["w"] if "w" in p else bool(self.flag)]
        was, self.place = self.place, place
        if self.leap:
            if was not in (None, place):
                self.crossing, self.leapt = place, emu.loads
                self.moved()
            if p["g"] == "z":
                self._shade(place == "dark")
            self.leap = time.monotonic() < emu.quiet_until      # (what is seen may still be from before)

    def _walk(self, emu, p):
        """keeps the squares of Metroid's map that the game has as seen; it counts a new one a moment later"""
        if not p or p["g"] != "s":
            self.square = None
            return
        was, self.square = self.square, (emu.loads, p["a"], round(p["x"]), round(p["y"]))
        if was != self.square:
            self.again = 3
        if not self.again:
            return
        self.again -= 1
        try:
            got = where.walked(emu, game.GAME_FLAG, not was or was[:2] != self.square[:2])
        except Exception:               # (no answer now)
            got = None
        if not got:
            self.square = None
            return
        old = self.g.get("walked") or [""] * 6
        new = [got[i].hex() if i in got else old[i] for i in range(6)]
        if new != old or got["flags"].hex() != self.g.get("flags"):
            self.g["walked"], self.g["flags"], self.strolled = new, got["flags"].hex(), True
            self.changed()

    def exchange(self, emu):
        """One round of the mailbox. The session's list and the game's counters decide it all, so
        stopping anywhere in it and starting over does no harm."""
        old, m = self.mail, game.read_mailbox(emu.memory())
        self.mail = m
        if m != old:
            self.changed()
        ours = (m["seed"] == self.guid.replace("-", "") and m["world"] == self.world and
                m["rptr"] <= m["wptr"] <= game.RECV_MAX and m["sent_rptr"] <= m["sent_wptr"] <= game.SENT_MAX)
        if ours != self.linked:
            self.linked = ours
            self.wake.set()
            self.changed()
        if not ours:
            return
        # what the game found for others
        for n in range(m["sent_rptr"], m["sent_wptr"]):
            to, item, index = struct.unpack("<HHH", emu.read_sram(game.SENT + n * 8, 6))
            if to < len(self.worlds):
                e = self.ask(net.send_event, net.ITEM_FOUND, self.world, to, item, index, n, "", False)
                if e["id"]:                     # (0: the server had it already)
                    self.events[e["id"]] = e
                    self.tell(e)
                    self.changed()
            # only onward from where this item was read: a state loaded meanwhile has its own count
            if emu.read_sram(game.SENT_RPTR, 4) != struct.pack("<HH", n, m["sent_wptr"]):
                return
            emu.write_sram(game.SENT_RPTR, struct.pack("<H", n + 1))
        # what the others found for this game
        have, owed = m["wptr"], self.owed
        if have < len(owed) and len(owed) <= game.RECV_MAX:
            part = owed[have:have + 32]
            data = b"".join(struct.pack("<HH", o[1] & 0xFFFF, o[2]) for o in part)
            at = game.RECV + have * 4
            emu.write_sram(at, data)
            if emu.read_sram(at, len(data)) != data:
                return
            if time.monotonic() < emu.quiet_until or \
                    struct.unpack("<H", emu.read_sram(game.RECV_WPTR, 2))[0] != have:
                return
            emu.write_sram(game.RECV_WPTR, struct.pack("<H", have + len(part)))
            have += len(part)
        # delivered: said once each
        ids = [o[0] for o in owed[:have] if not self.events.get(o[0], {"confirmed": True})["confirmed"]]
        if ids:
            for i in self.ask(net.confirm, ids) or ids:
                if i in self.events:
                    self.events[i] = dict(self.events[i], confirmed=True)
            self.changed()


def load_spoiler(guid):
    d = net.spoiler(guid)
    spheres = []
    try:
        spheres = json.loads((d.get("seed") or {}).get("spoiler") or "[]")
    except ValueError:
        pass
    return d.get("locations", []), spheres
