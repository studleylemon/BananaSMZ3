"""smz3/device.py against stand-in libraries (Mac only): python3 tests/test_device.py HEADERS OUT_DIR"""
import ctypes
import os
import struct
import subprocess
import sys
import tempfile
import zlib

import tidy  # noqa: F401  (its temporary files go when it ends)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
headers, out = sys.argv[1], sys.argv[2]
lib = os.path.join(out, "mock.dylib")
subprocess.run(["clang", "-dynamiclib", "-w", "-framework", "CoreText", "-framework", "CoreGraphics", "-framework",
                "CoreFoundation", "-I", headers, "-o", lib, os.path.join(ROOT, "tests", "mock_device.c")], check=True)
if len(sys.argv) < 4:
    for size in ("640x480", "1024x768"):
        subprocess.run([sys.executable, __file__, headers, out, size], check=True)
    sys.exit()
size = sys.argv[3]
w, h = map(int, size.split("x"))
tmp = tempfile.mkdtemp()
with open(tmp + "/card0", "wb") as f:
    f.truncate(0x400000 * 4)
os.environ.update(SMZ3_LIBDRM=lib, SMZ3_LIBSDL=lib, SMZ3_LIBTTF=lib, SMZ3_DRI=tmp, MOCK_SIZE=size,
                  MOCK_LOG=tmp + "/log", BANANA_TOP="DSI-2")
from smz3 import app, device, emu, store, ui  # noqa: E402

if not hasattr(os, "O_CLOEXEC"):
    os.O_CLOEXEC = 0
b = device.Backend()
top, bottom = b.display.panels
assert (top.name, bottom.name) == ("DSI-2", "DSI-1"), (top.name, bottom.name)
assert (top.w, top.h) == (w, h) and top.crtc != bottom.crtc
a = app.App(store.Store(tmp + "/data"), b, emu.Emulator(), [])
a.finding = False
assert b.size() == (w, h)
a.settings["integer"] = True                # the border is made with the real screens' size
made = a.make_border()
assert made and made[1:] == (w, h) and os.path.exists(made[0]), made
a.settings["integer"] = False
sheet = open(sys.argv[2] + "/z3.png", "rb").read() if os.path.exists(sys.argv[2] + "/z3.png") else None
if sheet:
    b.image("link", *ui.read_png(sheet))


def shot(name):
    a.dirty = True
    a.tick(0)
    for n, p in enumerate(b.display.panels):
        buf = p.buffers[p.front]
        raw = bytes(buf["map"])
        rows = b"".join(b"\0" + b"".join(raw[y * buf["pitch"] + x * 4:y * buf["pitch"] + x * 4 + 3][::-1]
                                         for x in range(w)) for y in range(h))
        part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
        with open("%s/%s-%s-%d.png" % (out, name, size, n), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
                    part(b"IDAT", zlib.compress(rows, 1)) + part(b"IEND", b""))


shot("home")
a.push(app.Look(a))
a.screen.rows()[0][2]()
shot("sprites")
# a picture made by repainting only what changed is the same as one made from nothing
import random  # noqa: E402
rnd, p = random.Random(7), b.painters[1]
b.image("spots", 32, 32, bytes(rnd.randrange(256) for _ in range(32 * 32 * 4)))


