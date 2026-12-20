#!/usr/bin/env bash
# The whole pipeline, from the exe to the output folder. First: bash ../../../rea-setup.sh
# About 50 minutes on 2 cores; decompile.py continues where it stopped.
# PES_EXE_EXE / PES_EXE_OUTPUT / PES_EXE_WORK run it on another exe (see ../../../../new pes 2017 v5 exe/README.md);
# each exe needs its own work folder, finished batches of one exe are not valid for another.
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd)
WORK=${REA_WORK:-$HOME/pes-work}
EXE=${PES_EXE_EXE:-$WORK/game/PES2017.exe}
W=${PES_EXE_WORK:-$WORK/out}
OUT=${PES_EXE_OUTPUT:-$T/../output}
export PES_EXE_OUTPUT=$OUT
python3 "$T/inventory.py" "$EXE" "$W/inv"
python3 "$T/find_functions.py" "$EXE" "$W/inv/functions_found.tsv" "$W/inv/exports.tsv"
python3 "$T/decompile.py" "$EXE" "$W/inv/functions_found.tsv" "$W/dec" 2 1000
python3 "$T/assemble.py" "$W/dec" "$W/inv/functions_found.tsv" "$W/inv" "$OUT"
python3 "$T/check.py" "$EXE"
