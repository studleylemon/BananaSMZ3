#!/bin/bash
# SMZ3-DS as an app from Banana OS's Store: its tile runs this. Games, saves and settings are in /data/smz3, the
# place the Ports version uses too, so they stay when the app is updated or removed.
cd "$(dirname "$0")" || exit 1
export SMZ3_DATA="${SMZ3_DATA:-/data/smz3}"
mkdir -p "$SMZ3_DATA"
LOG="$SMZ3_DATA/companion.log"
[ -f "$LOG" ] && mv -f "$LOG" "$LOG.old"
echo "SMZ3-DS $(cat VERSION), from the Store" > "$LOG"
# the clocks a Super Nintendo game and a port get: the Apps shelf's own ("balanced") are too slow for the game and the
# maps together. The menu puts its own back when the app ends.
banana-perf performance >> "$LOG" 2>&1
echo "clocks: $(cat /sys/devices/system/cpu/cpufreq/policy0/scaling_governor 2>/dev/null)" >> "$LOG"
exec python3 -m smz3 >> "$LOG" 2>&1
