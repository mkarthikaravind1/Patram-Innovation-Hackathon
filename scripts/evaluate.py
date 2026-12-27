"""CPU step: pick thresholds on dev, report on test, print tables and draw the trade-off graph."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from patram_trust.decide import DESCRIPTIONS, FINAL, METHODS
from patram_trust.metrics import flatten, pick_threshold, summarise, thresholds
from patram_trust.schemas import SCHEMAS

COLOURS = {"confidence": "#8a8f98", "agreement": "#d98324", "rules": "#3a7ca5", "full": "#1b7f5c", "complete": "#7a2f8f"}


def load(path):
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def pct(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def evaluate(dev, test, target, out, name):
    schema = SCHEMAS[test[0]["schema"]]
    report = {"target_error": target, "dev_pages": len(dev), "test_pages": len(test), "methods": {}}
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    print(f"\n{name}: {len(dev)} dev pages, {len(test)} test pages, target error {pct(target)}\n")
    print(f"{'Method':<42}{'Accepted':>10}{'To person':>11}{'Wrong':>7}{'Error':>8}{'95% upper':>11}")
    for m in METHODS:
        t = 0.0 if m == "raw" else pick_threshold(flatten(dev, schema, m), target)
        items = flatten(test, schema, m)
        s = summarise(items, t)
        report["methods"][m] = {"threshold": t, **s}
        print(f"{DESCRIPTIONS[m]:<42}{pct(s['accepted_share']):>10}{pct(s['person_share']):>11}{s['silent_errors']:>7}"
              f"{pct(s['error_rate']):>8}{pct(s['error_upper_95']):>11}")
        if m == "raw":
            ax.scatter(100 * s["person_share"], 100 * (1 - s["error_rate"]), marker="x", s=70, color="black",
                       label=DESCRIPTIONS[m], zorder=3)
        else:
            curve = [c for c in (summarise(items, x) for x in thresholds(items)) if c["accepted"]]
            ax.plot([100 * c["person_share"] for c in curve], [100 * (1 - c["error_rate"]) for c in curve],
                    color=COLOURS[m], label=DESCRIPTIONS[m])
            ax.scatter(100 * s["person_share"], 100 * (1 - s["error_rate"]), color=COLOURS[m], zorder=3)

    full = flatten(test, schema, FINAL)
    raw = flatten(test, schema, "raw")
    t = report["methods"][FINAL]["threshold"]
    report["conditions"] = {}
    print(f"\n{'Condition':<22}{'Raw errors':>12}{'Silent errors':>15}{'Accepted':>10}")
    for c in dict.fromkeys(i["condition"] for i in full):
        r = summarise([i for i in raw if i["condition"] == c], 0.0)
        s = summarise([i for i in full if i["condition"] == c], t)
        report["conditions"][c] = {"raw": r, "full": s}
        print(f"{c:<22}{r['silent_errors']:>12}{s['silent_errors']:>15}{pct(s['accepted_share']):>10}")

    report["failures"] = [i for i in full if i["value"] is not None and i["score"] >= t and i["score"] > 0
                          and i["value"] != i["truth"]]
    print(f"\nSilent errors that got through: {len(report['failures'])}")
    for i in report["failures"][:15]:
        print(f"  {i['doc']} {i['field']}: got {i['value']}, truth {i['truth']}, score {i['score']}")
    sec = sorted(r["seconds"] for r in test)
    print(f"Median seconds per page: {sec[len(sec) // 2]}")

    ax.set(xlabel="Fields sent to a person (%)", ylabel="Accuracy among accepted fields (%)", title=f"{name}: accuracy vs human review")
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(f"{out}/{name}_tradeoff.png", dpi=160)
    plt.close(fig)
    with open(f"{out}/{name}_report.json", "w") as fh:
        json.dump(report, fh, indent=1)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--target", type=float, default=0.0, help="highest acceptable error rate among accepted fields")
    a = ap.parse_args()
    found = False
    # Handwritten pages are too few to tune on, so they use the thresholds from the synthetic dev split.
    for name, tuned_on in (("gst", "gst"), ("cord", "cord"), ("handwritten", "gst"), ("handwriting_styles", "gst"), ("multi_rate", "gst")):
        dev, test = f"{a.results}/{tuned_on}_dev.jsonl", f"{a.results}/{name}_test.jsonl"
        if os.path.exists(dev) and os.path.exists(test):
            evaluate(load(dev), load(test), a.target, a.results, name)
            found = True
    if not found:
        sys.exit("No results found. Run scripts/read_dataset.py for the dev and test splits first.")
