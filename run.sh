#!/bin/sh
# Launch the NCAA 2K2 recompilation from a source build.
# ./run.sh            starts the game with disc/1ST_READ.BIN
# ./run.sh <bootbin>  passes another boot binary path
cd "$(dirname "$0")" || exit 1

if [ -x "./build/ncaa2k2" ]; then
    BIN=./build/ncaa2k2
elif [ -x "./build/ncaa2k2-gl" ]; then
    BIN=./build/ncaa2k2-gl
else
    echo "no build found: build with cmake first (see README)" >&2
    exit 1
fi

export DCRECOMP_GDROM=1
export DCRECOMP_BOOT_LOADER=1
export DCRECOMP_WINDOW=1
export DCRECOMP_KEEP_SAMPLER=1
export DCRECOMP_TA_ASYNC=1
export DCRECOMP_GDI_DIR="${DCRECOMP_GDI_DIR:-$PWD/disc}"

exec_boot() {
    if [ "$#" -gt 0 ]; then
        BOOT="$1"
        shift
    else
        BOOT="disc/1ST_READ.BIN"
    fi
    exec "$BIN" "$BOOT" "$@"
}
exec_boot "$@"
