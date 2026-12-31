"""The RG DS and RG DS Plus: both panels through DRM, drawing with SDL2 in memory, buttons and
touch from evdev. The companion holds the display; the top panel is lent to RetroArch while a game
runs, the way Banana OS's own menu does it (banana-ui's kms.cpp, banana-leaseshim.c)."""
import array
import collections
import ctypes as C
import fcntl
import gc
import glob
import math
import mmap
import os
import select
import struct
import sys
import time

from . import ui

u16, u32, u64 = C.c_uint16, C.c_uint32, C.c_uint64
P = C.POINTER


class ModeInfo(C.Structure):
    _fields_ = [("clock", u32), ("hdisplay", u16), ("h", u16 * 4), ("vdisplay", u16), ("v", u16 * 4),
                ("vrefresh", u32), ("flags", u32), ("type", u32), ("name", C.c_char * 32)]


class Res(C.Structure):
    _fields_ = [("count_fbs", C.c_int), ("fbs", P(u32)), ("count_crtcs", C.c_int), ("crtcs", P(u32)),
                ("count_connectors", C.c_int), ("connectors", P(u32)), ("count_encoders", C.c_int),
                ("encoders", P(u32)), ("size", u32 * 4)]


class Connector(C.Structure):
    _fields_ = [("id", u32), ("encoder_id", u32), ("type", u32), ("type_id", u32), ("connection", C.c_int),
                ("mm", u32 * 2), ("subpixel", C.c_int), ("count_modes", C.c_int), ("modes", P(ModeInfo)),
                ("count_props", C.c_int), ("props", P(u32)), ("prop_values", P(u64)), ("count_encoders", C.c_int),
                ("encoders", P(u32))]


class Encoder(C.Structure):
    _fields_ = [("id", u32), ("type", u32), ("crtc_id", u32), ("possible_crtcs", u32), ("clones", u32)]


class PlaneRes(C.Structure):
    _fields_ = [("count", u32), ("planes", P(u32))]


class Plane(C.Structure):
    _fields_ = [("count_formats", u32), ("formats", P(u32)), ("id", u32), ("crtc_id", u32), ("fb_id", u32),
                ("crtc_xy", u32 * 2), ("xy", u32 * 2), ("possible_crtcs", u32), ("gamma", u32)]


class Props(C.Structure):
    _fields_ = [("count", u32), ("ids", P(u32)), ("values", P(u64))]


class Prop(C.Structure):
    _fields_ = [("id", u32), ("flags", u32), ("name", C.c_char * 32)]


assert C.sizeof(ModeInfo) == 68

DSI, CONNECTED, PREFERRED, USERDEF, PLANE_OBJECT = 16, 1, 1 << 3, 1 << 5, 0xEEEEEEEE
XR24 = 0x34325258


def _iowr(n, size):
    return 3 << 30 | size << 16 | 0x64 << 8 | n


class DisplayError(Exception):
    pass


class Panel:
    pass


