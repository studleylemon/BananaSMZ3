#!/bin/bash
# SMZ3-DS for Banana OS: a port, started from the Ports shelf.
cd "$(dirname "$0")/smz3ds" || exit 1
export SMZ3_DATA=/data/smz3
mkdir -p "$SMZ3_DATA"
LOG="$SMZ3_DATA/companion.log"
[ -f "$LOG" ] && mv -f "$LOG" "$LOG.old"
exec python3 -m smz3 > "$LOG" 2>&1
