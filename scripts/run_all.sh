#!/usr/bin/env bash
# Reads every page with Patram and prints the results. Safe to stop and rerun with the same folder.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-results_new}"
python scripts/read_dataset.py --data gst --split dev --n 6 --out "$OUT"
python scripts/read_dataset.py --data gst --split test --n 14 --out "$OUT"
python scripts/read_dataset.py --data handwriting_styles --out "$OUT"
python scripts/read_dataset.py --data multi_rate --n 12 --out "$OUT"
python scripts/read_dataset.py --data cord --split dev --n 40 --out "$OUT"
python scripts/read_dataset.py --data cord --split test --n 80 --out "$OUT"
python scripts/evaluate.py --results "$OUT"
