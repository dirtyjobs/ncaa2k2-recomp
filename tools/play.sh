#!/bin/bash
# Human-play launcher: windowed GL, real keyboard/gamepad input, audio on.
# Keys: arrows = dpad, z=A, x=B, a=X, s=Y, Return=Start, q/w = L/R trigger.
# Usage: tools/play.sh        (runs 1 hour by default; pass --max-seconds N to shorten)
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
export DCRECOMP_GDROM=1
export DCRECOMP_BOOT_LOADER=1
export DCRECOMP_WINDOW=1
export DCRECOMP_KEEP_SAMPLER=1
export DCRECOMP_TA_ASYNC=1
export DCRECOMP_GDI_DIR="${DCRECOMP_GDI_DIR:-$ROOT/disc}"
if [ -x ./build/ncaa2k2 ]; then
    exec ./build/ncaa2k2 "$@"
fi
exec ./build/ncaa2k2-gl "$@"
