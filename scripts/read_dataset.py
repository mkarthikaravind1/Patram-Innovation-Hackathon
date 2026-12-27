"""GPU step: save Patram's raw reads. Safe to stop and rerun; finished pages are skipped."""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from patram_trust import cord, handwritten, synthetic
from patram_trust.reading import read_document
from patram_trust.schemas import CORD, GST


def load_done(path):
    """Read finished rows, dropping a last line cut off by a disconnect."""
    if not os.path.exists(path):
        return set()
    good = []
    with open(path) as fh:
        for line in fh:
            try:
                good.append((json.loads(line)["id"], line))
            except json.JSONDecodeError:
                print("Dropped one incomplete row")
    with open(path + ".tmp", "w") as fh:
        fh.writelines(line for _, line in good)
    os.replace(path + ".tmp", path)
    return {i for i, _ in good}


def run(reader, rows, schema, path):
    done = load_done(path)
    with open(path, "a") as fh:
        for row in rows:
            if row["id"] in done:
                continue
            start = time.time()
            reads = read_document(reader, row["image"], schema)
            sec = round(time.time() - start, 2)
            fh.write(json.dumps({"id": row["id"], "condition": row["condition"], "schema": schema.name,
                                 "truth": row["truth"], "reads": reads, "seconds": sec}) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
            print(row["id"], sec, "s", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", choices=["gst", "cord", "handwritten", "handwriting_styles", "multi_rate"], required=True)
    ap.add_argument("--split", choices=["dev", "test"], default="test")
    ap.add_argument("--n", type=int, default=14, help="gst: pages per condition (9 conditions); cord: total pages")
    ap.add_argument("--dir", help="handwriting: folder with images and labels.csv (default: folder named like --data)")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    from patram_trust.patram import PatramReader
    os.makedirs(a.out, exist_ok=True)
    rows = {"gst": lambda: synthetic.dataset(a.split, a.n), "cord": lambda: cord.dataset(a.split, a.n),
            "multi_rate": lambda: synthetic.multi_rate(a.n),
            "handwritten": lambda: handwritten.dataset(a.dir or a.data),
            "handwriting_styles": lambda: handwritten.dataset(a.dir or a.data)}[a.data]()
    run(PatramReader(), rows, CORD if a.data == "cord" else GST, f"{a.out}/{a.data}_{a.split}.jsonl")