class Display:
    """panels[0] the top one, panels[1] the bottom one"""

    def __init__(self):
        d = self.drm = C.CDLL(os.environ.get("SMZ3_LIBDRM", "libdrm.so.2"), use_errno=True)
        for name, res, args in (
                ("drmModeGetResources", P(Res), [C.c_int]), ("drmModeFreeResources", None, [P(Res)]),
                ("drmModeGetConnector", P(Connector), [C.c_int, u32]), ("drmModeFreeConnector", None, [P(Connector)]),
                ("drmModeGetEncoder", P(Encoder), [C.c_int, u32]), ("drmModeFreeEncoder", None, [P(Encoder)]),
                ("drmModeGetPlaneResources", P(PlaneRes), [C.c_int]),
                ("drmModeFreePlaneResources", None, [P(PlaneRes)]),
                ("drmModeGetPlane", P(Plane), [C.c_int, u32]), ("drmModeFreePlane", None, [P(Plane)]),
                ("drmModeObjectGetProperties", P(Props), [C.c_int, u32, u32]),
                ("drmModeFreeObjectProperties", None, [P(Props)]),
                ("drmModeGetProperty", P(Prop), [C.c_int, u32]), ("drmModeFreeProperty", None, [P(Prop)]),
                ("drmSetClientCap", C.c_int, [C.c_int, u64, u64]), ("drmSetMaster", C.c_int, [C.c_int]),
                ("drmDropMaster", C.c_int, [C.c_int]), ("drmIoctl", C.c_int, [C.c_int, C.c_ulong, C.c_void_p]),
                ("drmModeAddFB2", C.c_int, [C.c_int, u32, u32, u32, P(u32), P(u32), P(u32), P(u32), u32]),
                ("drmModeSetCrtc", C.c_int, [C.c_int, u32, u32, u32, u32, P(u32), C.c_int, P(ModeInfo)]),
                ("drmModePageFlip", C.c_int, [C.c_int, u32, u32, u32, C.c_void_p]),
                ("drmModeCreateLease", C.c_int, [C.c_int, P(u32), C.c_int, C.c_int, P(u32)])):
            f = getattr(d, name)
            f.restype, f.argtypes = res, args
        self.fd = -1
        self.leased, self.tells = False, True       # tells: the display says when a flip is done
        self.waited = 0.0                           # seconds, for that, so far
        for card in sorted(glob.glob(os.environ.get("SMZ3_DRI", "/dev/dri") + "/card*")):
            try:
                fd = os.open(card, os.O_RDWR | os.O_CLOEXEC)
            except OSError:
                continue
            panels = self._panels(fd)
            if len(panels) == 2:
                self.fd, self.panels = fd, panels
                break
            os.close(fd)
        if self.fd < 0:
            raise DisplayError("No display with two panels was found")
        # the menu lets go of the display as it starts this: a moment may pass
        for _ in range(200):
            if d.drmSetMaster(self.fd) == 0:
                break
            time.sleep(0.01)
        else:
            raise DisplayError("Another program holds the display. Start SMZ3-DS from the Ports shelf.")
        for p in self.panels:
            p.buffers = [self._buffer(p) for _ in range(2)]
            p.front, p.flying = 0, False
            self._light(p)

    def _panels(self, fd):
        d, found, used = self.drm, [], []
        res = d.drmModeGetResources(fd)
        if not res:
            return []
        r = res.contents
        for i in range(r.count_connectors):
            con = d.drmModeGetConnector(fd, r.connectors[i])
            if not con:
                continue
            k = con.contents
            if k.type == DSI and k.connection == CONNECTED and k.count_modes > 0 and len(found) < 2:
                p = Panel()
                p.connector, p.name, p.crtc = k.id, "DSI-%d" % k.type_id, 0
                modes = [k.modes[m] for m in range(k.count_modes)]
                pick = [m for m in modes if m.type & USERDEF] or [m for m in modes if m.type & PREFERRED] or modes
                p.mode = ModeInfo.from_buffer_copy(pick[0])
                p.w, p.h = p.mode.hdisplay, p.mode.vdisplay
                rate = p.mode.clock * 1000 / max(1, p.mode.h[2] * p.mode.v[2])
                p.every, p.at, p.sent = 1 / (rate if 40 < rate < 130 else 60), 0, 0
                for e in range(k.count_encoders):
                    enc = d.drmModeGetEncoder(fd, k.encoders[e])
                    if not enc:
                        continue
                    for c in range(r.count_crtcs):
                        if enc.contents.possible_crtcs >> c & 1 and r.crtcs[c] not in used and not p.crtc:
                            p.crtc, p.crtc_index = r.crtcs[c], c
                    d.drmModeFreeEncoder(enc)
                if p.crtc:
                    used.append(p.crtc)
                    found.append(p)
            d.drmModeFreeConnector(con)
        d.drmModeFreeResources(res)
        top = os.environ.get("BANANA_TOP", "DSI-2")
        found.sort(key=lambda p: p.name != top)
        return found

    def _buffer(self, p):
        d = self.drm
        req = C.create_string_buffer(struct.pack("=IIIIIIQ", p.h, p.w, 32, 0, 0, 0, 0), 32)
        if d.drmIoctl(self.fd, _iowr(0xB2, 32), req):
            raise DisplayError("No memory for the screens")
        _, _, _, _, handle, pitch, size = struct.unpack("=IIIIIIQ", req.raw)
        fb = u32()
        four = lambda v: (u32 * 4)(v, 0, 0, 0)
        if d.drmModeAddFB2(self.fd, p.w, p.h, XR24, four(handle), four(pitch), four(0), C.byref(fb), 0):
            raise DisplayError("The screen format was refused")
        req = C.create_string_buffer(struct.pack("=IIQ", handle, 0, 0), 16)
        if d.drmIoctl(self.fd, _iowr(0xB3, 16), req):
            raise DisplayError("The screen memory can't be reached")
        m = mmap.mmap(self.fd, size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE,
                      offset=struct.unpack("=IIQ", req.raw)[2])
        m[:] = bytes(size)
        return {"fb": fb.value, "pitch": pitch, "map": m, "at": C.addressof(C.c_char.from_buffer(m))}

    def _landed(self, p):
        """Waits until the panel shows the picture it was given last. Before that, the other one of the two is still on
        its way to the glass, and drawing in it would tear."""
        start = time.monotonic()
        while p.flying:
            left = start + 0.06 - time.monotonic()
            if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                p.flying = False
                break
            d = os.read(self.fd, 1024)
            at = 0
            while len(d) - at >= 16:
                kind, size, who = struct.unpack_from("=IIQ", d, at)
                if kind == 2:               # a flip is complete
                    for q in self.panels:
                        if q.crtc == who:
                            q.flying = False
                            if size >= 28:
                                sec, usec = struct.unpack_from("=II", d, at + 16)
                                q.at = sec + usec / 1e6
                if size < 16:
                    p.flying = False        # (not what a display says)
                    break
                at += size
            if len(d) < 16:
                p.flying = False
        self.waited += time.monotonic() - start

    def beat(self, p):
        """p.at: when a picture reached the glass; the next ones do so whole beats later"""
        known = p.at if 0 <= p.sent - p.at < 1 else 0       # (a display that doesn't say: beats of our own)
        return known + math.ceil((p.sent - known) / p.every) * p.every, p.every

    def _light(self, p):
        p.flying = False
        con = u32(p.connector)
        return self.drm.drmModeSetCrtc(self.fd, p.crtc, p.buffers[p.front]["fb"], 0, 0, C.byref(con), 1,
                                       C.byref(p.mode)) == 0

    def show(self, n, pixels, pitch, finish=None):
        """pixels: the address of a finished picture; finish(the panel's own memory, its pitch): what comes on top"""
        p = self.panels[n]
        if n == 0 and self.leased:
            return
        self._landed(p)
        back = p.buffers[p.front ^ 1]
        row = p.w * 4
        if pitch == back["pitch"]:
            C.memmove(back["at"], pixels, pitch * p.h)
        else:
            for y in range(p.h):
                C.memmove(back["at"] + y * back["pitch"], pixels + y * pitch, row)
        if finish:
            finish(back["at"], back["pitch"])
        p.front ^= 1
        p.sent = time.monotonic()
        for _ in range(4):
            r = self.drm.drmModePageFlip(self.fd, p.crtc, back["fb"], int(self.tells), p.crtc)
            if r == 0:
                p.flying = self.tells
                return
            if r == -22:                    # (EINVAL: a display that can't tell)
                self.tells = False
            time.sleep(0.006)           # the last flip is still on its way to the panel
        self.drm.drmSetMaster(self.fd)
        self._light(p)

    def _planes(self, p):
        """-> the panel's primary plane, and a free overlay plane or 0"""
        d = self.drm
        d.drmSetClientCap(self.fd, 2, 1)        # universal planes
        res = d.drmModeGetPlaneResources(self.fd)
        primary = other = overlay = 0
        for i in range(res.contents.count if res else 0):
            pl = d.drmModeGetPlane(self.fd, res.contents.planes[i])
            if not pl:
                continue
            k = pl.contents
            if k.possible_crtcs >> p.crtc_index & 1:
                kind = None
                props = d.drmModeObjectGetProperties(self.fd, k.id, PLANE_OBJECT)
                for j in range(props.contents.count if props else 0):
                    prop = d.drmModeGetProperty(self.fd, props.contents.ids[j])
                    if prop:
                        if prop.contents.name == b"type":
                            kind = props.contents.values[j]
                        d.drmModeFreeProperty(prop)
                if props:
                    d.drmModeFreeObjectProperties(props)
                if kind == 1:
                    if k.crtc_id == p.crtc:
                        primary = k.id
                    other = other or k.id
                elif kind == 0 and not k.fb_id and not overlay:
                    overlay = k.id
            d.drmModeFreePlane(pl)
        if res:
            d.drmModeFreePlaneResources(res)
        return primary or other, overlay

    def lease(self):
        p = self.panels[0]
        primary, overlay = self._planes(p)
        if not primary:
            raise DisplayError("The top screen can't be lent to the game")
        who = u32()
        fd = -1
        for objects in ([p.connector, p.crtc, primary, overlay], [p.connector, p.crtc, primary]):
            if objects[-1]:
                fd = self.drm.drmModeCreateLease(self.fd, (u32 * len(objects))(*objects), len(objects), 0,
                                                 C.byref(who))
                if fd >= 0:
                    self.leased = True
                    return fd
        raise DisplayError("The top screen can't be lent to the game (%s)" % os.strerror(C.get_errno()))

    def unlease(self):
        if self.leased:
            self.leased = False
            self.drm.drmSetMaster(self.fd)
            for p in self.panels:
                self._light(p)

    def close(self):
        if self.fd >= 0:
            self.drm.drmDropMaster(self.fd)
            os.close(self.fd)
            self.fd = -1


# ---- drawing ---------------------------------------------------------------

class Surface(C.Structure):
    _fields_ = [("flags", u32), ("format", C.c_void_p), ("w", C.c_int), ("h", C.c_int), ("pitch", C.c_int),
                ("pixels", C.c_void_p)]


class Rect(C.Structure):
    _fields_ = [("x", C.c_int), ("y", C.c_int), ("w", C.c_int), ("h", C.c_int)]


class Color(C.Structure):
    _fields_ = [("r", C.c_uint8), ("g", C.c_uint8), ("b", C.c_uint8), ("a", C.c_uint8)]


ARGB8888, XRGB8888 = 0x16362004, 0x16161804


SLICE = .006        # seconds at a time for a picture that is hidden by one that moves
NOWHERE = (1 << 30, 1 << 30, -1, -1)    # parts of the picture are (left, top, right, bottom)


