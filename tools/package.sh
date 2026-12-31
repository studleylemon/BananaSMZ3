#!/bin/sh
# smz3ds.zip: what goes into roms/ports on the card
set -e
cd "$(dirname "$0")/.."
T=$(mktemp -d)
mkdir "$T/smz3ds"
cp "SMZ3-DS.sh" "$T/"
cp -R smz3 README.md THIRD_PARTY.md gameinfo.xml icon.png "$T/smz3ds/"
find "$T" \( -name __pycache__ -o -name .DS_Store \) -prune -exec rm -rf {} +
rm -f smz3ds.zip
(cd "$T" && zip -qrX out.zip "SMZ3-DS.sh" smz3ds)
mv "$T/out.zip" smz3ds.zip
rm -rf "$T"