def some(n):
    ops = [("i", ui.ZELDA.back, 0, 0, ui.W // 2, ui.H // 2, 0, 0, ui.W, ui.H, True)] if n > 6 else []
    for _ in range(n):
        x, y = rnd.randrange(-20, 600), rnd.randrange(-20, 440)
        ops.append(rnd.choice((
            ("r", x, y, rnd.randrange(1, 200), rnd.randrange(1, 90), "#%06x" % rnd.randrange(1 << 24), rnd.randrange(8)),
            ("t", x, y, "Word %d" % rnd.randrange(50), rnd.choice((12, 14, 20)), 1, "#ffffff"),
            ("i", "spots", 0, 0, 32, 32, x, y, 32, 32, False),
            ("i", "spots", 4, 4, 20, 20, x, y, rnd.randrange(8, 90), rnd.randrange(8, 90), rnd.random() < .5))))
        if rnd.random() < .2:
            ops += [("c", x, y, 150, 100), ("r", x - 9, y + 5, 300, 20, "#806040", 3), ("u",)]
    return ops


def bits(got):
    return ctypes.string_at(got[0], got[1] * h)


ops = some(20)
for step in range(150):
    ops = list(ops)
    i = rnd.randrange(1, len(ops))
    if ops[i][0] in "rti":
        ops[i] = [o for o in some(1) if o[0] in "rti"][0] if rnd.random() < .7 else ops[i][:1] + ops[i][1:]
    if step % 40 == 39:
        ops = some(20)
    over = [o for o in some(2) if o[0] in "rti"] if step % 5 else ()
    quick = bits(p.paint(ops, over))
    p.done, p.stale = None, (0, 0, w, h)
    assert quick == bits(p.paint(ops, over)), step
# pixels made for the moment: their holes show what is below, and they leave nothing behind
base = [("r", 0, 0, ui.W, ui.H, "#204060", 0)]
clean = bits(p.paint(base))
data = b"\x10\x20\x30\xff" * 2 + bytes(8)
got = bits(p.paint(base, [("v", 0, 0, ui.W, ui.H, 2, 2, data, False)]))
assert got[:3] == b"\x10\x20\x30" and got[(h - 1) * w * 4:][:3] == clean[:3]
assert bits(p.paint(base)) == clean
# a page that changes under a tunnel is drawn bit by bit, and is the same in the end; so is one that changes meanwhile
tunnel = ("v", 0, 0, ui.W, ui.H, 2, 2, bytes(16), True)
slice_, device.SLICE = device.SLICE, 0
other = [("c", 30, 30, 300, 200)] + [("r", 9 * i, 5 * i, 90, 40, "#%02X40A0" % (i * 6), 3) for i in range(40)] + [("u",)] + \
    [("t", 20, 12 * i, "line %d" % i, 14, 0, "#FFFFFF") for i in range(30)]
fresh = bits(p.paint(other))
for change in (False, True):
    p.paint(base)
    hid = bits(p.paint(other, [("r", 5, 5, 9, 9, "#FFFFFF", 0), tunnel], True))
    assert p.todo, "all at once"
    if change:
        p.paint(base + other, [tunnel], True)
    steps = 0
    while p.paint(other, [tunnel], True) and p.todo:
        steps += 1
    assert steps > 3 and bits(p.paint(other)) == fresh, steps
    p.paint(base)
    p.paint(other, [tunnel], True)
    assert p.todo and bits(p.paint(other)) == fresh       # (it opens before that is over: the rest at once)
p.image("unseen", 1, 1, bytes(4))
assert p.done is not None                                 # a picture that isn't on it leaves the page alone
device.SLICE = slice_
# a sheet that has slid looks as if all on it had been drawn there
full = [o for o in some(40) if o[0] in "rti" and o[1] != ui.ZELDA.back]
base = [("r", 0, 0, ui.W, ui.H, "#204060", 0)]
ground = ("r", -60, -60, 520, 420, "#305070", 0)            # (opaque, as a map is)
for step in range(12):
    dx, dy = (rnd.randrange(-20, 20) * 5 for _ in "xy")     # (whole pixels at both sizes)
    sheet = ("s", 40 + dx, 40 + dy, 400, 300, 40, 40, (ground,) + tuple(full))
    window = ("c", 160, 160, 160, 60)
    one = bits(p.paint(base, [window, sheet, ("u",)]))
    two = bits(p.paint(base, [window] + ui.flat([sheet]) + [("u",)]))
    near = max(abs(i - j) for i, j in zip(one, two))
    assert near <= 2, (step, near)
# nothing is drawn in a picture that is still on the panel: the next one waits until the display says so
import threading, time  # noqa: E401, E402
r_, w_ = os.pipe()
real, b.display.fd = b.display.fd, r_
bottom.flying, front = True, bottom.front
said = []


def say():
    time.sleep(0.03)
    said.append(bottom.front == front)              # (not yet turned over)
    os.write(w_, struct.pack("=IIQIIII", 2, 32, top.crtc, 0, 0, 0, 0))      # the other panel's
    time.sleep(0.01)
    said.append(bottom.front == front)
    os.write(w_, struct.pack("=IIQIIII", 2, 32, bottom.crtc, 0, 0, 0, 0))


threading.Thread(target=say).start()
t, waited = time.monotonic(), b.display.waited
b.display.show(1, *p.paint([("r", 0, 0, 50, 50, "#ffffff", 0)]))
assert said == [True, True] and bottom.front != front and bottom.flying, said
assert 0.035 < time.monotonic() - t < 0.2 and b.display.waited - waited > 0.035
t = time.monotonic()                                # a display that never does: it goes on after a moment
b.display.show(1, *p.paint([("r", 0, 0, 60, 50, "#ffffff", 0)]))
assert 0.05 < time.monotonic() - t < 0.2
b.display.fd, bottom.flying = real, False
fd = b.lease()
assert fd >= 0 and b.display.leased
a.game_up = True
b.leased()
a.dirty = True
a.tick(0)
b.unlease()
assert not b.display.leased
# touch: the Goodix events of one tap and a drag, on the Plus's 1024x768 grid
t = device.TouchState((0, 1023), (0, 767))
got = [t.feed(*e) for e in ((3, 0x39, 7), (3, 0x35, 512), (3, 0x36, 384), (1, 330, 1), (0, 0, 0), (3, 0x35, 520), (0, 0, 0),
                            (3, 0x39, -1), (1, 330, 0), (0, 0, 0), (3, 0x39, 8), (1, 330, 1), (0, 0, 0))]
got = [g for g in got if g]
assert [g[0] for g in got] == ["down", "move", "up", "down"], got
assert got[0][1:] == (320, 240) and got[3][1:] == got[2][1:], got
# two fingers: told of together, until one of them goes
t = device.TouchState((0, 639), (0, 479))
got = [t.feed(*e) for e in ((3, 0x39, 1), (3, 0x35, 100), (3, 0x36, 90), (1, 330, 1), (0, 0, 0), (3, 0x2F, 1), (3, 0x39, 2),
                            (3, 0x35, 300), (3, 0x36, 200), (0, 0, 0), (3, 0x35, 320), (0, 0, 0), (0, 0, 0), (3, 0x39, -1),
                            (0, 0, 0), (3, 0x2F, 0), (3, 0x35, 110), (0, 0, 0), (3, 0x39, -1), (1, 330, 0), (0, 0, 0))]
assert [g for g in got if g] == [("down", 100, 90), ("two", 100, 90, 300, 200), ("two", 100, 90, 320, 200), ("two",),
                                 ("move", 110, 90), ("up", 110, 90)], got
# a real pipe of input_event records through Input.read
r, wr = os.pipe()
os.set_blocking(r, False)
b.input.devices[r] = {"path": "x", "touch": None, "down": set(), "known": None, "axes": []}
os.write(wr, b"".join(device.EVENT.pack(0, 0, *e) for e in ((1, 316, 1), (0, 0, 0), (1, 311, 1), (1, 311, 2), (1, 311, 0))))
assert b.poll(0.1) == [("key", 316, True), ("key", 311, True), ("key", 311, False)]
# the kernel's buffer ran over while F + R1 were held, and their releases were lost with it
now = {316, 311}
b.input.held = lambda fd: now
rec = lambda *ev: b"".join(device.EVENT.pack(0, 0, *e) for e in ev)
os.write(wr, rec((1, 316, 1), (1, 311, 1), (0, 0, 0)))
assert b.poll(0.1) == [("key", 316, True), ("key", 311, True)]
now = {310}
os.write(wr, rec((0, 3, 0), (1, 305, 1), (0, 0, 0)))
assert b.poll(0.1) == [("key", 311, False), ("key", 316, False), ("key", 310, True)]
now = set()
b.input.devices[r] = {"path": "x", "touch": device.TouchState((0, 639), (0, 479))}
os.write(wr, rec((3, 0x39, 1), (3, 0x35, 100), (3, 0x36, 100), (1, 330, 1), (0, 0, 0), (0, 3, 0)))
assert b.poll(0.1) == [("touch", "down", 100, 100), ("touch", "up", -100, -100)]
del b.input.devices[r]


class Pad:
    """The kernel's side of one pad: its state, who grabbed it, and another program (the game) reading it"""
    def __init__(self):
        self.r, self.w = os.pipe()
        os.set_blocking(self.r, False)
        self.keys, self.game, self.saw, self.grabbed = set(), set(), [], False
        b.input.devices[self.r] = {"path": "pad", "touch": None, "down": set(), "known": None, "axes": []}

    def event(self, code, value):
        if (code in self.keys) == bool(value):
            return                              # (input core: nothing changed)
        (self.keys.add if value else self.keys.discard)(code)
        os.write(self.w, rec((1, code, value), (0, 0, 0)))
        if not self.grabbed:
            (self.game.add if value else self.game.discard)(code)
            self.saw.append((code, value))

    def held(self, fd):
        try:
            os.read(self.r, 1 << 16)
        except BlockingIOError:
            pass
        return set(self.keys)

    def grab(self, fd, on):
        self.grabbed = on

    def inject(self, fd, events):
        assert not self.grabbed
        for kind, code, value in events:
            self.event(code, value)


pad = Pad()
b.input.held, b.input.grab, b.input.inject = pad.held, pad.grab, pad.inject
b.input.stick_events = lambda fd, axes: []
from smz3 import hotkeys  # noqa: E402
keys, F, L2, LEFT, R1 = hotkeys.Hotkeys(hotkeys.DEFAULTS), 316, 312, 546, 311


def do(code, value):
    pad.event(code, value)
    return [x for e in b.poll(0) for x in keys.feed(*e[1:])]        # (what was pressed is in the pipe already)


assert do(F, 1) == [] and not pad.grabbed and do(F, 0) == []    # no game: the pad stays everyone's
b.input.playing = True
pad.saw.clear()
assert do(LEFT, 1) == [] and do(F, 1) == [] and pad.grabbed
assert do(L2, 1) == [("rewind", True)]                          # at the press, with F still down
assert do(LEFT, 0) == [] and pad.grabbed and LEFT not in pad.game   # let go meanwhile: the game stops walking
assert b.poll(0.02) == [] and keys.active                       # and it goes on
assert do(L2, 0) == [("rewind", False)]
assert do(L2, 1) == [("rewind", True)]
assert do(F, 0) == [("rewind", False)] and not pad.grabbed
assert do(L2, 0) == [] and pad.game == pad.keys == set(), pad.game
assert (L2, 1) not in pad.saw, pad.saw                          # the game never got the L2
do(R1, 1), do(F, 1)
assert do(L2, 1) == [("rewind", True)] and do(F, 0) == [("rewind", False)] and pad.game == {R1}
do(L2, 0), do(R1, 0), do(F, 1)
assert pad.grabbed
b.input.give_back()                                             # the game closed with F down
assert not pad.grabbed and pad.game == {F}
do(F, 0)
import random
rnd = random.Random(3)
b.input.playing = True
for n in range(4000):
    do(rnd.choice((F, F, L2, LEFT, R1, 305)), rnd.randrange(2))
    assert pad.grabbed == (F in pad.keys) and pad.game <= pad.keys, (n, pad.game, pad.keys)
for c in list(pad.keys):
    do(c, 0)
assert not pad.game and not keys.down and not keys.active
del b.input.devices[pad.r]
# the menus' music, by the clock: it fades in, goes round, and gives the speaker back before a game
import array
import time
from smz3 import sound
mock = ctypes.CDLL(lib)


def heard():
    v = array.array("h", open(tmp + "/log.pcm", "rb").read())
    return [max(map(abs, v[i:i + 960]), default=0) for i in range(0, len(v), 960)]      # each hundredth of a second


def until(what, seconds=5):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(.01)
    assert what()


m = a.sound = sound.Player()
a.settings["menu_music"] = 3
a.tick(0)
until(lambda: m.device)
assert m.count == 3200000, m.count                              # 40 bars, to the sample
m.at = m.count - sound.SLICE * 30                               # round the end within the first second
time.sleep(1.2)
assert m.at < sound.RATE * 2 and not m.silent.is_set()
t = time.monotonic()
m.hold(0)                                                       # a game starts: nobody waits for it at first
assert time.monotonic() - t < .1 and m.hold() and m.device == 0 and .8 < time.monotonic() - t < 1.6
until(lambda: m.data is None)                                   # nothing of it is kept, and its thread sleeps
load = time.process_time()
time.sleep(.3)
assert time.process_time() - load < .03
h = heard()
assert max(h[:3]) < max(h[20:100]) and max(h[-3:]) < 300 < max(h[-60:-40]) < max(h[20:100]), h
mock.mock_busy(1)                                               # the emulator still has it: it is tried again
m.free()
time.sleep(.3)
assert not m.device
mock.mock_busy(0)
until(lambda: m.device)
a.settings["menu_music"] = 0                                    # turned off: nobody is kept from the speaker
a.tick(0)
until(m.silent.is_set)
a.settings["menu_music"] = 1
a.tick(0)
until(lambda: m.device)
real, m._route = m._route, lambda: "headphones"                 # they are put in: opened anew
n = open(tmp + "/log").read().count("sound opened")
until(lambda: open(tmp + "/log").read().count("sound opened") > n)
t = time.monotonic()
m.close()
assert m.silent.is_set() and time.monotonic() - t < .6
until(lambda: not m.thread.is_alive())
none = sound.Player("/nothing.wav")                             # no file: silence, and nothing waits for it
none.want(2)
until(lambda: none.dead)
assert none.hold()
assert "ran out" not in open(tmp + "/log").read()


def pic(p):
    """what a panel shows, row by row"""
    raw, pitch = bytes(p.buffers[p.front]["map"]), p.buffers[p.front]["pitch"]
    return b"".join(raw[y * pitch:y * pitch + p.w * 4] for y in range(p.h))


# a row slides out of one picture into another, whose map lies lower; it ends with just the new one
rows = lambda shift, tray: [("r", 0, 0, 640, 480, "#101010", 0)] + [
    ("r", 0, 92 + i * 6 - shift, 640, 6, "#%02X40%02X" % (i * 4, 255 - i * 4), 0) for i in range(62) if 92 <= 92 + i * 6 - shift < 428] + (
    [("r", 0, 356, 640, 72, "#FF0000", 0), ("r", 40, 370, 100, 40, "#00FF00", 0)] if tray else [])
last, show = [], b.display.show
for away in (True, False):
    b.present(None, rows(36 if away else 0, away))
    old, b.hold = b.keep(), True
    before = pic(bottom)
    b.present(None, rows(0 if away else 36, not away))
    b.hold = False
    assert pic(bottom) == before                                # nothing of it shows yet
    last.clear()

    def watch(n, *q):
        show(n, *q)
        last.append(pic(bottom))
    b.display.show = watch
    b.sweep(old, .2, away, (92, 356, 428, 608))
    b.display.show = show
    px, pitch = b.pictures[1]
    assert last[-1] == ctypes.string_at(px, pitch * bottom.h), away
    y = round(390 * b.painters[1].k) + b.painters[1].dy
    red = [s[y * bottom.w * 4:(y + 1) * bottom.w * 4].count(b"\x00\x00\xff\xff") for s in last]
    assert red == sorted(red, reverse=away) and max(red) > 300, red
pw, ph, px = b.photo()                                          # a screenshot is what the panel shows
assert (pw, ph, px) == (bottom.w, bottom.h, pic(bottom))
# a picture at three times its size that goes on beyond its window lies where one would that doesn't, to the pixel
b.image("grid", 64, 64, b"".join(bytes((x * 4, y * 4, 128, 255)) for y in range(64) for x in range(64)))
for x in range(-7, 1):
    for y in (-5, -1, 40):
        for sheet in (False, True):
            ops = [("i", "grid", 0, 0, 64, 64, x + 10, y + 10, 192, 192, 0)]
            b.last = [None, None]
            b.present(None, [("r", 0, 0, 640, 480, "#000000", 0), ("c", 10, 10, 150, 140)] + (
                [("s", 10, 10, 150, 140, 10, 10, tuple(ops))] if sheet else ops) + [("u",)])
            p, k = b.display.panels[1], b.display.panels[1].w / 640
            got = pic(p)
            for of in range(64):
                for part in (0, 1, 2) if k == 1 else (1,):
                    for sx, sy in ((of, 20), (20, of)):
                        px, py = x + 10 + sx * 3 + part, y + 10 + sy * 3 + part
                        if 10 <= px < 159 and 10 <= py < 149:
                            at = (int((py + .5) * k) * p.w + int((px + .5) * k)) * 4
                            assert (got[at + 2], got[at + 1]) == (sx * 4, sy * 4), (x, y, sheet, sx, sy, got[at:at + 4])
# from one page to another: the new one within a circle that grows, or the old one within one that shrinks
def flat(color):
    b.last = [None, None]
    b.present([("r", 0, 0, 640, 480, color, 0)], [("r", 0, 0, 640, 480, color, 0)])
for away in (False, True):
    flat("#FF0000")
    olds, b.hold = [b.keep(0), b.keep(1)], True
    flat("#0000FF")
    b.hold = False
    steps, show = [[], []], b.display.show

    def watch(n, *q):
        show(n, *q)
        steps[n].append(pic(b.display.panels[n]))
    b.display.show = watch
    b.wipe(olds, 1, away)
    b.display.show = show
    for n, p in enumerate(b.display.panels):
        px, pitch = b.pictures[n]
        new = b"".join(ctypes.string_at(px + y * pitch, p.w * 4) for y in range(p.h))
        assert steps[n][-1] == new
        assert len(steps[n]) >= 4, len(steps[n])
        cell = lambda s, x, y: s[(y * p.w + x) * 4:][:4]
        blue, red = cell(new, p.w // 2, p.h // 2), b"\0\0\xff\xff"
        dots = lambda s: memoryview(s).cast("I")
        share = [sum(dots(s)[y * p.w + 1:(y + 1) * p.w:7].tolist().count(dots(blue)[0]) for y in range(1, p.h, 7)) for s in steps[n]]
        assert blue != red and share == sorted(share) and share[0] < share[-1] / 9, share[:9]
        middle = steps[n][len(steps[n]) // 2]
        assert (cell(middle, p.w // 2, p.h // 2) == red) == away and (cell(middle, 1, 1) == red) != away
# the app opens out of the dark and closes into it: each step has the finished picture within a circle, and nothing around it
a.game_up, a.stack = False, a.stack[:1]
sys.modules["smz3.app"].OPENING = 1.8                            # (a busy computer takes its time over each picture)
for closes in (False, True):
    steps, show = [[], []], b.display.show

    def watch(n, *q):
        show(n, *q)
        steps[n].append(pic(b.display.panels[n]))
    b.display.show = watch
    a.dirty = True
    (a.leave if closes else lambda: a._iris(False))()
    b.display.show = show
    for p, seen in zip(b.display.panels, steps):
        full, black, was = seen[0 if closes else -1], b"\0\0\0\xff" * (p.w * p.h), None
        assert len(seen) >= 4 and seen[-1 if closes else 0] == black != full, (closes, len(seen))
        for s in seen[1:-1:3]:
            row = lambda y, of: of[y * p.w * 4:(y + 1) * p.w * 4]
            wide = []
            for y in range(p.h):
                r = row(y, s)
                l = next((x for x in range(0, p.w, 1) if r[x * 4:x * 4 + 4] != black[:4]), p.w) if r != row(y, black) else p.w
                assert r[l * 4:(p.w - l) * 4] == row(y, full)[l * 4:(p.w - l) * 4] if l * 2 < p.w else 1, (closes, y, l)
                wide.append(max(0, p.w - 2 * l))
            assert was is None or (sum(wide) <= was + p.w * 9 if closes else sum(wide) + p.w * 9 >= was), (closes, sum(wide), was)
            was = sum(wide)
assert a.quit
b.close()
log = open(tmp + "/log").read()
assert "lease 202 %d" % top.crtc in log and "LEASED" not in log and "unknown" not in log, log
print("ok", size, [l for l in log.splitlines() if not l.startswith("flip")])
