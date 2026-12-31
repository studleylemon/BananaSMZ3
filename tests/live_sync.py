"""End to end against the live service: python3 tests/live_sync.py SEED_ID PLAYERS.json
Two players of one seed, each with the stand-in emulator; items go both ways, through a loaded
state, a rewind and a dropped token."""
import json
import os
import sys
import tempfile
import time

import tidy  # noqa: F401  (its temporary files go when it ends)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from smz3 import emu, game, logic, net, rom, store, sync  # noqa: E402

guid, players = sys.argv[1], json.load(open(sys.argv[2]))
passed = failed = 0
LAST = 16                   # of the items there are for a player already, so many are given anew


def check(what, ok):
    global passed, failed
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    passed, failed = passed + bool(ok), failed + (not ok)


def until(fn, t=25):
    end = time.time() + t
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.1)
    return False


class Side:
    def __init__(self, n):
        self.dir = tempfile.mkdtemp()
        self.store = store.Store(self.dir)
        self.store.games[guid] = {"client": players[n]["client_guid"]}
        self.room = sync.Room(self.store, guid)
        self.room.refresh()
        self.room.login()
        data = bytearray(rom.merge(bytes(rom.SM_SIZE), bytes(rom.Z3_SIZE)))
        rom.apply_seed(data, self.room.patch())
        self.path = self.dir + "/t.sfc"
        open(self.path, "wb").write(data)
        self.script = open(self.dir + "/script", "a", buffering=1)
        self.emu = emu.Emulator([sys.executable, ROOT + "/tools/fake_retroarch.py", "--script", self.dir + "/script"])
        self.room.start()
        self.emu.start(self.path, self.dir, {"rewind": 1})

    def attach(self, last=None):
        """last: only so many of the items there are for them are still to come: each run leaves more"""
        if last is not None:
            had = max(0, len(self.room.owed) - last)
            self.script.write("poke 1004600 %s\n" % " ".join("%02x %02x" % (had & 255, had >> 8) for _ in "rw"))
            until(lambda: self.emu.find_memory() and self.mail()["wptr"] == had)
        data = open(self.path, "rb").read()
        self.room.attach(self.emu, bytes(data[game.CHESTS:game.CHESTS + 504]), logic.read_seed(open(self.path, "rb")))

    def find(self, loc, item, world):
        self.script.write("find %d %d %d\n" % (loc, item, world))

    def mail(self):
        return game.read_mailbox(self.emu.memory())


a, b = Side(0), Side(1)
until(lambda: a.room.events and b.room.events)
time.sleep(.5)
if len(a.room.owed) < len(b.room.owed):     # (each run leaves more, and a game takes 384)
    a, b = b, a
    players.reverse()
a.attach(LAST)
b.attach(LAST)
to = b.room.world
check("seed and player recognised in the game's memory", until(lambda: a.room.linked and b.room.linked))
check("events so far arrive", until(lambda: a.room.events and b.room.events))
time.sleep(1)
# four locations no earlier run has used: the server refuses repeats
used = {e["location"] for e in b.room.events.values()}
base = next(i for i in range(256, 3000) if not used & {(i + k - 256) * 8 + 0x8000 for k in range(4)})
n = len(b.room.owed)
check("the backlog is delivered", until(lambda: b.mail()["rptr"] == n))
a.find(base, 0x12, to)
check("an item found by A reaches B's game", until(lambda: b.mail()["rptr"] == n + 1))
check("B's tracker shows it", until(lambda: b.room.items and b.room.items["have"]["lamp"]))
check("it is confirmed on the service", until(lambda: b.room.events and all(
    e["confirmed"] for e in b.room.events.values() if e["to"] == to and e["type"] == 0)))
check("A's sent list is worked off", until(lambda: a.mail()["sent_rptr"] == a.mail()["sent_wptr"]))

# B goes back to before the item: it must come again, once
b.emu.save_state()
time.sleep(0.5)
a.find(base + 1, 0x07, to)
check("a second item arrives", until(lambda: b.mail()["rptr"] == n + 2))
b.emu.load_state()
time.sleep(0.4)
check("loading the older state takes it back", b.mail()["wptr"] == n + 1)
check("and it is given again", until(lambda: b.mail()["rptr"] == n + 2))
check("exactly once", (time.sleep(2), b.mail()["wptr"] == n + 2)[1])

# A finds something, rewinds past it, finds it again: B gets one
a.find(base + 2, 0x08, to)
check("a third item arrives", until(lambda: b.mail()["rptr"] == n + 3))
a.emu.hold("REWIND", True)
time.sleep(1.5)
a.emu.hold("REWIND", False)
time.sleep(1.5)
check("rewinding A takes its find back", a.mail()["sent_wptr"] < 3)
a.find(base + 2, 0x08, to)
check("the repeat is worked off", until(lambda: a.mail()["sent_rptr"] == a.mail()["sent_wptr"]))
time.sleep(4)
check("B isn't given it twice", b.mail()["wptr"] == n + 3)

# another login elsewhere replaces the token
net.login(guid, players[0]["client_guid"])
a.find(base + 3, 0x09, to)
check("sending goes on after the token was replaced", until(lambda: b.mail()["rptr"] == n + 4))

a.room.chat("hello from the test")
check("chat reaches B", until(lambda: any(e["message"] == "hello from the test" and e["type"] == 2
                                          for e in b.room.events.values())))

# a state is loaded: place, side and items are there at once, without a step, also when paused or on another page
for how in ("", ", paused", ", with the map out of sight"):
    b.room.watched = "sight" not in how
    b.script.write("outdoors 0x16 3106 1329\n")
    until(lambda: b.room.side == "z" and (b.room.where or {}).get("x", 0) > 190)
    b.emu.save_state()
    time.sleep(0.3)
    had = dict(b.room.items["have"])
    b.script.write("samus 2 10 8\npoke 7e09c4 1f 03\n")
    until(lambda: b.room.side == "s" and b.room.items["game"] == "sm")
    if "paused" in how:
        b.emu.toggle_pause()
        time.sleep(0.3)
    t = time.monotonic()
    b.emu.load_state()
    ok = until(lambda: b.room.side == "z" and b.room.where["x"] > 190 and b.room.items["game"] == "z3" and
               b.room.items["have"] == had)
    t = time.monotonic() - t
    check("a loaded state shows in %.2f s%s" % (t, how), ok and t < 0.8)
    if "paused" in how:
        b.emu.toggle_pause()
    time.sleep(1.2)

check("what each can get is worked out", until(lambda: all(s.room.reach and 272 in s.room.reach[0] | s.room.items["done"]
                                                          for s in (a, b))))
a.script.write("game sm\n")
check("tracker follows into Super Metroid", until(lambda: a.room.items and a.room.items["game"] == "sm"))
for s in (a, b):
    s.emu.stop()
check("both games close", not a.emu.running and not b.emu.running)
check("players show as not playing", until(lambda: not a.room.linked and not b.room.linked))
b.emu.start(b.path, b.dir, {})
b.room.attach(b.emu, open(b.path, "rb").read()[game.CHESTS:game.CHESTS + 504])
check("restarted: the save keeps its count, nothing comes twice",
      until(lambda: b.room.linked) and (time.sleep(2), b.mail()["wptr"] == n + 4)[1])
b.emu.stop()
a.room.close()
b.room.close()
print("%d passed, %d failed" % (passed, failed))
sys.exit(bool(failed))
