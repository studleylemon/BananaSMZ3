#!/usr/bin/env python3
"""store/catalog.json: every app of Banana OS's own Store, and SMZ3-DS (store/catalog-entry.json), for a handheld
whose Store reads this one instead. python3 tools/catalog.py [Banana OS's catalog.json, else the one on GitHub]"""
import hashlib
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANANA = "https://raw.githubusercontent.com/Bananalinux/BananaLinux/main/store/"
if len(sys.argv) > 1:
    raw = open(sys.argv[1], "rb").read()
else:
    raw = urllib.request.urlopen(BANANA + "catalog.json", timeout=30).read()
catalog = json.loads(raw)
own = json.load(open(os.path.join(ROOT, "store", "catalog-entry.json"), encoding="utf-8"))
# (a file that isn't what this knows leaves the one there as it is)
assert catalog["schema"] == 1 and len(catalog["apps"]) > 5 and all(a["id"] and a["name"] for a in catalog["apps"])


def full(app, base):
    """its pictures by their whole address: they are not beside this catalog"""
    at = lambda p: p if "://" in p else base + p
    return dict(app, icon=at(app["icon"]), screenshots=[at(p) for p in app.get("screenshots", ())])


# the name it had until 2.9.4: the Store removes only what its catalog has, so it stays in there for those who have it
old = json.load(open(os.path.join(ROOT, "store", "renamed.json"), encoding="utf-8"))
apps = [full(a, BANANA) for a in catalog["apps"] if a["id"] not in (own["id"], old["id"])]
HOME = "https://raw.githubusercontent.com/%s/main/store/" % own["release"]["github"]
mine = full(own, HOME)
# where this version is, outright: the Store then needn't look it up at GitHub, which answers only 60 times an hour to
# one connection, and one refresh of the Store asks for each of the other apps
rel, version = own["release"], open(os.path.join(ROOT, "VERSION")).read().strip()
asset = rel["asset"].replace("{version}", version)
try:
    with open(os.path.join(ROOT, "store", asset), "rb") as f:
        data = f.read()
    # what is new in it, which the Store shows by an update: store/notes.md, "# version" and then the release's notes
    head, _, notes = open(os.path.join(ROOT, "store", "notes.md"), encoding="utf-8").read().partition("\n")
    if head.strip() != "# " + version or not notes.strip():
        sys.exit("store/notes.md isn't about %s: write what is new in it there first" % version)
    mine["release"] = {"url": "https://github.com/%s/releases/download/%s%s/%s" % (rel["github"], rel["tag_prefix"], version, asset),
                       "version": version, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "notes": notes.strip()}
except FileNotFoundError:       # (at GitHub, once a day: the package isn't in the repository, so what the catalog says of it stays)
    with open(os.path.join(ROOT, "store", "catalog.json"), encoding="utf-8") as f:
        mine["release"] = next(a["release"] for a in json.load(f)["apps"] if a["id"] == own["id"])
    if mine["release"]["version"] != version:
        sys.exit("The catalog has %s, not %s: tools/store.py first" % (mine["release"]["version"], version))
catalog = dict(catalog, apps=[mine] + apps + [full(old, HOME)])
with open(os.path.join(ROOT, "store", "catalog.json"), "w", encoding="utf-8") as f:
    f.write(json.dumps(catalog, indent=1, ensure_ascii=False) + "\n")
print(len(apps), "apps of Banana OS's, and", own["name"])
