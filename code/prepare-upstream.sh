#!/usr/bin/env bash
# Prepare the original source and stock copy from an extracted evidence archive.
set -euo pipefail
cd "$(dirname "$0")/.."
pin=2127ad480d0466d1289c1386c6cf1eb761a85c37
src=code/upstream
mkdir -p .local "$src" code/experiment
if [[ ! -d "$src/.git" ]]; then
    if [[ -n "$(find "$src" -mindepth 1 -maxdepth 1 ! -name LICENSE -print -quit)" ]]; then
        echo "Refusing to merge with a nonempty checkout" >&2
        exit 1
    fi
    test -f "$src/LICENSE"
    stage=$(mktemp -d "$PWD/.local/upstream.XXXXXX")
    git init -q "$stage"
    git -C "$stage" remote add origin https://github.com/SJTU-IPADS/Spars-artifacts.git
    git -C "$stage" fetch --depth=1 origin "$pin"
    git -C "$stage" checkout --detach "$pin"
    cmp "$stage/LICENSE" "$src/LICENSE"
    cp -a "$stage"/. "$src/"
fi
test "$(git -C "$src" rev-parse HEAD)" = "$pin"
test -z "$(git -C "$src" status --porcelain)"
if [[ ! -e code/experiment/Spars ]]; then
    tar -C "$src" --exclude=.idea --exclude=.gradle --exclude=.cxx --exclude=local.properties --exclude=build -cf - Spars | tar -C code/experiment -xf -
fi
python3 code/phase1/check_sources.py
