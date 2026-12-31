"""samus.link client: the REST API (seeds, spoilers, sprites) and the gRPC-web
session service (multiworld), with nothing but the standard library."""
import base64
import json
import re
import ssl
import struct
import threading
import urllib.error
import urllib.parse
import urllib.request

SITE = "https://samus.link"
SERVICE = "https://svc.samus.link"
AGENT = "smz3ds/1.0"

# event types
ITEM_FOUND, ITEM_REQUEST, CHAT, SYSTEM, FORFEIT, FORFEIT_VOTE, STATUS, OTHER = range(8)
# client states
DISCONNECTED, REGISTERING, REGISTERED, IDENTIFYING, PATCHING, READY, PLAYING, COMPLETED = range(8)


class NetError(Exception):
    """code: HTTP status, or 'grpc-N', or None when the service was not reached."""
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


_ctx = None
_ctx_lock = threading.Lock()


def _context():
    global _ctx
    with _ctx_lock:
        if _ctx is None:
            _ctx = ssl.create_default_context()
        return _ctx


def request(url, body=None, headers=None, timeout=20):
    h = {"User-Agent": AGENT}
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_context()) as r:
            return r.read(), r.headers
    except urllib.error.HTTPError as e:
        text = ""
        try:
            text = e.read(2000).decode("utf-8", "replace").strip()
        except OSError:
            pass
        if text.startswith("<") or len(text) > 200:
            text = ""
        raise NetError(text or "The server answered %d" % e.code, e.code)
    except ssl.SSLCertVerificationError:
        raise NetError("Secure connection failed. Check the device's date and time.")
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            raise NetError("Secure connection failed. Check the device's date and time.")
        raise NetError("samus.link can't be reached. Check Wi-Fi.")
    except (OSError, ValueError, EOFError) as e:
        raise NetError("Connection lost (%s)" % type(e).__name__)
    except Exception as e:  # http.client's exceptions are not OSErrors
        raise NetError("Connection lost (%s)" % type(e).__name__)


def _json(url, body=None):
    data, _ = request(url, None if body is None else json.dumps(body).encode(),
                      {"Content-Type": "application/json"} if body is not None else None,
                      timeout=60 if body is not None else 25)
    try:
        return json.loads(data.decode("utf-8"))
    except ValueError:
        raise NetError("samus.link sent something unexpected")


# ---- REST ------------------------------------------------------------------

def randomizer():
    for r in _json(SITE + "/api/randomizers"):
        if r.get("id") == "smz3":
            return r
    raise NetError("samus.link no longer lists the SMZ3 randomizer")


def generate(options):
    return _json(SITE + "/api/randomizers/smz3/generate", {k: str(v) for k, v in options.items()})


def seed(guid):
    return _json(SITE + "/api/seed/" + guid)


def spoiler(guid, key=""):
    url = SITE + "/api/spoiler/" + guid
    if key:
        url += "?" + urllib.parse.urlencode({"key": key})
    return _json(url)


def sprite(path):
    return request(SITE + "/sprites/" + urllib.parse.quote(path))[0]


def slug(guid):
    raw = bytes.fromhex(guid.replace("-", ""))
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def share_link(guid, multiworld=True):
    return "%s/%s/%s" % (SITE, "multiworld" if multiworld else "seed", slug(guid))


def parse_code(text):
    """A share link, its 22-character code, or a 32-digit id -> the seed's id, or None."""
    text = text.strip().rstrip("/")
    m = re.search(r"(?:multiworld|seed)/([^/?#\s]+)", text)
    if m:
        text = m.group(1)
    plain = text.replace("-", "")
    if re.fullmatch(r"[0-9a-fA-F]{32}", plain):
        return plain.lower()
    if re.fullmatch(r"[A-Za-z0-9_-]{22}", text):
        return base64.urlsafe_b64decode(text + "==").hex()
    return None


# ---- protobuf --------------------------------------------------------------

def _varint(n):
    n &= 0xFFFFFFFFFFFFFFFF
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode(*fields):
    """(number, value) pairs; None is left out; ints, bools, str, bytes, lists of ints (packed)."""
    out = bytearray()
    for num, v in fields:
        if v is None:
            continue
        if isinstance(v, (bool, int)):
            out += _varint(num << 3) + _varint(int(v))
            continue
        if isinstance(v, (list, tuple)):
            if not v:
                continue
            v = b"".join(_varint(int(x)) for x in v)
        elif isinstance(v, str):
            v = v.encode("utf-8")
        out += _varint(num << 3 | 2) + _varint(len(v)) + v
    return bytes(out)


def _read_varint(b, i):
    n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        if not c & 0x80:
            return n, i
        shift += 7
        if shift > 63:
            raise ValueError("varint")


def fields(b):
    out = {}
    i = 0
    while i < len(b):
        tag, i = _read_varint(b, i)
        kind = tag & 7
        if kind == 0:
            v, i = _read_varint(b, i)
        elif kind == 2:
            n, i = _read_varint(b, i)
            if i + n > len(b):
                raise ValueError("truncated")
            v = bytes(b[i:i + n])
            i += n
        elif kind == 1:
            v = b[i:i + 8]
            i += 8
        elif kind == 5:
            v = b[i:i + 4]
            i += 4
        else:
            raise ValueError("wire type")
        out.setdefault(tag >> 3, []).append(v)
    return out


