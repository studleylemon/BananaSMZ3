import os
import signal
import sys
import time
import traceback

from . import app, device, emu, sound, store


def folders():
    out = ["/data/roms/snes", "/data/roms/sfc", "/data/roms/snesh"]
    try:
        with open("/run/banana/sd2/roms") as f:
            second = f.read().strip()
        out += [second + "/snes", second + "/sfc"] if second else []
    except OSError:
        pass
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [p for p in out if os.path.isdir(p)] + [here]


def main():
    data = os.environ.get("SMZ3_DATA", "/data/smz3")
    sys.setswitchinterval(0.001)        # what draws waits less for the threads that load and listen
    keep = store.Store(data)
    try:
        backend = device.Backend()
    except device.DisplayError as e:
        print("smz3ds: %s" % e, file=sys.stderr)
        return 1
    a = app.App(keep, backend, emu.Emulator(), folders(), True)
    a.sound = sound.Player()

    def stop(*_):
        a.quit = True
        backend.wake()
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, stop)
    failures = 0
    try:
        while not a.quit:
            try:
                a.tick()
                failures = 0
            except Exception:           # (a drawing or input mistake must not take the running game down)
                traceback.print_exc()
                failures += 1
                if a.emu.running:
                    if failures == 3:
                        a.plain()
                    elif failures > 3:      # (the game goes on, whatever is wrong with the panel)
                        time.sleep(0.25)
                elif failures > 5:
                    if len(a.stack) == 1:
                        raise
                    a.stack = a.stack[:1]
                a.dirty = True
    finally:
        a.shutdown()
        backend.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
