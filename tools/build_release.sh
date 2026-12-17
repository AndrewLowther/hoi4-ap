#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/dist"

rm -rf "$OUT"
mkdir -p "$OUT"

( cd "$ROOT/apworld" && zip -q -r -X "$OUT/hoi4.apworld" hoi4 \
    -x "*/__pycache__/*" "*.pyc" "test/*" "hoi4/tools/*" )

unzip -l "$OUT/hoi4.apworld" | grep -q "hoi4/archipelago.json"

echo "Built ${NEW_VERSION:-unversioned}:"; ls -l "$OUT"