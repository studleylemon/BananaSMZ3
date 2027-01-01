"""SMZ3-DS: what is on screen, what a touch or a button does, and starting the game."""
import hashlib
import collections
import json
import math
import os
import queue
import struct
import threading
import time
import traceback
import zipfile
import zlib

from . import emu as emu_mod
from . import (
    battery, bird, border, camp, credits, fanfare, finale, foes, folk, game, glass, hands, hints, hotkeys, icons, keyring, latch, launch, levels, logic, mapmaker, mapview, menus, music, names, net, players, pond, prizes, qr, rest,
    rom, route, summary, swords, sync, title, tour, ui, voyage, where)
from .ui import (BLACK, BLUE, BOTH, DARK, DIM, FAINT, GOLD, GREEN, H, INK, LINE, METROID, ORANGE, PANEL, RAISED, RED,
                 W, ZELDA)

SHADES = 10                 # of its red
PULSE = 1.1                 # seconds from one red to the next while a boss keeps one waiting
SHAKE, SHAKES = 1 / 60, 2    # while the ground rumbles: how long the picture stays off to one side; how far
NEWS = 3.0                  # seconds an item found shows on the status line
SLIDE = 0.28                # seconds the row of buttons takes to slide away
DPAD = {544: (0, -1), 545: (0, 1), 546: (-1, 0), 547: (1, 0)}
STATES = {net.DISCONNECTED: ("Away", FAINT), net.REGISTERING: ("Joining", DIM), net.REGISTERED: ("Joined", DIM),
          net.IDENTIFYING: ("Connecting", DIM), net.PATCHING: ("Connecting", DIM), net.READY: ("Ready", GOLD),
          net.PLAYING: ("Playing", GREEN), net.COMPLETED: ("Released", ORANGE)}

TOP, TALL = 8, 36                # where all that is in the top line starts, and its height: the same on every page
GAP = 6                         # between any two things beside or under each other; 12 to the edge of the screen
SAY = 368                   # the status line's room for words, beside the battery


