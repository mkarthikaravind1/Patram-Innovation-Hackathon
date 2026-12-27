"""Read one image or a folder of images and print each field with its status."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PIL import Image

from patram_trust.decide import FINAL, decide
from patram_trust.images import prepare
from patram_trust.reading import read_document
from patram_trust.schemas import SCHEMAS

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--schema", choices=list(SCHEMAS), default="gst_invoice")
    ap.add_argument("--report", default="results/gst_report.json", help="report holding the tuned threshold")
    a = ap.parse_args()
    with open(a.report) as fh:
        threshold = json.load(fh)["methods"][FINAL]["threshold"]
    from patram_trust.patram import PatramReader
    reader, schema = PatramReader(), SCHEMAS[a.schema]
    paths = [a.path] if os.path.isfile(a.path) else sorted(
        os.path.join(a.path, p) for p in os.listdir(a.path) if p.lower().endswith((".png", ".jpg", ".jpeg", ".webp")))
    for p in paths:
        image = prepare(Image.open(p))
        print(json.dumps({"file": os.path.basename(p), "fields": decide(read_document(reader, image, schema), schema, threshold)}, indent=1))