def _int(f, n):
    v = f.get(n, [0])[-1] & 0xFFFFFFFFFFFFFFFF
    return v - (1 << 64) if v >> 63 else v


def _str(f, n):
    return f.get(n, [b""])[-1].decode("utf-8", "replace")


def _ints(f, n):
    out = []
    for v in f.get(n, []):
        if isinstance(v, int):
            out.append(v)
        else:
            i = 0
            while i < len(v):
                x, i = _read_varint(v, i)
                out.append(x)
    return out


def _event(b):
    f = fields(b)
    return {"id": _int(f, 1), "seq": _int(f, 2), "from": _int(f, 3), "to": _int(f, 4), "item": _int(f, 5),
            "location": _int(f, 6), "type": _int(f, 7), "time": _str(f, 8), "message": _str(f, 9),
            "confirmed": bool(_int(f, 10))}


def _world(b):
    f = fields(b)
    return {"id": _int(f, 1), "guid": _str(f, 2), "world": _int(f, 3), "name": _str(f, 4),
            "settings": _str(f, 5), "state": _int(f, 6)}


def _player(b):
    f = fields(b)
    return {"client_guid": _str(f, 2), "token": _str(f, 3), "name": _str(f, 4), "world": _int(f, 5)}


def call(method, message, timeout=20):
    body = b"\0" + struct.pack(">I", len(message)) + message
    data, headers = request(SERVICE + "/randomizer." + method, body, {
        "Content-Type": "application/grpc-web+proto", "Accept": "application/grpc-web+proto",
        "X-Grpc-Web": "1", "X-User-Agent": "grpc-web-python/1.0"}, timeout)
    status, text = headers.get("grpc-status"), headers.get("grpc-message")
    reply = b""
    i = 0
    while i + 5 <= len(data):
        flag, n = data[i], struct.unpack(">I", data[i + 1:i + 5])[0]
        part = data[i + 5:i + 5 + n]
        if len(part) < n:
            raise NetError("Connection lost mid-answer")
        i += 5 + n
        if flag & 0x80:
            for line in part.decode("utf-8", "replace").splitlines():
                k, _, v = line.partition(":")
                if k.strip().lower() == "grpc-status":
                    status = v.strip()
                elif k.strip().lower() == "grpc-message":
                    text = v.strip()
        else:
            reply += part
    if status not in (None, "0"):
        raise NetError(urllib.parse.unquote(text or "") or "The multiworld service refused (%s)" % status,
                       "grpc-" + status)
    try:
        return fields(reply)
    except (ValueError, IndexError):
        raise NetError("The multiworld service sent something unexpected")


# ---- the services ----------------------------------------------------------

def get_session(guid):
    f = call("Session/GetSession", encode((1, guid)))
    s = fields(f.get(4, [b""])[-1])
    return {"id": _int(f, 1), "guid": _str(f, 2), "state": _int(f, 3),
            "seed": {"id": _int(s, 1), "guid": _str(s, 2), "number": _str(s, 3), "hash": _str(s, 4),
                     "players": _int(s, 5), "mode": _str(s, 6), "game": _str(s, 7), "version": _str(s, 8),
                     "worlds": [_world(w) for w in s.get(10, [])]}}


def register(guid, world):
    f = call("Session/RegisterPlayer", encode((1, guid), (2, world)))
    return {"client_guid": _str(f, 2), "token": _str(f, 3), "name": _str(f, 4), "world": _int(f, 5)}


def login(guid, client_guid):
    f = call("Session/LoginPlayer", encode((1, guid), (2, client_guid)))
    return {"client_guid": _str(f, 2), "token": _str(f, 3), "name": _str(f, 4), "world": _int(f, 5)}


def unregister(token):
    return bool(_int(call("Session/UnregisterPlayer", encode((1, token))), 1))


def update_player(token, state, device="BananaOS"):
    return bool(_int(call("Session/UpdatePlayer", encode((1, token), (2, state), (3, device))), 1))


def get_patch(token):
    return call("Metadata/GetPatch", encode((1, token)), 60).get(1, [b""])[-1]


def get_report(token, seed_id, from_event, world, types=(0, 1, 2, 3, 4, 5, 6)):
    f = call("Event/GetReport", encode((1, token), (2, seed_id), (3, from_event), (4, world), (5, list(types))))
    return [_world(w) for w in f.get(1, [])], [_event(e) for e in f.get(2, [])]


def get_events(token, to_world=None, from_world=None, types=(0,), from_event=None):
    f = call("Event/GetEvents", encode((1, token), (2, from_event), (4, from_world), (5, to_world), (7, list(types))))
    return [_event(e) for e in f.get(1, [])]


def send_event(token, kind, from_world, to_world, item=0, location=0, seq=-1, message="", confirmed=False):
    ev = encode((2, seq), (3, from_world), (4, to_world), (5, item), (6, location), (7, kind), (9, message),
                (10, confirmed))
    f = call("Event/SendEvent", encode((1, token), (2, ev)))
    return _event(f.get(1, [b""])[-1])


def confirm(token, ids):
    return _ints(call("Event/ConfirmEvents", encode((1, token), (2, list(ids)))), 1)