def ago(t):
    s = max(0, time.time() - t)
    return "just now" if s < 60 else "%d min ago" % (s // 60) if s < 3600 else "%d h ago" % (s // 3600) \
        if s < 86400 else time.strftime("%b %d", time.localtime(t)).replace(" 0", " ")


def clock(stamp):
    """The service's UTC time -> this device's"""
    t = sync.moment(stamp)
    if t is None:
        return ""
    l, n = time.localtime(t), time.localtime()
    return time.strftime("%H:%M" if l[:3] == n[:3] else "%b %d, %H:%M", l)


# the parts of the zoom's slider: the picture's size, and what is on it
KNOBS = (("close.more", 24, 24, [(4, 10, 16, 4, 1), (10, 4, 4, 16, 1)]), ("close.less", 24, 12, [(4, 4, 16, 4, 1)]),
         ("close.track", 12, 116, [(4, 4, 4, 108, 1.5)]), ("close.knob", 26, 26, [(4, 4, 18, 18, 9)]))
TURN = .4                               # and until a game's page is there, or gone
OPENING = .6                            # seconds until the app is out of the dark, or back in it


class App:
    def __init__(self, store, backend, emulator, folders, opens=False):
        self.store, self.backend, self.emu, self.folders = store, backend, emulator, folders
        self.jobs = queue.Queue()
        self.soft = collections.deque()             # those after which the page can stay as it is: see quietly()
        self.dirty = True
        self.scroll = {}
        self.focus = self.pressed = self.touch = None
        self.two = None                     # two fingers are down: what moves with them, called with (x, y, how far apart)
        self.power, self.power_at = None, 0.0       # battery.read()'s answer, and when to ask again
        self.tapped = None          # where a finger was let go last; None: a button did it
        self.pad = False                    # the d-pad was used last: the focus ring shows
        self.canvas = ui.Canvas()
        self.toast_text, self.toast_until, self.toast_color = "", 0, GOLD
        self.now = time.monotonic()                 # when the picture is of
        self.over, self.over_due, self.over_cost, self.stirred = [], None, 0.005, False    # what moves on top of it
        self.worn, self.cost = None, 0.02           # the theme on the screen; the seconds a picture takes
        self.players = False                        # Link and Samus are drawn, for the map
        self.note_text, self.note_until = "", 0     # an answer to a button, on the Map tab's status line
        self.lows, self.was_stuck = (None, []), False     # shorts(), and for what; stuck() a moment ago
        self.news_text, self.news_until = "", 0     # and the items found, one after the other
        self.party = None                           # the one the fanfare is for, and since when
        self.partying = None                        # the one whose fanfare is on the panel
        self.dark = False                   # the player is in the Dark World, as far as the panel shows it
        self.getting = None                 # the room whose game is being got ready, until it starts
        self.lending = threading.Lock()     # (one at a time puts a game's music in its place)
        self.starting = None                # set once the emulator has been started, or couldn't be
        self.launch = None                  # launch.Launch: into the world, until their place is known; launch.Quick
        self.border = None                  # what surrounds a pixel-perfect picture
        self.wait = None                    # launch.Wait: the game is at its title screen or its menu
        self.fight = None                   # foes.Fight: the boss they are up against goes about over the map
        self.feat = None                    # foes.Feat: what they won, all over the panel
        self.ported = None                  # the room whose game the mirror's portal was drawn from
        self.magic = []                     # folk.Magic, as fairies heal Link
        self.blades = []                    # the swords and silver arrows still to be shown: (sync.News, since when)
        self.blade = None                   # Link's sword as it was last seen: (the room, its loaded states, which)
        self.grab = None                    # swords.Grab: the hand has him
        self.caught = None                  # when the hand last had him: sync.Room.grabbed
        self.sharper = []                   # each step up since then: (which, when)
        self.pond = None                    # pond.Pond: they are by the catfish
        self.fished = False                 # he was there, and swam away
        self.angled = None                  # the room whose game he was drawn from
        self.camp = None                    # camp.Camp: they are under the bridge, or on the way there
        self.credited = 0.0                 # until when a prize in Metroid is the last boss's, which was told already
        self.flying = False                 # the bird was called, and hasn't set out with them yet
        self.bare = None                    # only that is drawn into the map's place: "map" or "camp", to keep a picture of it
        self.quake_at = 0.0                 # when the picture jumps next, while the ground shakes
        self.latch = None                   # latch.Latch: a Metroid, while it has Samus
        self.glass = None                   # glass.Glass: that of the Glass Tunnel, while they are in it
        self.voyage = None                  # voyage.Voyage: the player is on the way to another world
        self.hot = None                     # what a hotkey just did: (icon, words, until when it shows)
        self.slow = self.mute = False
        self.unpacking = None       # the zip that is being unpacked: [name, how far, whether to stop]
        self.built_music, self.no_music = None, ""      # the pack chosen when the game started; why it has none
        self.built_ways = {}                # and how its packs were numbered
        self.anew = False                   # it starts once more when it has ended, from its title screen
        self.built_look = None              # the look() the game that runs was built with
        self.flashes = {}                   # a hotkey's button looks pressed until then
        self.due = None                     # when to draw again at the latest
        self.room = None
        self.keys = hotkeys.Hotkeys(store.hotkeys)
        self.capture = None
        self.finding = False
        self.sheets = set()
        self.quit = False
        self.shader_on = bool(store.settings["shader"])
        self.inside = False                 # whether a game's page was open when last drawn
        self.closing = False                # its game has just ended
        self.menu = ZELDA                   # the colours of the menus, by the button that led there
        self.game_up = False
        self.sample = 0                     # until when the boss warning is shown for a look at it
        self.levels, self.level, self.level_until = levels.Levels(), None, 0    # the volume or brightness, just changed
        self.pace = None                    # how evenly the tunnel into a game runs
        self.sound = None                   # the menus' music, where there is a speaker
        self.leaving = False
        self.atlas = mapview.Atlas(self)
        backend.image("glyphs", *ui.glyph_sheet(), bottom=True)
        backend.image("veil", *rest.veil(), bottom=True)
        for name, w, h, shapes in KNOBS:
            backend.image(name, w, h, ui.soft(w, h, shapes))
        backend.image("alarm", 160, 120 * SHADES, b"".join(bytes((255, 16, 24, 26 + 9 * i)) * (160 * 120) for i in range(SHADES)),
                      bottom=True)
        backend.image("alarm.edge", W, 10 * SHADES, b"".join(bytes((255, 16, 24, 60 + 21 * i)) * (W * 10) for i in range(SHADES)),
                      bottom=True)
        backend.image("dusk", 160, 120 * mapview.DUSKS, b"".join(bytes((8, 12, 14, 255 * (i + 1) // mapview.DUSKS)) * (160 * 120)
                                                                for i in range(mapview.DUSKS)), bottom=True)
        backend.image("gray", *foes.gray(), bottom=True)
        backend.image("vortex", *hands.vortex(), bottom=True)
        for pack in ("theme.pack", "title.pack"):
            with open(os.path.join(ui.HERE, "data", pack), "rb") as f:
                for name, p in mapmaker.unpack(f.read()).items():
                    backend.image(name, *p)
        self.sketching = False              # they are being made: all else is slower meanwhile
        self.little = set()                 # the title's little Link and Samus, out of the games that are there
        self.settled = False                # whether no more of them are to come
        self.tried = []                     # which were made, or tried, and out of what
        self.looked = False                 # whether a look for the two games has ended since the start
        self.scanned = None                 # (files looked at, all of them) while it goes through the card
        self.pictures = {}                  # the little ones, kept on the card: there at once, and without their games
        self.source = {}                    # out of what each was made: built_games()' word for it, or "own"
        try:
            with open(os.path.join(store.folder, players.KEPT), "rb") as f:
                for k, p in mapmaker.unpack(f.read()).items():
                    k, _, mark = k.partition(" ")
                    if k[1:] in (".link", ".samus"):
                        self.pictures["t" + k[1:]], self.source["t" + k[1:]] = p, mark
        except (OSError, ValueError, struct.error, zlib.error):
            pass                            # (they are made again)
        for name, p in self.pictures.items():
            backend.image(name, *p)
            self.little.add(name)
        self.stack = [Home(self)]
        self.title = title.Title(self)
        self.above, self.above_due, self.above_cost = None, None, 0.02      # the top screen, when it moves again
        self.above_calm = 0
        self.above_at, self.above_beats = 0, 2      # when its next picture is seen, and how many of the panel's that is
        emulator.on_exit = lambda: self.post(self._game_ended)
        self.opening = opens                # it comes out of the dark first, and looks for the games then
        if opens:
            self.finding = True
        else:
            self.find_roms()

    # -- plumbing --------------------------------------------------------

    @property
    def settings(self):
        return self.store.settings

    def enter(self, theme, screen):
        self.menu = theme
        self.push(screen)

    @property
    def frame(self):
        """how long a picture stays while all of it moves, which is never for long: two thirds of the time may go into
        drawing (one takes 21 ms on the RG DS, and what is on top 2 ms)"""
        return min(0.12, max(1 / 30, self.cost * 1.5))

    def animate(self, seconds=0.0, rush=False, best=1 / 30):
        """draw what is on top again after this long. On the beat of a clock, so that the steps are even: 30 a second,
        fewer where that would take more than a third of the time; rush: more than four fifths, for a few seconds. best: the most often it may be"""
        beat = best
        while beat < min(0.12, self.over_cost * (1.25 if rush else 3)):
            beat += 1 / 60 if rush else 1 / 30
        t = max(self.now + seconds, (self.now // beat + 1) * beat)
        self.over_due = t if self.over_due is None else min(self.over_due, t)

    @property
    def hyrule(self):
        """Zelda's colours: others while one is in its Dark World"""
        return DARK if self.dark else ZELDA

    def theme(self):
        """the colours of the game one is in; both while there is none"""
        s, r = self.screen, self.room
        if isinstance(s, Home):
            return BOTH
        if isinstance(s, RoomScreen):
            if not r or not r.seed or s.page == 0 and not s.up:
                return BOTH
            if s.page == 0 and self.wait and self.wait.shown and s.tour is None:
                return BOTH
            if s.page == 0:
                return METROID if s.map.view == "s" else self.hyrule
            if s.page == 1 and s.view < 2:
                return METROID if s.view else self.hyrule
        if r and r.side:
            return METROID if r.side == "s" else self.hyrule
        return self.menu

    def set(self, key, value):
        self.settings[key] = value
        self.store.save()
        self.dirty = True

    def changed(self):
        self.dirty = True
        self.backend.wake()

    def moved(self):
        self.stirred = True
        self.backend.wake()

    def post(self, fn):
        self.jobs.put(fn)
        self.backend.wake()

    def quietly(self, fn):
        """as post(), for what only moves on top of the page: that isn't drawn anew for it"""
        self.soft.append(fn)

    def work(self, fn, done=None, fail=None):
        """fn() on a thread; done(answer) or fail(text) back here"""
        def run():
            try:
                r = fn()
            except (net.NetError, rom.RomError, emu_mod.EmuError, music.PackError) as e:
                text = str(e)
            except OSError as e:
                text = "The card can't be written: %s" % (e.strerror or e)
            except Exception as e:
                traceback.print_exc()
                text = "Something went wrong (%s)" % type(e).__name__
            else:
                if done:
                    self.post(lambda: done(r))
                return
            self.post(lambda: (fail or self.alert)(text))
        threading.Thread(target=run, daemon=True).start()

    def shorts(self, room):
        """the places that hold who has no Power Bomb left, as route.short() has them: the map's yellow ones"""
        state, flags = room.player, room.g.get("flags", "")
        if not state:
            return []
        key = room, state.key, flags
        if self.lows[0] != key:
            was = self.lows[1] if self.lows[0] and self.lows[0][0] is room else []
            self.lows = key, was                                # (as it was, until that is worked out)

            def done(got):
                if self.lows[0] == key and got != was:
                    self.lows, self.dirty = (key, got), True
            self.work(lambda: route.short(state, bytes.fromhex(flags)), done, lambda t: None)
        return self.lows[1]

    def bird_comes(self, r):
        return bool(r.calls and self.emu.running and not self.emu.paused and not self.flying)

    def fly(self, n):
        """a landing place of the flute's bird was tapped"""
        r = self.room
        p = r and r.where
        if not p or p["g"] != "z" or p.get("w") != 0 or not self.emu.running:
            return self.note(hands.AWAY, 4)
        if not self.bird_comes(r):
            return self.note("The bird is on its way" if self.flying else hands.NOT_NOW, 4)
        x, y = hands.LANDS[n]
        place = names.here({"g": "z", "w": 0, "x": x, "y": y})[0]

        def go():
            def run():
                try:
                    wrong = hands.fly(self.emu, n)
                except ValueError as e:
                    wrong = str(e)
                except Exception as e:
                    print("fly:", repr(e), flush=True)
                    wrong = "The game didn't answer. Try again"
                self.flying = False
                self.post(lambda: self.note(wrong, 4) if wrong else setattr(self, "dirty", True))
            if self.game_up and self.room is r and not r.race and not self.flying:
                self.flying = True
                self.note("The bird is on its way", 4)
                threading.Thread(target=run, daemon=True).start()
        self.push(Ask(self, "Fly there?", "The bird takes you to %s." % place, "Fly", go, no="Stay here"))

    def stuck(self, room):
        """whether they are in such a place now, and have none left: then the app has some more"""
        p = room.where if room and self.game_up and room.spent else None
        return bool(p and p["g"] == "s" and any((p["a"], round(p["x"]), round(p["y"])) in t[2] for t in self.shorts(room)))

    def toast(self, text, color=GOLD, seconds=3.0):
        self.toast_text, self.toast_color, self.toast_until = text, color, time.monotonic() + seconds
        self.dirty = True

    def note(self, text, seconds=2.5):
        """a word on what a button did: on the Map tab's status line where that shows"""
        s = self.screen
        if self.game_up and isinstance(s, RoomScreen) and s.page == 0:
            self.note_text, self.note_until = text, time.monotonic() + seconds
            self.dirty = True
        else:
            self.toast(text, GREEN, 1.5)

    def did(self, icon, text, seconds=3.0):
        """what a hotkey or its button did just now, for the status line, which lights up for it"""
        self.hot, self.dirty = (icon, text, time.monotonic() + seconds), True
        if not isinstance(self.screen, RoomScreen):
            self.toast(text, GOLD, seconds)

    def doing(self):
        """-> (icon, words) while a hotkey is at work or has just been, or None"""
        e = self.emu
        if not self.game_up or not e.running:
            return None
        if "REWIND" in e.held:
            return "rewind", "Rewinding"
        if self.hot:
            return self.hot[:2]
        return ("wait", "Slow motion") if self.slow else ("fast", "Fast forward") if e.fast else \
            ("pause", "Paused") if e.paused else None

    def flash(self, action):
        self.flashes[action] = time.monotonic() + 0.35
        self.dirty = True

    def lit(self, action):
        return action in self.flashes

    def again(self, seconds):
        """draw again after this long, whatever happens"""
        t = time.monotonic() + seconds
        self.due = t if self.due is None else min(self.due, t)

    def _clock(self, now):
        """what ends or changes by itself"""
        if now >= self.power_at:
            power, self.power_at = battery.read(), now + 5
            if power != self.power:
                self.power, self.dirty = power, True
        level = self.levels.news()
        if level:
            self.level, self.level_until, self.dirty = level, now + levels.LASTS, True
        elif self.level and now >= self.level_until:
            self.level, self.dirty = None, True
        for k in [k for k, t in self.flashes.items() if now >= t]:
            del self.flashes[k]
            self.dirty = True
        if self.hot and now >= self.hot[2]:
            self.hot, self.dirty = None, True
        if self.note_text and now >= self.note_until:
            self.note_text, self.dirty = "", True
        r = self.room
        news = r.news if r and not self.feat else None
        if self.news_text and now >= self.news_until and not self.note_text:
            self.news_text, self.dirty = "", True
        if news and not self.news_text and not self.note_text:
            self.news_text, self.news_until, self.dirty = news.popleft(), now + NEWS, True
            given = self.camp and self.camp.there and r.handed and getattr(self.news_text, "item", None) == r.handed[0] and \
                now - r.handed[1] < 6                   # (he holds it out himself)
            if not given and self.settings["fanfare"] and self.game_up and isinstance(self.screen, RoomScreen) and \
                    isinstance(self.news_text, sync.News) and len(news) < fanfare.MANY:
                if self.news_text.item in (swords.SWORD, swords.SILVER) and self.news_text.mine and self.atlas.foes:
                    self.blades.append((self.news_text, now))
                else:
                    self.party, self.news_until = (self.news_text, now), now + fanfare.LASTS     # (one after the other)
        stuck = self.stuck(r)
        if stuck != self.was_stuck:
            self.was_stuck, self.dirty = stuck, True            # (the button on the Items page)
        if r and r.ran_out and (stuck or not r.spent):          # (once they are where they can't get on without)
            r.ran_out = False
            if stuck:
                self.toast("Get Power Bombs from the Item screen", GOLD, 5)
        if r and r.crossing is not None:
            to, r.crossing = r.crossing, None
            if not to:
                if self.voyage and not isinstance(self.voyage, finale.Finale):
                    self.voyage.ends = self.voyage.ends or now
            elif (to in voyage.KINDS or to == "bird" and self.backend.has_image("bird")) and not self.launch and not self.wait and \
                    not self.leaving and self.settings["voyage"] and self.game_up and isinstance(self.screen, RoomScreen):
                self.voyage = bird.Swoop(now, r.flown) if to == "bird" else voyage.Voyage(to, now)
                self.spread(now, self._voyage)
        self._pane(now, r)
        self._bite(now, r)
        self._foes(now, r)
        self._camp(now, r)
        self._blades(now, r)
        self._hand(now, r)
        self._pond(now, r)
        self._heal(now, r)
        if r and r.portal and r.people and self.game_up and self.ported is not r:
            self.make_portal(r)
        if self.launch:
            s = self.screen
            if not isinstance(s, RoomScreen) or s.room is not r:
                self.launch, self.dirty = None, True
            else:
                was = self.launch.ends
                self.launch.step(now, s.busy, self.game_up, r, self.atlas.world)
                self.dirty = self.dirty or was != self.launch.ends      # (the page as it is now lies beneath)
                if was is None and self.launch.ends and self.launch.menu:
                    self.wait = launch.Wait(now, self.emu.loads, True)
        if self.wait:
            self._wait(now, r)
        elif self.started_over(now):
            if isinstance(self.screen, RoomScreen):
                self.screen.go(0)
            self.begin()
        if isinstance(self.voyage, finale.Finale):
            was = self.voyage.ends
            self.voyage.step(now, self.game_up)
            self.dirty = self.dirty or was != self.voyage.ends      # (the page as it is now lies beneath)
        elif self.voyage and not self.game_up:
            self.voyage, self.dirty = None, True
        elif self.voyage and r and r.where and self.voyage.there(r.where):
            self.voyage.arrive(now)
        if not self.held(now):
            self.dark = bool(self.game_up and r and r.side == "z" and r.dark)
        if self.due is not None and now >= self.due:
            self.due, self.dirty = None, True
        ends = list(self.flashes.values()) + [t for t in (self.due, self.over_due, self.above_due) if t is not None]
        ends += [self.hot[2]] if self.hot else []
        ends += [self.level_until] if self.level else []
        ends += [self.note_until] if self.note_text else [self.news_until] if self.news_text else []
        return max(0.0, min(ends) - now) if ends else 1.0

    def _foes(self, now, r):
        """the boss over the map, and what they won"""
        up = r if r and self.game_up else None
        foe = up and up.foe if self.settings["bosses"] and not self.race else None
        there = bool(foe and self.atlas.foe(foe[0]))
        f = self.fight
        if f:
            if not foe or foe[0] != f.name:
                f.leave(now, False)
            elif foes.ends(foe, now):
                f.leave(now, True)
            if foe and foe[0] == "lanmo" == f.name:
                f.follow(up.snakes, now)
            if f.gone(now) or not up:
                self.fight, self.dirty = None, True
            elif f.settled(now) != f.still:
                f.still, self.dirty = f.settled(now), True      # (from then on the gray is part of the page beneath)
        elif there and foes.begins(foe, now):
            self.fight, self.dirty = (foes.Snakes if foe[0] == "lanmo" else foes.Strider if foe[0] in foes.PACE else foes.Fight)(
                foe[0], now), True
        if not up or not self.settings["fanfare"]:
            self.feat = None
            if up:
                up.prizes.clear()
            return
        if up.fallen and now - up.fallen[1] > 240:
            up.fallen = None
        if up.side == "s" and now < self.credited:      # (the last one's prize, told with its boss)
            up.prizes.clear()
        if self.feat or self.voyage or self.launch or not isinstance(self.screen, RoomScreen):
            return
        name = up.fallen[0] if up.fallen else None
        metroid, won = name in foes.METROID, None
        if up.prizes and not metroid:
            kind, bit = up.prizes.popleft()
            won = foes.prize({"pendant": 0, "crystal": 0x40, "token": 0x80}[kind], bit)
        elif not name or up.waking or now - up.fallen[1] < 1 or not metroid and name not in foes.ALONE:
            return
        elif metroid:
            mark = up.rules and next((up.rules.marks.get(k) for k, b in prizes.ZEBES.items() if b == name), None)
            won = foes.prize(*mark) if mark else None
            up.prizes.clear()
        need = ["rays"] + ([name] if name else [])
        if not all([self.atlas.foe(n) for n in need]):
            if won and not metroid:
                up.prizes.appendleft((kind, bit))
            if self.atlas.foes:
                self.again(.1)
            return
        self.feat = foes.Feat(now, name, won, metroid)
        if metroid:
            self.credited = now + 30
        if won and not metroid and name is None and up.side == "s":
            self.feat.metroid = True
        up.fallen, self.dirty = None, True

    def _blades(self, now, r):
        """a scene of its own for each sword, once the game has given it to Link, and for the silver arrows"""
        if not r or not self.game_up or not self.settings["fanfare"]:
            self.blades, self.blade, self.sharper = [], None, []
            return
        which = ((r.items or {}).get("have") or {}).get("sword")
        if which is not None:
            was, self.blade = self.blade, (r, r.loads, which)
            if not was or was[:2] != self.blade[:2]:        # (a state was loaded: that is no step up)
                self.sharper = []
            elif was[2] < which <= 4:
                self.sharper += [(n, now) for n in range(was[2] + 1, which + 1)]
        self.sharper = [s for s in self.sharper if now - s[1] < 20]
        self.blades = [b for b in self.blades if now - b[1] < swords.WAITS]
        if not self.blades or self.feat or self.voyage or self.launch or self.party or not isinstance(self.screen, RoomScreen):
            return
        there = self.atlas.foe(swords.FILE)
        for b in self.blades:
            silver = b[0].item == swords.SILVER
            since = b[1] if silver else max(b[1], self.sharper[0][1]) if self.sharper else now
            if not there and now - since > 5:               # (it has no pictures: the fanfare any item gets)
                self.blades.remove(b)
                self.sharper = self.sharper[not silver:]
                self.party, self.news_until = (b[0], now), now + fanfare.LASTS
                return
            if there and (silver or self.sharper):
                self.blades.remove(b)
                self.feat, self.dirty = swords.Scene(now, 5 if silver else self.sharper.pop(0)[0], b[0].head, self.dressed(r)), True
                return

    def _hand(self, now, r):
        """the hand that takes Link back to where he came in, in the map's place"""
        if self.grab and (self.grab.over(now) or not self.game_up):
            self.grab, self.dirty = None, True
        on = r and self.game_up and self.settings["voyage"]
        if on and r.gates and r.gates[0] in swords.ROOMS:
            self.atlas.foe(swords.FILE)                         # (there before the hand is)
        at = r.grabbed if on else None
        if at is None or at == self.caught or now - at > 1 or self.grab or self.camp or self.fight or self.voyage or \
                self.launch or not self.shows(getattr(self.screen, "map", None)) or not self.atlas.foe(swords.FILE):
            return
        self.caught, self.grab, self.dirty = at, swords.Grab(at, self.dressed(r)), True

    def dressed(self, r):
        """which of their own pictures of Link the scenes take: his mail's; None: the game's plain ones"""
        return min(2, ((r.items or {}).get("have") or {}).get("mail", 0)) if self.backend.has_image("me.hold") else None

    def _pond(self, now, r):
        """the catfish in his pond, over the lower part of the map"""
        fish = r.fish if r and self.game_up and self.settings["voyage"] else None
        if fish is None or any(f[1] == 1 and f[3] for f in fish):       # (or an earlier moment was loaded)
            self.fished = False
        p = r.where if fish is not None else None
        far = math.dist(pond.SPOT, (p["x"], p["y"])) if p and "w" in p else 99
        if not self.pond:
            if not fish or self.fished or fish[0][1] > 3 or far > pond.NEAR[0] or not r.people or self.camp or \
                    not isinstance(self.screen, RoomScreen):
                return
            if self.angled is not r:
                self.angled = r
                self.work(lambda: r.people.look_at(self.emu, pond.picture),
                          lambda pic: self.backend.image("catfish", *pic, bottom=True),
                          lambda text: print("pond:", text, flush=True))
            if not self.backend.has_image("catfish"):
                return
            self.pond, self.dirty = pond.Pond(now), True
        self.pond.step(now, far <= pond.NEAR[1], fish)
        if self.pond.over or not self.game_up:
            self.fished = self.pond.gone is not None        # (not again for what he threw)
            self.pond, self.dirty = None, True

    def make_portal(self, room):
        """the pictures of the mirror's portal, as it first shows"""
        self.ported = room
        self.work(lambda: room.people.portal(self.emu), lambda pic: (self.backend.image("portal", *pic, bottom=True),
                                                                     setattr(self, "dirty", True)),
                  lambda text: print("portal:", text, flush=True))

    def _heal(self, now, r):
        """a fairy heals Link: her magic goes over the page"""
        if not r or not r.healed:
            return
        (kind, at), r.healed = r.healed, None
        if not self.game_up or not self.settings["fanfare"] or now - at > 1 or self.voyage or self.launch or \
                not isinstance(self.screen, RoomScreen) or not r.people:
            return
        great = kind == "great"

        def begin(pic):
            self.backend.image("fairy", *pic, bottom=True)
            if self.room is r and self.game_up:
                if great:
                    self.magic = []
                self.magic = self.magic[-2:] + [folk.Magic(time.monotonic(), great)]
                self.dirty = True
        self.work(lambda: r.people.fairies(self.emu), begin, lambda text: print("fairy:", text, flush=True))

    def _magic(self, c):
        if self.voyage or self.launch:
            self.magic = []
        self.magic = [m for m in self.magic if m.draw(c, self.now)]
        if self.magic:
            self.animate(rush=True)

    def _camp(self, now, r):
        """the place under the bridge instead of the map"""
        at = r.under if r and self.game_up and self.settings["voyage"] else None
        if not self.camp:
            if not at or not self.atlas.foe("camp") or at[0] == "out" or not isinstance(self.screen, RoomScreen):
                return
            self.camp = camp.Camp(now)
            r.handed = None
        if self.camp.step(now, at, self._blocks):
            self.dirty = True
        if self.camp.over or not self.game_up:
            self.camp, self.dirty = None, True
        elif r.handed and self.camp.there and not self.camp.item:
            self.camp.gave(r.handed[0], now)

    def _blocks(self, what):
        """the map's part of the page as it is with the map, or the place under the bridge: in blocks of each size"""
        b, s = self.backend, self.screen
        if not hasattr(b, "blocks") or not isinstance(s, RoomScreen) or s.page or s.map.picking or s.gear:
            return None
        self.bare, b.hold = what, True
        try:
            self.draw()
            return b.blocks(s.map_box(), [camp.FINEST * (i + 1) for i in range(camp.SIZES)])
        finally:
            self.bare, b.hold, self.dirty = None, False, True

    def _shake(self, now):
        """the picture jumps to and fro while the ground does in the game -> the seconds until it does next, or None"""
        b, r = self.backend, self.room
        by = r and r.shaking if self.game_up and self.settings["voyage"] else None
        if not hasattr(b, "again"):
            return None
        if not by:
            if b.tilt != (0, 0):
                b.tilt = 0, 0
                b.again()
            return None
        if now >= self.quake_at:
            way = -1 if sum(b.tilt) > 0 else 1
            b.tilt = tuple(way * SHAKES if v else 0 for v in by)
            self.quake_at = now + SHAKE
            if not self.dirty:
                b.again()
        return max(0, self.quake_at - time.monotonic())

    def _feat(self, c):
        f = self.feat
        if f and f.draw(c, self.now, self.backend.has_image("prizes"), self.atlas.letters.get("s" if f.metroid else "z")):
            self.animate(rush=True)
        else:
            self.feat = None

    def _pane(self, now, r):
        """the glass over the page follows the tunnel's"""
        there = r and self.game_up and self.settings["voyage"] and self.backend.has_image("glass")
        what, way, at = r.glass if there else ("", 0, 0)
        had = self.glass and (self.glass.what, self.glass.at)
        if what == "pane" and (not self.glass or self.glass.what != "pane") or what == "crack" and not self.glass:
            self.glass = glass.Glass(now, way)
        if self.glass:
            self.glass.turns(what, way, at, now)
        if had != (self.glass and (self.glass.what, self.glass.at)):
            self.over_due = now

    def _bite(self, now, r):
        """a Metroid that has Samus has this screen too"""
        p = r and r.where
        there = bool(p and self.game_up and self.settings["voyage"] and p["g"] == "s" and p.get("id") in latch.ROOMS and
                     self.atlas.foe(latch.FILE))        # (asked for as they come in)
        has = there and r.latched
        if has and not self.latch:
            self.latch, self.dirty = latch.Latch(now), True
        if self.latch:
            was = self.latch.left
            self.latch.follow(has, now)
            if was != self.latch.left:
                self.over_due = now

    def _latch(self, c):
        if self.latch and isinstance(self.screen, RoomScreen):
            if self.latch.draw(c, self.now, foes.recipes()[latch.FILE]["size"]):
                self.animate(.04)
            else:
                self.latch = None

    def _glass(self, c):
        if self.glass and isinstance(self.screen, RoomScreen):
            more = self.glass.draw(c, self.now)
            if more is False:
                self.glass = None
            elif more is not None:
                self.animate(more, True)

    def _wait(self, now, r):
        w, s = self.wait, next((s for s in self.stack if isinstance(s, RoomScreen)), None)
        if not s or s.room is not r:
            self.wait, self.dirty = None, True
            return
        covered = not self.launch or self.launch.has_shut(now)
        if w.over:
            if covered:
                self.wait, self.dirty = None, True
                s.end_tour()                    # (out of sight: it opens on the page as it was before the tutorial)
            return
        if covered and not w.shown:
            w.shown = self.dirty = True
        does = w.step(now, s.busy or self.leaving or self.anew, self.game_up, r, self.emu.loads)
        if does == "enter" and self.screen is s:
            self.launch, w.over = launch.Launch(now, True), True
            self.spread(now, self._launch)
        elif does:
            self.wait, self.dirty = None, True
            if does == "enter" or r.where:      # (a slot was loaded: they play already)
                s.end_tour()

    def spread(self, now, tunnel):
        """a tunnel sets out over the page, which stays as it was last seen, with all that moved on it: to draw it anew
        would hold up the first pictures"""
        self.dirty = True                           # (once it is out of sight)
        if self.worn:
            still = [o for o in self.over if o[0] != "v" and not (o[0] == "i" and o[1].startswith("alarm"))]
            self.canvas.tops = [(None, self.worn, lambda c: c.ops.extend(still), False)]
            self.canvas.on_top(tunnel)
            self.over_due, self.backend.rush = now, True

    def started_over(self, now):
        """whether the game went back to its title screen by itself: by RetroArch's own menu, or its own"""
        r, e = self.room, self.emu
        since = r.menu_at if r and self.game_up and e.running else None     # (it is None as soon as they play)
        return since is not None and r.idles and not r.credits and now - max(since, e.quiet_until) >= launch.AGAIN and \
            not (self.launch or self.voyage or self.leaving or self.anew)

    def begin(self):
        """the game starts from its title screen"""
        now = time.monotonic()
        self.launch, self.wait, self.dirty = launch.Quick(now), launch.Wait(now, self.emu.loads), True

    def goes_on(self):
        """whether Play leads right into the world: to the state in which the game was closed"""
        g = self.room.g
        return bool(self.resumes and not self.anew and not g.get("at_menu") and g.get("rom") and
                    emu_mod.rests(self.store.game_folder(self.room.guid), g["rom"]))

    def held(self, now):
        """the page is not drawn anew: the tunnel to another world spreads over it, or the one into the game hides it"""
        return bool(isinstance(self.screen, RoomScreen) and self.screen.map.hushed() or
                    self.glass and self.worn and self.glass.moves(now) and isinstance(self.screen, RoomScreen) or
                    self.voyage and self.worn and self.voyage.opens(now) or
                    self.launch and self.worn and (self.launch.opens(now) or self.launch.ends is None and
                                                   self.launch.covers(now)) or
                    self.feat and self.feat.covers(now) and now - self.feat.since > 2 * foes.OPENS or
                    self.party and self.partying is self.party[0] and fanfare.moves(now - self.party[1]))

    def shows(self, map_):
        """whether that map is on the panel"""
        s = self.screen
        return isinstance(s, RoomScreen) and s.map is map_ and s.page == 0 and not map_.picking and not self.voyage and \
            not self.launch

    def alert(self, text):
        self.toast(text, RED, 6.0)

    def push(self, screen):
        self.stack.append(screen)
        self.focus = None
        self.dirty = True

    def plain(self):
        """something can't be drawn: the game's page anew, without all that was open or on the way"""
        self.party = self.launch = self.wait = self.voyage = self.glass = self.latch = self.touch = self.focus = self.pressed = None
        if self.room:
            self.stack = self.stack[:1] + [RoomScreen(self, self.room)]
        self.dirty = True

    def pop(self):
        if len(self.stack) > 1:
            self.stack.pop().closed()
            self.focus = None
            self.dirty = True

    @property
    def screen(self):
        return self.stack[-1]

    # -- one turn of the main loop ---------------------------------------

    def tick(self, wait=0.25):
        if self.opening:
            self.opening = False
            self.title.born = time.monotonic()
            try:
                self._iris(False)
            finally:
                self.title.born = self.title.last = time.monotonic()    # (it goes on from the picture that was there)
                self.finding, self.dirty = False, True
                self.find_roms()
        now = time.monotonic()
        if self.sound:
            self.sound.want(self.settings["menu_music"])
        if self.toast_text and now > self.toast_until:
            self.toast_text, self.dirty = "", True
        wait = min(wait, self._clock(now))
        shake = self._shake(now)
        wait = wait if shake is None else min(wait, shake)
        for ev in self.backend.poll(0 if self.dirty and not self.held(now) else wait):
            self.input(*ev)
        if self.quit:                       # (it stays dark)
            return
        while True:
            try:
                self.jobs.get_nowait()()
            except queue.Empty:
                break
            self.dirty = True
        while self.soft:
            self.soft.popleft()()
        self.screen.idle()
        if self.stirred:                    # the player moved
            self.stirred = False
            if self.canvas.tops:            # (on the next beat: they are drawn a moment late anyway)
                self.over_due = self.over_due or 0
            else:
                self.dirty = True
        if self.held(time.monotonic()):
            if self.over_due is not None and time.monotonic() >= self.over_due:
                self.draw_over()
        elif self.dirty or self.theme() is not self.worn:     # (the player went over to the other game)
            self.dirty, self.due = False, None
            self.turn()
        elif self.over_due is not None and time.monotonic() >= self.over_due:
            self.draw_over()
        if self.above_due is not None and time.monotonic() >= self.above_due:
            self.draw_above()

    def draw_above(self):
        """what moves on the top screen, while no game has it"""
        self.above_due = None
        if self.game_up or not self.above or not self.above.tops:
            return
        start = self.now = time.monotonic()
        if abs(self.above_at - start) < .2:
            self.now = self.above_at            # (drawn as it is when it is seen: even steps, however long it takes)
        waited = self.backend.present(self.above.ops, None, (), self.above.over()) or 0
        cost = time.monotonic() - start - waited
        if not self.sketching:                  # (one that took long by itself, as with new pictures, says little)
            self.above_cost += (min(cost, self.above_cost * 1.5) - self.above_cost) / 8
        self._next_above()

    def _next_above(self):
        """Each picture stays for as many of the panel's own as the one before, so that it moves evenly: for one or two,
        or more where drawing would take over 80% of the time"""
        self.above_due = None
        if not self.above or not self.above.tops:
            return
        seen, every = self.backend.beat() if hasattr(self.backend, "beat") else (self.now, 1 / 60)
        need = lambda cost: max(math.ceil(cost * 1.2 / every + .1), math.ceil(cost / every / .8))
        beats = need(self.above_cost)
        if beats > self.above_beats:
            self.above_calm = self.now
        elif beats < self.above_beats:          # (faster again only with room to spare for a while: a steady pace looks best)
            beats = min(self.above_beats, need(self.above_cost * 1.3))
            if beats == self.above_beats:
                self.above_calm = self.now
            elif self.now - self.above_calm < 3:
                beats = self.above_beats
        self.above_beats = beats = min(12, beats)
        self.above_at = seen + beats * every
        self.above_due = max(seen, self.above_at - math.ceil(self.above_cost * 1.2 / every + .1) * every) + .05 * every

    def draw(self):
        c = self.canvas = ui.Canvas(self.focus if self.pad else None, self.pressed)
        start = self.now = time.monotonic()
        c.th = self.worn = self.theme()
        c.image(c.th.back, (0, 0, W // 2, H // 2), 0, 0, W, H)
        self.screen.draw(c)
        if self.bare:                       # (not shown: a look at the map alone)
            self.over = c.over()
            self.backend.present(None, c.ops, self.over)
            return
        if self.game_up or self.now < self.sample:
            c.on_top(self._alarm)
        if self.game_up:
            c.on_top(self._glass)
            c.on_top(self._latch)
        if self.voyage:
            c.on_top(self._voyage)
        if self.launch:
            c.on_top(self._launch)
        if self.toast_text:
            lines = ui.wrap(self.toast_text, 16, 1, W - 60)[:3]

            def toast(c):
                c.rect(12, 6, W - 24, 20 + len(lines) * 21, self.toast_color, 6)
                for i, l in enumerate(lines):
                    c.text(28, 16 + i * 21, l, 16, BLACK, 1)
            c.on_top(toast)
        if self.game_up and self.settings["fanfare"]:
            self.sheet("icons")             # (there before the first item is)
        if self.magic:
            c.on_top(self._magic)
        if self.party:
            c.on_top(self._party)
        if self.feat:
            c.on_top(self._feat)
        if self.level:
            c.on_top(lambda c: self.level and ui.level(c, *self.level))
        if self.pad and self.focus not in [h["key"] for h in c.hits] and c.hits:
            keep = [h for h in c.hits if h["key"] != "back"] or c.hits
            self.focus = keep[0]["key"]
            return self.draw()
        self.backend.rush = bool(self.launch or self.voyage)
        t = None
        if not self.game_up:
            t = ui.Canvas()
            self.screen.top(t)
        self.over_due = None
        self.over = c.over()
        self.above = t
        waited = self.backend.present(t.ops if t else None, c.ops, self.over, t.over() if t else ()) or 0
        if self.party and self.partying is not self.party[0]:   # (it begins now that the page is there: that took its time)
            self.partying, begins = self.party[0], self.party[1] + time.monotonic() - start
            self.party, self.news_until = (self.partying, begins), begins + fanfare.LASTS
        self._next_above()
        self.cost += (time.monotonic() - start - waited - self.cost) / 8

    def leave(self):
        """the app closes, into the dark"""
        self.atlas.stop()
        self._iris(True)
        self.quit = True

    def sweep(self, turn, away):
        """turn() puts the row of buttons away, or has it back: the page before it and the one after are drawn once, and
        the row slides between them"""
        b = self.backend
        self.pressed = None
        if not hasattr(b, "sweep") or self.launch or self.voyage or self.party or self.toast_text or \
                self.held(time.monotonic()):
            return turn()
        old, pages = b.keep(), [self.canvas]
        turn()
        self.dirty, b.hold = False, True
        try:
            self.draw()
        finally:
            b.hold = False
        pages.append(self.canvas)
        rests = next((h["box"] for h in pages[away].hits if h["key"] == "other"), None)     # (the sun, and the slider)
        b.sweep(old, SLIDE, away, (92, 356, 428, 608), rests and (rests[0] + 8, 98, 36, 230))

    def turn(self):
        """draws the page. From the title to a game's page it comes up in a circle, and goes in one on the way back; as a game
        ends, its page closes into the dark, and the one with Play opens out of it"""
        b = self.backend
        was, self.inside = self.inside, any(isinstance(s, RoomScreen) for s in self.stack)
        ended, self.closing = self.closing, False
        if self.inside == was and not ended or self.game_up or self.launch or self.voyage or not hasattr(b, "wipe") or \
                not all(b.pictures):
            return self.draw()
        if ended:
            b.iris(TURN * .75, True, lambda: self.quit, (0,))       # (the game had the other panel)
        else:
            old = [b.keep(n) for n in (0, 1)]
        self.title.last = max(self.title.last, time.monotonic())
        b.hold = True
        try:
            self.draw()
        finally:
            b.hold = False
        if ended:
            b.iris(TURN, False, lambda: self.quit)
        else:
            b.wipe(old, TURN, was)
        self.title.last = time.monotonic()                          # (it goes on from the picture that was there)

    def _iris(self, closes):
        """the app opens out of the dark in a circle, as the maps do, on both panels at once, or closes the same way.
        Nothing else goes on meanwhile: the two pictures are drawn once, and rest until it is over"""
        b = self.backend
        if not hasattr(b, "iris"):
            return
        self.title.last = max(self.title.last, time.monotonic())
        b.hold = True
        try:
            self.draw()
        finally:
            b.hold = False
        b.iris(OPENING, closes, lambda: self.quit)

    def _alarm(self, c):
        """red that comes and goes over the page, stronger along its edge, for as long as a boss keeps them waiting"""
        if self.now < self.sample or self.game_up and self.room and self.room.waking and self.settings["bosses"] and \
                not self.race:
            i = round((1 - math.cos(self.now * 2 * math.pi / PULSE)) / 2 * (SHADES - 1))
            for k in range(16):             # (each in its own size: SDL has its quick way for that)
                c.image("alarm", (0, 120 * i, 160, 120), k % 4 * 160, k // 4 * 120, 160, 120)
            for y in (0, H - 10):
                c.image("alarm.edge", (0, 10 * i, W, 10), 0, y, W, 10)
            for x in (0, W - 10):
                for y in range(10, H - 10, 115):
                    c.image("alarm", (0, 120 * min(i + 4, SHADES - 1), 10, 115), x, y, 10, 115)
            self.animate(.06)

    def _voyage(self, c):
        if self.voyage and self.voyage.draw(c, self.now):
            self.animate(rush=True)
        else:
            self.voyage = None

    def _launch(self, c):
        if self.launch and self.launch.draw(c, self.now):
            self.animate(rush=True)
            if self.pace and self.pace[0] is self.launch:
                self.pace[2:] = self.pace[2] + 1, max(self.pace[3], self.now - self.pace[4]), self.now
            else:                               # (whose, since when, how many, the longest wait for one, the last)
                self.pace = [self.launch, self.now, 1, 0, self.now]
        else:
            if self.pace and self.now > self.pace[1]:
                print("tunnel: %d pictures in %.1f s, at most %.0f ms apart, each takes %.1f ms" % (
                    self.pace[2], self.now - self.pace[1], self.pace[3] * 1000, self.over_cost * 1000), flush=True)
            self.launch = self.pace = None

    def _party(self, c):
        if self.party and fanfare.draw(c, self.party[0], self.now - self.party[1], self.atlas.world, self.atlas.letters):
            self.animate(rush=True, best=1 / 60)
        else:
            self.party = None

    def draw_over(self):
        """only what moves"""
        start = self.now = time.monotonic()
        self.over_due = None
        self.over = self.canvas.over()
        if self.canvas.short:               # the sheet doesn't reach that far
            return self.draw()
        waited = self.backend.present(None, self.canvas.ops, self.over) or 0
        self.over_cost += (time.monotonic() - start - waited - self.over_cost) / 8

    # -- input -----------------------------------------------------------

    def input(self, kind, *a):
        if kind == "touch":
            self.on_touch(*a)
        elif kind == "key":
            self.on_key(*a)

    def _under(self, x, y):
        best = None
        for h in reversed(self.canvas.hits):
            bx, by, bw, bh = self.canvas.box(h)
            if bx <= x < bx + bw and by <= y < by + bh:
                if h["clip"]:
                    cx, cy, cw, ch = h["clip"]
                    if not (cx <= x < cx + cw and cy <= y < cy + ch):
                        continue
                if not h["near"]:
                    return best[1] if best else h
                far = (bx + bw / 2 - x) ** 2 + (by + bh / 2 - y) ** 2
                if best is None or far < best[0]:
                    best = far, h
        return best[1] if best else None

    def _pinch(self, *at):
        """two fingers: a button under the first is not meant"""
        if not at or self.two is None:
            self.dirty = True
        if not at:
            self.two = None
            self._settle()
            return
        x, y, far = (at[0] + at[2]) / 2, (at[1] + at[3]) / 2, max(20, math.hypot(at[0] - at[2], at[1] - at[3]))
        if self.two is None:
            if self.touch and self.touch["hit"] and self.touch["hit"]["hold"]:
                self.touch["hit"]["hold"](False)
            self.touch = self.pressed = None
            covered = any(v and v.covers(time.monotonic()) for v in (self.voyage, self.launch))
            pinch = next((p for (a, b, w, h), _, p in self.canvas.pans if p and a <= x < a + w and b <= y < b + h), None)
            self.two = pinch(x, y, far) if pinch and not covered else lambda *_: None
        self.two(x, y, far)

    def _settle(self):
        """a finger let go: what it changed on the way is kept"""
        if isinstance(self.screen, RoomScreen):
            self.screen.map.keep_close()

    def on_touch(self, phase, x=0, y=0, *other):
        if phase == "two":
            return self._pinch(*(x, y) + other if other else ())
        if phase != "move" or not self.touch or not self.touch["pan"]:
            self.dirty = True
        if phase == "down" and self.feat:       # (it hides all else)
            self.feat.close(time.monotonic())
            return
        if phase == "down" and any(v and v.covers(time.monotonic()) for v in (self.voyage, self.launch)):
            return                          # (nothing of what lies there is to be seen)
        if phase == "down":
            self.pad = False
            h = self._under(x, y)
            area = next((a for a in self.canvas.areas if a["box"][0] <= x < a["box"][0] + a["box"][2] and
                         a["box"][1] <= y < a["box"][1] + a["box"][3]), None)
            pan = next((start for (a, b, w, k), start, _ in self.canvas.pans if a <= x < a + w and b <= y < b + k), None)
            self.touch = {"x": x, "y": y, "hit": h, "area": area, "moved": False, "pan": pan and pan(),
                          "from": self.scroll.get(area["key"], 0) if area else 0}
            self.pressed = h["key"] if h else None
            if h and h["hold"]:
                h["hold"](True)
        elif self.touch and phase == "move":
            t = self.touch
            if t["pan"]:
                if abs(x - t["x"]) + abs(y - t["y"]) > 9:
                    if not t["moved"]:
                        t["moved"], self.pressed, self.dirty = True, None, True
                if t["moved"]:              # from then on only the map moves, with the finger
                    t["pan"](x - t["x"], y - t["y"])
                    self.over_due = 0
            elif t["area"] and not (t["hit"] and t["hit"]["hold"]):
                if abs(y - t["y"]) > 10:
                    t["moved"], self.pressed = True, None
                if t["moved"]:
                    a = t["area"]
                    self.scroll[a["key"]] = min(max(0, t["from"] + t["y"] - y), a["max"])
        elif self.touch and phase == "up":
            t, self.touch, self.pressed, self.tapped = self.touch, None, None, (x, y)
            h = t["hit"]
            if h and h["hold"]:
                h["hold"](False)
            elif h and h["fn"] and not t["moved"]:
                bx, by, bw, bh = self.canvas.box(h)
                if bx - 16 <= x < bx + bw + 16 and by - 16 <= y < by + bh + 16:
                    h["fn"]()
            elif not h and t["pan"] and not t["moved"] and isinstance(self.screen, RoomScreen):
                self.screen.map.let_go()
            self._settle()

    def on_key(self, code, down):
        if self.capture:
            self.capture.feed(code, down)
            if not down:                    # (one held since before is let go here)
                for action, _ in self.keys.feed(code, False):
                    self.act(action, False)
            self.dirty = True
            return
        if self.game_up:
            for action, on in self.keys.feed(code, down):
                self.act(action, on)
            return
        if not down or self.launch and code != 304:
            return
        self.dirty = True
        if code in DPAD:
            if self.pad:
                if not (DPAD[code][1] and self.screen.pushed(DPAD[code][1])):
                    self._move(*DPAD[code])
            self.pad = True
        elif code == 305 and self.pad:
            h = next((h for h in self.canvas.hits if h["key"] == self.focus), None)
            if h and h["fn"]:
                self.tapped = None
                h["fn"]()
        elif code == 304:
            self.screen.back()
        elif code in (310, 311):
            self.screen.tab(1 if code == 311 else -1)

    def _move(self, dx, dy):
        hits = self.canvas.hits
        cur = next((h for h in hits if h["key"] == self.focus), None)
        if not cur:
            return
        x, y, w, h = self.canvas.box(cur)
        best = None
        for o in hits:
            ox, oy, ow, oh = self.canvas.box(o)
            if o is cur:
                continue
            if o.get("slides"):             # (only what shows of the map)
                a, b, c, d = o["clip"]
                if not (a <= ox + ow / 2 < a + c and b <= oy + oh / 2 < b + d):
                    continue
            # how far that way, and how far aside (none where the two overlap)
            ahead = (ox - (x + w) if dx > 0 else x - (ox + ow)) if dx else (oy - (y + h) if dy > 0 else y - (oy + oh))
            if ahead < -8:
                continue
            aside = max(0, oy - (y + h), y - (oy + oh)) if dx else max(0, ox - (x + w), x - (ox + ow))
            centre = abs(oy + oh / 2 - y - h / 2) if dx else abs(ox + ow / 2 - x - w / 2)
            cost = ahead + aside * 3 + centre * 0.2
            if best is None or cost < best[0]:
                best = cost, o
        if best:
            o = best[1]
            self.focus = o["key"]
            if o["clip"]:
                for a in self.canvas.areas:
                    if a["box"] == o["clip"]:
                        at, top, high = self.scroll.get(a["key"], 0), o["box"][1] - a["box"][1], o["box"][3]
                        if top < 0:
                            at += top
                        elif top + high > a["box"][3]:
                            at += top + high - a["box"][3] + 4
                        self.scroll[a["key"]] = min(max(0, at), a["max"])

    # -- the game's controls: one place for the panel and the hotkeys ----

    @property
    def race(self):
        return bool(self.room and self.room.race)

    @property
    def resumes(self):
        """whether a closed game goes on where it was: by a state, so not in a race"""
        return bool(self.settings["resume"] and not self.race)

    def step_slot(self, by):
        """to the next slot for states, or the one before; the game begins with it the next time"""
        self.emu.set_slot(self.emu.slot + by)
        if self.room:
            self.room.g["slot"] = self.emu.slot
            self.store.save_soon()

    def act(self, action, down=True):
        e, s = self.emu, self.settings
        if not e.running:
            return
        if self.race and action in hotkeys.NO_RACE:
            if down:
                self.did("gear", "Off in a race seed")
            return
        if action == "rewind":
            if down and not s["rewind"]:
                self.alert("Rewind is off: turn it on in Settings, then start the game again")
            elif s["rewind"]:
                e.hold("REWIND", down)
                self.hot = None
        elif action == "slowmo":
            e.press("SLOWMOTION")
            self.slow, self.hot = down, None
        elif action == "fast":
            self.hot = None
            if s["ff_hold"]:
                e.toggle_fast(down)
            elif down:
                e.toggle_fast()
        if not down or action in ("rewind", "slowmo", "fast"):
            self.dirty = True
            return
        if action == "save":
            e.save_state()
            self.flash("save")
            self.did("save", "Saved in slot %d" % e.slot)
        elif action == "load":
            if e.slot in self.states():
                e.load_state()
                self.flash("load")
                self.did("load", "Loaded slot %d" % e.slot)
            else:
                self.did("load", "Slot %d is empty" % e.slot)
        elif action in ("slot_up", "slot_down"):
            self.step_slot(1 if action == "slot_up" else -1)
            self.flash(action)
            at = self.states().get(e.slot)
            self.did("save", "Slot %d, %s" % (e.slot, ago(at) if at else "empty"))
        elif action == "shader":
            self.shader_on = not self.shader_on
            if self.shader_on and not s["shader"]:
                known = emu_mod.shaders()
                self.set("shader", s["last_shader"] or (known[1][1] if len(known) > 1 else ""))
            e.set_shader(s["shader"] if self.shader_on else "")
            self.did("look", "Shader: " + self.shader_name())
        elif action == "shader_next":
            known = emu_mod.shaders()
            at = next((i for i, n in enumerate(known) if n[1] == (s["shader"] if self.shader_on else "")), 0)
            self.pick_shader(known[(at + 1) % len(known)][1])
            self.did("look", "Shader: " + self.shader_name())
        elif action == "pause":
            e.toggle_pause()
            self.hot = None
        elif action == "screenshot":
            e.press("SCREENSHOT")
            self.photo()
            self.flash("screenshot")
            self.did("shot", "Screenshot saved")
        elif action == "fps":
            e.press("FPS_TOGGLE")
            if not s["top_messages"]:
                self.did("gear", "FPS needs Top screen messages on", 5)
        elif action == "menu":
            e.press("MENU_TOGGLE")
        elif action == "mute":
            e.press("MUTE")
            self.mute = not self.mute
            self.did("gear", "Sound off" if self.mute else "Sound on")
        elif action == "reset":
            for s in self.stack:
                if isinstance(s, RoomScreen):
                    s.go(0)
            self.begin()
            if self.music_waits():          # (the emulator takes a pack only as it starts)
                self.anew = True
                self.close_game()
            else:
                e.reset()
            self.did("play", "Game reset")
        elif action == "panel":
            self.screen.tab(1)
        elif action == "quit":
            self.close_game()
        self.dirty = True

    def photo(self):
        """the touch screen as a picture, beside the ones RetroArch takes of the game"""
        b = self.backend
        if not self.room or not hasattr(b, "photo"):
            return
        if not self.held(time.monotonic()):     # (without the button that took it, or word of the one before)
            self.hot, b.hold = None, True
            self.flashes.clear()
            try:
                self.draw()
            finally:
                b.hold = False
        w, h, px = b.photo()
        folder = os.path.join(self.store.game_folder(self.room.guid), "screenshots")
        name = time.strftime("touch-screen-%y%m%d-%H%M%S")

        def write():
            data = ui.write_png(w, h, px)
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, name)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path + ".png")
        self.work(write)

    def shader_name(self):
        now = self.settings["shader"] if self.shader_on else ""
        return next((n for n, p in emu_mod.shaders() if p == now), "None")

    def pick_shader(self, path):
        self.shader_on = bool(path)
        if path:
            self.settings["last_shader"] = path
        self.set("shader", path)
        if self.emu.running:
            self.emu.set_shader(path)

    def states(self):
        path = self.room and self.room.g.get("rom")
        return emu_mod.state_files(self.store.game_folder(self.room.guid), path) if path else {}

    # -- the two source games --------------------------------------------

    def find_roms(self, again=False):
        if self.finding:
            return
        self.finding, self.scanned, was = True, None, self.store.roms
        said = [0]

        def far(i, n):
            now = time.monotonic()
            if now - said[0] > .4:          # (from the thread that looks)
                said[0] = now
                self.post(lambda: setattr(self, "scanned", (i, n)))

        def some(found):
            self.store.roms = dict(self.store.roms, **found)
            self.make_little()              # (not only once the whole card has been gone through)

        def done(found):
            self.finding, self.looked, self.store.roms = False, True, found
            if found != was:
                self.sheets.discard("icons")    # (drawn again with Super Metroid's own)
            if found != self.store.known:
                self.store.known = found
                self.store.save()
            self.atlas.start()
            self.make_little()
            if again and len(found) == 2:
                self.toast("Both games found", GREEN)
            elif again:
                self.alert("Still not found: " + " and ".join(self.missing()))

        def fail(text):
            self.finding, self.looked, self.settled = False, True, True
            self.alert(text)
        self.work(lambda: rom.find_games(self.folders, self.store.known, far, tell=lambda f: self.post(lambda: some(f))), done, fail)

    def built_games(self):
        """the seeds' ROMs on the card, the one played last first: [(which one, and how it was built; its path)]"""
        games = sorted(self.store.games.items(), key=lambda g: (-g[1].get("played", 0), -g[1].get("opened", 0)))
        return [(hashlib.md5(("%s %s" % (guid, g.get("rom_key"))).encode()).hexdigest()[:12], g["rom"])
                for guid, g in games if g.get("rom") and os.path.exists(g["rom"])]

    def make_little(self):
        """the title's Link and Samus as they look in the seed played last, their chosen sprites too; without any seed
        out of their own games"""
        if self.sketching:
            return                              # (have_little looks again)
        jobs, built = [], self.built_games()
        for name, k in (("t.link", "z3"), ("t.samus", "sm")):
            want = built[0][0] if built else "own" if k in self.store.roms else None
            if want and self.source.get(name) != want and (name, want) not in self.tried:
                self.tried.append((name, want))
                jobs.append((name, k, self.store.roms.get(k)))
        if not jobs:
            self.settled = True
            return
        self.sketching = True
        self.work(lambda: self.draw_little(jobs, built), self.have_little, self.have_little)

    def draw_little(self, jobs, built):
        for name, k, where in jobs:
            made = {}
            for mark, path in built:
                try:
                    with open(path, "rb") as f:
                        made = players.little(None, None, f, name)
                except OSError:
                    continue                    # (taken away meanwhile)
                if made:
                    break
            else:
                if not where or self.source.get(name) == "own":
                    continue
                try:
                    mark, game = "own", rom.read_game(*where)[1]
                    made = players.little(game if k == "sm" else None, game if k == "z3" else None)
                except (OSError, KeyError, zipfile.BadZipFile, zlib.error, RuntimeError):
                    continue
            self.post(lambda made=made, mark=mark: self.show_little(made, mark))        # (the title waits for him)

    def have_little(self, _):
        self.sketching = False
        self.make_little()                      # (a game may have been found since)
        self.settled = True

    def show_little(self, d, mark="own"):
        """new pictures of them; kept on the card, each as soon as it is there"""
        for name, p in d.items():
            self.backend.image(name, *p)
            self.pictures[name], self.source[name] = p, mark
            if (name, mark) in self.tried:      # (when another seed was played in between, it is made again)
                self.tried.remove((name, mark))
        self.title.came(set(d) - self.little)
        self.little |= set(d)
        if d:
            try:
                mapmaker._keep(os.path.join(self.store.folder, players.KEPT),
                               {"%s %s" % (k, self.source[k]): p for k, p in self.pictures.items()})
            except OSError as e:
                print("title:", e)

    def missing(self):
        """the games that nobody has seen since the start: also those that are still looked for"""
        return [n for k, n in (("sm", "Super Metroid"), ("z3", "A Link to the Past")) if k not in self.store.roms]

    def lacking(self):
        """those that aren't there, as far as a finished look can say"""
        return self.missing() if self.looked else []

    # -- samus.link's sprites --------------------------------------------

    def cached(self, path):
        """A file of samus.link/sprites, from the card when it was fetched before."""
        name = os.path.join(self.store.folder, "sprites", path.replace("/", "-"))
        try:
            with open(name, "rb") as f:
                return f.read()
        except OSError:
            pass
        data = net.sprite(path)
        os.makedirs(os.path.dirname(name), exist_ok=True)
        with open(name + ".new", "wb") as f:
            f.write(data)
        os.replace(name + ".new", name)
        return data

    def read_icons(self):
        sm = None
        if "sm" in self.store.roms:
            try:
                sm = rom.read_game(*self.store.roms["sm"])[1]
            except Exception:       # a file gone or damaged: the other icons still show
                pass
        return icons.sheet(sm)

    def sheet(self, which):
        """The picture of all sprites, fetched the first time it is wanted"""
        if which not in self.sheets:
            self.sheets.add(which)
            if which == "icons":
                self.work(self.read_icons, lambda p: self.backend.image(which, *p), lambda text: None)
                return False
            name = {"link": "z3.png", "samus": "sm.png"}[which]
            self.work(lambda: ui.read_png(self.cached(name)), lambda p: self.backend.image(which, *p),
                      lambda text: None)
        return self.backend.has_image(which)

    # -- a game: built, started, ended -----------------------------------

    def open_room(self, guid):
        if self.room and self.room.guid != guid:
            self.close_room()
        if not self.room:
            self.store.bring_back(guid)
            self.room = sync.Room(self.store, guid, self.changed)
            self.room.moved = self.moved
            self.room.on_message = self.chat_arrived
            self.room.g["opened"] = time.time()
            self.room.g.pop("gone", None)       # (one deleted before is back)
            room = self.room
            self.work(room.refresh, lambda _: room.start() if room.joined else None, lambda text: self._offline(text))
        self.push(RoomScreen(self, self.room))

    def _offline(self, text):
        self.alert(text)
        if self.room and self.room.seed and self.room.joined:
            self.room.start()       # (it keeps trying)
        elif self.room and not self.room.seed:
            self.store.games.pop(self.room.guid, None)
            self.room = None
            self.stack = self.stack[:1]

    # a deleted game: off the main menu and without its ROM, the rest of its folder stays

    def delete_game(self, guid, forget=False):
        """forget: off the History too, into the recycle bin"""
        g = self.store.games.get(guid)
        if g is None:                       # (asked for twice, and the first one is through)
            return
        if self.room and self.room.guid == guid:
            if self.game_up:
                return
            self.close_room()
        folder = self.store.game_folder(guid)

        def fetch():
            for n in os.listdir(folder):
                if n.startswith("SMZ3-V") and n.endswith((".sfc", ".sfc.new")):
                    os.unlink(os.path.join(folder, n))
            if forget and guid in self.store.games:
                self.store.put_away(guid)

        def done(_):
            if forget:
                self.store.games.pop(guid, None)
            else:
                g["gone"] = time.time()
            self.store.save()
            self.toast("Moved to the recycle bin. Your saves are kept" if forget else "ROM removed. Your saves are kept", GREEN)
        self.work(fetch, done, self.alert)

    def restore_game(self, guid, say, done):
        """back on the main menu; the ROM too, where there was one"""
        g = self.store.games.get(guid)
        if g is None:                       # (just put into the recycle bin)
            return done()

        def fetch():
            if g.get("rom"):
                if self.missing():
                    raise rom.RomError("%s not found: a rebuild needs it" % " and ".join(self.missing()))
                self.build(sync.Room(self.store, guid), lambda t: self.post(lambda: say(t)))

        def back(_):
            done()
            g.pop("gone", None)
            self.store.save()
            self.toast("Back on the main menu, saves and all", GREEN)

        def fail(text):
            done()
            self.alert(text)
        self.work(fetch, back, fail)

    def close_room(self):
        room, self.room = self.room, None
        if room:
            threading.Thread(target=room.close, daemon=True).start()

    def chat_arrived(self, text):
        def show():
            if self.settings["top_messages"] and self.emu.running:
                self.emu.message(text)
            if not (isinstance(self.screen, RoomScreen) and self.screen.page == 2):
                self.toast(text)
        self.post(show)

    def look(self):
        return {k: self.settings[k] for k in ("link", "samus", "heart_color", "heart_beep", "quick_swap",
                                              "energy_beep", "spinjumps")}

    def build(self, room, say):
        """-> the path of the seed's ROM, built again only when something in it changed"""
        folder = self.store.game_folder(room.guid)
        look = self.built_look = self.look()
        key = hashlib.md5(json.dumps([3, look, room.seed["version"], room.world], sort_keys=True).encode()).hexdigest()
        path = room.g.get("rom")
        if path and room.g.get("rom_key") == key and os.path.exists(path) and os.path.getsize(path) == 0x600000:
            return path
        version = [int("".join(c for c in p if c.isdigit()) or 0) for p in room.seed["version"].split(".")[:3]]
        base = "zsm.ips.gz" if version > [11, 2, 0] else "zsm.v11.2.ips.gz"
        say("Getting the seed from samus.link")
        saved = os.path.join(folder, "patch-%d.bin" % (room.world or 0))
        try:
            with open(saved, "rb") as f:
                patch = f.read()
        except OSError:
            patch = room.patch()
            with open(saved + ".new", "wb") as f:
                f.write(patch)
            os.replace(saved + ".new", saved)
        sprites = {}
        for k in ("link", "samus"):
            if look[k]:
                say("Getting the sprites")
                sprites[k] = self.cached(look[k])
        say("Reading your games")
        games = {}
        for k in ("sm", "z3"):
            try:
                which, games[k] = rom.read_game(*self.store.roms[k])
            except (OSError, KeyError, zipfile.BadZipFile, zlib.error):
                which = None                    # (taken away since)
                self.post(self.find_roms)
            if which != k:
                raise rom.RomError("Your copy of %s has moved or changed" %
                                   {"sm": "Super Metroid", "z3": "A Link to the Past"}[k])
        say("Building the game")
        with open(os.path.join(ui.HERE, "data", base), "rb") as f:
            ips = f.read()
        data = rom.build(games["sm"], games["z3"], ips, patch, look, sprites.get("link"), sprites.get("samus"))
        who = "".join(ch for ch in room.name(room.world) if ch.isalnum()) or "player%d" % ((room.world or 0) + 1)
        path = os.path.join(folder, "SMZ3-V%s-%s-%s.sfc" % (room.seed["version"], room.seed["number"], who))
        with open(path + ".new", "wb") as f:
            f.write(data)
        os.replace(path + ".new", path)
        room.g.update(rom=path, rom_key=key)
        self.store.save()
        return path

    def play(self, say, fail):
        room = self.room
        if self.getting is room:                # (pressed twice)
            return
        anew, self.anew = self.anew, False
        if self.emu.running or self.game_up:
            return
        self.getting = room

        def start(got):
            path, table, rules, marks = got
            self.getting = None if self.getting is room else self.getting
            if self.room is not room:
                return self.unmute()
            if marks:
                self.backend.image("prizes", *marks)
            try:
                fd = self.backend.lease()
            except OSError as e:
                return broken(e)
            self.game_up, self.starting = True, threading.Event()
            room.attach(None, table, rules)         # (where they were in the last one says nothing about this)
            options = dict(self.settings, anew=anew, border=self.border, slot=room.g.get("slot", 0))
            if room.race:                   # (a state that is there from before stays as it is)
                options.update(resume=False, rewind=False, slot=0)
            self.built_music, self.built_ways = self.chosen_music(), self.music_ways()
            self.keys.clear()
            self.leaving = self.slow = self.mute = False
            self.hot = None

            def begin():                    # (the card and a new program take their time: the tunnel turns meanwhile)
                try:
                    self.emu.start(path, self.store.game_folder(room.guid), options, fd)
                except (emu_mod.EmuError, OSError) as e:
                    return e
                finally:
                    self.starting.set()
            self.work(begin, lambda e: begun(e, table, rules, path), broken)

        def broken(e):
            self.game_up = False
            self.backend.unlease()
            self.unmute()
            fail(str(e))

        def begun(e, table, rules, path):
            if e:
                return broken(e)
            self.backend.leased()
            if not self.game_up:            # (it ended at once: that has been told)
                return
            if self.room is not room:
                return self.close_game()
            if self.no_music:
                self.toast(self.no_music, ORANGE, 6)
            if "played" not in room.g:      # a new game's map starts with everything on it
                self.settings["map_show"] = 1
            room.g["played"] = time.time()
            self.store.save_soon()
            room.attach(self.emu, table, rules)
            self.players = False
            room.people = folk.Folk(path, lambda name, pic: self.quietly(
                lambda: self.backend.image(name, *pic, bottom=True, loose=True) if pic else self.backend.drop(name)))
            self.magic = []
            self.work(lambda: self.read_players(room, path), self.have_players, lambda text: None)     # (else a dot will do)
            shader = self.settings["shader"] if self.shader_on else ""

            def ready():
                for _ in range(80):
                    if not self.emu.running:
                        return
                    if self.emu.find_memory():
                        break
                    time.sleep(0.25)
                self.emu.set_shader(shader)
            threading.Thread(target=ready, daemon=True).start()
            self.dirty = True

        def ready():
            path = self.build(room, lambda t: self.post(lambda: say(t)))
            if self.sound:                      # it fades out: the emulator needs the speaker for itself
                self.sound.hold(0)
            voyage.ready()
            self.make_bird(path)
            self.make_glass()
            self.border = self.make_border()
            with self.lending:
                if self.room is room:           # (else another game may be at it already)
                    path = self.with_music(room, path)
            with open(path, "rb") as f:         # (here, not between two pictures of the tunnel)
                f.seek(game.CHESTS)
                table = f.read(game.CHEST_COUNT * 3)
                rules = logic.read_seed(f)
                try:
                    marks = prizes.pictures(f)
                except (ValueError, IndexError, struct.error):
                    rules.marks, marks = {}, None       # (another randomizer's: its maps stay as they were)
            if self.sound:
                self.sound.hold()
            return path, table, rules, marks

        def over(text):
            self.getting = None if self.getting is room else self.getting
            self.unmute()
            fail(text)
        self.work(ready, start, over)

    def make_bird(self, path):
        """the flute's bird out of a built game, once"""
        if self.backend.has_image("bird"):
            return
        try:
            with open(path, "rb") as f:
                pic = bird.pictures(f)
        except (OSError, ValueError, IndexError, struct.error):
            return                              # (another randomizer's: then none comes)
        gray = bird.gray(*pic)
        self.post(lambda: (self.backend.image("bird", *pic), self.backend.image("bird.gray", *gray, bottom=True)))

    def make_glass(self):
        """the Glass Tunnel's pane, once"""
        if not self.backend.has_image("glass"):
            pic = glass.picture()
            self.post(lambda: self.backend.image("glass", *pic))

    def unmute(self):
        """no game has the speaker: the menus' music may go on"""
        if self.sound:
            self.sound.free()

    def make_border(self):
        """-> what surrounds a pixel-perfect picture: (its file, the panel's size), or None for the black there is"""
        if not self.settings["integer"] or not hasattr(self.backend, "size"):
            return None
        try:
            w, h = self.backend.size()
            return (border.make(os.path.join(self.store.folder, "borders"), w, h), w, h) if border.hole(w, h) else None
        except Exception as e:                  # (whatever it is, the game starts: only without the border)
            print("border:", repr(e))
            return None

    def with_music(self, room, path):
        """-> the ROM to start, with the chosen pack beside it. Whatever is wrong with the pack, the game starts."""
        self.no_music, self.emu.tuner = "", None
        music.clear()
        keys = self.chosen_music()
        if not any(keys):
            return path
        try:
            have = {p.key: p for p in music.packs(self.music_folder(), self.settings["music_ways"])[0]}
            tracks = music.both(*[have.get(k) for k in keys])
            if not tracks:
                self.no_music = "Your music pack isn't on the card: this is the game's own music"
            elif not music.knows(path):
                self.no_music = "This seed is too old for music packs: this is the game's own music"
            elif music.ready_states(self.store.game_folder(room.guid), os.path.splitext(os.path.basename(path))[0]):
                self.no_music = "Music would lose a save state of this game: this is the game's own music"
            else:
                path = music.lend(path, tracks)
                self.emu.tuner = music.Tuner(tracks)
                gone = [n for n, k in zip(("Zelda", "Metroid"), keys) if k and k not in have]
                if gone:
                    self.no_music = "%s's music pack isn't on the card: %s has its own music" % (gone[0], gone[0])
        except OSError as e:
            print("music:", e)
            self.no_music = "The music pack can't be read: this is the game's own music"
        return path

    def chosen_music(self):
        """-> (the pack for Zelda, the one for Metroid): their keys, "" for the game's own"""
        z, m = self.settings["music"], self.settings["music_m"]
        return z, z if m is None else m

    def music_ways(self):
        """how the chosen packs' tracks are numbered, where the player said so"""
        ways = self.settings["music_ways"]
        return {k: ways[k] for k in self.chosen_music() if k in ways}

    def music_waits(self):
        """whether the game that runs has other music than the chosen"""
        return self.emu.running and self.built_music is not None and \
            (self.built_music, self.built_ways) != (self.chosen_music(), self.music_ways())

    def use_music(self, zelda, metroid):
        was = self.chosen_music()
        self.settings["music"] = zelda
        self.set("music_m", None if metroid == zelda else metroid)
        if self.chosen_music() != was:
            self.tell_music()

    def tell_music(self):
        """after a change: what it takes to hear it"""
        if self.music_waits():
            text = "To hear it, reset the game: go to Settings, then Reset. The game goes back to its title screen, so save first."
        elif not self.emu.running and self.resumes:
            text = "A game in progress needs to be reset before you hear the new music. Once it is running, save first, then go to " \
                "Settings and Reset."
        else:
            return
        self.push(Ask(self, "Music changed", text, "OK", lambda: None, no=""))

    def music_folder(self):
        p = os.path.join(self.store.folder, music.FOLDER)
        os.makedirs(p, exist_ok=True)
        return p

    def read_players(self, room, path):
        """the map's Link and Samus out of the game; kept beside it, for the next start"""
        name, key = os.path.join(self.store.game_folder(room.guid), "players.pack"), str(room.g.get("rom_key")).encode()
        try:
            with open(name, "rb") as f:
                if f.readline().strip() == b"3 " + key:
                    return mapmaker.unpack(f.read())
        except (OSError, ValueError, struct.error, zlib.error):
            pass
        d = players.make(path)
        if d and room.g.get("rom_key"):
            try:
                with open(name + ".new", "wb") as f:
                    f.write(b"3 " + key + b"\n" + mapmaker.pack(d))
                os.replace(name + ".new", name)
            except OSError:
                pass
        return d

    def have_players(self, d):
        for name, p in d.items():
            self.backend.image(name, *p, bottom=True)
        self.players = bool(d)

    def close_game(self):
        if self.emu.running and not self.leaving:
            self.leaving = True
            threading.Thread(target=self.emu.stop, daemon=True).start()
            self.dirty = True

    def _game_ended(self):
        self.game_up = False
        self.unmute()
        print("map: a picture takes %.1f ms, what moves %.1f ms, asking where %.1f ms" % (
            self.cost * 1000, self.over_cost * 1000, self.room.asking * 1000 if self.room else 0), flush=True)
        for action, _ in self.keys.clear():
            pass
        self.backend.unlease()
        code = self.emu.proc.returncode if self.emu.proc else 0
        if code and not self.leaving:
            self.alert("The game closed by itself (%d). Its log is in %s" % (
                code, self.store.game_folder(self.room.guid) if self.room else self.store.folder))
        elif self.room:                     # (what it goes on from next time)
            self.room.g["at_menu"] = bool(self.wait or self.room.idles)
            self.store.save()
        self.leaving = False
        if not self.anew:
            self.make_little()              # (the title shows them as they were in this one)
            self.closing = True
        if self.anew:
            while len(self.stack) > 1 and not isinstance(self.stack[-1], RoomScreen):
                self.pop()
        if isinstance(self.stack[-1], RoomScreen):
            self.stack[-1].go(0)
            if self.anew:
                self.stack[-1].play()
        self.anew = False
        self.dirty = True

    def shutdown(self):
        self.atlas.stop()
        if self.sound:
            self.sound.close()
        if self.unpacking:
            self.unpacking[2] = True
        if self.starting:                   # (a game on its way up is stopped too)
            self.starting.wait(3)
        self.emu.stop(6.0)
        if self.room:
            self.room.close()
        self.store.save()


# ---- screens ---------------------------------------------------------------

class Screen:
    title = ""
    beside = 0                  # how much of the top's right side buttons take

    def __init__(self, app):
        self.app = app

    def back(self):
        self.app.pop()

    def closed(self):
        pass

    def tab(self, step):
        pass

    def idle(self):
        pass

    def pushed(self, dy):
        """the pad up or down -> whether that is all it does here (a page without buttons)"""
        return False

    @property
    def edge(self):
        """where the top's right side ends: at the battery, while no game runs; then it is at the left, as on the tabs"""
        return W - 90 if self.app.power and not self.app.game_up else W

    def header(self, c, title=None, right="", color=DIM):
        c.rect(0, 0, W, 52, c.th.panel)
        c.rect(0, 50, W, 2, c.th.edge)
        x = 16
        if len(self.app.stack) > 1:
            c.button("back", 12, TOP, 72, TALL, "Back", self.back, size=16)
            x = 98
        self.battery(c, 12 if x == 16 else 90)
        if self.app.power and self.app.game_up:
            x += 90
        rw = max(self.beside, ui.width(right, 16, 0) if right else 0)
        c.menu(x, 17, title or self.title, c.th.tint, "l", self.edge - x - rw - 30)
        if right:
            c.mid(self.edge - 16, TOP, TALL, right, 16, color, 0, "r")

    def battery(self, c, x=12):
        """at the right, or at x while a game runs"""
        if self.app.power:
            ui.battery(c, x if self.app.game_up else W - 96, TOP, *self.app.power)

    def list(self, c, key, y, h, n, rh, draw, x=12, w=W - 24):
        """n rows of the height rh; draw(i, x, y, w) for those in sight"""
        app = self.app
        most = max(0, n * rh - h)
        at = app.scroll[key] = min(max(0, app.scroll.get(key, 0)), most)
        box = (x, y, w, h)
        th = c.th               # (a row may wear another)
        c.clip(*box)
        first = int(at // rh)
        for i in range(max(0, first - 1), min(n, int((at + h) // rh) + 2)):
            draw(i, x, y + i * rh - at, w - (12 if most else 0))
            c.th = th
        c.unclip()
        c.areas.append({"key": key, "box": box, "max": most})
        if most:
            size = max(24, h * h / (n * rh))
            c.rect(x + w - 6, y, 6, h, PANEL, 2)
            c.rect(x + w - 6, y + (h - size) * at / most, 6, size, c.th.edge, 2)

    def top(self, c):
        # what the screens under this one show: the room's, else the title
        for s in reversed(self.app.stack[:-1]):
            if type(s).top is not Screen.top:
                return s.top(c)


class Home(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.history = False
        self.busy = {}              # games being put back: guid -> what is being done

    def draw(self, c):
        a = self.app
        miss = a.missing()
        self.header(c, "SMZ3-DS", "Looking for your games" if a.finding and miss else
                    "Missing a source game" if miss else "Both games found", ORANGE if miss else GREEN)
        left = lambda *b, **k: self.half(c, METROID, 12, *b, **k)
        right = lambda *b, **k: self.half(c, ZELDA, 323, *b, **k)
        scans = bool(a.finding and miss)
        needs = "Waiting for the game scan" if scans else "Needs both games"
        left("new", 60, 76, "New game", lambda: a.enter(METROID, NewGame(a)), sub=needs if miss else "Make a seed",
             emblem="em.s", off=bool(miss))
        right("join", 60, 76, "Join a game", self.join, sub=needs if miss else "With a friend's code", emblem="em.z",
              off=bool(miss))
        c.frame(12, 144, W - 24, 268)
        if a.lacking():
            self.draw_needed(c, a.lacking())
        else:
            self.draw_games(c)
        if scans:                               # nothing of it can be used yet
            c.hits = [h for h in c.hits if h["box"][1] < 144]
            c.areas = []
            c.image("veil", (rest.SHADES - 1, 0, 1, 1), 16, 148, W - 32, 260)
            c.frame(110, 224, W - 220, 108)
            c.menu(W / 2, 243, "Scanning for your games", "g", "c", W - 250)
            at, n = a.scanned or (0, 0)
            c.text(W / 2, 273, "%d of %d ROM files checked" % (at, n) if n else "Checking your two source games", 16, INK, 0, "c")
            c.rect(140, 305, W - 280, 8, BLACK, 3)
            c.rect(140, 305, (W - 280) * at / max(1, n), 8, GOLD, 3) if at else None
        for theme, x, k, name, fn in ((METROID, 12, "settings", "Settings", lambda: a.enter(METROID, Settings(a))),
                                      (BOTH, 198, "credits", "Credits", lambda: a.enter(BOTH, Credits(a))),
                                      (ZELDA, 450, "exit", "Exit", self.leave)):
            self.half(c, theme, x, k, 420, 52, name, fn, w=178)
        c.tool("coffee", 384, 420, 58, 52, "coffee", lambda: a.enter(BOTH, Donate(a)))

    def draw_needed(self, c, miss):
        """what to do about the source games that aren't there, in place of the list of games"""
        a = self.app
        for i, (name, full, which) in enumerate((("Super Metroid", "Super Metroid", "Japan, USA version"),
                                                 ("A Link to the Past", "Zelda no Densetsu: Kamigami no Triforce",
                                                  "Japanese version 1.0, not the USA one"))):
            here, x = name not in miss, 24 + i * 299
            c.th = (METROID, ZELDA)[i]
            c.plate(x, 156, 293, 92, None if here else c.th.back_low, c.th.lit if here else RED)
            c.image(*(("em." + "sz"[i], (0, 0, 22, 20)) if here else ("t.em", (22 * i, 0, 22, 20))), x + 10, 164, 44, 40)
            c.menu(x + 64, 166, name[2:] if i else name, c.th.tint, "l", 224)
            c.text(x + 64, 187, "Found" if here else "Not found", 15, GREEN if here else RED, 1)
            c.text(x + 10, 209, full, 13, INK, 1, "l", 275)
            c.text(x + 10, 227, which, 13, DIM, 0, "l", 275)
        c.th = BOTH
        y = 257
        for n, text in enumerate(("Get your own copy of %s. Only the version above works." % (
                                      "each game" if len(miss) == 2 else "the missing game"),
                                  "Put it in the roms/snes folder on the SD card, as .sfc, .smc or .zip. Any file name "
                                  "works.",
                                  "Tap Look again, or start SMZ3-DS again.")):
            c.text(28, y, "%d." % (n + 1), 15, GOLD, 1)
            y = c.para(48, y, W - 84, text, 15, INK, gap=1.25) + 3
        c.button("again", 24, 356, W - 48, 46, "Looking for your games" if a.finding else "Look again",
                 lambda: a.find_roms(True), kind="main", off=a.finding, size=17)

    def draw_games(self, c):
        a = self.app
        every = sorted(a.store.games.items(), key=lambda g: -max(g[1].get("opened", 0), g[1].get("played", 0)))
        every = [g for g in every if g[1].get("seed")]
        games = [g for g in every if not g[1].get("gone")]
        past = [g for g in every if g[1].get("played") or g[1].get("gone")]
        for i, name in enumerate(("Active Games", "History")):
            k, x = "home:%d" % i, 22 + i * 299
            c.chip(k, x, 152, 296, 34, name, self.history == bool(i), 15, False)
            c.hit(k, x, 152, 296, 34, lambda i=i: self.turn(bool(i)))
            c.ring(k, x, 152, 296, 34)
        if self.history:
            self.draw_history(c, past)
        elif not games and past:
            c.para(36, 206, W - 72, "No games here. The ones you deleted are in History, with their saves.", 18)
        elif not games:
            y = c.para(36, 200, W - 72, "No games yet", 19, INK, 1)
            c.para(36, y + 4, W - 72, "Make a new one and share its code, or join a friend's with the code at the "
                   "end of their samus.link address.", 17)
        else:
            def draw(i, x, y, w):
                guid, g = games[i]
                s = g["seed"]
                when = g.get("played")
                c.tool("del:" + guid, x + w - 50, y, 50, 54, "trash", lambda: self.ask_delete(guid, g))
                c.row("g:" + guid, x, y, w - 54, 58, self.names(g),
                      ago(when) if when else "Not played", lambda: a.open_room(guid),
                      s.get("hash", "") or str(s["number"]), mark=GREEN if g.get("client") or s["mode"] != "multiworld"
                      else GOLD, done=sync.progress(g))
            self.list(c, "home", 192, 212, len(games), 58, draw, 20, W - 40)

    def turn(self, history):
        self.history = history

    @staticmethod
    def names(g):
        return ", ".join(p["name"] for p in g.get("worlds", [])) or "Seed " + str(g["seed"]["number"])

    def draw_history(self, c, games):
        binned = self.app.store.bin()
        if not games:
            c.para(36, 206 if not binned else 266, W - 72, "Every game you play is listed here, also after you delete it.", 18)

        def draw(i, x, y, w):
            if i == len(games):
                n = len(binned)
                c.row("bin", x, y, w, 58, "Recycle bin", "%d game%s" % (n, "" if n == 1 else "s"),
                      lambda: self.app.enter(METROID, Bin(self.app)), "Games you deleted from History")
                return
            guid, g = games[i]
            s, gone, busy = g["seed"], g.get("gone"), self.busy.get(guid)
            when = "Played " + ago(g["played"]) if g.get("played") else "Not played"
            back = lambda: self.bring_back(guid)
            sub = busy or "%s, %s" % (when, "saves kept, no ROM" if gone and g.get("rom") else "deleted" if gone else
                                      "active")
            c.tool("forget:" + guid, x + w - 50, y, 50, 54, "trash", lambda: self.ask_forget(guid, g), off=bool(busy))
            w -= 54
            c.row("h:" + guid, x, y, w - (122 if gone else 0), 58, self.names(g),
                  "" if gone else str(s.get("hash") or s["number"]),
                  None if gone else lambda: self.app.open_room(guid), sub, mark=c.th.line if gone else GREEN,
                  done=sync.progress(g))
            if gone:
                c.button("back:" + guid, x + w - 118, y, 118, 54, "Working" if busy else "Rebuild ROM" if g.get("rom")
                         else "Put back", back, off=bool(busy), size=16)
        self.list(c, "history", 192, 212, len(games) + bool(binned), 58, draw, 20, W - 40)

    def ask_delete(self, guid, g):
        a = self.app
        a.enter(METROID, Ask(a, "Delete this game?", "%s, %s. The ROM will be removed from your device. Your saves and "
                             "save states will not be deleted. You can rebuild it from History at any time." % (
                                 self.names(g), g["seed"].get("hash") or g["seed"]["number"]),
                             "Delete the ROM" if g.get("rom") else "Delete", lambda: a.delete_game(guid), danger=True))

    def ask_forget(self, guid, g):
        a = self.app
        a.enter(METROID, Ask(a, "Delete from History?", "%s, %s. It leaves %s%s. Your saves stay on the card, and you can restore "
                             "it from the recycle bin at the end of History." % (
                                 self.names(g), g["seed"].get("hash") or g["seed"]["number"],
                                 *(("History", "") if g.get("gone") else ("History and Active Games", ", and its ROM is removed"))),
                             "Delete", lambda: a.delete_game(guid, True), danger=True))

    def bring_back(self, guid):
        def say(text):
            if guid in self.busy:
                self.busy[guid] = text
                self.app.dirty = True
        self.busy[guid] = "Starting"
        self.app.restore_game(guid, say, lambda: self.busy.pop(guid, None))

    @staticmethod
    def half(c, theme, x, key, y, h, label, fn, w=305, **k):
        """a button on one game's side"""
        c.th = theme
        c.button(key, x, y, w, h, label, fn, menu=True, **k)
        c.th = BOTH

    def back(self):
        self.leave()

    def leave(self):
        a = self.app
        a.enter(ZELDA, Ask(a, "Close SMZ3-DS?", "", "Close", a.leave))

    def join(self):
        a = self.app

        def done(text):
            guid = net.parse_code(text)
            if not guid:
                return "That isn't a full code: it has 22 letters, numbers, - and _"
            a.pop()
            a.open_room(guid)
        a.enter(ZELDA, Keyboard(a, "Join with a code", "", done, "The last part of samus.link/multiworld/...", most=64,
                        code=True))

    def top(self, c):
        c.image("bg.title", (0, 0, W, H), 0, 0, W, H)
        c.on_top(lambda c: self.app.title.draw(c, self.app.now))


class Bin(Screen):
    """The games that were deleted from the History"""
    title = "Recycle bin"

    def draw(self, c):
        self.header(c)
        games = self.app.store.bin()
        if not games:
            c.para(28, 72, W - 56, "It is empty.", 18)

        def draw(i, x, y, w):
            guid, g = games[i]
            c.row("b:" + guid, x, y, w - 122, 58, Home.names(g), "", None,
                  "%s, deleted %s" % (g["seed"].get("hash") or g["seed"]["number"], ago(g.get("binned", 0))), done=sync.progress(g))
            c.button("restore:" + guid, x + w - 118, y, 118, 54, "Restore", lambda: self.restore(guid), size=16)
        self.list(c, "bin", 60, 404, len(games), 58, draw)

    def restore(self, guid):
        a = self.app
        if a.store.bring_back(guid):
            a.toast("Back in History, saves and all", GREEN)
        if not a.store.bin():
            a.pop()


class Ask(Screen):
    """A question with two answers"""
    def __init__(self, app, title, text, yes, fn, danger=False, no="Cancel"):
        super().__init__(app)
        self.title, self.body, self.yes, self.fn, self.danger, self.no = title, text, yes, fn, danger, no

    def draw(self, c):
        lines = ui.wrap(self.body, 18, 0, W - 104) if self.body else []
        h = 150 + len(lines) * 25
        y = (H - h) / 2
        self.battery(c)
        c.frame(28, y, W - 56, h)
        c.menu(52, round(y) + 24, self.title, c.th.tint, "l", W - 104)
        c.para(52, y + 58, W - 104, self.body, 18)
        if self.no:                         # (else there is only something to know)
            c.button("no", 52, y + h - 76, 256, 54, self.no, self.app.pop)
        c.button("yes", *((332, y + h - 76, 256) if self.no else (52, y + h - 76, W - 104)), 54, self.yes, self.go,
                 kind="danger" if self.danger else "main")

    def go(self):
        self.app.pop()
        self.fn()


class Race(Screen):
    """What a race seed goes without; fn: makes the seed, once they have said that they know"""
    title = "Race seed"
    OFF = ("Save states, rewind and resume", "Fast forward, slow motion, pause", "RetroArch menu",
           "The eye, hints and spoiler log", "Reachable and Route on the map", "Map in dark rooms without a light",
           "Stuck and boss warnings", "Tapping items to use them, and birds")
    ON = "Item tracker", "Map with what you took", "Your place on the map", "Screenshots", "Sprites and music"

    def __init__(self, app, fn=None):
        super().__init__(app)
        self.fn = fn

    def draw(self, c):
        self.header(c)
        c.text(20, 60, "Set up to follow racetime.gg's rules for SMZ3.", 17)
        for x, w, name, color, rows in ((12, 344, "Turned off", ORANGE, self.OFF), (364, 264, "Still there", GREEN, self.ON)):
            c.frame(x, 90, w, 219)
            c.mid(x + 16, 98, 28, name, 18, color, 1)
            for i, t in enumerate(rows):
                c.rect(x + 16, 135 + i * 22, 7, 7, color, 2)
                c.mid(x + 32, 126 + i * 22, 25, t, 16)
        y = c.para(20, 321, W - 40, "Save in the game before you close it: resuming is off.", 17, ORANGE, 1)
        c.para(20, y + 6, W - 40, "An event's own rules come first. Streaming, glitches and outside help are up to you.", 15, DIM)
        if self.fn:
            c.button("no", 12, 408, 300, 60, "Cancel", self.app.pop)
            c.button("yes", 328, 408, 300, 60, "Create the seed", self.go, kind="main")
        else:
            c.button("yes", 12, 408, W - 24, 60, "OK", self.app.pop, kind="main")

    def go(self):
        self.app.pop()
        self.fn()


class Donate(Screen):
    """A coffee for who made the app: the way to their page, for a phone"""
    title = "Buy me a coffee"

    def __init__(self, app):
        super().__init__(app)
        self.code = qr.encode(credits.DONATE)

    def draw(self, c):
        self.header(c)
        c.frame(12, 58, W - 24, H - 66)
        draw_code(c, self.code, 30, 105, 320)
        c.glyph("coffee", 368, 105, 28, 32)
        y = c.para(368, 152, 236, "Thanks for all the support!", 21, INK, 1)
        y = c.para(368, y + 12, 236, "If you enjoy SMZ3-DS, scan this with your phone to donate $5 to studleylemon.", 18)
        c.para(368, y + 12, 236, "It opens PayPal, where you type in the amount.", 15)


class Credits(Screen):
    """Who made all this, as a roll to push along"""
    title = "Credits"
    LINE, TOP, HIGH = 24, 68, H - 84

    def __init__(self, app):
        super().__init__(app)
        app.scroll["credits"] = 0
        self.lines = []             # (its kind, what it says, its colours)
        add = lambda kind, text="", th=BOTH: self.lines.append((kind, text, th))
        for name, th, what in credits.PARTS:
            th = {"z": ZELDA, "s": METROID}.get(th, BOTH)
            add("part", name, th)
            add("")
            if what[0] is credits.ZELDA:
                add("games", ("A Link to the Past", "Super Metroid"))
                for i in range(max(map(len, what))):
                    add("two", [w[i] if i < len(w) else "" for w in what])
                add("")
                continue
            for did, who in what:
                if did:
                    add("did", did, th)
                for line in ui.wrap(who, 18, 1, W - 90):
                    add("who", line)
                if did:
                    add("")
            if not what[-1][0]:
                add("")
        for line in ui.wrap(credits.LAST, 15, 0, W - 90):
            add("last", line)

    def draw(self, c):
        self.header(c)
        c.frame(12, 58, W - 24, H - 66)

        def draw(i, x, y, w):
            kind, text, th = self.lines[i]
            mid = W / 2
            if kind == "part":
                c.th = th
                half = ui.menu_width(text.upper()) / 2 + 14
                for a, b in ((x + 4, mid - half), (mid + half, x + w - 4)):
                    c.rect(a, y + 13, b - a, 2, th.edge)
                c.menu(mid, y + 5, text, th.tint, "c")
            elif kind == "games":
                for at, name, own in zip((x + w / 4, x + w * 3 / 4), text, (ZELDA, METROID)):
                    c.menu(at, y + 2, name, own.tint, "c")
            elif kind == "two":
                for at, name in zip((x + w / 4, x + w * 3 / 4), text):
                    c.mid(at, y, self.LINE, name, 16, INK, 0, "c")
            elif kind:
                c.mid(mid, y, self.LINE, text, {"did": 15, "who": 18, "last": 15}[kind], INK if kind == "who" else DIM,
                      int(kind == "who"), "c")
        self.list(c, "credits", self.TOP, self.HIGH, len(self.lines), self.LINE, draw, 22, W - 44)

    def pushed(self, dy):
        self.slide(dy * self.LINE * 4)
        return True

    def tab(self, step):
        self.slide(step * (self.HIGH - self.LINE * 2))

    def slide(self, far):
        self.app.scroll["credits"] = max(0, self.app.scroll.get("credits", 0) + far)    # (list() knows the end)
        self.app.dirty = True


class End(Screen):
    """The numbers of a finished game: by itself when the credits start, or asked for later"""
    def __init__(self, app, room):
        super().__init__(app)
        self.pages, self.live = summary.Pages(app, room, room.g["end"]), room.credits

    def draw(self, c):
        a = self.app
        self.pages.draw(c, self.back, self.leave if self.live and a.game_up and not a.leaving else None)

    def leave(self):
        """the game ends here, and is celebrated: then comes its page, with Play"""
        a, r = self.app, self.pages.room
        a.pop()
        a.voyage = finale.Finale(time.monotonic(), self.pages.end, r.seed.get("hash", ""))
        a.spread(time.monotonic(), a._voyage)
        a.close_game()

    def tab(self, step):
        self.pages.go(self.pages.page + step)

    def idle(self):
        r = self.pages.room
        if self.live and r.where and not r.credits:     # (a state from before: the game goes on)
            self.app.pop()


class Choose(Screen):
    """One of a list; names: [(label, value)]"""
    def __init__(self, app, title, names, current, fn, sheet=None):
        super().__init__(app)
        self.title, self.names, self.current, self.fn, self.sheet = title, names, current, fn, sheet
        self.find = ""
        at = next((i for i, n in enumerate(names) if n[1] == current), 0)
        self.rh = 60 if sheet else 54
        app.scroll["choose"] = max(0, (at - 2) * self.rh)

    def draw(self, c):
        a = self.app
        self.beside = 190 if len(self.names) > 40 else 0
        self.header(c)
        names = [(i, n) for i, n in enumerate(self.names) if self.find.lower() in n[0].lower()]
        if len(self.names) > 40:
            c.button("find", self.edge - 196, TOP, 184, TALL, 'Find: "%s"' % self.find if self.find else "Find by name",
                     lambda: a.push(Keyboard(a, "Find", self.find, self.found, most=20, empty=True)), size=16)
        ready = self.sheet and a.sheet(self.sheet)
        cell = (16, 24) if self.sheet == "link" else (32, 48)

        def draw(i, x, y, w):
            n, (label, value) = names[i]
            on = value == self.current
            c.row("c:%d" % n, x, y, w, self.rh, ("          " if self.sheet else "") + label, "Chosen" if on else "",
                  lambda: self.pick(value), color=GOLD, mark=GOLD if on else None)
            if ready:
                c.image(self.sheet, (n * cell[0], 0) + cell, x + 14, y + 4, 32, 48)
        self.list(c, "choose", 58, H - 66, len(names), self.rh, draw)
        if not names:
            c.text(W / 2, 200, "Nothing by that name", 18, DIM, 0, "c")

    def found(self, text):
        self.find = text.strip()
        self.app.scroll["choose"] = 0
        self.app.pop()

    def pick(self, value):
        self.app.pop()
        self.fn(value)


class Keyboard(Screen):
    ROWS = ("1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,.?")

    def __init__(self, app, title, text, done, hint="", most=20, code=False, empty=False):
        """done(text) -> a complaint to show, or nothing"""
        super().__init__(app)
        self.title, self.text, self.done, self.hint, self.most = title, text, done, hint, most
        self.code, self.empty = code, empty
        self.shift = not text and not code
        self.lock = False
        self.problem = ""

    def draw(self, c):
        right = "%d of 22" % len(self.text) if self.code and len(self.text) <= 22 else ""
        self.header(c, right=right, color=GREEN if len(self.text) == 22 else DIM)
        c.frame(12, 58, W - 24, 64)
        size = 24
        shown = self.text
        while ui.width(shown + "|", size, 1) > W - 60:
            shown = shown[1:]
        c.mid(28, 58, 64, shown, size, INK, 1)
        c.rect(30 + ui.width(shown, size, 1), 74, 3, 32, GOLD)
        c.text(16, 134, self.problem or self.hint, 16, RED if self.problem else DIM, 0, "l", W - 32)
        kw = (W - 24 + GAP) / 10
        for r, row in enumerate(self.ROWS):
            for i, ch in enumerate(row):
                if self.code and not ch.isalnum():
                    ch = {"'": "-", ",": "_", ".": "-", "?": "_"}[ch]
                    if row[i] in ".?":
                        continue
                big = ch.upper() if self.shift or self.lock else ch
                c.button("k:%d:%d" % (r, i), 12 + i * kw, 166 + r * 62, kw - GAP, 56, big, lambda b=big: self.type(b),
                         size=22)
        y = 166 + 4 * 62
        c.button("shift", 12, y, 118, 58, "ABC" if not self.lock else "abc", self.flip, on=self.shift or self.lock)
        if self.code:
            c.button("clear", 136, y, 180, 58, "Clear", lambda: self.set(""), off=not self.text)
        else:
            c.button("space", 136, y, 180, 58, "Space", lambda: self.type(" "))
        c.button("del", 322, y, 118, 58, "Delete", lambda: self.set(self.text[:-1]), off=not self.text)
        c.button("done", 446, y, 182, 58, "Done", self.finish, kind="main", off=not (self.text.strip() or self.empty))

    def flip(self):
        # a code's capitals matter and come in any order: there it stays until pressed again
        if self.code or self.shift:
            self.lock, self.shift = not self.lock, False
        elif self.lock:
            self.lock = False
        else:
            self.shift = True

    def set(self, text):
        self.text, self.problem = text, ""

    def type(self, ch):
        if len(self.text) < self.most:
            self.set(self.text + ch)
        self.shift = False

    def finish(self):
        self.problem = self.done(self.text.strip()) or ""


class NewGame(Screen):
    title = "New game"

    def __init__(self, app):
        super().__init__(app)
        self.options, self.values, self.busy, self.error = None, {}, "", ""
        self.players = [app.settings["name"] or "Player 1", "Player 2"]
        self.load()

    def load(self):
        self.error = ""
        self.app.work(net.randomizer, self.got, self.failed)

    def failed(self, text):
        self.busy, self.error = "", text
        if self.options:
            self.app.alert(text)

    def got(self, r):
        self.options = [o for o in r["options"] if o["key"] != "players"]
        self.version = r["version"]
        # who plays comes first; the rest in the site's own order
        self.options.sort(key=lambda o: o["key"] != "gamemode")
        last = self.app.settings["last_options"]
        for o in self.options:
            v = "" if o["default"] is None else str(o["default"])
            if o["key"] == "gamemode":
                v = "multiworld"
            if o["key"] != "seed" and last.get(o["key"]) in (o.get("values") or {}):
                v = last[o["key"]]
            self.values[o["key"]] = v

    def rows(self):
        a, out = self.app, []
        for o in self.options:
            k, v, vals = o["key"], self.values[o["key"]], o.get("values") or {}
            if o["type"] == "checkbox":
                out.append((o["description"], "Yes" if v == "true" else "No",
                            lambda k=k, v=v: self.set(k, "false" if v == "true" else "true")))
            elif vals:
                out.append((o["description"], vals.get(v, v), lambda o=o, k=k, v=v, vals=vals: a.push(
                    Choose(a, o["description"], [(n, i) for i, n in vals.items()], v, lambda x: self.set(k, x)))))
            elif k == "seed":
                out.append(("Seed number", v or "Random", lambda v=v: a.push(
                    Keyboard(a, "Seed number", v, self.set_seed, "Leave it empty for a random one", 10, empty=True))))
            if k == "gamemode" and v == "multiworld":
                n = len(self.players)
                out.append(("Players", str(n), lambda n=n: a.push(
                    Choose(a, "Players", [("%d players" % i, i) for i in range(2, 17)], n, self.count))))
            if k == "gamemode":
                for i in range(len(self.players) if v == "multiworld" else 0):
                    out.append(("    Player %d" % (i + 1), self.players[i] + ("  (you)" if i == 0 else ""),
                                lambda i=i: a.push(Keyboard(a, "Player %d's name" % (i + 1), self.players[i],
                                                            lambda t, i=i: self.rename(i, t)))))
        return out

    def draw(self, c):
        a = self.app
        self.header(c, right="samus.link " + self.version if self.options else "")
        if not self.options:
            c.frame(12, 60, W - 24, 150)
            c.para(36, 82, W - 72, self.error or "Getting the options from samus.link", 18, RED if self.error else DIM)
            if self.error:
                c.button("retry", 36, 140, 200, 52, "Try again", self.load)
            return
        rows = self.rows()

        def draw(i, x, y, w):
            t, v, fn = rows[i]
            c.row("o:%d" % i, x, y, w, 52, t, v, fn, color=INK)
        self.list(c, "new", 58, 342, len(rows), 52, draw)
        c.button("make", 12, 410, W - 24, 60, self.busy or "Create the seed", self.make, kind="main",
                 off=bool(self.busy), size=19, menu=not self.busy)

    def set(self, k, v):
        self.values[k] = v

    def set_seed(self, t):
        if t and (not t.isdigit() or int(t) > 0x7FFFFFFF):
            return "A number up to 2147483647"
        self.values["seed"] = t
        self.app.pop()

    def count(self, n):
        self.players = (self.players + ["Player %d" % (i + 1) for i in range(len(self.players), 16)])[:n]

    def rename(self, i, t):
        if not any(ch.isascii() and ch.isalnum() for ch in t):
            return "A name needs a letter or a number"
        if t.lower() in [p.lower() for j, p in enumerate(self.players) if j != i]:
            return "Another player has that name"
        self.players[i] = t
        if i == 0:
            self.app.set("name", t)
        self.app.pop()

    def make(self):
        """a race seed only once they know what it goes without"""
        if self.values.get("race") == "true":
            return self.app.push(Race(self.app, self.create))
        self.create()

    def create(self):
        a = self.app
        multi = self.values["gamemode"] == "multiworld"
        opts = dict(self.values, players=len(self.players) if multi else 1)
        for i, n in enumerate(self.players if multi else self.players[:1]):
            opts["player-%d" % i] = n
        self.busy = "samus.link is creating the seed"
        a.set("last_options", {k: v for k, v in self.values.items() if k not in ("seed", "race")})

        def done(d):
            guid = d["guid"].replace("-", "")
            self.busy = ""
            if self in a.stack:             # (a page opened on this one meanwhile closes)
                while self in a.stack:
                    a.pop()
                a.open_room(guid)
        a.work(lambda: net.generate(opts), done, self.failed)


class RoomScreen(Screen):
    PAGES = ("Map", "Items", "Activity", "Hints", "Players")

    def __init__(self, app, room):
        super().__init__(app)
        self.room = room
        self.page = 0
        self.busy = self.error = ""
        self.view = 0               # Items: Zelda's, Metroid's, summary, checks, keys
        self.playing = None         # which of the first two the player is in, when last looked
        self.area = None
        self.lifted = None          # the screen of the game's whose veil over the map was tapped away
        self.lifted_at, self.rest_y = 0.0, 206
        self.rest = rest.Rest()     # that veil, as it comes and goes
        self.others_at = 0          # when the activity last asked what the others found for each other
        self.spoiler = self.spheres = self.state = None
        self.spoiler_view, self.spoiler_busy, self.spoiler_error = 0, False, ""
        self.told, self.told_until = "", 0      # the name of the icon tapped last
        self.told_key = ""
        self.steps = []             # samus.link's playthrough as it came
        self.hint, self.hinted, self.hint_of = "", [], (0, 0)      # the one that shows, those shown, which of how many
        self.need = None            # of it, what one can't do without: hints.needed()
        self.spoiler_open = False   # hidden again, it stays here: showing it once more asks nobody
        self.who, self.where, self.find = -1, "", ""
        if not voyage.known("play"):    # (there by the time Play is pressed)
            app.work(voyage.ready)
        if room.g.get("rom"):
            app.work(lambda: (app.make_bird(room.g["rom"]), app.make_glass()))
        self.code = None
        self.map = mapview.MapView(app, room)
        self.map.treasure = self.treasure
        self.map.items = lambda: self.treasures if self.peek else None
        self.playing = self.map.view == "s"
        self.treasures = None       # what lies where in this player's world: location id -> (item, whose)
        self.peeking = False        # being fetched
        self.gear = False
        self.using = False                  # a tapped item is on its way into the game
        self.tour = None            # the tutorial: which step it is at, from 0
        self.toured = None          # and what was open before it
        self.ended = None           # the credits whose summary was shown

    def show_end(self):
        self.app.push(End(self.app, self.room))

    def back(self):
        a = self.app
        if self.tour is not None:
            self.end_tour()
        elif self.page == 1 and self.view == 3 and self.area:
            self.area = None
            a.dirty = True
        elif self.gear and a.game_up:
            self.turn_gear()
        elif self.page == 0 and self.map.choosing and a.game_up:
            self.map.turn_shows()
        elif self.page == 0 and self.map.picking and a.game_up:
            self.map.turn_places()
        elif a.emu.running:
            self.ask_close()
        elif self.page:
            self.go(0)
        else:
            a.pop()

    def closed(self):
        self.app.close_room()

    @property
    def tabs(self):
        """the pages there are, by number: who plays alone has no list of players, and a race no hints"""
        return [i for i, name in enumerate(self.PAGES) if not (
            name == "Players" and not self.room.multiworld or name == "Hints" and self.room.race)]

    @property
    def tools(self):
        """whether the row of the emulator's buttons shows; a race has none"""
        return bool(self.app.settings["tools"] or self.tour is not None) and not self.room.race

    @property
    def up(self):
        """whether the pages are those of a running game; the tutorial shows them before it does"""
        return self.app.game_up or self.tour is not None

    @property
    def keysanity(self):
        return any('"keyshuffle":"keysanity"' in (w["settings"] or "").replace(" ", "") for w in self.room.worlds
                   if w["world"] == self.room.world)

    # -- the tutorial

    def start_tour(self):
        m = self.map
        self.toured = self.page, self.view, self.gear, self.spoiler_open, self.area
        self.tour, self.spoiler_open, self.area = 0, False, None
        m.picking = m.choosing = False
        self.app.dirty = True

    def step_tour(self, by):
        if self.tour is None:                   # (it ended under the finger, with the game)
            return
        self.tour = min(max(0, self.tour + by), len(tour.steps(self)) - 1)
        self.app.dirty = True

    def end_tour(self):
        if self.tour is None:
            return
        self.tour = None
        self.page, self.view, self.gear, self.spoiler_open, self.area = self.toured
        self.app.focus, self.app.dirty = None, True

    def draw_tour(self, c):
        steps = tour.steps(self)
        self.tour = min(self.tour, len(steps) - 1)
        step = steps[self.tour]
        self.page, self.gear = step.page, step.gear
        if step.view is not None:
            self.view = step.view
        self.draw_page(c)
        tour.draw(c, step, self.tour, len(steps), self.step_tour, self.end_tour)

    @property
    def peek(self):
        """whether the eye is open; a race has none"""
        return bool(self.room.g.get("peek")) and not self.room.race

    def tab(self, step):
        if self.tour is not None:
            return self.step_tour(step)
        if self.room.joined and self.app.game_up:
            tabs = self.tabs
            self.go(tabs[(tabs.index(self.page) + step) % len(tabs)] if self.page in tabs else 0)

    def go(self, page):
        self.page, self.gear = page, False
        if page == 1:                           # the items of the game one is in
            self.set_view(self.playing or 0)
        self.app.focus = None
        self.app.dirty = True

    def idle(self):
        r = self.room
        if self.tour is not None and not self.app.game_up and not self.app.wait:
            self.end_tour()                     # (the game didn't start, or was closed)
        if r.credits is not self.ended and not self.app.touch:      # (not under a finger)
            self.ended = r.credits
            if r.credits:
                return self.show_end()
        if self.map.update() and self.page == 0:
            self.app.dirty = True
        # (on every page, so that Map has the right colours at once)
        if self.told and time.monotonic() > self.told_until:
            self.told, self.app.dirty = "", True
        g = r.side or {"z3": "z", "sm": "s"}.get((r.items or {}).get("game"))
        if g and (g == "s") != self.playing:
            self.playing = g == "s"
            r.g["side"] = "s" if self.playing else "z"
            self.app.store.save()
            if self.page == 1 and self.view < 2:        # (who looks at another list goes on doing so)
                self.set_view(int(self.playing))
                self.app.dirty = True
        if self.page == 2:
            if r.new_chat:
                r.new_chat, self.app.dirty = 0, True
            if r.online and time.monotonic() - self.others_at > 12:
                self.others_at = time.monotonic()
                self.app.work(r.poll_others, None, lambda t: None)

    def ask_close(self):
        a = self.app
        a.push(Ask(a, "Close the game?", "It is saved where you are and goes on from there next time."
                   if a.resumes else "Save in the game%s first, or the time since then is lost." % (
                       "" if a.race else " or to a slot"),
                   "Close the game", a.close_game))

    def draw(self, c):
        r = self.room
        r.watched = False
        if not r.seed:
            self.header(c, "Opening the game")
            c.text(W / 2, 200, "Asking samus.link", 18, DIM, 0, "c")
            return
        if not r.joined:
            return self.draw_join(c)
        if self.tour is not None:
            return self.draw_tour(c)
        self.draw_page(c)

    def draw_page(self, c):
        r, up = self.room, self.up
        if not up and self.PAGES[self.page] in ("Items", "Hints") or self.page not in self.tabs:
            self.page = 0           # (they come with the game)
        if self.gear and self.page and up:
            self.bar(c, "Settings")
            self.draw_gear(c)
        else:
            (self.draw_play, self.draw_items, self.draw_activity, self.draw_spoiler, self.draw_players)[self.page](c)
        if not up:
            return                  # no tabs before there is a game
        doing = self.page and self.app.doing()
        if doing:                   # (Map's status line has it)
            w = round(ui.width(doing[1], 15, 1)) + 58
            c.rect(W / 2 - w / 2 - 2, 390, w + 4, 34, BLACK, 7)
            c.rect(W / 2 - w / 2, 392, w, 30, GOLD, 6)
            c.glyph(doing[0], round(W / 2 - w / 2) + 6, 392, 36, 30, BLACK)
            c.mid(W / 2 - w / 2 + 46, 392, 30, doing[1], 15, BLACK, 1)
        tabs = self.tabs
        w = W / len(tabs)
        for n, i in enumerate(tabs):
            name, k, on = self.PAGES[i], "tab:%d" % i, i == self.page
            c.rect(n * w, 428, w, 52, INK if c.pressed == k else c.th.raised if on else c.th.panel)
            c.rect(n * w, 428, w, 4 if on else 2, c.th.lit if on else c.th.line)
            c.menu((n + 0.5) * w, 446, name, "k" if c.pressed == k else c.th.tint if on else "d", "c")
            if i == 2 and r.new_chat:
                c.rect((n + 1) * w - 16, 438, 9, 9, GOLD)
            c.hit(k, n * w, 428, w, 52, lambda i=i: self.go(i))
            c.ring(k, n * w, 428, w, 52)

    def bar(self, c, title=None, right="", color=DIM):
        """the top of every page while a game runs: the battery, its name, and the way to the settings -> where what
        is its own may start"""
        a, x = self.app, 12
        if title:
            c.rect(0, 0, W, 52, c.th.panel)
            c.rect(0, 50, W, 2, c.th.edge)
        if a.power:
            ui.battery(c, x, TOP, *a.power)
            x = 102                                 # (as on the first of them)
        c.tool("gear", 576, TOP, 52, TALL, "gear", self.turn_gear, on=self.gear)
        if title:
            c.menu(x + 4, 17, title, c.th.tint)
        if right:
            c.mid(564, TOP, TALL, right, 16, color, 0, "r")
        return x

    # -- before joining

    def draw_join(self, c):
        r = self.room
        self.header(c, "Which player are you?")

        def draw(i, x, y, w):
            p = r.worlds[i]
            state = STATES.get(p["state"], ("", DIM))
            taken = p["state"] > 0
            c.row("w:%d" % i, x, y, w, 62, p["name"], state[0] if taken else "Free", lambda: self.join(p),
                  color=state[1] if taken else GREEN, mark=GREEN if not taken else None)
        self.list(c, "join", 58, 370, len(r.worlds), 62, draw)
        c.text(16, 444, self.busy or "Each player joins once, on their own device.", 16, GOLD if self.busy else DIM)

    def join(self, p):
        r, a = self.room, self.app
        if self.busy:
            return
        self.busy = "Joining as %s" % p["name"]

        def done(_):
            self.busy = ""
            a.settings["name"] = a.settings["name"] or p["name"]
            r.start()

        def fail(text):
            self.busy = ""
            a.alert(text)
        a.work(lambda: r.join(p["world"]), done, fail)

    # -- Map

    def status(self):
        """What the line at the top says: (text, colour)"""
        r, a = self.room, self.app
        some = lambda n: "%d item%s" % (n, "" if n == 1 else "s")
        if a.leaving:
            return "Closing the game", DIM
        if a.game_up and a.emu.running and r.multiworld:
            if not r.online:
                return "No internet. Items are safe and will go later", ORANGE
            if not r.linked:
                return "Start a new file in the game to connect", GOLD
            if r.game_error and time.monotonic() - r.trouble_at > 3 and not a.emu.paused:
                return "Items wait until the game goes on", GOLD
            m = r.mail or {}
            coming = max(len(r.owed), m.get("wptr", 0)) - m.get("rptr", 0)
            going = m.get("sent_wptr", 0) - m.get("sent_rptr", 0)
            if coming > 0:
                return some(coming) + " on the way to you", GOLD
            if going > 0:
                return "Sending %s to your friends" % some(going), GOLD
            return "All caught up", GREEN
        if not r.multiworld:
            return "One player", DIM
        if r.error or not r.online:
            return r.error or "Connecting to samus.link", ORANGE if r.error else DIM
        on = sum(1 for w in r.worlds if w["state"] in (net.READY, net.PLAYING))
        return "%d of %d players connected" % (on, len(r.worlds)), GREEN

    def draw_play(self, c):
        a, r = self.app, self.room
        text, color = self.status()
        self.room.watched = a.game_up
        waits = a.wait if a.wait and a.wait.shown and self.tour is None else None
        if waits and not a.game_up:
            return self.draw_wait(c, waits)
        if not self.up:
            self.header(c, r.name(r.world) if r.multiworld else "One-player seed", "Seed " + str(r.seed["number"]))
            c.frame(12, 60, W - 24, 78)
            c.rect(20, 72, 5, 54, color)
            wide = W - 200 if r.g.get("end") else W - 80
            c.text(36, 72, r.seed["hash"], 20, INK, 1, "l", wide)
            c.text(36, 102, a.news_text or text, 16, color, 0, "l", wide)
            miss = a.lacking()
            if a.missing() and not miss:
                c.button("play", 12, 148, W - 24, 100, "Looking for your games", kind="main", off=True, size=20)
            elif miss:
                c.frame(12, 148, W - 24, 100)
                c.para(32, 160, W - 260, "%s not found. Copy your ROM to roms/snes." % " and ".join(miss), 17, ORANGE)
                c.button("again", W - 212, 168, 180, 56, "Looking" if a.finding else "Look again",
                         lambda: a.find_roms(True), off=a.finding)
            else:
                if self.busy and not title.bursting(a):
                    c.button("play", 12, 148, W - 24, 100, self.busy, kind="main", off=True, size=20)
                else:
                    title.play(c, a, 12, 148, W - 24, 100, self.busy and (lambda: None) or self.play)
            if r.g.get("end"):
                c.button("end", W - 152, 72, 128, 54, "Summary", self.show_end)
            for i, (k, name, fn, sub) in enumerate(q for q in (
                    ("look", "Look and sound", lambda: a.enter(METROID, Look(a)), "Sprites, hearts, beeps"),
                    ("keys", "Hotkeys", lambda: a.enter(ZELDA, Keys(a)), "States, rewind, speed"),
                    ("emu", "Emulator", lambda: a.enter(METROID, Emu(a)), "Shader, speed, rewind"),
                    ("share", "Share the code", self.share, "Invite the other players"),
                    ("players", "Players", lambda: self.go(4), "Who is here, or leave"),
                    ("activity", "Activity", lambda: self.go(2),
                     "Items and messages" if r.multiworld else "What you found"))
                    if r.multiworld or q[0] not in ("share", "players")):
                c.th = ZELDA if i % 2 else METROID
                c.button(k, 12 + i % 2 * 311, 254 + i // 2 * 75, 305, 69, name, fn, sub=sub, menu=True)
            c.th = BOTH
            return
        say, news = a.note_text, a.news_text
        x = 12                                      # (in line with the map's buttons beneath)
        if a.power:
            ui.battery(c, x, TOP, *a.power)
            x = 102
        doing = a.doing()
        end = 570 if r.race else 512                # (no eye there)
        c.plate(x, TOP, end - x, TALL, GOLD if doing else c.th.panel, "#FFF3B8" if doing else None)
        if doing:
            c.glyph(doing[0], x + 6, 8, 36, 36, BLACK)
        else:
            c.rect(x + 12, 20, 12, 12, color, 4)
        if r.credits:
            c.hit("end", x, TOP, end - x, TALL, self.show_end)
            say = say or "Game complete. Tap for the summary"
        else:                                       # (the dot tells how the connection is; a tap puts it in words)
            c.hit("status", x, TOP, end - x, TALL, lambda: a.note(self.status()[0]))
        if a.party and news is a.party[0]:
            news = ""                               # the banner has it
        started = r.linked or not r.multiworld or not r.online
        here, m = None, self.map
        way, room = not doing and not waits and m.wanted(), SAY + end - 512
        if way:                                     # (the button at the line's end takes some of its room)
            room = 424 - x - 34
            if m.going and not say and not news and started:
                say = m.directions()
        if started and not say and not news and not r.resting and self.page == 0:
            say = m.words()                         # (what is chosen stays there as long as it is)
        if started and not say and not news:
            here = (r.resting, "") if r.resting else self.page == 0 and m.looked_at() or (
                names.here(r.where) if r.where else None)
        if doing:
            say, here = doing[1], None
        lines = (say or news or (here[0] if here else text)).split("\n")
        size = 16 if len(lines) == 1 else 14
        if here:                                    # where they are, and the floor, the world or the area
            wide = ui.width(here[1], 14, 1)
            most = (432 if way else end) - x - 58 - wide
            size = next((n for n in (16, 15, 14, 13) if ui.width(here[0], n, 1) <= most), 13)
            lines = [ui.fit(here[0], size, 1, most)]
            c.mid((420 if way else end - 12) - wide, 8, 36, here[1], 14, DIM, 1)
        elif len(lines) == 1 and ui.width(lines[0], 16, 1) > room:
            lines, size = ui.wrap(lines[0], 14, 1, room)[:2], 14
        for i, line in enumerate(lines):        # (two for a spot with two treasures)
            c.mid(x + (50 if doing else 34), 8 + i * 16, 36 if len(lines) == 1 else 20, line, size,
                  BLACK if doing else INK if say or here else color, 1, "l", most if here else room)
        if way:
            on = way == m.going
            c.rect(432, 12, 74, 28, BLACK, 5)
            c.rect(433, 13, 72, 26, INK if c.pressed == "route" else GOLD if on else RAISED, 5)
            c.mid(469, 13, 26, "Route", 15, BLACK if on or c.pressed == "route" else INK, 1, "c")
            c.hit("route", 424, 4, 90, 44, m.turn_route)
        peek = self.peek
        if not r.race:
            c.tool("eye", 518, TOP, 52, TALL, "eye" if peek else "eye_off", self.turn_eye, on=peek)
        if peek and self.treasures is None and not self.peeking:
            self.get_treasures()
        c.tool("gear", 576, TOP, 52, TALL, "gear", self.turn_gear, on=self.gear)
        if self.gear:
            return self.draw_gear(c)
        if waits:
            return self.draw_wait(c, waits)
        self.draw_map(c)
        if self.map.picking:
            if self.tools:
                self.draw_tools(c, 0)
        elif self.tools:
            self.draw_tools(c, 0)
            self.draw_tab(c, False)
        elif not r.race:
            c.on_top(lambda c: self.draw_tab(c, True))      # (over the map)
            self.hit_tab(c)

    def draw_wait(self, c, w):
        """until they play: what the game waits for, and the slots, which lead right into it"""
        a, r = self.app, self.room
        if not a.game_up:                           # the top line, as it is once the game is there
            x = 12
            if a.power:
                ui.battery(c, x, TOP, *a.power)
                x = 102
            c.plate(x, TOP, W - 12 - x, TALL)
            c.mid(x + 14, TOP, TALL, r.name(r.world) if r.multiworld else "One-player seed", 16, INK, 1, "l", 240)
            c.mid(W - 26, TOP, TALL, "Seed " + str(r.seed["number"]), 14, DIM, 1, "r")
        c.frame(12, 50, W - 24, 306)
        c.on_top(lambda c: (w.draw(c, a.now, 50, 306, w.words(self.busy, r)), a.animate(.05)))
        c.th = BOTH
        c.button("tour", 236, 60, 168, 44, "Tutorial", self.start_tour, menu=True)
        if a.game_up and not r.race:
            c.th = a.theme()
            self.draw_tools(c, 0)
        else:
            c.plate(12, 362, W - 24, 60)
            c.mid(W / 2, 362, 60, r.seed["hash"], 18, DIM, 1, "c", W - 60)

    def hit_tab(self, c):
        c.hit("tools", 598, 356, 42, 70, self.turn_tools)

    def turn_tools(self):
        """the row of the emulator's buttons slides out of the way, and the map gets its place; or back"""
        a = self.app
        a.sweep(lambda: a.set("tools", not a.settings["tools"]), a.settings["tools"])

    def draw_tab(self, c, big):
        """what the row goes away with, at the edge of the screen. big: the map is behind it"""
        a = self.app
        c.th = a.theme()
        x, y, h = (616, 364, 56) if big else (608, 362, 60)
        c.plate(x, y, 44, h, INK if a.pressed == "tools" else c.th.raised, None)
        for k in range(9):                                  # an arrow's head
            n = min(k, 8 - k)
            c.rect(x + (15 - n * 2 if big else 11 + n * 2) - 4 * big, y + h // 2 - 9 + k * 2, 5, 3,
                   BLACK if a.pressed == "tools" else INK, 1)
        if not big:
            self.hit_tab(c)

    def draw_tools(self, c, off):
        """off: how far they have slid"""
        a = self.app
        e, lit, states = a.emu, a.lit, a.states()
        c.th = a.theme()
        c.plate(12 + off, 362, 170, 60)
        for key, x, icon, by in (("slot_down", 12 + off, "down", -1), ("slot_up", 97 + off, "up", 1)):
            on = c.pressed == key or lit(key)
            if on:
                c.rect(x if by < 0 else x + 37, 362, 48, 60, INK, 6)
            c.glyph(icon, x if by < 0 else x + 37, 362, 48, 60, BLACK if on else INK)
            c.hit(key, x, 362, 85, 60, lambda by=by: a.step_slot(by))
        if off < 490:                                       # (words stay on the panel)
            c.mid(97 + off, 368, 26, "Slot %d" % e.slot, 18, INK, 1, "c")
            c.mid(97 + off, 392, 22, ago(states[e.slot]) if e.slot in states else "empty", 13,
                  GREEN if e.slot in states else DIM, 0, "c", 88)
        hold, x = a.settings["ff_hold"], 188 + off
        rewinds = a.settings["rewind"]
        c.tool("save", x, 362, 64, 60, "save", lambda: a.act("save"), lit=lit("save"))
        c.tool("load", x + 70, 362, 64, 60, "load", lambda: a.act("load"), off=e.slot not in states, lit=lit("load"))
        c.tool("rewind", x + 140, 362, 64, 60, "rewind", hold=lambda d: a.act("rewind", d), on="REWIND" in e.held,
               off=not rewinds)
        if not rewinds:
            c.hit("rewind", x + 140, 362, 64, 60, lambda: a.act("rewind"))
        c.tool("fast", x + 210, 362, 64, 60, "fast", None if hold else lambda: a.act("fast"),
               hold=(lambda d: a.act("fast", d)) if hold else None, on=e.fast)
        c.tool("pause", x + 280, 362, 64, 60, "play" if e.paused else "pause", lambda: a.act("pause"), on=e.paused)
        c.tool("shot", x + 350, 362, 64, 60, "shot", lambda: a.act("screenshot"), lit=lit("screenshot"))

    def draw_map(self, c):
        a, m = self.app, self.map
        m.done = (self.room.items or {}).get("done", set())
        self.draw_game(c, m)
        x = 174
        if m.view == "s":
            name, left = mapview.AREAS[m.area], m.left_of(m.area)
        else:
            name, left = "Hyrule", m.left()             # (all of it: the dungeons and both worlds)
            if m.inside is not None:
                x, left = 216, m.left_in(m.inside)
                name = names.title(m.inside)
                c.tool("leave", 174, 50, 36, 36, "left_s", m.leave)
            elif m.zoom and not m.picking:
                name, left = ("Light World", "Dark World")[m.world], m.left(m.world)
        on = c.pressed == "places"
        ink = BLACK if on else INK
        c.plate(x, 50, 386 - x, 36, INK if on else c.th.raised, INK if on else c.th.edge)
        c.mid(x + 10, 51 if left else 50, 20 if left else 36, name, 14, ink, 1, "l", 348 - x)
        show = m.show_now
        if left:
            can = m.can(m.shown())
            known = show == mapview.CAN and self.room.reach
            c.mid(x + 10, 68, 15, "%d reachable" % can if known else "%d left" % left, 12,
                  ink if on else mapview.NOW if known and can else DIM)
        c.glyph("up_s" if m.picking else "down_s", 356, 50, 26, 36, ink)
        c.hit("places", x, 50, 386 - x, 36, m.turn_places)
        down, can = c.pressed == "show", show == mapview.CAN
        c.plate(392, 50, 120, 36, INK if down else c.th.raised, INK if down else mapview.NOW if can else c.th.edge if
                m.choosing else None)
        c.mid(402, 50, 36, mapview.SHOWS[m.view == "s"][show], 14, BLACK if down else mapview.NOW if can else INK, 0,
              "l", 82)
        c.glyph("up_s" if m.choosing else "down_s", 484, 50, 26, 36, BLACK if down else INK)
        c.hit("show", 392, 50, 120, 36, m.turn_shows)
        c.plate(518, 50, 52, 36, *[INK] * 2 * (c.pressed == "follow"))
        c.glyph("follow" if m.follow else "look", 518, 50, 52, 36,
                BLACK if c.pressed == "follow" else ui.BLUE if m.follow else INK)
        c.hit("follow", 518, 50, 52, 36, self.follow)
        zoom = m.zoom
        c.tool("zoom", 576, 50, 52, 36, "zoom_out" if zoom else "zoom_in", lambda: m.set_zoom(not zoom), on=zoom)
        rests = a.game_up and self.tour is None and self.room.resting
        self.lifted = self.lifted if rests == self.lifted else None
        had = [len(z) for z in (c.hits, c.pans)]
        wide = not self.tools        # (the map has the row's place too)
        box = (0, 92, W, 336) if wide else (12, 92, 616, 264)
        scene, n = None if m.picking or not a.atlas.world else a.bare or (a.camp or a.fight or a.grab) and "scene", len(c.tops)
        m.draw(c, 92, box[3], wide, bool(scene))
        if scene:
            self.draw_scene(c, box, scene, n, had)
            if a.bare:
                return
            m.controls(c, 92)
        if m.view == "z" and m.zoom and m.inside is None and not m.picking and a.atlas.world:
            x = box[0] + box[2] - 58                # the same place in the other world, on the map itself
            c.on_top(lambda c: self.draw_other(c, x, 98))
            c.hit("other", x, 98, 52, 48, m.turn_world)
            self.draw_close(c, x, 150, had[1])
        if a.pond and not scene and not m.picking and not m.choosing:
            for z, k in zip((c.hits, c.pans), had):
                del z[k:]

            def water(c):
                if a.pond:
                    a.pond.draw(c, box, a.now)
                    a.animate(rush=True)
            c.clip(0, 0, W, box[1] + box[3])        # (he leaps out over all that is above)
            c.on_top(water)
            c.unclip()
        veiled = rests and not self.lifted and not m.picking and not m.choosing
        self.rest.turn((rests, "r" if rests == where.OVER else "g", "Tap to look at the map", True) if veiled else None,
                       time.monotonic() - max(self.room.rests_at, self.lifted_at) < 1)
        if self.rest.shows(a.now):              # (over the map while there is nobody on it)
            if rests:                           # (higher up while the map is around where they are about to start)
                self.rest_y = 112 if m.starting else 206
            c.on_top(lambda c: self.rest.draw(c, a.now, box, 320, self.rest_y) and a.animate(rush=True))
            if veiled and m.starting and m.zoom:
                m._corners(c, 320, 92 + box[3] // 2, 17)
        if m.choosing and not m.picking:
            for z, n in zip((c.hits, c.pans), had):
                del z[n:]
            c.hit("shut", *box, m.turn_shows)
            c.on_top(lambda c: self.draw_shows(c, False))
            self.draw_shows(c, True)
        elif veiled:
            for z, n in zip((c.hits, c.pans), had):
                del z[n:]
            c.hit("veil", *box, lambda: self.lift(rests))

    def map_box(self):
        """where the map is on the page"""
        return (12, 92, 616, 264) if self.tools else (0, 92, W, 336)

    def draw_scene(self, c, box, what, n, had):
        """the boss over the gray map, or the place under the bridge, beneath all that can be touched there. n, had: how many
        there were of what lies on top, and of what can be touched, before the map"""
        a = self.app
        for z, k in zip((c.hits, c.pans), had):
            del z[k:]
        if what == "map":
            return
        c.clip(*box)
        if a.fight and a.fight.still and not a.camp and not a.bare:     # (it stays as it is, with all that moves on it)
            tops = c.tops[n:]
            del c.tops[n:]
            for clip, th, fn, slides in tops:
                if not slides:
                    if clip:
                        c.ops.append(("c", *clip))
                    c.th = th
                    fn(c)
            c.th = a.theme()
            c.ops.append(("c", *box))
            a.fight.shade(c, box, a.fight.since + foes.COMES)

        def draw(c):
            if a.bare or a.camp:
                p = a.camp
                if a.bare or not p.veil(c, box, a.now):
                    if a.bare or p.there:
                        p.draw(c, box, a.now)
            elif a.fight:
                if not a.fight.still:
                    a.fight.shade(c, box, a.now)
                a.fight.draw(c, box, a.now)
            elif a.grab:
                a.grab.draw(c, box, a.now)
            else:
                return
            a.animate(rush=True)
        c.on_top(draw)
        c.unclip()

    def draw_game(self, c, m):
        """the game whose map shows, and behind the arrows the one a tap turns to"""
        a, down = self.app, c.pressed == "game"
        own, other = (METROID, a.hyrule) if m.view == "s" else (a.hyrule, METROID)
        c.th = other
        c.plate(100, 50, 68, 36, INK if down else c.th.raised, INK if down else c.th.edge)
        c.image("em." + other.name, (0, 0, 22, 20), 140, 58, 22, 20)
        c.th = own
        c.plate(12, 50, 104, 36, INK if down else c.th.raised, INK if down else c.th.lit)
        c.image("em." + own.name, (0, 0, 22, 20), 18, 58, 22, 20)
        c.mid(44, 50, 36, "Metroid" if m.view == "s" else "Zelda", 15, BLACK if down else INK, 1, "l", 66)
        for y, way in ((62, 1), (72, -1)):              # one arrow there, one back
            c.rect(120, y, 16, 2, BLACK if down else INK)
            for k in range(1, 4):
                c.rect(134 - 2 * k if way > 0 else 120 + 2 * k, y - k, 2, 2 * k + 2, BLACK if down else INK)
        c.th = a.theme()
        c.hit("game", 12, 50, 156, 36, lambda: m.game("z" if m.view == "s" else "s"))
        c.ring("game", 12, 50, 156, 36)

    def draw_other(self, c, x, y):
        """a sun or a moon to see through, with a shade so that it shows on any ground"""
        icon, down = ("sun", "moon")[self.map.world], self.app.pressed == "other"
        s = ui.glyph(icon, ui.SHADE)
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            c.image("glyphs", s, x + 6 + dx, y + 4 + dy, 40, 40)
        c.image("glyphs", ui.glyph(icon, INK if down else ui.GHOST), x + 6, y + 4, 40, 40)

    def draw_close(self, c, x, y, n):
        """a slider like it, for how close the map is; n: where its place among the pans is, before the map's"""
        m, track = self.map, (y + 34, 108)             # (from the top: the closest)
        low, high = mapview.CLOSE

        def draw(c):
            on = round(track[0] + (high - m.close) / (high - low) * track[1])
            c.image("close.more", (0, 0, 24, 24), x + 14, y + 4, 24, 24)
            c.image("close.less", (0, 0, 24, 12), x + 14, y + 154, 24, 12)
            for top, end in ((track[0], on - 12), (on + 12, track[0] + track[1])):          # (none lies over another:
                if end - top >= 4:                                                          # one sees through them)
                    n = end - top - 4
                    c.image("close.track", (0, 0, 12, 4 + n), x + 20, top - 4, 12, 4 + n)
                    c.image("close.track", (0, 108, 12, 8), x + 20, end - 4, 12, 8)
            c.image("close.knob", (0, 0, 26, 26), x + 13, on - 13, 26, 26)
        c.on_top(draw)
        c.hit("closer", x, y, 52, 30, lambda: m.set_close(m.close + .5))
        c.hit("close", x, y + 30, 52, 116, lambda: m.set_close(
            high - (self.app.tapped[1] - track[0]) / track[1] * (high - low)))
        c.hit("farther", x, y + 146, 52, 30, lambda: m.set_close(m.close - .5))

        def start():
            was = m.close
            return lambda dx, dy: m.set_close(was - dy / track[1] * (high - low), True)
        c.pans.insert(n, ((x, y + 30, 52, 116), start, None))

    def draw_shows(self, c, touch):
        """what the map can show, under its button; touch: only where to tap"""
        m, now = self.map, self.map.show_now
        ids = m.shown()
        left = sum(1 for i in ids if i not in m.done)
        n = {0: left, 1: len(ids), mapview.CAN: m.can(ids) if self.room.reach else None, mapview.OPEN: len(ids) - left}
        x, y, w, rh = 332, 90, 180, 44
        rows = [v for v in (2, mapview.OPEN, 0, mapview.CAN, 1) if v != mapview.CAN or not self.room.race]
        if not touch:
            c.th = self.app.theme()
            c.rect(x - 2, y - 2, w + 4, rh * len(rows) + 8, BLACK, 6)
            c.rect(x, y, w, rh * len(rows) + 4, c.th.edge, 6)
        for i, v in enumerate(rows):
            k, at = "shows:%d" % v, y + 2 + i * rh
            if touch:
                c.hit(k, x, at, w, rh, lambda v=v: m.set_show(v))
                continue
            down, on = self.app.pressed == k or self.app.pad and self.app.focus == k, v == now
            ink = BLACK if down else mapview.NOW if v == mapview.CAN else INK if on else DIM
            c.rect(x + 2, at, w - 4, rh, INK if down else c.th.raised if on else c.th.panel, 4)
            if on and not down:
                c.rect(x + 4, at + 8, 4, rh - 16, c.th.lit)
            c.mid(x + 18, at, rh, mapview.SHOWS[m.view == "s"][v], 16, ink, int(on))
            if n.get(v) is not None:
                c.mid(x + w - 14, at, rh, str(n[v]), 14, ink, 0, "r")

    def lift(self, rests):
        self.lifted, self.lifted_at = rests, time.monotonic()

    def follow(self):
        self.map.track()
        self.app.note("Following you" if self.room.where else "The map follows you once you play")

    # what the treasures are, for the eye

    def turn_eye(self, on=None):
        r, a = self.room, self.app
        r.g["peek"] = not r.g.get("peek") if on is None else on
        a.store.save()
        a.dirty = True
        self.map.turned()

    def get_treasures(self):
        """from the card, else out of the spoiler log and onto the card"""
        a, r = self.app, self.room
        path = os.path.join(a.store.game_folder(r.guid), "treasures-%d.json" % (r.world or 0))
        self.peeking = True

        def fetch():
            try:
                with open(path, encoding="utf-8") as f:
                    return {int(k): (str(i), int(w)) for k, (i, w) in json.load(f).items()}
            except (OSError, ValueError, TypeError, AttributeError):
                pass
            got = {l["locationId"]: (l["itemName"], l["itemWorldId"]) for l in sync.load_spoiler(r.guid)[0]
                   if l["worldId"] == (r.world or 0)}
            if not got:
                raise net.NetError("samus.link has no spoiler log for this seed")
            with open(path + ".new", "w", encoding="utf-8") as f:
                json.dump(got, f)
            os.replace(path + ".new", path)
            return got

        def done(got):
            self.peeking, self.treasures = False, got
            a.dirty = True
            if a.screen is self and self.page == 0 and self.peek:
                self.map.say()          # (it was tapped before the answer came)

        def fail(text):
            self.peeking = False
            self.turn_eye(False)
            a.note("This is a race seed: its treasures stay secret" if self.room.race else text, 5)
        a.work(fetch, done, fail)

    def treasure(self, ids, name):
        """what a tap on the map says of these places, "Big Chest: Hookshot for Mia"; nothing with the eye shut"""
        r = self.room
        if not self.peek:
            return ""
        if self.treasures is None:
            return "Asking samus.link what it is"
        out = []
        for i in ids:
            item, w = self.treasures.get(i, ("Unknown", r.world))
            item += " for " + r.name(w) if r.multiworld and w != r.world else ""
            out.append((name if len(ids) == 1 else game.LOCATIONS[i][0]) + ": " + item)
        if len(out) == 1 and ui.width(out[0], 16, 1) > SAY:
            return "%s:\n%s" % (name, item)
        return "\n".join(out)

    def turn_gear(self):
        self.gear = not self.gear
        self.app.dirty = True

    def draw_gear(self, c):
        a, race = self.app, self.room.race
        tiles = [
            ("shader", "Shader", lambda: a.push(Choose(
                a, "Shader", emu_mod.shaders(), a.settings["shader"] if a.shader_on else "", a.pick_shader)),
             a.shader_name()),
            ("keys", "Hotkeys", lambda: a.push(Keys(a)), "Screenshot, shaders" if race else "States, rewind, speed"),
            ("look", "Look and sound", lambda: a.push(Look(a)), "Sprites, hearts, beeps"),
            ("emu", "Emulator", lambda: a.push(Emu(a)), "Pixels" if race else "Speed, rewind, pixels"),
            ("race", "Race seed", lambda: a.push(Race(a)), "What is turned off") if race else
            ("menu", "RetroArch menu", lambda: a.act("menu"), "On the top screen"),
            ("share", "Share the code", self.share, "Invite the other players"),
            ("reset", "Reset", lambda: a.push(
                Ask(a, "Reset the console?", "The game goes back to its title screen. Your save file stays.", "Reset",
                    lambda: a.act("reset"), True)), "Back to the title screen"),
            ("quit", "Close the game", self.ask_close,
             "Goes on from there next time" if a.resumes else "Save first")]
        for i, (k, name, fn, sub) in enumerate(tiles):
            c.button(k, 12 + i % 2 * 311, 58 + i // 2 * 92, 305, 86, name, fn, sub=sub, menu=True,
                     kind="danger" if k == "quit" else "plain", off=k == "share" and not self.room.multiworld)

    def play(self):
        if self.app.room is not self.room or self.app.getting is self.room:     # (closed a moment ago; pressed twice)
            return

        def say(t):
            self.busy = t

        def fail(t):
            self.busy = ""
            self.app.alert(t)
        self.busy = "Getting ready"
        if self.app.goes_on():
            now = time.monotonic()
            self.app.launch, self.app.wait = launch.Launch(now), None
            self.app.spread(now, self.app._launch)
        elif not self.app.wait:                 # (else a reset has begun it)
            self.app.begin()

        def started():
            for _ in range(600):
                if self.app.game_up or not self.busy:
                    break
                time.sleep(0.1)
            self.app.post(lambda: say(""))
        self.app.play(say, fail)
        threading.Thread(target=started, daemon=True).start()

    def share(self):
        self.app.push(Share(self.app, self.room))

    # -- Items

    def tell(self, key, text):
        self.told_key, self.told, self.told_until = key, text, time.monotonic() + 4

    def use(self, key, text):
        """an item was tapped: its name, and in the game Link takes it in his hand, or Samus puts it on or off"""
        a, room = self.app, self.room
        self.tell(key, text)
        have = (room.items or {}).get("have", {})
        metroid = key in hands.GEAR
        if not hands.equips(key) or not have.get(key) or not a.game_up or a.room is not room or room.race or \
                not room.side or self.using:
            return
        name = {"bow": "Bow", "boomerang": "Boomerang", "bottle": "Bottle"}.get(key) or text.split(": ")[0]
        self.using = True

        def run():
            word = wrong = None
            try:
                loads = a.emu.loads
                word = hands.equip(a.emu, key, room.hand and room.hand[0] if room.side == "s" else None)
                if not metroid:
                    room.hand = (key, loads) if word == hands.LATER else None
            except ValueError as e:
                wrong = str(e)
            except Exception as e:              # (no answer: it closes, or RetroArch's own menu is open)
                print("equip:", repr(e), flush=True)
                wrong = "The game didn't answer. Try again"

            def told():
                self.using = False
                if wrong:
                    return a.toast(wrong, GOLD, 3)
                if metroid and room.items:      # (shown at once)
                    off = set(room.items["have"].get("off", ()))
                    off = off - {key} | ({"spazer", "plasma"} - {key} if key in ("spazer", "plasma") else set()) \
                        if word == "Turned on" else off | {key}
                    got = room.items["have"]
                    room.items = dict(room.items, have=dict(got, off=sorted(k for k in off if got.get(k))))
                self.tell(key, "%s: %s" % (name, word))
            a.post(told)
        threading.Thread(target=run, daemon=True).start()

    def more_bombs(self):
        """a pack of Power Bombs for who has used them up and can't get out without; not in a race"""
        a, room = self.app, self.room

        def go():
            def run():
                try:
                    text = "You have %d Power Bombs again" % game.add_power_bombs(a.emu)
                    if room.items:
                        room.items = dict(room.items, out=False)        # (the button goes at once)
                except ValueError as e:
                    text = str(e)
                except Exception:               # (no answer: it closes, or RetroArch's own menu is open)
                    text = "The game didn't answer. Try again"
                a.post(lambda: self.tell("bombs", text))
            if a.game_up and a.room is room and not room.race:
                threading.Thread(target=run, daemon=True).start()
        a.push(Ask(a, "Get 5 Power Bombs?", "Whoops, stuck? Get 5 Power Bombs on the house.", "Get 5", go))

    def draw_things(self, c, have, metroid):
        """one game's items: its own menu, or plain tiles while that isn't drawn yet"""
        a = self.app
        if metroid and a.stuck(self.room):
            c.button("bombs", 12, 366, 268, 44, "Get 5 Power Bombs", self.more_bombs, size=16)
        if a.atlas.menus:
            menus.draw(c, 52, metroid, have, self.use, (self.told_key, self.told))
            return
        a.atlas.start()
        a.sheet("icons")
        ts = game.TRACKER[game.Z3_COUNT:] if metroid else game.TRACKER[:game.Z3_COUNT]
        every = ts + game.BOSSES if metroid else ts
        c.frame(6, 56, W - 12, 200, "Super Metroid" if metroid else "A Link to the Past",
                "%d of %d" % (sum(1 for t in every if have.get(t[0], 0)), len(every)), True)
        self.tiles(c, ts, have, 86)
        for i, (b, name) in enumerate(game.BOSSES if metroid else ()):
            v = have.get(b, 0)
            x, y, k = 14 + i * 153, 200, "i:" + b
            c.plate(x + 1, y, 150, 42, METROID.raised if v else METROID.back_low, METROID.edge if v else None)
            c.image("icons", icons.source(b, v), x + 10, y + 5, 32, 32)
            c.mid(x + 52, y, 42, name, 15, INK if v else FAINT, 1)
            c.hit(k, x, y, 153, 42, lambda b=b, v=v: self.tell(b, menus.name(b, v)))
            c.ring(k, x, y, 153, 42)

    def tiles(self, c, tiles, have, top):
        """items of one game, eleven a row"""
        tw, th = 55.6, 52
        for i, t in enumerate(tiles):
            v = have.get(t[0], 0)
            x, y, k = 14 + i % 11 * tw, top + i // 11 * th, "i:" + t[0]
            if v or c.pressed == k:
                c.rect(x + 1, y, tw - 2, th - 2, c.th.edge if c.pressed == k else c.th.line, 4)
                c.rect(x + 2, y + 1, tw - 4, th - 4, c.th.raised, 3)
            c.image("icons", icons.source(game.tile_icon(t, v), v), round(x + tw / 2) - 16, y + 3, 32, 32)
            if t[3] is None and v:
                for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 0)):         # an outline, then the number
                    c.text(x + tw - 4 + dx, y + 20 + dy, str(v), 14, BLACK if dx else INK, 1, "r")
            off = t[0] in have.get("off", ())
            c.mid(x + tw / 2, y + 36, 13, t[1], 10, INK if v and not off else FAINT, 0, "c", tw + 3)
            c.hit(k, x, y, tw, th, lambda t=t, v=v, off=off: self.use(
                t[0], game.tile_name(t, v) + (": Turned off" if off else "")))
            c.ring(k, x, y, tw, th)

    def draw_items(self, c):
        r, a = self.room, self.app
        it = r.items
        have = it["have"] if it else {}
        x = self.bar(c)
        for i, n in enumerate(("Zelda", "Metroid", "Summary", "Checks", "Keys")[:5 if self.keysanity else 4]):
            c.th = (a.hyrule, METROID)[i] if i < 2 else BOTH       # (the others are about both games)
            w = (58, 72, 80, 66, 48)[i]
            c.chip("view:%d" % i, x, TOP, w, TALL, n, self.view == i, 14)
            c.hit("view:%d" % i, x, TOP, w, TALL, lambda i=i: self.set_view(i))
            c.ring("view:%d" % i, x, TOP, w, TALL)
            x += w + GAP
        c.th = a.theme()
        done = len(it["done"]) if it else 0
        told = bool(self.told) and (self.view == 1 or self.view == 0 and not a.atlas.menus)
        if told or self.view != 2 or not it:
            of = len(game.LOCATIONS)
            if self.view < 2:                       # (one game's page: what is found there)
                here = [i for i in game.LOCATIONS if (i < 256) == (self.view == 1)]
                done, of = sum(1 for i in here if it and i in it["done"]), len(here)
            text = self.told if told else "%d of %d" % (done, of) if it else "Not started"
            room = 568 - x
            size = next((n for n in (17, 16, 15, 14, 13, 12) if ui.width(text, n, 1) <= room), 12)
            lines = [text] if ui.width(text, size, 1) <= room else ui.wrap(text, 12, 1, room)[:2]
            for i, line in enumerate(lines):
                c.mid(568, 6 + i * 17, 38 if len(lines) == 1 else 20, line, size, GOLD if told else DIM, int(told), "r")
        if self.view < 2:
            self.draw_things(c, have, self.view == 1)
        elif self.view == 2:
            self.draw_summary(c, it["done"] if it else ())
        elif self.view == 4:
            a.sheet("icons")
            keyring.draw(c, r, a.hyrule, self.tell, (self.told_key, self.told), lambda: a.now, a.animate)
            c.th = a.theme()
        elif not self.area:
            rows = []
            for th, name, metroid in ((a.hyrule, "A Link to the Past", False), (METROID, "Super Metroid", True)):
                part = [n for n in game.AREA_ORDER if (game.AREAS[n][0] < 256) == metroid]
                ids = [i for n in part for i in game.AREAS[n]]
                rows += [(th, name, ids, True)] + [(th, n, game.AREAS[n], False) for n in part]

            def draw(i, x, y, w):
                c.th, name, ids, head = rows[i]
                n = sum(1 for k in ids if it and k in it["done"])
                if head:
                    c.image("em." + c.th.name, (0, 0, 22, 20), x + 6, y + 16, 22, 20)
                    c.menu(x + 36, y + 18, name, c.th.tint)
                    c.mid(x + w - 14, y + 12, 28, "%d / %d" % (n, len(ids)), 16, INK, 1, "r")
                    c.rect(x, y + 41, w, 2, c.th.edge)
                    return
                c.row("a:%d" % i, x, y, w, 50, name, "%d / %d" % (n, len(ids)), lambda: self.set_area(name),
                      color=DIM if n < len(ids) else c.th.lit, mark=c.th.edge)
                c.rect(x + 16, y + 39, (w - 32) * n / len(ids), 3, c.th.lit)
            self.list(c, "areas", 50, 372, len(rows), 50, draw)
        else:
            ids = game.AREAS[self.area]
            c.th = METROID if ids[0] < 256 else a.hyrule
            c.button("area", 12, 50, 150, 40, "All areas", lambda: self.set_area(None), size=16)
            c.menu(176, 61, self.area, c.th.tint)
            left = sorted(ids, key=lambda k: bool(it and k in it["done"]))

            def draw(i, x, y, w):
                on = it and left[i] in it["done"]
                c.plate(x, y, w, 36, c.th.panel)
                c.rect(x + 12, y + 10, 16, 16, c.th.line, 3)
                c.rect(x + 14, y + 12, 12, 12, c.th.lit if on else c.th.back_low, 2)
                c.mid(x + 42, y, 36, game.LOCATIONS[left[i]][0], 16, FAINT if on else INK, 0, "l", w - 56)
            self.list(c, "area", 96, 326, len(left), 40, draw)
            c.th = a.theme()

    def draw_summary(self, c, done):
        """how much of everything is found: in all, by game, by area"""
        th = c.th
        count = lambda ids: sum(1 for i in ids if i in done)

        def bar(x, y, w, h, n, of):
            c.rect(x, y, w, h, BLACK, 2)
            c.rect(x, y, w * n / of, h, c.th.lit, 2)
        n, of = count(game.LOCATIONS), len(game.LOCATIONS)
        c.th = BOTH
        c.frame(6, 48, W - 12, 78, "Total", "%d left" % (of - n), True)
        c.mid(22, 78, 28, "%d of %d found" % (n, of), 20, INK, 1)
        c.mid(W - 24, 78, 28, "%d%%" % (100 * n // of), 20, GOLD, 1, "r")
        bar(22, 108, W - 44, 8, n, of)
        for c.th, title, x, w, wide, high, metroid in ((self.app.hyrule, "Zelda", 6, 392, 2, 29, False),
                                                       (METROID, "Metroid", 404, W - 410, 1, 38, True)):
            names = [a for a in game.AREA_ORDER if (game.AREAS[a][0] < 256) == metroid]
            ids = [i for a in names for i in game.AREAS[a]]
            n = count(ids)
            c.frame(x, 132, w, 292, title, "%d/%d" % (n, len(ids)), True)
            bar(x + 16, 164, w - 32, 8, n, len(ids))
            rows, each = -(-len(names) // wide), (w - 24) / wide
            for i, a in enumerate(names):
                k, ids = "sum:" + a, game.AREAS[a]
                n, bx, by = count(ids), x + 12 + i // rows * each, 180 + i % rows * high
                down = c.pressed == k
                if down:
                    c.rect(bx, by, each, high - 2, INK, 3)
                full = n == len(ids)
                ink = BLACK if down else c.th.lit if full else INK
                c.mid(bx + 6, by, high - 6, a, 15, ink, int(full), "l", each - 62)
                c.mid(bx + each - 6, by, high - 6, "%d/%d" % (n, len(ids)), 14, ink if down or full else DIM, 0, "r")
                bar(bx + 6, by + high - 7, each - 12, 3, n, len(ids))
                c.hit(k, bx, by, each, high - 2, lambda a=a: (self.set_view(3), self.set_area(a)))
                c.ring(k, bx, by, each, high - 2)
        c.th = th

    def set_view(self, i):
        self.view, self.area, self.told = i, None, ""

    def set_area(self, name):
        self.area = name
        self.app.scroll["area"] = 0

    # -- Activity

    def describe(self, e):
        r = self.room
        item = game.item_name(e["item"])
        text = e["message"].replace("<itemId>", item)
        me = lambda w, you: you if w == r.world else r.name(w)
        if e["type"] == net.ITEM_FOUND:
            loc = game.index_location(e["location"])
            place = game.LOCATIONS[loc][0] if loc is not None else "Sent again" if e["location"] == -1 else ""
            sub = [clock(e["time"]), place]
            if e["id"] < 0:
                return "You found " + item, sub, BLUE
            if e["to"] == r.world:
                return "%s from %s" % (item, me(e["from"], "yourself")), sub, GREEN
            return "%s found %s for %s" % (me(e["from"], "You"), item, me(e["to"], "you")), sub, \
                ORANGE if e["from"] == r.world else LINE
        if e["type"] == net.CHAT:
            return "%s: %s" % (me(e["from"], "You"), text), [clock(e["time"])], ui.CHAT.lit
        if e["type"] == net.FORFEIT_VOTE and not text:
            return "%s voted to release %s's items" % (me(e["from"], "You"), r.name(e["to"])), [clock(e["time"])], LINE
        if e["type"] == net.FORFEIT and not text:
            return "%s released their items" % me(e["from"], "You"), [clock(e["time"])], LINE
        return text or "Session update", [clock(e["time"])], LINE

    def draw_activity(self, c):
        a, r = self.app, self.room
        if self.up:
            self.bar(c)
        else:
            self.header(c, "Activity")
        if r.multiworld:
            c.button("say", 402 if self.up else self.edge - 180, TOP, 168, TALL, "Send a message", self.say, size=16)
        ev = [e for e in r.activity() if e["type"] != net.STATUS]
        if not ev:
            c.para(16, 76, W - 32, "Nothing yet. What you find shows up here." if not r.multiworld else
                   r.error or "Connecting to samus.link" if not r.online else
                   "Nothing yet. What anyone finds shows up here, and what they say.", 17)

        def draw(i, x, y, w):
            e = ev[i]
            text, sub, color = self.describe(e)
            if e["type"] == net.ITEM_FOUND:             # in the colours of the item's game
                c.th = METROID if e["item"] >= 0xB0 else a.hyrule
            elif e["type"] == net.CHAT:
                c.th = ui.CHAT
            mine = e["type"] == net.ITEM_FOUND and e["from"] == r.world and e["to"] != r.world
            c.row("e:%d" % e["id"], x, y, w, 60, text, sub="   ".join(s for s in sub if s), mark=color,
                  wait="" if e["type"] != net.ITEM_FOUND or e["confirmed"] else "On its way",
                  fn=(lambda: self.resend(e)) if mine else (lambda: a.push(Ask(
                      a, "Message", text, "Reply", self.say))) if e["type"] == net.CHAT else None)
        self.list(c, "activity", *((50, 372) if self.up else (58, 364)), len(ev), 60, draw)

    def say(self):
        a, r = self.app, self.room

        def done(text):
            a.pop()
            a.work(lambda: r.chat(text), lambda _: a.toast("Sent", GREEN, 1.5))
        a.push(Keyboard(a, "Message to everyone", "", done, most=120))

    def resend(self, e):
        a, r = self.app, self.room
        a.push(Ask(a, "Send it again?", "%s gets %s a second time. Use it only if it never arrived; everyone is told."
                   % (r.name(e["to"]), game.item_name(e["item"])), "Send again",
                   lambda: a.work(lambda: r.resend(e), lambda _: a.toast("Sent again", GREEN))))

    # -- Spoiler

    def hide_spoiler(self):
        self.spoiler_open = False

    def get_spoiler(self, then=None):
        """opens the spoiler log; then: what to do with it instead"""
        then = then or (lambda: setattr(self, "spoiler_open", True))
        if self.spoiler is not None:
            then()
            return
        self.spoiler_busy, self.spoiler_error = True, ""

        def done(d):
            self.spoiler_busy = False
            (locs, spheres), self.state = d
            order = {a: i for i, a in enumerate(game.AREA_ORDER)}
            self.spoiler = sorted(locs, key=lambda l: (l["worldId"], order.get(l["locationArea"], 99), l["locationId"]))
            self.spheres, self.steps = [], spheres
            for i, s in enumerate(spheres):
                self.spheres.append(("Step %d" % (i + 1), None))
                self.spheres += list(s.items())
            then()

        def fail(t):
            self.spoiler_busy = False
            self.spoiler_error = "This is a race seed: samus.link keeps its spoiler locked." \
                if self.room.race else t

        def fetch():
            s = sync.load_spoiler(self.room.guid)
            state = {w["worldId"]: json.loads(w["worldState"]) for w in net.seed(self.room.guid)["worlds"]
                     if w.get("worldState")}
            return s, state
        self.app.work(fetch, done, fail)

    def get_hint(self):
        """the next one, about somebody who can get something that helps"""
        a, r = self.app, self.room
        if self.spoiler_busy:
            return
        counted = r.counted
        if not counted or not r.rules:
            self.hint = "Let the game run a moment first: a hint goes by what you have."
            return

        def work():
            if r.online and len(r.worlds) > 2:      # (what the others found for each other; else r.events has it all)
                try:
                    r.poll_others()
                except (net.NetError, OSError):
                    pass                            # (by what is known, then)
            events = {e["id"]: e for got in [*r.others.values(), r.events] for e in list(got.values())}
            items, received = counted
            can = r.reach[0] if r.reach else ()
            if self.need is None:
                self.need = hints.needed(self.spoiler, self.steps, self.state, r.worlds)
            return hints.find(self.spoiler, self.steps, self.state, r.worlds, events.values(), r.world or 0,
                              logic.inventory(r.rules, items, received), can, items["done"], self.need)

        def done(got):
            self.spoiler_busy = False
            new = [h for h in got if h not in self.hinted]
            if got and not new:                     # (round again)
                self.hinted, new = [], got
            self.hint = new[0] if got else "Nothing the playthrough still needs is in reach just now."
            self.hinted += new[:1]
            self.hint_of = len([h for h in got if h in self.hinted]), len(got)

        def fail(t):
            self.spoiler_busy, self.spoiler_error = False, t

        def think():
            self.spoiler_busy = True
            a.work(work, done, fail)
        self.get_spoiler(think)

    def hint_words(self, h):
        r = self.room
        me = lambda w: "you" if w == (r.world or 0) else r.name(w)
        l = next(l for l in self.spoiler if (l["worldId"], l["locationId"]) == (h.world, h.place))
        name, area = l["locationName"], l["locationArea"]
        if h.place < 256:                           # (those of Super Metroid are called after an item)
            name = "the %s spot" % name
        place = name if area.lower() in name.lower() else "%s in %s" % (name, area)
        return "Hmm, %s should probably check out %s next%s" % (
            me(h.world), place, "..." if h.owner == h.world and h.sure else
            ", if they haven't yet..." if h.owner == h.world else
            ". Something there would help %s along." % me(h.owner))

    def show_place(self, world, place):
        """a treasure of anyone's on the zoomed map"""
        r = self.room
        l = next((l for l in self.spoiler or () if (l["worldId"], l["locationId"]) == (world, place)), None)
        if not l or not self.map.locate(place, world):
            return
        self.go(0)
        many = len(r.worlds) > 1
        self.app.note("%s%s:\n%s%s" % (l["locationName"], ", %s's world" % self.owner(world) if many else "",
                                       l["itemName"], " for " + self.owner(l["itemWorldId"]) if many else ""), 8)

    def show_hint(self):
        """where the hint sends one, without a word on what is there"""
        h = self.hint
        if self.map.locate(h.place, h.world):
            self.go(0)
            self.app.note(game.LOCATIONS[h.place][0] + (
                "" if h.world == (self.room.world or 0) else "\nin %s's world" % self.owner(h.world)), 8)

    def owner(self, w):
        return self.room.name(w)

    def draw_spoiler(self, c):
        a, r = self.app, self.room
        if not self.spoiler_open:
            self.bar(c)
            h = self.hint
            c.frame(12, 50, W - 24, 222, edge=c.th.lit)
            c.rect(28, 66, W - 56, 130, c.th.line, 5)                       # what a hint is written on
            c.rect(29, 67, W - 58, 128, c.th.raised, 4)
            text = "Tells you who should look where next, and only for what you can't go on without." \
                if not h else h if isinstance(h, str) else self.hint_words(h)
            size = next((n for n in (18, 17, 16) if len(ui.wrap(text, n, 0, W - 80)) <= 3), 15)
            c.para(40, 76, W - 80, text, size, INK)
            if h and not isinstance(h, str):
                c.mid(40, 168, 24, "Step %d, hint %d of %d" % ((h.step + 1,) + self.hint_of), 15, DIM)
                c.button("hinted", 28, 204, 280, 52, "Show on the map", self.show_hint)
            c.button("hint", 332, 204, 280, 52, "Get a hint", self.get_hint, kind="second", off=self.spoiler_busy)
            c.frame(12, 278, W - 24, 144)
            c.para(36, 294, W - 72, self.spoiler_error or "Shows where every item in this seed is, and the order it can "
                   "be finished in. Hide puts it away again.", 17, RED if self.spoiler_error else DIM)
            c.button("show", 332, 354, 280, 52, "Asking samus.link" if self.spoiler_busy else "Show the spoiler",
                     self.get_spoiler, kind="main", off=self.spoiler_busy)
            return
        x = self.bar(c)
        c.segments("sv", x, TOP, 484 - x, TALL, ("Locations", "Playthrough", "Dungeons"), self.spoiler_view, self.set_sv)
        c.button("hide", 490, TOP, 80, TALL, "Hide", self.hide_spoiler, size=16)
        if self.spoiler_view == 0:
            players = [("All players", -1)] + [(w["name"], w["world"]) for w in r.worlds]
            areas = [("All areas", "")] + [(n, n) for n in game.AREA_ORDER]
            c.button("who", 12, 50, 201, 42, players[self.who + 1][0] if self.who + 1 < len(players) else "All players",
                     lambda: a.push(Choose(a, "Whose world", players, self.who, lambda v: self.refine(who=v))), size=16)
            c.button("where", 219, 50, 202, 42, self.where or "All areas",
                     lambda: a.push(Choose(a, "Area", areas, self.where, lambda v: self.refine(where=v))), size=16)
            c.button("find", 427, 50, 201, 42, 'Find: "%s"' % self.find if self.find else "Find an item", lambda: a.push(
                Keyboard(a, "Find an item or a place", self.find, lambda t: (a.pop(), self.refine(find=t))[1],
                         most=24, empty=True)), size=16)
            f = self.find.lower()
            rows = [l for l in self.spoiler if self.who in (-1, l["worldId"]) and self.where in ("", l["locationArea"])
                    and (f in l["itemName"].lower() or f in l["locationName"].lower())]
            many = len(r.worlds) > 1

            def draw(i, x, y, w):
                l = rows[i]
                c.th = METROID if l["locationId"] < 256 else a.hyrule
                c.row("s:%d" % i, x, y, w, 54, l["itemName"] + (" for " + self.owner(l["itemWorldId"]) if many else ""),
                      sub=l["locationName"] + (", in %s's world" % self.owner(l["worldId"]) if many else ""),
                      mark=c.th.edge, fn=lambda: self.show_place(l["worldId"], l["locationId"]))
            self.list(c, "spoiler", 98, 324, len(rows), 54, draw)
            if not rows:
                c.text(W / 2, 200, "Nothing matches", 18, DIM, 0, "c")
        elif self.spoiler_view == 1:
            rows = self.spheres
            at = {l["locationName"] + (" (%s)" % self.owner(l["worldId"]) if r.multiworld else ""):
                  (l["worldId"], l["locationId"]) for l in self.spoiler}

            def draw(i, x, y, w):
                place, item = rows[i]
                if item is None:
                    c.menu(x + 6, y + 18, place, "g", "l", w)
                else:
                    c.row("p:%d" % i, x, y, w, 54, item, sub=place,
                          fn=(lambda: self.show_place(*at[place])) if place in at else None)
            self.list(c, "sphere", 50, 372, len(rows), 54, draw)
        else:
            names = ("Eastern Palace", "Desert Palace", "Tower of Hera", "Dark Palace", "Swamp Palace", "Skull Woods",
                     "Thieves' Town", "Ice Palace", "Misery Mire", "Turtle Rock", "Kraid", "Phantoon", "Draygon",
                     "Ridley")
            words = {"CrystalBlue": "Blue crystal", "CrystalRed": "Red crystal", "PendantGreen": "Green pendant",
                     "PendantNonGreen": "Pendant", "BossTokenKraid": "Kraid's token", "BossTokenPhantoon":
                     "Phantoon's token", "BossTokenDraygon": "Draygon's token", "BossTokenRidley": "Ridley's token"}
            rows = []
            for w, s in sorted((self.state or {}).items()):
                if len(r.worlds) > 1:
                    rows.append((self.owner(w), None))
                rows += [(n, words.get(v, v)) for n, v in zip(names, s.get("rewards", []))]
                rows += [("%s opens with" % n, v) for n, v in zip(("Misery Mire", "Turtle Rock"),
                                                                  s.get("medallions", []))]
                rows += [("Ganon's Tower opens with", "%s crystals" % s.get("towerCrystals")),
                         ("Ganon can be hurt with", "%s crystals" % s.get("ganonCrystals")),
                         ("Tourian opens with", "%s bosses" % s.get("tourianBossTokens"))]

            def draw(i, x, y, w):
                if rows[i][1] is None:
                    c.menu(x + 6, y + 14, rows[i][0], "g", "l", w)
                else:
                    c.row("d:%d" % i, x, y, w, 44, rows[i][0], rows[i][1], color=INK)
            self.list(c, "dungeon", 50, 372, len(rows), 44, draw)

    def set_sv(self, i):
        self.spoiler_view = i

    def refine(self, who=None, where=None, find=None):
        self.who = self.who if who is None else who
        self.where = self.where if where is None else where
        self.find = self.find if find is None else find
        self.app.scroll["spoiler"] = 0

    # -- Players

    def draw_players(self, c):
        a, r = self.app, self.room
        says = "Connected" if r.online else "Offline" if r.multiworld else "", GREEN if r.online else ORANGE
        if self.up:
            self.bar(c, None, *says)
        else:
            self.header(c, "Players", *says)
        ev = [e for e in r.events.values() if e["type"] == net.ITEM_FOUND]

        def draw(i, x, y, w):
            p = r.worlds[i]
            me = p["world"] == r.world
            word, color = STATES.get(p["state"], ("", DIM))
            if not r.multiworld:
                word = ""
            if me:
                sub = "You: %d received, %d sent" % (sum(e["to"] == r.world for e in ev),
                                                     sum(e["from"] == r.world for e in ev))
            else:
                sub = "%d for you, %d from you" % (
                    sum(e["from"] == p["world"] and e["to"] == r.world for e in ev),
                    sum(e["to"] == p["world"] and e["from"] == r.world for e in ev))
            c.row("p:%d" % i, x, y, w, 64, p["name"], word, (lambda: self.player(p)) if r.multiworld else None,
                  sub=sub, color=color, mark=color)
        self.list(c, "players", *((50, 308) if self.up else (58, 300)), len(r.worlds), 64, draw)
        c.button("share", 12, 364, W - 24, 54, "Show the code for the others", self.share, off=not r.multiworld)

    def player(self, p):
        a, r = self.app, self.room
        if p["world"] == r.world:
            a.push(Ask(a, "Give up your seat?", "This device leaves the game and someone else can join as %s. Your "
                       "save stays on this card." % p["name"], "Leave", self.leave, True))
        else:
            a.push(Ask(a, "Release %s's items?" % p["name"], "A vote to send out everything still in their world, for "
                       "someone who has stopped playing. With more than two players it takes two votes.",
                       "Vote", lambda: a.work(lambda: r.vote(p["world"]), lambda _: a.toast("Your vote is in", GREEN)),
                       True))

    def leave(self):
        a, r = self.app, self.room
        if a.emu.running:
            return a.alert("Close the game first")

        def done(_):
            if a.screen is self:
                a.pop()
            a.toast("You left the game")
        a.work(r.leave, done)

    # -- the top screen while no game runs

    def top(self, c):
        r = self.room
        if not r.seed:
            return self.app.stack[0].top(c)
        c.image("bg.both", (0, 0, W // 2, H // 2), 0, 0, W, H)
        c.frame(16, 12, W - 32, 84)
        c.text(36, 24, r.seed["hash"], 26, INK, 1, "l", W - 72)
        c.text(36, 62, "Seed %s, version %s" % (r.seed["number"], r.seed["version"]), 17, DIM)
        wide = W - 32
        if r.multiworld:
            wide = 310
            if self.code is None:
                self.code = qr.encode(net.share_link(r.guid))
            c.th = ZELDA
            c.frame(338, 104, 286, 308)
            draw_code(c, self.code, 357, 116, 248)
            c.text(481, 370, "Scan to join on samus.link,", 15, DIM, 0, "c")
            c.text(481, 389, "or type the code in SMZ3-DS", 15, DIM, 0, "c")
            c.th = BOTH
            c.frame(16, 420, W - 32, 48)
            c.mid(W / 2, 420, 48, net.slug(r.guid), 22, GOLD, 1, "c")
        c.th = METROID
        c.frame(16, 104, wide, 308 if r.multiworld else 364, "Players")
        step = min(40, 268 / max(1, len(r.worlds)))
        for i, p in enumerate(r.worlds):
            y = 140 + i * step
            word, color = STATES.get(p["state"], ("", DIM))
            c.rect(34, y + 5, 10, 10, color, 3)
            c.text(54, y, p["name"], 18 if step > 30 else 13, INK, 1 if p["world"] == r.world else 0, "l", wide - 140)
            if r.multiworld:
                c.text(wide, y + 1, word, 16 if step > 30 else 13, color, 0, "r")
        c.th = BOTH


def draw_code(c, rows, x, y, size):
    c.rect(x, y, size, size, "#FFFFFF")
    n = len(rows) + 8
    s = size // n
    x += (size - s * len(rows)) // 2
    y += (size - s * len(rows)) // 2
    for r, row in enumerate(rows):
        i = 0
        while i < len(row):
            j = i
            while j < len(row) and row[j]:
                j += 1
            if j > i:
                c.rect(x + i * s, y + r * s, (j - i) * s, s, "#000000")
            i = j + 1


class Share(Screen):
    title = "Share the code"

    def __init__(self, app, room):
        super().__init__(app)
        self.room = room
        self.code = qr.encode(net.share_link(room.guid))

    def draw(self, c):
        self.header(c)
        draw_code(c, self.code, 16, 66, 260)
        c.para(296, 70, W - 312, "Friends with SMZ3-DS type this code in under Join a game. A phone can scan it, to join in a "
               "browser.", 18)
        c.text(296, 226, "samus.link/multiworld/", 17, DIM)
        c.frame(12, 346, W - 24, 70)
        c.mid(W / 2, 346, 70, net.slug(self.room.guid), 26, GOLD, 1, "c")
        c.text(W / 2, 430, "Capitals matter.", 16, DIM, 0, "c")


# ---- settings --------------------------------------------------------------

class Rows(Screen):
    def draw(self, c):
        self.header(c)
        rows = self.rows()

        def draw(i, x, y, w):
            title, value, fn, sub, th = (rows[i] + ("",) * (4 - len(rows[i])) + (None,))[:5]
            c.th = th or c.th
            c.row("r:%d" % i, x, y, w, 58, title, value, fn, sub, INK)
        self.list(c, type(self).__name__, 58, H - 66, len(rows), 58, draw)

    def switch(self, key):
        self.app.set(key, not self.app.settings[key])

    def choose(self, title, key, names, sheet=None):
        a = self.app
        a.push(Choose(a, title, names, a.settings[key], lambda v: a.set(key, v), sheet))


class Settings(Rows):
    title = "Settings"

    def rows(self):
        a = self.app
        miss = a.lacking()
        return [
            ("Your name", a.settings["name"] or "Not set", lambda: a.push(
                Keyboard(a, "Your name", a.settings["name"], self.name)), "Filled in when you make a game"),
            ("Look and sound", "", lambda: a.push(Look(a)), "Sprites, hearts, beeps, quick swap"),
            ("Menu music", ("Off", "Quiet", "Medium", "Loud")[a.settings["menu_music"]], lambda: a.set(
                "menu_music", (a.settings["menu_music"] - 1) % 4), "Plays on the screens before a game starts"),
            ("Emulator", "", lambda: a.push(Emu(a)), "Shader, fast forward, rewind"),
            ("Hotkeys", "", lambda: a.push(Keys(a)), "Button combinations for states, rewind and speed"),
            ("Source games", "Looking" if a.finding else "%d of 2" % (2 - len(a.missing())), lambda: a.find_roms(True),
             "Not found: " + " and ".join(miss) if miss else "Tap to look again"),
            ("Top screen messages", "On" if a.settings["top_messages"] else "Off", lambda: self.switch("top_messages"),
             "RetroArch's own, chat and FPS over the game. From the next start"),
            ("Item fanfare", "On" if a.settings["fanfare"] else "Off", lambda: self.switch("fanfare"),
             "A banner on this screen when an item comes or goes"),
            ("World effect", "On" if a.settings["voyage"] else "Off", lambda: self.switch("voyage"),
             "This screen shows the way to another world, the bird, the glass"),
            ("Trap warnings", "On" if a.settings["traps"] else "Off", lambda: self.switch("traps"),
             "Red or yellow: you could get stuck"),
            ("Boss warnings", "On" if a.settings["bosses"] else "Off", self.bosses,
             "This screen pulses red until you can act again")]

    def bosses(self):
        """turned on, it shows itself for two of its pulses"""
        self.switch("bosses")
        self.app.sample = time.monotonic() + 2 * PULSE if self.app.settings["bosses"] else 0

    def name(self, t):
        self.app.set("name", t)
        self.app.pop()


class Look(Rows):
    title = "Look and sound"
    COLORS = [("Red", "red"), ("Yellow", "yellow"), ("Blue", "blue"), ("Green", "green")]
    BEEPS = [("Off", "off"), ("Quarter speed", "quarter"), ("Half speed", "half"), ("Normal", "normal"),
             ("Double speed", "double")]
    _lists = None

    def __init__(self, app):
        super().__init__(app)
        if Look._lists is None:
            with open(os.path.join(ui.HERE, "data", "sprites.json"), encoding="utf-8") as f:
                d = json.load(f)
            Look._lists = {"link": [("Link", "")] + [tuple(x) for x in d["link"]],
                           "samus": [("Samus", "")] + [tuple(x) for x in d["samus"]]}

    def music(self):
        z, m = [music.label(k) for k in self.app.chosen_music()]
        return "The game's own" if not z and not m else z if z == m else "%s for %s" % (
            (z, "Zelda") if z else (m, "Metroid")) if not z or not m else "Two packs"

    def rows(self):
        s, l = self.app.settings, self._lists
        name = lambda names, v: next((n for n, x in names if x == v), "?")
        onoff = lambda k: "On" if s[k] else "Off"
        a = self.app
        return [
            ("Music", self.music(),
             lambda: a.push(Music(a)), "Packs for both games, from your card"),
            ("Link's sprite", name(l["link"], s["link"]), lambda: self.sprite("Link's sprite", "link"),
             "%d to choose from" % len(l["link"]), ZELDA),
            ("Samus's sprite", name(l["samus"], s["samus"]),
             lambda: self.sprite("Samus's sprite", "samus"), "%d to choose from" % len(l["samus"]), METROID),
            ("Heart colour", name(self.COLORS, s["heart_color"]),
             lambda: self.choose("Heart colour", "heart_color", self.COLORS), "Link's", ZELDA),
            ("Low-heart beep", name(self.BEEPS, s["heart_beep"]),
             lambda: self.choose("Low-heart beep", "heart_beep", self.BEEPS), "Link's alarm", ZELDA),
            ("Low-energy beep", onoff("energy_beep"), lambda: self.switch("energy_beep"), "Samus's alarm", METROID),
            ("Quick swap", onoff("quick_swap"), lambda: self.switch("quick_swap"),
             "L and R change items in A Link to the Past", ZELDA),
            ("Show missing Space Jump", onoff("spinjumps"), lambda: self.switch("spinjumps"),
             "Screw Attack spins differently until you find Space Jump", METROID)]

    def sprite(self, title, key):
        a, names = self.app, self._lists[key]

        def sure(v):
            if v == a.settings[key]:
                return
            if a.emu.running and a.built_look and a.built_look[key] == v:     # (the one the game shows, after all)
                return a.set(key, v)
            name = next(n for n, x in names if x == v)
            a.push(Ask(a, "Change the sprite?", "%s will show up after you %s. The colors may look wrong until you enter "
                       "another area." % (
                           name, "close the game and start it again" if a.emu.running else "start the game"),
                       "Change", lambda: a.set(key, v)))
        a.push(Choose(a, title, names, a.settings[key], sure, key))

    def draw(self, c):
        super().draw(c)
        a = self.app
        if a.music_waits():
            when_music_shows(c, a)
        elif a.emu.running and a.built_look not in (None, a.look()):
            c.rect(0, H - 34, W, 34, c.th.raised)
            c.mid(W / 2, H - 34, 34, "Changes show the next time you start the game", 15, GOLD, 0, "c")


def when_music_shows(c, a):
    if a.music_waits():
        c.rect(0, H - 34, W, 34, c.th.raised)
        c.mid(W / 2, H - 34, 34, "Reset the game in Settings to hear the new music", 15, GOLD, 0, "c")


class Music(Rows):
    """The packs on the card, what is in each, and the zips to unpack"""
    title = "Music"

    def __init__(self, app):
        super().__init__(app)
        self.packs = None
        self.zips = []
        self.scan()

    def scan(self, fresh=None):
        """fresh: the folder of a pack just installed. It plays where the game's own music would"""
        a, self.packs = self.app, None

        def look():
            if not a.unpacking:
                music.tidy(a.music_folder())
            return music.packs(a.music_folder(), a.settings["music_ways"])

        def done(got):
            self.packs, self.zips = got
            new = [p for p in self.packs if fresh and p.key.split("/")[0] == fresh]
            if new:
                keys, best = a.chosen_music(), max(new, key=lambda p: len(p.tracks))
                a.use_music(*[k or (best.key if n else "") for k, n in zip(keys, (best.zelda, best.metroid))])
            a.dirty = True

        def fail(text):
            self.packs = []
            a.alert(text)
        a.work(look, done, fail)

    def rows(self):
        a = self.app
        keys = a.chosen_music()
        used = lambda k: "Chosen" if keys == (k, k) else "For Zelda" if keys[0] == k else "For Metroid" if keys[1] == k else ""
        out = [("The game's own music", used(""), lambda: a.use_music("", ""), "Super Nintendo sound")]
        for name, size, there in self.zips if self.packs is not None else ():
            now = a.unpacking and a.unpacking[0] == name
            out.append((name, "%d%%" % (a.unpacking[1] * 100) if now else "Delete zip" if there else "Install",
                        self.halt if now else (lambda n=name: self.drop(n)) if there else (lambda n=name: self.install(n)),
                        "Unpacking: tap to stop" if now else music.megabytes(size) + (", unpacked already" if there else ", zipped")))
        for p in self.packs or ():
            out.append((p.name, used(p.key), lambda p=p: a.push(OnePack(a, p, self)), p.says()))
        for k in dict.fromkeys(keys):
            if k and self.packs is not None and k not in [p.key for p in self.packs]:
                out.append((music.label(k), used(k), self.scan, "Not on the card now"))
        return out

    def install(self, name):
        a = self.app
        if a.unpacking:
            return a.toast("One at a time: %s is being unpacked" % a.unpacking[0])
        a.unpacking = job = [name, 0, False]
        folder, shown = a.music_folder(), [0]

        def told(part):
            job[1] = part
            if time.monotonic() > shown[0] + .3:
                shown[0] = time.monotonic()
                a.changed()

        def done(whole):
            a.unpacking, here = None, a.stack[-1] is self
            self.scan(music.clean(name[:-4]) if whole else None)
            if not whole:
                a.toast("Stopped: nothing was installed")
            elif here:
                self.drop(name, "%s is installed" % music.clean(name[:-4]))
            else:
                a.toast("%s is installed" % music.clean(name[:-4]))

        def fail(text):
            a.unpacking = None
            self.scan()
            a.alert(text)
        a.work(lambda: music.unpack(folder, name, told, lambda: job[2]), done, fail)
        a.dirty = True

    def halt(self):
        if self.app.unpacking:
            self.app.unpacking[2] = True

    def drop(self, name, title="Delete the zip?"):
        a = self.app

        def go():
            a.work(lambda: os.unlink(os.path.join(a.music_folder(), name)), lambda _: self.scan())
        a.push(Ask(a, title, "The zip isn't needed any more. Delete %s from the card? The unpacked pack stays." % name,
                   "Delete zip", go, True, "Keep it"))

    def draw(self, c):
        super().draw(c)
        n = len(self.rows())
        if self.packs is None:
            c.text(W / 2, 80 + n * 58, "Looking at your packs", 17, DIM, 0, "c")
        elif n < 5:
            c.para(24, 72 + n * 58, W - 48, "Copy an MSU-1 pack's zip into smz3/music on the card, then choose Install here. Where a "
                   "pack has no track, the game's own music plays.", 17, DIM)
        when_music_shows(c, self.app)


class OnePack(Rows):
    """One pack: which game it is for, how it is numbered, and taking it off the card"""
    def __init__(self, app, pack, parent):
        super().__init__(app)
        self.pack, self.parent, self.title = pack, parent, pack.name
        self.size = None

        def done(n):
            self.size = n
            app.dirty = True
        app.work(lambda: music.size(app.music_folder(), pack), done)

    def rows(self):
        p, keys = self.pack, self.app.chosen_music()
        out = []
        many = lambda n: "%d track%s" % (n, "" if n == 1 else "s") if n else "No tracks in this pack"
        if p.zelda and p.metroid:
            out.append(("Use it for both games", "Chosen" if keys == (p.key, p.key) else "",
                        lambda: self.app.use_music(p.key, p.key), "Zelda and Metroid"))
        for i, (game, n) in enumerate((("Zelda", p.zelda), ("Metroid", p.metroid))):
            out.append(("%s's music" % game, "On" if keys[i] == p.key else "Off", lambda i=i, n=n: self.use(i, n), many(n)))
        out.append(("Track numbers", "Metroid from 1" if p.other else "Zelda from 1", self.turn,
                    "Change this if you hear one game's music in the other"))
        out.append(("Delete this pack", music.megabytes(self.size) if self.size else "", self.ask, "Takes it off the card"))
        return out

    def use(self, i, n):
        keys = list(self.app.chosen_music())
        if keys[i] != self.pack.key and not n:
            return self.app.alert("This pack has no tracks for %s." % ("Zelda", "Metroid")[i])
        keys[i] = "" if keys[i] == self.pack.key else self.pack.key
        self.app.use_music(*keys)

    def turn(self):
        p = self.pack
        p.other = not p.other
        ways = dict(self.app.settings["music_ways"])
        ways[p.key] = p.other
        if p.other == music.turned(p.files, p.key):     # (as it would be taken anyway)
            del ways[p.key]
        self.app.set("music_ways", ways)
        if p.key in self.app.chosen_music():
            self.app.tell_music()

    def ask(self):
        a, p = self.app, self.pack
        if a.emu.running and p.key in (a.built_music or ()):
            return a.alert("The game is playing this pack. Close the game first.")

        def go():
            def done(_):
                keys = ["" if k == p.key else k for k in a.chosen_music()]
                a.settings["music_ways"].pop(p.key, None)
                if a.stack[-1] is self:
                    a.pop()
                a.use_music(*keys)
                self.parent.scan()
                a.toast("%s is deleted" % p.name)
            a.work(lambda: music.delete(a.music_folder(), p), done)
        a.push(Ask(a, "Delete this pack?", "%s goes off the card for good. Your saves stay." % p.name, "Delete pack", go, True))

    def draw(self, c):
        super().draw(c)
        when_music_shows(c, self.app)


class Emu(Rows):
    title = "Emulator"
    SPEEDS = [("As fast as it goes", 0), ("2 times", 2), ("3 times", 3), ("4 times", 4), ("6 times", 6)]

    def rows(self):
        a, s = self.app, self.app.settings
        onoff = lambda k: "On" if s[k] else "Off"
        return [
            ("Shader", a.shader_name(), lambda: a.push(Choose(
                a, "Shader", emu_mod.shaders(), s["shader"] if a.shader_on else "", a.pick_shader))),
            ("Fast forward", "While held" if s["ff_hold"] else "On and off", lambda: self.switch("ff_hold"),
             "How its button works"),
            ("Fast forward speed", next(n for n, v in self.SPEEDS if v == s["ff_speed"]),
             lambda: self.choose("Fast forward speed", "ff_speed", self.SPEEDS), "From the next start"),
            ("Rewind", onoff("rewind"), lambda: self.switch("rewind"), "From the next start. Uses some battery"),
            ("Resume where you left off", onoff("resume"), lambda: self.switch("resume"), "From the next start"),
            ("Pixel-perfect picture", onoff("integer"), self.pixels,
             "Sharper but smaller, with a border. From the next start")]

    def pixels(self):
        a = self.app
        self.switch("integer")
        if a.emu.running:
            text = "The game has to be restarted for this to take effect: close it, then press Play. " + (
                "It goes on where you left off." if a.resumes else "Save first.")
        else:
            text = "This takes effect the next time a game starts."
        a.push(Ask(a, "Pixel-perfect picture " + ("on" if a.settings["integer"] else "off"), text, "OK", lambda: None, no=""))


class Keys(Screen):
    title = "Hotkeys"
    beside = 204

    def __init__(self, app):
        super().__init__(app)
        self.waiting = None

    def draw(self, c):
        a = self.app
        if self.waiting:
            cap = a.capture
            self.battery(c)
            c.rect(28, 110, W - 56, 260, PANEL, 10)
            c.text(W / 2, 134, hotkeys.NAMES[self.waiting], 22, INK, 1, "c")
            c.text(W / 2, 172, "Hold the buttons, then let go", 18, DIM, 0, "c")
            held = hotkeys.chord_name(cap.held) if cap and cap.held else "..."
            c.text(W / 2, 216, held, 28, GOLD, 1, "c", W - 80)
            c.button("cancel", 52, 294, 256, 56, "Cancel", self.stop)
            c.button("clear", 332, 294, 256, 56, "Take it off", lambda: self.bind([]))
            return
        self.header(c)
        c.button("defaults", self.edge - 212, TOP, 200, TALL, "Defaults", lambda: a.push(
            Ask(a, "Put all hotkeys back?", "", "Put back", self.defaults)), size=16)

        def draw(i, x, y, w):
            k, name, _ = hotkeys.ACTIONS[i]
            c.row("h:%s" % k, x, y, w, 50, name, hotkeys.chord_name(a.store.hotkeys[k]), lambda: self.listen(k),
                  color=INK if a.store.hotkeys[k] else FAINT)
        self.list(c, "keys", 58, H - 100, len(hotkeys.ACTIONS), 50, draw)
        c.text(16, H - 32, "While you hold F, buttons only work as hotkeys.", 15, DIM)

    def listen(self, action):
        self.waiting = action
        self.app.capture = hotkeys.Capture()

    def stop(self):
        self.waiting = self.app.capture = None

    def idle(self):
        cap = self.app.capture
        if self.waiting and cap and cap.chord:
            self.bind(cap.chord)

    def closed(self):
        self.stop()

    def bind(self, chord):
        a = self.app
        for k, c in a.store.hotkeys.items():        # a chord does one thing
            if chord and k != self.waiting and sorted(c) == sorted(chord):
                a.store.hotkeys[k] = []
                a.toast("%s had that one: it has none now" % hotkeys.NAMES[k])
        a.store.hotkeys[self.waiting] = chord
        a.store.save()
        self.stop()
        a.dirty = True

    def defaults(self):
        self.app.store.hotkeys.update({k: list(v) for k, v in hotkeys.DEFAULTS.items()})
        self.app.store.save()