def _both(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _common(a, b):
    e = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return e if e[0] < e[2] and e[1] < e[3] else NOWHERE


class Painter:
    """Turns a drawing list into a picture of the panel's size."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.linear = True
        self.smooth = collections.OrderedDict()     # pictures at another size: (name, part, w, h) -> surface
        # PyDLL: with CDLL each of the many small calls lets the other threads in, and then waits for them
        s = self.sdl = C.PyDLL(os.environ.get("SMZ3_LIBSDL", "libSDL2-2.0.so.0"))
        t = self.ttf = C.PyDLL(os.environ.get("SMZ3_LIBTTF", "libSDL2_ttf-2.0.so.0"))
        S = P(Surface)
        for lib, name, res, args in (
                (s, "SDL_CreateRGBSurfaceWithFormat", S, [u32, C.c_int, C.c_int, C.c_int, u32]),
                (s, "SDL_CreateRGBSurfaceWithFormatFrom", S, [C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_int, u32]),
                (s, "SDL_FillRect", C.c_int, [S, P(Rect), u32]),
                (s, "SDL_FillRects", C.c_int, [S, C.c_void_p, C.c_int, u32]), (s, "SDL_FreeSurface", None, [S]),
                (s, "SDL_UpperBlit", C.c_int, [S, P(Rect), S, P(Rect)]),
                (s, "SDL_UpperBlitScaled", C.c_int, [S, P(Rect), S, P(Rect)]),
                (s, "SDL_SetClipRect", C.c_int, [S, P(Rect)]), (s, "SDL_SetSurfaceBlendMode", C.c_int, [S, C.c_int]),
                (s, "SDL_SoftStretchLinear", C.c_int, [S, P(Rect), S, P(Rect)]),
                (t, "TTF_Init", C.c_int, []), (t, "TTF_OpenFont", C.c_void_p, [C.c_char_p, C.c_int]),
                (t, "TTF_SetFontKerning", None, [C.c_void_p, C.c_int]),
                (t, "TTF_SetFontHinting", None, [C.c_void_p, C.c_int]),
                (t, "TTF_RenderUTF8_Blended", S, [C.c_void_p, C.c_char_p, Color])):
            f = getattr(lib, name, None)
            if f is None and name == "SDL_SoftStretchLinear":   # (before SDL 2.0.16)
                self.linear = False
                continue
            f.restype, f.argtypes = res, args
        if t.TTF_Init():
            raise DisplayError("The fonts can't be drawn")
        self.k = min(w / ui.W, h / ui.H)
        self.dx, self.dy = int((w - ui.W * self.k) / 2), int((h - ui.H * self.k) / 2)
        self.surface = s.SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, ARGB8888)
        self.fonts, self.words, self.images = {}, collections.OrderedDict(), {}
        self.done = None            # the list that is on the surface
        self.todo = None            # one that is being drawn there: [it, where, how many of its ops are, the last clip]
        self.sheet = None           # the last sheet: (its ops, surface, w, h)
        self.copy = None            # the same with something on top, but where it is stale
        self.stale = self.covered = NOWHERE
        self.swift = {}             # for _swift: (name, part, w, h) -> (surface, the part in it), and so on
        self.hems, self.cuts, self.solid = {}, {}, NOWHERE              # for _hem, _cut, _sheet
        self.extra = self.pins = None               # for _grow
        self.copied = None                          # the ground of a sheet while that is drawn
        self.backs = {}             # backdrops at the panel's size, without alpha: quick to copy

    def _box(self, x, y, w, h):
        k = self.k
        a, b = round(x * k) + self.dx, round(y * k) + self.dy
        return Rect(a, b, round((x + w) * k) + self.dx - a, round((y + h) * k) + self.dy - b)

    def _fill(self, x, y, w, h, color):
        self.sdl.SDL_FillRect(self.surface, C.byref(Rect(x, y, w, h)), color)

    def _word(self, text, size, bold, color):
        key = text, size, bold, color
        s = self.words.get(key)
        if s:
            self.words.move_to_end(key)
            return s
        px = max(6, round(size * self.k))
        font = self.fonts.get((px, bold))
        if not font:
            font = self.fonts[px, bold] = self.ttf.TTF_OpenFont(os.fsencode(ui.FONTS[bold]), px)
            if not font:
                raise DisplayError("SMZ3-DS's fonts are missing")
            self.ttf.TTF_SetFontKerning(font, 0)    # as ui.width measures it
            self.ttf.TTF_SetFontHinting(font, 1)
        n = int(color[1:], 16)
        s = self.ttf.TTF_RenderUTF8_Blended(font, text.encode("utf-8", "replace"),
                                            Color(n >> 16, n >> 8 & 255, n & 255, 255))
        if s:
            self.words[key] = s
            if len(self.words) > 600:
                self.sdl.SDL_FreeSurface(self.words.popitem(last=False)[1])
        return s

    def image(self, name, w, h, rgba, loose=False):
        """loose: a new name, which only ever moves on top of the page: what is made ready for that stays"""
        if not loose or name in self.images:
            self.drop(name)
        turned = bytearray(rgba)            # as the screen has its colours: SDL is much quicker at laying those down
        turned[0::4], turned[2::4] = rgba[2::4], rgba[0::4]
        keep = C.create_string_buffer(bytes(turned), len(rgba))
        self.images[name] = keep, self.sdl.SDL_CreateRGBSurfaceWithFormatFrom(keep, w, h, 32, w * 4, ARGB8888)

    def drop(self, name):
        if self.done is not None and self._shows(self.done, name):
            self.done = None                # (else the page stays: pictures come in while a game starts)
        if self.todo and self._shows(self.todo[0], name):
            self.todo = self.done = None
        if self.sheet:
            self.sheet = (None,) + self.sheet[1:]
        old = self.images.pop(name, None)
        if old:
            self.hems.pop(name, None)
            self._unpin()
            self._forget()
            for k in [k for k in self.smooth if k[0] == name]:
                self.sdl.SDL_FreeSurface(self.smooth.pop(k))
            self.sdl.SDL_FreeSurface(old[1])

    def _shows(self, ops, name):
        return any(op[0] == "i" and op[1] == name or op[0] == "s" and self._shows(op[7], name) or
                   op[0] == "z" and (self._shows(op[8], name) or any(self._shows(p[2], name) for p in op[9])) for op in ops)

    def _forget(self):
        for v in self.swift.values():
            for s in v if isinstance(v, list) else ():      # (the others belong to someone else)
                self.sdl.SDL_FreeSurface(s)
        self.swift.clear()

    def _between(self, name):
        """a picture at the panel's size, moved by -3/8, -1/8, 1/8 and 3/8 of a pixel: what drifts slowly would tick
        from pixel to pixel otherwise"""
        pic = self.images[name][1]
        w, h = round(pic.contents.w * self.k), round(pic.contents.h * self.k)
        make = lambda h: self.sdl.SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, ARGB8888)
        tall = make(h * 4)
        out = [make(h) for _ in range(4)]
        self.sdl.SDL_SoftStretchLinear(pic, C.byref(Rect(0, 0, pic.contents.w, pic.contents.h)), tall, None)
        a, step = tall.contents.pixels, tall.contents.pitch
        for n, s in enumerate(out):
            b, pitch = s.contents.pixels, s.contents.pitch
            for y in range(h):
                C.memmove(b + y * pitch, a + (y * 4 + 3 - n) * step, w * 4)
        self.sdl.SDL_FreeSurface(tall)
        return out

    def _swift(self, ops, whole):
        """_draw for what moves all the time: as little as possible for each op, and it doesn't say what it touched"""
        s, k, dx, dy, ready, clip = self.sdl, self.k, self.dx, self.dy, self.swift, whole
        blit, fill, target, at, part = s.SDL_UpperBlit, s.SDL_FillRect, self.surface, Rect(), Rect()
        to, of = C.byref(at), C.byref(part)
        s.SDL_SetClipRect(target, None)
        for op in ops:
            kind = op[0]
            if kind == "i" and op[10] == 2 and self.linear and op[1] in self.images:
                _, name, sx, sy, sw, sh, x, y, w, h, _ = op
                four = ready.get(name)
                if not four:
                    four = ready[name] = self._between(name)
                top = int(y // 1)
                move = (y - sy) * k + .5
                by = int(move // 1)
                at.x, at.y = round(x * k) + dx, round(top * k) + dy
                part.x, part.y = round(sx * k), round(top * k) - by
                part.w, part.h = round(sw * k), round((top + h) * k) - round(top * k)
                pic = four[min(3, int((move - by) * 4))]
                if part.y < 0:                          # (no more than there is of it)
                    at.y -= part.y
                    part.h += part.y
                    part.y = 0
                part.h = min(part.h, pic.contents.h - part.y)
                if part.h > 0:
                    blit(pic, of, target, to)
            elif kind == "i" and not op[1].startswith("bg."):
                x, y = op[6], op[7]
                at.x, at.y = a, b = round(x * k) + dx, round(y * k) + dy
                key = op[1:6], round((x + op[8]) * k) + dx - a, round((y + op[9]) * k) + dy - b, op[10]
                have = ready.get(key)
                if have is None:
                    have = False
                    if op[1] in self.images and key[1] > 0 and key[2] > 0:
                        if key[1:3] == op[4:6]:
                            have = self.images[op[1]][1], C.byref(Rect(*op[2:6]))
                        elif self.linear and (op[10] or op[1] == "letters"):
                            other = self._resized(op[1], op[2:6], key[1], key[2])
                            have = (other, None) if other else False
                    if len(ready) > 700:
                        self._forget()
                    if have and have[1]:                    # (_resized keeps its own, and may let go of them)
                        ready[key] = have
                if have:
                    blit(have[0], have[1], target, to)
                else:
                    self._draw((op,), clip, False)
            elif kind == "r" and not op[6]:
                color = ready.get(op[5])
                if color is None:
                    color = ready[op[5]] = 0xFF000000 | int(op[5][1:], 16)
                x, y = op[1], op[2]
                at.x, at.y = a, b = round(x * k) + dx, round(y * k) + dy
                at.w, at.h = round((x + op[3]) * k) + dx - a, round((y + op[4]) * k) + dy - b
                fill(target, to, color)
            elif kind == "s":
                key = op[3:]
                have = ready.get(key)
                if have is None:
                    pic = s.SDL_CreateRGBSurfaceWithFormat(0, round(op[3] * k), round(op[4] * k), 32, ARGB8888)
                    self.surface, self.dx, self.dy = pic, -round(op[5] * k), -round(op[6] * k)
                    try:
                        self._draw(op[7], (0, 0, pic.contents.w, pic.contents.h), False)
                    finally:
                        self.surface, self.dx, self.dy = target, dx, dy
                    have = ready[key] = [pic]
                at.x, at.y = round(op[1] * k) + dx, round(op[2] * k) + dy
                blit(have[0], None, target, to)
            elif kind in "cu":
                clip = _common(self._extent(op), whole) if kind == "c" else whole
                s.SDL_SetClipRect(target, C.byref(Rect(clip[0], clip[1], max(0, clip[2] - clip[0]), max(0, clip[3] - clip[1]))))
            else:
                self._draw((op,), clip, False)

    def _resized(self, name, part, w, h):
        """a part of a picture at another size, without steps in it"""
        key = name, part, w, h
        s = self.smooth.get(key)
        if s:
            self.smooth.move_to_end(key)
            return s
        s = self.sdl.SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, ARGB8888)
        if not s or self.sdl.SDL_SoftStretchLinear(self.images[name][1], C.byref(Rect(*part)), s, None):
            if s:
                self.sdl.SDL_FreeSurface(s)
            return None
        self.smooth[key] = s
        while len(self.smooth) > 1 and (len(self.smooth) > 400 or sum(k[2] * k[3] for k in self.smooth) > 4000000):
            self.sdl.SDL_FreeSurface(self.smooth.popitem(last=False)[1])
        return s

    def _shade(self, r, top, low, n):
        """a box from one colour to another in at most 16 bands"""
        a, b = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (top, low))
        bands = min(16, max(1, r.h // 2))
        for k in range(bands):
            y0, y1 = r.h * k // bands, r.h * (k + 1) // bands
            t = k / max(1, bands - 1)
            v = [round(p + (q - p) * t) for p, q in zip(a, b)]
            color = 0xFF000000 | v[0] << 16 | v[1] << 8 | v[2]
            y = y0
            while y < y1:
                cut = max(0, n - y, n - (r.h - 1 - y))
                end = y + 1 if cut else min(y1, r.h - n)
                self._fill(r.x + cut, r.y + y, r.w - 2 * cut, max(1, end - y), color)
                y = max(end, y + 1)

    def _back(self, name):
        s = self.backs.get(name)
        if not s and name in self.images:
            s = self.sdl.SDL_CreateRGBSurfaceWithFormat(0, self.surface.contents.w, self.surface.contents.h, 32, XRGB8888)
            if s:
                pic = self.images[name][1]
                self.sdl.SDL_UpperBlitScaled(pic, None, s, None)
                self.backs[name] = s
        return s

    def _extent(self, op):
        """the pixels an op may touch: (left, top, right, bottom)"""
        if op[0] == "t":
            word = self._word(op[3], op[4], op[5], op[6])
            x, y = round(op[1] * self.k) + self.dx, round(op[2] * self.k) + self.dy
            return (x, y, x + word.contents.w, y + word.contents.h) if word else (x, y, x, y)
        r = self._box(*(op[6:10] if op[0] == "i" else op[1:5]))
        return r.x, r.y, r.x + r.w, r.y + r.h

    def _changed(self, old, ops):
        """the part of the picture where the two lists differ, or None for all of it"""
        i, n = 0, min(len(old), len(ops))
        while i < n and old[i] == ops[i]:
            i += 1
        j = 0
        while j < n - i and old[-1 - j] == ops[-1 - j]:
            j += 1
        start = next((op for op in reversed(ops[:i]) if op[0] in "cu"), ("u",))
        area, ends = NOWHERE, []
        for part in (old[i:len(old) - j], ops[i:len(ops) - j]):
            clip = start
            for op in part:
                if op[0] in "cu":
                    clip = op
                elif op[0] == "i" and op[1].startswith("bg."):
                    return None
                else:                       # (all of the clip: what is stretched is then cut as it was before)
                    area = _both(area, self._extent(clip if clip[0] == "c" else op))
            ends.append(clip)
        if ends[0] != ends[1]:
            return None
        while True:                         # nothing stretched may be cut anew
            was, clip = area, None
            for op in ops:
                if op[0] in "cu":
                    clip = self._extent(op) if op[0] == "c" else None
                elif op[0] == "i" and not op[1].startswith("bg."):
                    e = self._extent(op)
                    if (e[2] - e[0], e[3] - e[1]) != op[4:6]:
                        e = _common(e, clip) if clip else e
                        if _common(e, area) != NOWHERE:
                            area = _both(area, e)
            if area == was:
                return area

    def paint(self, ops, over=(), swift=False):
        """over: what lies on top and changes often; without the rest being drawn again. swift: all the time"""
        h, pitch = self.surface.contents.h, self.surface.contents.pitch
        whole = 0, 0, self.surface.contents.w, h
        hidden = next((i for i in range(len(over) - 1, -1, -1) if over[i][0] == "v" and over[i][8] and
                       self._extent(over[i]) == whole), None) if swift else None
        if hidden:                                          # (nor is what else moves, beneath the one that covers all)
            over = over[hidden:]
        hidden = hidden is not None
        if self.todo and self.todo[0] != ops:
            self.todo = self.done = None
        if not self.todo and (self.done is None or ops != self.done):
            area = whole if self.done is None else self._changed(self.done, ops) or whole
            self.todo = [ops, _common(area, whole), 0, None]
        if self.todo:
            self._go_on(hidden)
        self.stale = _both(self.stale, self.covered)        # (the copy still has the last top there)
        self.covered = NOWHERE
        if not over:
            return self.surface.contents.pixels, pitch
        if not self.copy:
            self.copy = self.sdl.SDL_CreateRGBSurfaceWithFormat(0, whole[2], h, 32, ARGB8888)
            self.stale = whole
        _, y0, _, y1 = self.stale
        if hidden:
            y1 = y0                                         # (nothing of what lies beneath is to be seen)
        if y1 > y0:
            C.memmove(self.copy.contents.pixels + y0 * pitch, self.surface.contents.pixels + y0 * pitch,
                      (y1 - y0) * pitch)
        self.stale = NOWHERE
        self.surface, self.copy = self.copy, self.surface
        try:
            if swift:
                self.covered = whole
                self._swift(over, whole)
            else:
                self.covered = _common(self._draw(over, whole, False), whole)
        finally:
            self.surface, self.copy = self.copy, self.surface
        return self.copy.contents.pixels, pitch

    def _go_on(self, hidden):
        """draws what is to do; hidden: nothing of it is to be seen yet, so only some, and what moves above keeps its pace"""
        ops, area, at, clip = self.todo
        until = time.monotonic() + SLICE
        while area != NOWHERE and (at < len(ops) or not at):
            some = ops[at:at + 6] if hidden else ops[at:]
            self._draw(([clip] if clip else []) + some, area, not at)
            clip = next((op for op in reversed(some) if op[0] in "cu"), clip)
            at += max(1, len(some))
            if hidden and at < len(ops) and time.monotonic() >= until:
                self.todo[2:] = at, clip
                return
        self.stale = _both(self.stale, area)
        self.done, self.todo = ops, None

    def _sheet(self, op, w, h):
        """-> the surface with the ops of a sheet, made anew only when they are others"""
        if self.sheet and self.sheet[2:] != (w, h):
            self.sdl.SDL_FreeSurface(self.sheet[1])
            self.sheet = None
        if not self.sheet:
            self.sheet = None, self.sdl.SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, ARGB8888), w, h
            self.solid = NOWHERE
        if self.sheet[0] != op[7]:
            keep = self.surface, self.dx, self.dy
            self.surface, self.dx, self.dy = self.sheet[1], -round(op[5] * self.k), -round(op[6] * self.k)
            try:
                self.sdl.SDL_SetClipRect(self.surface, None)
                self.sdl.SDL_FillRect(self.surface, None, 0)
                first, pic = op[7][0] if op[7] else ("",), None
                self.solid = self._filled(first, (0, 0, w, h))
                if first[0] == "i" and first[1] in self.images:
                    pic = self.images[first[1]][1]
                    self.sdl.SDL_SetSurfaceBlendMode(pic, 0)        # (there is nothing under it: only copied)
                self.copied = pic
                try:
                    self._draw(op[7][:1], (0, 0, w, h), False)
                finally:
                    self.copied = None
                    if pic:
                        self.sdl.SDL_SetSurfaceBlendMode(pic, 1)
                self._draw(op[7][1:], (0, 0, w, h), False)
            finally:
                self.surface, self.dx, self.dy = keep
            self.sheet = (op[7],) + self.sheet[1:]
        return self.sheet[1]

    def _filled(self, op, area):
        """the pixels an op hides all of -> (left, top, right, bottom)"""
        if op[0] == "r" and not op[6]:
            return _common(self._extent(op), area)
        if op[0] != "i" or op[1] not in self.images or op[2:4] != (0, 0):
            return NOWHERE
        pic, part = self.images[op[1]][1].contents, self._hem(op[1])
        if part is None or op[4:6] != (pic.w, pic.h):
            return NOWHERE
        r = self._extent(op)
        ex, ey = (r[2] - r[0]) / pic.w, (r[3] - r[1]) / pic.h
        return _common((r[0] + math.ceil(part[0] * ex) + 1, r[1] + math.ceil(part[1] * ey) + 1,
                        r[0] + int(part[2] * ex) - 1, r[1] + int(part[3] * ey) - 1), area)

    def _hem(self, name):
        """the largest part of a picture, about its middle, that hides all: (left, top, right, bottom), or None. The
        worlds' edges are ragged"""
        if name not in self.hems:
            keep, s = self.images[name]
            w, h = s.contents.w, s.contents.h
            alpha, best = keep.raw[3:w * h * 4:4], None
            for n in range(0, w // 8, 2):
                full = lambda y: alpha.count(255, y * w + n, (y + 1) * w - n) == w - 2 * n
                a = b = h // 2
                while a > 0 and full(a - 1):
                    a -= 1
                while b < h and full(b):
                    b += 1
                if b - a > h // 2 and (best is None or (b - a) * (w - 2 * n) > (best[2] - best[0]) * (best[3] - best[1])):
                    best = n, a, w - n, b
            self.hems[name] = best
        return self.hems[name]

    def _lay(self, pic, w, h, solid, x, y, clip):
        """a picture of that size; solid: the part of it that hides all, which is only copied"""
        s, seen = self.sdl, _common((0, 0, w, h), (clip[0] - x, clip[1] - y, clip[2] - x, clip[3] - y))
        if seen == NOWHERE:
            return
        a, b, e, f = _common(solid, seen)
        parts = ((0, a, b, e, f),) if e > a else ()
        l, t, r, u = seen
        for part in ((l, t, r, b), (l, f, r, u), (l, b, a, f), (e, b, r, f)) if parts else (seen,):
            parts += (1,) + part,
        for blend, l, t, r, u in parts:             # (no more of it than shows)
            if r > l and u > t:
                s.SDL_SetSurfaceBlendMode(pic, blend)
                s.SDL_UpperBlit(pic, C.byref(Rect(l, t, r - l, u - t)), self.surface, C.byref(Rect(x + l, y + t, 0, 0)))
        s.SDL_SetSurfaceBlendMode(pic, 1)

    def _cut(self, w, h, n, color):
        """a small box with cut corners"""
        key = w, h, n, color
        pic = self.cuts.get(key)
        if not pic:
            if len(self.cuts) > 200:
                for old in self.cuts.values():
                    self.sdl.SDL_FreeSurface(old)
                self.cuts.clear()
            pic = self.cuts[key] = self.sdl.SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, ARGB8888)
            self.sdl.SDL_FillRect(pic, None, 0)
            for i in range(n):
                for y in (i, h - 1 - i):
                    self.sdl.SDL_FillRect(pic, C.byref(Rect(n - i, y, w - 2 * (n - i), 1)), color)
            self.sdl.SDL_FillRect(pic, C.byref(Rect(0, n, w, h - 2 * n)), color)
        return pic

    def _grow(self, op, clip):
        """a map on its way closer or farther: its ground at that size, and the marks where they are then, as big as ever"""
        s, scale = self.sdl, self.k
        k, dx, dy, ground, pins = op[5:]
        x0, y0, x1, y1 = clip
        wide, high = x1 - x0, y1 - y0
        for g in ground:
            if g[0] != "i" or g[1] not in self.images:
                continue
            pic, (sx, sy, sw, sh) = self.images[g[1]][1], g[2:6]
            left, top = (g[6] * k + dx) * scale + self.dx - x0, (g[7] * k + dy) * scale + self.dy - y0
            ex, ey = g[8] * k * scale / sw, g[9] * k * scale / sh           # (pixels here for one of the picture)
            a, b = max(0, int(-left // ex)), max(0, int(-top // ey))
            e, f = min(sw, int((wide - left) // ex) + 1), min(sh, int((high - top) // ey) + 1)
            if e <= a or f <= b:
                continue
            # whole pixels of it, to beyond the edge, and only then cut: SDL would shift all of it a little otherwise
            x, y = round(left + a * ex), round(top + b * ey)
            w, h = round(left + e * ex) - x, round(top + f * ey) - y
            to, part, solid = self._spare(w, h), self._hem(g[1]), NOWHERE
            if part:
                solid = _common((math.ceil(left + part[0] * ex) + 1 - x, math.ceil(top + part[1] * ey) + 1 - y,
                                 int(left + part[2] * ex) - 1 - x, int(top + part[3] * ey) - 1 - y), (0, 0, w, h))
            s.SDL_SetSurfaceBlendMode(pic, 0)
            s.SDL_UpperBlitScaled(pic, C.byref(Rect(sx + a, sy + b, e - a, f - b)), to, C.byref(Rect(0, 0, w, h)))
            s.SDL_SetSurfaceBlendMode(pic, 1)
            self._lay(to, w, h, solid, x0 + x, y0 + y, clip)
        if self.pins is None or self.pins[0] is not pins:
            self._unpin()
            self.pins = pins, {}
        have, at = self.pins[1], Rect()
        for n, (x, y, ops) in enumerate(pins):
            px, py = round((x * k + dx) * scale) + self.dx, round((y * k + dy) * scale) + self.dy
            if not (x0 - 40 * scale < px < x1 + 40 * scale and y0 - 40 * scale < py < y1 + 40 * scale):
                continue
            pic = have.get(n)
            if pic is None:
                pic = have[n] = self._pin(x, y, ops)
            at.x, at.y = px + pic[1], py + pic[2]
            s.SDL_UpperBlit(pic[0], None, self.surface, C.byref(at))

    def _spare(self, w, h):
        """a surface at least that big"""
        if not self.extra or self.extra[1] < w or self.extra[2] < h:
            if self.extra:
                self.sdl.SDL_FreeSurface(self.extra[0])
            w, h = w + 16, h + 16
            self.extra = self.sdl.SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, ARGB8888), w, h
        return self.extra[0]

    def _pin(self, x, y, ops):
        """one mark -> (its picture, where that lies from the mark's place)"""
        box = NOWHERE
        for op in ops:
            box = _both(box, self._extent(op))
        w, h = max(1, box[2] - box[0]), max(1, box[3] - box[1])
        pic = self.sdl.SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, ARGB8888)
        keep = self.surface, self.dx, self.dy
        px, py = round(x * self.k) + self.dx, round(y * self.k) + self.dy
        self.surface, self.dx, self.dy = pic, self.dx - box[0], self.dy - box[1]
        try:
            self.sdl.SDL_FillRect(pic, None, 0)
            self._draw(ops, (0, 0, w, h), False)
        finally:
            self.surface, self.dx, self.dy = keep
        return pic, box[0] - px, box[1] - py

    def _unpin(self):
        for pic, _, _ in self.pins[1].values() if self.pins else ():
            self.sdl.SDL_FreeSurface(pic)
        self.pins = None

    def _draw(self, ops, area, fresh=True):
        """fresh: on an empty ground. -> what the ops touched"""
        s, clip, touched = self.sdl, area, NOWHERE
        rect = lambda e: C.byref(Rect(e[0], e[1], e[2] - e[0], e[3] - e[1]))
        s.SDL_SetClipRect(self.surface, rect(area))
        if fresh:
            s.SDL_FillRect(self.surface, None, 0xFF000000 | int(ui.BG[1:], 16))
        for op in ops:
            kind = op[0]
            if kind in "cu":
                clip = _common(self._extent(op), area) if kind == "c" else area
                if clip != NOWHERE:
                    s.SDL_SetClipRect(self.surface, rect(clip))
                continue
            if clip == NOWHERE:
                continue
            seen = _common(self._extent(op), clip)
            if seen == NOWHERE:
                continue
            touched = _both(touched, seen)
            if kind == "r":
                r, color = self._box(*op[1:5]), 0xFF000000 | int(op[5][1:], 16)
                n = min(round(op[6] * self.k), r.h // 2, r.w // 2)
                if n > 0 and r.w <= 40 and r.h <= 40:       # (one of many alike)
                    s.SDL_UpperBlit(self._cut(r.w, r.h, n, color), None, self.surface, C.byref(r))
                    continue
                for i in range(n):          # the cut corners
                    self._fill(r.x + n - i, r.y + i, r.w - 2 * (n - i), 1, color)
                    self._fill(r.x + n - i, r.y + r.h - 1 - i, r.w - 2 * (n - i), 1, color)
                self._fill(r.x, r.y + n, r.w, r.h - 2 * n, color)
            elif kind == "g":
                r = self._box(*op[1:5])
                self._shade(r, op[5], op[6], min(round(op[7] * self.k), r.h // 2, r.w // 2))
            elif kind == "t":
                word = self._word(op[3], op[4], op[5], op[6])
                if word:
                    at = Rect(round(op[1] * self.k) + self.dx, round(op[2] * self.k) + self.dy, 0, 0)
                    s.SDL_UpperBlit(word, None, self.surface, C.byref(at))
            elif kind == "s":
                r = self._box(*op[1:5])
                pic = self._sheet(op, r.w, r.h)
                self._lay(pic, r.w, r.h, self.solid, r.x, r.y, clip)
            elif kind == "z":
                self._grow(op, clip)
            elif kind == "v":
                pic = s.SDL_CreateRGBSurfaceWithFormatFrom(C.cast(C.c_char_p(op[7]), C.c_void_p), op[5], op[6], 32,
                                                           op[5] * 4, ARGB8888)
                if pic:
                    s.SDL_SetSurfaceBlendMode(pic, 0 if op[8] else 1)       # (as they are, or by their alpha)
                    s.SDL_UpperBlitScaled(pic, None, self.surface, C.byref(self._box(*op[1:5])))
                    s.SDL_FreeSurface(pic)
            elif kind == "i" and op[1].startswith("bg."):
                back = self._back(op[1])
                if back:
                    s.SDL_UpperBlit(back, None, self.surface, None)
            elif kind == "i" and op[1] in self.images:
                pic, part, box = self.images[op[1]][1], Rect(*op[2:6]), self._box(*op[6:10])
                if box.w <= 0 or box.h <= 0:
                    continue
                other = None
                if (box.w, box.h) == (part.w, part.h):
                    s.SDL_UpperBlit(pic, C.byref(part), self.surface, C.byref(box))
                    continue
                if self.linear and (op[10] or op[1] in ("glyphs", "letters")):
                    other = self._resized(op[1], op[2:6], box.w, box.h)
                if other:
                    s.SDL_UpperBlit(other, None, self.surface, C.byref(box))
                elif box.x >= clip[0] and box.y >= clip[1] and box.x + box.w <= clip[2] and box.y + box.h <= clip[3]:
                    s.SDL_UpperBlitScaled(pic, C.byref(part), self.surface, C.byref(box))
                else:
                    self._scaled(pic, part, box, clip)
        return touched

    def _scaled(self, pic, part, box, clip):
        """a picture at another size that goes on beyond the clip: whole pixels of it, to beyond the edge, and only then cut.
        SDL would shift all of it a little otherwise, away from what is drawn on top of it"""
        ex, ey = box.w / part.w, box.h / part.h
        a, b = max(0, int((clip[0] - box.x) // ex)), max(0, int((clip[1] - box.y) // ey))
        e, f = min(part.w, int((clip[2] - box.x) // ex) + 1), min(part.h, int((clip[3] - box.y) // ey) + 1)
        if box.w * box.h <= 90000:                  # (a small one looks the same wherever it is cut)
            a, b, e, f = 0, 0, part.w, part.h
        if e <= a or f <= b:
            return
        x, y = box.x + round(a * ex), box.y + round(b * ey)
        w, h = box.x + round(e * ex) - x, box.y + round(f * ey) - y
        if w <= 0 or h <= 0:
            return
        to, whole = self._spare(w, h), pic is self.copied
        self.sdl.SDL_SetSurfaceBlendMode(pic, 0)
        self.sdl.SDL_UpperBlitScaled(pic, C.byref(Rect(part.x + a, part.y + b, e - a, f - b)), to, C.byref(Rect(0, 0, w, h)))
        self.sdl.SDL_SetSurfaceBlendMode(pic, 0 if whole else 1)
        self._lay(to, w, h, (0, 0, w, h) if whole else NOWHERE, x, y, clip)


# ---- buttons and touch -----------------------------------------------------

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
EVENT = struct.Struct("llHHi")
PAD_CODES = set(range(304, 319)) | set(range(544, 548))


def _ior(n, size):
    return 2 << 30 | size << 16 | 0x45 << 8 | n


class TouchState:
    """One touchscreen's events -> ("down" | "move" | "up", x, y) on the 640x480 canvas; with a second finger there
    ("two", x, y, x2, y2), and ("two",) as one of them goes"""
    def __init__(self, ax, ay, start=(0, 0)):
        self.ax, self.ay = ax, ay           # (lowest, highest) of each axis
        self.x, self.y = start
        self.down = self.was = self.moved = False
        self.slot = 0
        self.second, self.other = False, [None, None]       # the second finger: whether it is there, and where
        self.pair = False                   # two were told of

    def feed(self, kind, code, value):
        if kind == EV_ABS:
            if code == 0x2F:
                self.slot = value
            elif code in (0x35, 0x36, 0x39) and self.slot:
                if self.slot == 1 and code == 0x39:         # (a third is not followed)
                    self.second = self.moved = value >= 0
                elif self.slot == 1:
                    self.other[code - 0x35], self.moved = value, True
            elif code in (0x35, 0):
                self.x, self.moved = value, True
            elif code in (0x36, 1):
                self.y, self.moved = value, True
            elif code == 0x39:
                self.down = value >= 0
        elif kind == EV_KEY and code == 330 and not value:
            self.down = False
        elif kind == EV_KEY and code == 330:
            self.down = True
        elif kind == EV_SYN and code == 0:
            on = lambda x, y: ((x - self.ax[0]) * ui.W / (self.ax[1] - self.ax[0] + 1),
                               (y - self.ay[0]) * ui.H / (self.ay[1] - self.ay[0] + 1))
            at, out = on(self.x, self.y), None
            if self.down and self.was and self.second and None not in self.other:
                if self.moved or not self.pair:
                    out = ("two",) + at + on(*self.other)
                self.pair = True
            elif self.pair:
                self.pair, out = False, ("two",)
            elif self.down and not self.was:
                out = ("down",) + at
            elif self.down and self.moved:
                out = ("move",) + at
            elif self.was and not self.down:
                out = ("up",) + at
            self.was, self.moved = self.down, False
            return out
        return None


class Input:
    """The pad and the bottom touchscreen. While a game runs and F is held, the pad is the companion's
    alone (EVIOCGRAB): the game doesn't get what is pressed with F. RetroArch can do that by itself, but
    then it reads no commands until F is let go, so a rewind would only start at the end."""
    def __init__(self, folder="/dev/input"):
        self.folder = folder
        self.playing = False
        self.devices = {}
        self.scan()

    def scan(self):
        bottom = os.environ.get("BANANA_TOUCH", "fe5e0000.i2c")
        known = {d["path"] for d in self.devices.values()}
        for path in sorted(glob.glob(self.folder + "/event*")):
            if path in known:
                continue
            try:
                fd = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                continue
            try:
                keys = fcntl.ioctl(fd, _ior(0x20 + EV_KEY, 96), bytes(96))
                axes = fcntl.ioctl(fd, _ior(0x20 + EV_ABS, 8), bytes(8))
                has = lambda bits, n: bits[n >> 3] >> (n & 7) & 1
                if has(axes, 0x35) and has(axes, 0x36):
                    real = os.path.realpath("/sys/class/input/%s/device" % os.path.basename(path))
                    if bottom not in real:
                        os.close(fd)        # the top screen's
                        continue
                    info = lambda a: struct.unpack("iiiiii", fcntl.ioctl(fd, _ior(0x40 + a, 24), bytes(24)))
                    x, y = info(0x35), info(0x36)
                    # a first touch where the last one was brings no position: the pointer axes remember it
                    start = (info(0)[0], info(1)[0]) if has(axes, 0) and has(axes, 1) else (0, 0)
                    self.devices[fd] = {"path": path, "touch": TouchState(x[1:3], y[1:3], start)}
                elif any(has(keys, k) for k in PAD_CODES):
                    self.devices[fd] = {"path": path, "touch": None, "down": set(), "known": None,
                                        "axes": [n for n in range(64) if has(axes, n)]}
                else:
                    os.close(fd)
            except OSError:
                os.close(fd)

    def read(self, fd):
        out = []
        d = self.devices[fd]
        try:
            data = os.read(fd, EVENT.size * 64)
        except BlockingIOError:
            return out
        except OSError:                     # unplugged
            os.close(fd)
            del self.devices[fd]
            return out
        for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
            _, _, kind, code, value = EVENT.unpack_from(data, i)
            if kind == EV_SYN and code == 3:
                # SYN_DROPPED: more came than the kernel keeps (the sticks never stop) while a page was
                # drawn. A lost release would leave F held for good, so what is held now is asked for
                out += self.resync(fd)
                break
            if d["touch"]:
                t = d["touch"].feed(kind, code, value)
                if t and t[0] in ("move", "two") and out and out[-1][:2] == ("touch", t[0]) and len(out[-1]) == len(t) + 1:
                    out[-1] = ("touch",) + t
                elif t:
                    out.append(("touch",) + t)
            elif kind == EV_KEY and value != 2 and code in PAD_CODES:
                (d["down"].add if value else d["down"].discard)(code)
                out.append(("key", code, bool(value)))
        return out if d["touch"] else out + self.share(fd)

    # -- the pad to ourselves while F is held

    def share(self, fd, keep=True):
        """Takes the pad or gives it back. d["known"], while it is ours: the buttons the others (the game,
        bananad) still believe to be down, for they saw the press before we took it."""
        d = self.devices[fd]
        want = keep and self.playing and 316 in d["down"]
        try:
            if d["known"] is None:
                if not want:
                    return []
                self.grab(fd, True)
                d["known"] = self.held(fd) & PAD_CODES
                return self.resync(fd)      # (that question emptied the queue)
            gone = d["known"] - d["down"]
            if want and not gone:
                return []
            self.grab(fd, False)
            events = [(EV_KEY, c, v) for c in sorted(gone) for v in (1, 0)]
            if not want:
                events += self.stick_events(fd, d["axes"])
            self.inject(fd, events)
            known, d["known"] = d["known"] - gone, None
            if want:
                self.grab(fd, True)
                d["known"] = known
            return self.resync(fd)          # (what we put in came back to us too: gone with the queue)
        except OSError:                     # bananad has it, or it was unplugged: the game sees the buttons
            d["known"] = None
            return []

    def give_back(self):
        """the game ended"""
        self.playing = False
        for fd, d in list(self.devices.items()):
            if not d["touch"]:
                self.share(fd, False)

    @staticmethod
    def grab(fd, on):
        fcntl.ioctl(fd, 0x40044590, 1 if on else 0)     # EVIOCGRAB

    @staticmethod
    def inject(fd, events):
        """as if the pad had sent them. The kernel drops what changes nothing, so a release the others
        missed goes as press and release, in one report: nobody sees the press by itself"""
        if events:
            os.write(fd, b"".join(EVENT.pack(0, 0, *e) for e in events + [(EV_SYN, 0, 0)]))

    @staticmethod
    def stick_events(fd, axes):
        """where the sticks are now, for those who missed them moving"""
        out = []
        for a in axes:
            v, low, high = struct.unpack("iiiiii", fcntl.ioctl(fd, _ior(0x40 + a, 24), bytes(24)))[:3]
            out += [(EV_ABS, a, low if v > (low + high) // 2 else high), (EV_ABS, a, v)]
        return out

    def held(self, fd):
        """The buttons down on a device, by the kernel (which also forgets the key events still queued)"""
        bits = fcntl.ioctl(fd, _ior(0x18, 96), bytes(96))
        return {k for k in PAD_CODES | {330} if bits[k >> 3] >> (k & 7) & 1}

    def resync(self, fd):
        d = self.devices[fd]
        try:
            now = self.held(fd)
        except OSError:
            now = set()
        if d["touch"]:
            t = d["touch"]
            t.slot, t.down, t.second = 0, 330 in now, False
            if t.pair:
                t.pair, t.was = False, t.down
                return [("touch", "two")]
            if t.was and not t.down:
                t.was = t.moved = False
                return [("touch", "up", -100, -100)]    # let go somewhere: no button is pressed by it
            return []
        now &= PAD_CODES
        out = [("key", c, False) for c in sorted(d["down"] - now)]
        out += [("key", c, True) for c in sorted(now - d["down"], key=lambda c: c != 316)]
        d["down"] = now
        return out


def around(w, h, r, step):
    """-> (array of x, y, w, h; how many): the boxes that leave a circle in the middle of a panel, in steps that high"""
    out, mx, my = array.array("i"), w // 2, h // 2
    for d in range(0, my, step):                    # rows this far from the middle, above it and below
        half = int(math.sqrt(max(0, r * r - d * d)))
        if half < mx:
            for y in (my - d - step, my + d):
                out.extend((0, y, mx - half, step, mx + half, y, w - mx - half, step))
    return out, len(out) // 4


class Backend:
    def __init__(self):
        self.display = Display()
        p = self.display.panels
        self.painters = [Painter(p[0].w, p[0].h), Painter(p[1].w, p[1].h)]
        self._backlight()
        self.input = Input()
        self.wake_r, self.wake_w = os.pipe()
        os.set_blocking(self.wake_r, False)
        os.set_blocking(self.wake_w, False)
        self.last = [None, None]
        self.pictures = [None, None]        # where the last one of each panel is, and its pitch
        self.hold = False                   # they are drawn, but not shown
        self.tilt = 0, 0                    # how far off the bottom panel's picture is shown, while the ground shakes
        self.rush = False                   # what lies on top of the bottom panel's picture covers all of it and never rests
        self.names = set()
        self.lease_fd = None
        self.scan_at = time.monotonic()

    @staticmethod
    def _backlight():
        """run-port darkens the bottom panel for a port; this one uses it"""
        for path in ("/run/banana/panel-off",):
            try:
                with open(path) as f:
                    light = f.readline().strip()
                if light.startswith("/sys/class/backlight/"):
                    with open(light + "/bl_power", "w") as f:
                        f.write("0")
                    os.unlink(path)
            except OSError:
                pass

    def poll(self, wait):
        out = []
        if time.monotonic() - self.scan_at > 5:     # a pad that came back after sleep
            self.scan_at = time.monotonic()
            self.input.scan()
        try:
            ready = select.select(list(self.input.devices) + [self.wake_r], [], [], wait)[0]
        except (OSError, ValueError):
            return out
        for fd in ready:
            if fd == self.wake_r:
                try:
                    os.read(fd, 4096)
                except OSError:
                    pass
            elif fd in self.input.devices:
                out += self.input.read(fd)
        return out

    def wake(self):
        try:
            os.write(self.wake_w, b"x")
        except OSError:
            pass

    def present(self, top, bottom, over=(), above=()):
        """over: what lies on top of the bottom panel's picture; above: of the top one's. -> the seconds spent on waiting for the display"""
        waited = self.display.waited
        for n, ops, more in ((0, top, above), (1, bottom, over)):
            if ops is not None and (ops, more) != self.last[n]:
                self.last[n] = ops, more
                self.pictures[n] = self.painters[n].paint(ops, more, n == 0 or self.rush)
                if not self.hold:
                    self.display.show(n, *self.pictures[n], *([self._tilted()] if n and self.tilt != (0, 0) else ()))
        return self.display.waited - waited

    def again(self):
        """shows the bottom panel's picture once more, as far off as self.tilt says"""
        if self.pictures[1] and not self.hold:
            self.display.show(1, *self.pictures[1], *([self._tilted()] if self.tilt != (0, 0) else ()))

    def _tilted(self):
        """the picture a little off; at the edge it comes from stays what is there"""
        p, (pixels, pitch) = self.painters[1], self.pictures[1]
        dx, dy = (round(v * p.k) for v in self.tilt)
        n = (p.w - abs(dx)) * 4

        def lay(at, size):
            for y in range(max(0, dy), p.h + min(0, dy)):
                C.memmove(at + y * size + max(0, dx) * 4, pixels + (y - dy) * pitch + max(0, -dx) * 4, n)
        return lay

    def blocks(self, box, sizes):
        """a part of the bottom panel's picture in blocks: for each of the sizes (it, how many across, down, their pixels)"""
        p, (pixels, pitch) = self.painters[1], self.pictures[1]
        r, out = p._box(*box), []
        rows = {}
        for size in sizes:
            across, down = (math.ceil(v / size) for v in box[2:])
            data = []
            for j in range(down):
                y = min(p.h - 1, r.y + min(r.h - 1, round((j + .5) * size * p.k)))
                if y not in rows:
                    rows[y] = memoryview(C.string_at(pixels + y * pitch, p.w * 4)).cast("I")
                row = rows[y]
                data.append(struct.pack("<%dI" % across, *[row[min(p.w - 1, r.x + min(r.w - 1, round((i + .5) * size * p.k)))]
                                                            for i in range(across)]))
            out.append((size, across, down, b"".join(data)))
        return out

    def _steps(self, seconds, step, stop=lambda: False):
        """step(from 0 to 1) shows a picture, as often as the panels take one; nothing else goes on"""
        was, began, k = gc.isenabled(), time.monotonic(), 0
        gc.disable()                                # (it would hold up one or another)
        try:
            while k < 1 and not stop():
                start = time.monotonic()
                k = min(1, (start - began) / seconds)
                step(k)
                if not self.display.tells:          # (nothing to wait for)
                    time.sleep(max(0, start + 1 / 60 - time.monotonic()))
        finally:
            if was:
                gc.enable()

    def keep(self, n=1):
        """-> a copy of a panel's picture, as it is now; the bottom one's"""
        pixels, pitch = self.pictures[n]
        return C.create_string_buffer(C.string_at(pixels, pitch * self.painters[n].h), pitch * self.painters[n].h)

    def photo(self):
        """-> (w, h, blue green red and a fourth byte for each pixel) of the bottom panel's picture"""
        p, pitch = self.painters[1], self.pictures[1][1]
        raw = self.keep().raw
        return p.w, p.h, raw if pitch == p.w * 4 else b"".join(raw[y * pitch:y * pitch + p.w * 4] for y in range(p.h))

    def sweep(self, old, seconds, away, lines, rests=None):
        """from old to the bottom panel's last picture: a row of buttons slides out to the right, or in from there. lines:
        where the map begins, the row, and what is below it; where the row ends. rests: a box that doesn't go with the map"""
        p, (pixels, pitch) = self.painters[1], self.pictures[1]
        top, row, low, _ = (round(v * p.k) + p.dy for v in lines)
        edge = min(p.w, round(lines[3] * p.k) + p.dx)
        left = p.dx
        new, was = pixels, C.addressof(old)
        with_, without = (was, new) if away else (new, was)
        # the map has another height without the row, and so its middle is elsewhere: it moves there with it
        at = [top + (row - top) * i // 9 for i in range(1, 9)]
        a, b = left + round(60 * p.k), round(480 * p.k) * 4
        box = p._box(*rests) if rests else None
        line = lambda base, y: C.string_at(base + y * pitch + a * 4, b)
        far = max(range(0, low - row), default=0, key=lambda d: (sum(line(with_, y) == line(without, y + d) for y in at), -d))
        if sum(line(with_, y) == line(without, y + far) for y in at) < 4:
            far = 0

        def step(k):
            q = k * k * (3 - 2 * k)
            q = q if away else 1 - q                        # how far the row is gone
            off, d = round(q * (edge - left)), round(far * (1 - q))

            def lay(at, size):
                if d:
                    for y in range(top, low - d):
                        C.memmove(at + y * size, without + (y + d) * pitch, p.w * 4)
                    for y in range(box.y, box.y + box.h) if box else ():
                        C.memmove(at + y * size + box.x * 4, without + y * pitch + box.x * 4, box.w * 4)
                n = (edge - left - off) * 4
                if n > 0:
                    for y in range(row, low):
                        C.memmove(at + y * size + (left + off) * 4, with_ + y * pitch + left * 4, n)
            self.display.show(1, *((pixels, pitch) if k == 1 else (without, pitch, lay)))
        self._steps(seconds, step)

    def wipe(self, old, seconds, away):
        """from old, a copy of each panel's picture, to their last ones: these come up in a circle that grows, or away: the
        old ones go in one that shrinks"""
        def step(k):
            for n, p in enumerate(self.display.panels):
                new, pitch = self.pictures[n]
                if k == 1:
                    self.display.show(n, new, pitch)
                    continue
                was, mx, my = C.addressof(old[n]), p.w // 2, p.h // 2
                around_, within = (new, was) if away else (was, new)
                r = (1 - k if away else k) * math.hypot(mx, my) * 1.01

                def lay(at, size):
                    for d in range(min(my, math.ceil(r))):
                        half = min(mx, int(math.sqrt(r * r - d * d)))
                        x, wide = (mx - half) * 4, half * 8
                        for y in (my - d - 1, my + d):
                            C.memmove(at + y * size + x, within + y * pitch + x, wide)
                self.display.show(n, around_, pitch, lay)
        self._steps(seconds, step)

    def iris(self, seconds, closes, stop, unlit=()):
        """both panels' last pictures come out of the dark in a circle, or go: each step copies them, and fills in the
        dark, which is quick enough for each of the panels' own beats. unlit: the panels that show nothing meanwhile"""
        views = {}

        def dark(p, r):
            s, step = self.painters[0].sdl, max(1, round(3 * min(p.w / ui.W, p.h / ui.H)))
            boxes, n = around(p.w, p.h, r, step)

            def fill(at, pitch):
                view = views.get(at)
                if not view:
                    view = views[at] = s.SDL_CreateRGBSurfaceWithFormatFrom(at, p.w, p.h, 32, pitch, ARGB8888)
                if n:
                    s.SDL_FillRects(view, boxes.buffer_info()[0], n, 0xFF000000)
            return fill
        def step(k):
            fills = {}
            for n, p in enumerate(self.display.panels):
                if self.pictures[n]:
                    key = p.w, p.h, n in unlit
                    if key not in fills:
                        fills[key] = dark(p, 0 if key[2] else (1 - k if closes else k) * math.hypot(p.w / 2, p.h / 2) * 1.01)
                    self.display.show(n, *self.pictures[n], fills[key])
        try:
            self._steps(seconds, step, stop)
        finally:
            for view in views.values():
                self.painters[0].sdl.SDL_FreeSurface(view)

    def beat(self):
        """-> (when the top panel shows, or will show, its last picture; the seconds between two of its pictures)"""
        return self.display.beat(self.display.panels[0])

    def image(self, name, w, h, rgba, bottom=False, loose=False):
        """bottom: only that panel shows it; loose: as in Painter.image()"""
        self.names.add(name)
        for p in self.painters[1:] if bottom else self.painters:
            p.image(name, w, h, rgba, loose)
        if loose:
            return
        self.last[1] = None
        if not bottom:
            self.last[0] = None

    def drop(self, name):
        self.names.discard(name)
        for p in self.painters:
            p.drop(name)

    def has_image(self, name):
        return name in self.names

    def size(self):
        """the top panel's"""
        return self.painters[0].w, self.painters[0].h

    def lease(self):
        try:
            self.lease_fd = self.display.lease()
        except DisplayError as e:
            raise OSError(0, str(e))
        return self.lease_fd

    def leased(self):
        """the game has its copy of the lease: this one closed, so the lease ends with the game"""
        if self.lease_fd is not None:
            os.close(self.lease_fd)
            self.lease_fd = None
            self.input.playing = True

    def unlease(self):
        self.leased()
        self.input.give_back()
        self.display.unlease()
        self.last = [None, None]

    def close(self):
        self.display.close()


def available():
    return sys.platform.startswith("linux") and os.path.isdir("/dev/dri")
