"""CPU step: compare methods on the dev split only. Tuning numbers, not results."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from patram_trust.decide import DESCRIPTIONS, METHODS
from patram_trust.metrics import flatten, pick_threshold, summarise
from patram_trust.schemas import SCHEMAS

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--data", choices=["gst", "cord"], default="gst")
    ap.add_argument("--target", type=float, default=0.0)
    a = ap.parse_args()
    with open(f"{a.results}/{a.data}_dev.jsonl") as fh:
        rows = [json.loads(line) for line in fh]
    schema = SCHEMAS[rows[0]["schema"]]
    for m in METHODS:
        items = flatten(rows, schema, m)
        t = 0.0 if m == "raw" else pick_threshold(items, a.target)
        s = summarise(items, t)
        print(f"{DESCRIPTIONS[m]:<42} accepted {s['accepted_share']:6.1%}  wrong {s['silent_errors']:>3}"
              f"  error {s['error_rate']:5.1%}  threshold {t:.4f}")
    raw = flatten(rows, schema, "raw")
    print()
    for c in dict.fromkeys(i["condition"] for i in items):
        r = summarise([i for i in raw if i["condition"] == c], 0.0)
        s = summarise([i for i in items if i["condition"] == c], t)
        print(f"{c:<15} raw errors {r['silent_errors']:>3}  silent errors {s['silent_errors']:>3}  accepted {s['accepted_share']:.0%}")
    print("\nWrong but accepted:")
    for i in items:
        if i["value"] is not None and i["score"] >= t and i["score"] > 0 and i["value"] != i["truth"]:
            print(f"  {i['doc']} {i['field']}: got {i['value']}, truth {i['truth']}, score {i['score']}")
