"""Import this first: all that a test run writes goes into one temporary folder, gone when the run ends. What a run
that was killed left behind goes with the next one."""
import atexit
import os
import re
import shutil
import tempfile
import time

NAME = "smz3ds-test-%d-"


def _runs(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


def _clear(folder, me=os.getpid()):
    if os.getpid() != me:                   # (a fork of the run: the folder isn't its own)
        return
    for _ in range(5):                      # (a thread may still be writing)
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            return
        time.sleep(.1)


for _n in os.listdir(tempfile.gettempdir()):
    _m = re.fullmatch(r"smz3ds-test-(\d+)-\w+", _n)
    if _m and not _runs(int(_m[1])):
        shutil.rmtree(os.path.join(tempfile.gettempdir(), _n), ignore_errors=True)
FOLDER = tempfile.mkdtemp(prefix=NAME % os.getpid())
tempfile.tempdir = os.environ["TMPDIR"] = FOLDER        # (for what the tests start, too)
atexit.register(_clear, FOLDER)
