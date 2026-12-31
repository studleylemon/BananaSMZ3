#!/usr/bin/env python3
"""Both screens in a web page on this computer, for working on SMZ3-DS without the device.
    python3 tools/simulator.py [--port 8733] [--data FOLDER] [--roms FOLDER] [--find SECONDS]
The seeds and players are samus.link's real ones; the game is tools/fake_retroarch.py. Without source
ROMs in --roms, blank ones stand in (--blank)."""
import argparse
import json
import os
import queue
import struct
import sys
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from smz3 import app, emu, rom, store, ui  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8><title>SMZ3-DS simulator</title><style>
@font-face{font-family:I;src:url(/font0);font-weight:500}@font-face{font-family:I;src:url(/font1);font-weight:700}
body{margin:0;background:#33383d;font:14px I;color:#dde;display:flex;flex-direction:column;align-items:center;gap:8px;padding:8px}
canvas{width:640px;height:480px;touch-action:none;cursor:pointer}div{display:flex;gap:4px;flex-wrap:wrap;justify-content:center}
button{font:12px I;padding:6px 9px}</style><canvas id=a width=1280 height=960></canvas><canvas id=b width=1280 height=960></canvas><div id=k></div>
<script>
const K={A:305,B:304,X:307,Y:308,L1:310,R1:311,L2:312,R2:313,Select:314,Start:315,F:316,Up:544,Down:545,Left:546,Right:547};
const im={};let n=-1;const send=e=>fetch('/input',{method:'POST',body:JSON.stringify(e)});
for(const[k,c]of Object.entries(K)){const b=document.createElement('button');b.textContent=k;b.onpointerdown=()=>send(['key',c,true]);b.onpointerup=()=>send(['key',c,false]);document.getElementById('k').append(b)}
const L={};function draw(id,ops){L[id]=[id,ops];const x=document.getElementById(id).getContext('2d');x.setTransform(2,0,0,2,0,0);x.fillStyle='#000';x.fillRect(0,0,640,480);
 if(!ops){x.fillStyle='#456';x.font='700 26px I';x.fillText('The game runs here',200,240);return}
 x.textBaseline='alphabetic';x.fontKerning='none';let c=0;for(const o of ops){
  if(o[0]=='r'){let[,X,Y,W,H,f,t]=o;x.fillStyle=f;t=Math.min(t,W/2,H/2);x.beginPath();x.moveTo(X+t,Y);x.lineTo(X+W-t,Y);x.lineTo(X+W,Y+t);x.lineTo(X+W,Y+H-t);x.lineTo(X+W-t,Y+H);x.lineTo(X+t,Y+H);x.lineTo(X,Y+H-t);x.lineTo(X,Y+t);x.fill()}
  else if(o[0]=='g'){let[,X,Y,W,H,f,g,t]=o;const G=x.createLinearGradient(0,Y,0,Y+H);G.addColorStop(0,f);G.addColorStop(1,g);x.fillStyle=G;t=Math.min(t,W/2,H/2);x.beginPath();x.moveTo(X+t,Y);x.lineTo(X+W-t,Y);x.lineTo(X+W,Y+t);x.lineTo(X+W,Y+H-t);x.lineTo(X+W-t,Y+H);x.lineTo(X+t,Y+H);x.lineTo(X,Y+H-t);x.lineTo(X,Y+t);x.fill()}
  else if(o[0]=='t'){x.fillStyle=o[6];x.font=(o[5]?700:500)+' '+o[4]+'px I';x.fillText(o[3],o[1],o[2]+o[4]*.969)}
  else if(o[0]=='c'){x.save();x.beginPath();x.rect(o[1],o[2],o[3],o[4]);x.clip();c++}else if(o[0]=='u'){if(c){x.restore();c--}}
  else if(o[0]=='i'){if(!im[o[1]]){im[o[1]]=new Image();im[o[1]].onload=()=>{draw(...L.a);draw(...L.b)};im[o[1]].src='/image/'+o[1]}if(im[o[1]].complete){x.imageSmoothingEnabled=!!o[10];x.imageSmoothingQuality='high';x.drawImage(im[o[1]],...o.slice(2,10))}}}while(c--)x.restore()}
const B=document.getElementById('b');let d=0;const at=(p,e)=>{const r=B.getBoundingClientRect();send(['touch',p,(e.clientX-r.left)*640/r.width,(e.clientY-r.top)*480/r.height])};
B.onpointerdown=e=>{d=1;B.setPointerCapture(e.pointerId);at('down',e)};B.onpointermove=e=>{if(d)at('move',e)};B.onpointerup=e=>{d=0;at('up',e)};
(async()=>{await document.fonts.load('500 16px I');await document.fonts.load('700 16px I');for(;;){try{const r=await(await fetch('/frame?'+n)).json();if(r.n!=n){n=r.n;draw('a',r.top);draw('b',r.bottom)}}catch(e){await new Promise(r=>setTimeout(r,500))}}})()
</script>"""


class Web:
    def __init__(self):
        self.events, self.cond = queue.Queue(), threading.Condition()
        self.n, self.top, self.bottom, self.images = 0, None, [], {}

    def poll(self, wait):
        out = []
        try:
            out.append(self.events.get(timeout=wait) if wait else self.events.get_nowait())
            while True:
                out.append(self.events.get_nowait())
        except queue.Empty:
            pass
        return [e for e in out if e]

    def wake(self):
        self.events.put(None)

    def present(self, top, bottom, over=(), above=()):
        with self.cond:
            self.n += 1
            if top is not None or bottom is not None:
                self.top = top if top is None else ui.flat(top + list(above))
            if bottom is not None:
                self.bottom = ui.flat(bottom + list(over))
            self.cond.notify_all()

    def drop(self, name):
        self.images.pop(name, None)

    def image(self, name, w, h, rgba, bottom=False):
        raw = b"".join(b"\0" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
        part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
        self.images[name] = b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + \
            part(b"IDAT", zlib.compress(raw)) + part(b"IEND", b"")

    def has_image(self, name):
        return name in self.images

    def lease(self):
        return None

    def leased(self):
        pass

    unlease = leased


def serve(web, port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def answer(self, body, kind):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path, _, q = self.path.partition("?")
            if path == "/frame":
                with web.cond:
                    web.cond.wait_for(lambda: web.n != int(q or -1), timeout=10)
                    body = json.dumps({"n": web.n, "top": web.top, "bottom": web.bottom}).encode()
                self.answer(body, "application/json")
            elif path in ("/font0", "/font1"):
                self.answer(open(ui.FONTS[int(path[-1])], "rb").read(), "font/ttf")
            elif path.startswith("/image/") and path[7:] in web.images:
                self.answer(web.images[path[7:]], "image/png")
            elif path == "/":
                self.answer(PAGE.encode(), "text/html")
            else:
                self.send_error(404)

        def do_POST(self):
            web.events.put(tuple(json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.answer(b"{}", "application/json")
    s = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8733)))
    p.add_argument("--data", default=os.path.join(ROOT, "simulator-data"))
    p.add_argument("--roms", action="append", default=[])
    p.add_argument("--find", default="0")
    p.add_argument("--script")
    p.add_argument("--blank", action="store_true")
    a = p.parse_args()
    if a.blank:         # stand-ins for the two games: nothing in them, enough for the toy game
        rom.find_games = lambda *_, **__: {"sm": ["", None], "z3": ["", None]}
        blank = {"sm": bytes(rom.SM_SIZE), "z3": bytes(rom.Z3_SIZE)}
        order = []

        def read_game(*_):
            order.append(1)
            k = "sm" if len(order) % 2 else "z3"
            return k, blank[k]
        rom.read_game = read_game
    emu.SHADER_LIST[:] = [(n, "/" + f) for n, f in emu.SHADER_LIST]
    emu.shaders = lambda: [("None", "")] + list(emu.SHADER_LIST)
    web = Web()
    command = [sys.executable, os.path.join(ROOT, "tools", "fake_retroarch.py"), "--find", a.find]
    if a.script:
        command += ["--script", a.script]
    c = app.App(store.Store(a.data), web, emu.Emulator(command), a.roms)
    serve(web, a.port)
    print("http://127.0.0.1:%d" % a.port, flush=True)
    try:
        while not c.quit:
            c.tick()
    except KeyboardInterrupt:
        pass
    c.shutdown()


if __name__ == "__main__":
    main()
