#!/bin/bash
# Every test at once, on a computer: tests/all.sh OUT_DIR
# Each part whose needs aren't there is named and left out. In the environment:
#   SMZ3_ROMS, SMZ3_MAPS   the two games, and a folder the map maker filled
#   DRM_HEADERS            the headers tests/mock_device.c is built with (a Mac only)
#   LIVE_SEED, LIVE_PLAYERS   a seed on samus.link of one's own, for tests/live_sync.py
#   MORE_TESTS             another command to run beside them
cd "$(dirname "$0")/.." || exit 1
out=${1:?where to: a folder}; mkdir -p "$out/a" "$out/b"; rm -f "$out"/*.txt "$out/failed"
began=$SECONDS

part() {                    # name, command...
    local name=$1 t=$SECONDS; shift
    if "$@" > "$out/$name.txt" 2>&1; then echo "ok    $name, $((SECONDS - t)) s $(grep -h '^Ran\|passed,' "$out/$name.txt" | sed 's/ in .*//')"
    else echo "FAIL  $name"; echo "$name" >> "$out/failed"; grep -A14 '^FAIL\|^ERROR\|^Traceback' "$out/$name.txt" | head -40; fi
}
unit() { local name=$1; shift; part "$name" python3 -B -W ignore tests/test_companion.py "$@"; }

unit play Play & a=$!
unit hints Hints Icons Spoiler Quick & b=$!
unit title Music TitleScreen Border & c=$!
unit route Route Activity PowerBombs Eggs Statue Slopes Hairpins & d=$!
unit rest Maps Net Roms Tracker Keys Slots NewSeed Where Chests & e=$!
SMZ3_PLAYS=7 unit random1 30 Soak &             # two players at random, each with dice of their own
SMZ3_PLAYS=$RANDOM unit random2 30 Soak &
if [ -n "$LIVE_SEED" ]; then part live python3 -B tests/live_sync.py "$LIVE_SEED" "$LIVE_PLAYERS" & else echo "--    live: no LIVE_SEED"; fi
[ -n "$MORE_TESTS" ] && part more bash -c "$MORE_TESTS" &
if [ -n "$DRM_HEADERS" ]; then
    # (these measure time: once most of the others are through)
    (wait_for() { for p; do while kill -0 "$p" 2>/dev/null; do sleep .2; done; done; }
     wait_for $a $b $c $d $e
     part device1 python3 -B tests/test_device.py "$DRM_HEADERS" "$out/a" 640x480 &
     part device2 python3 -B tests/test_device.py "$DRM_HEADERS" "$out/b" 1024x768
     wait) &
else echo "--    device: no DRM_HEADERS"; fi
wait
grep -l "^FAIL\|^ERROR" "$out"/*.txt 2>/dev/null
echo "$((SECONDS - began)) s, $([ -e "$out/failed" ] && echo "FAILED: $(tr '\n' ' ' < "$out/failed")" || echo "all well")"
[ ! -e "$out/failed" ]
