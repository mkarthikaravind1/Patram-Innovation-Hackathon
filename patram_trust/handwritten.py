"""Images of handwritten or simulated-handwriting invoices with a labels.csv beside them (blank cell = not written on the page)."""
import csv
import os

from PIL import Image, ImageOps

from .schemas import GST


def dataset(folder):
    with open(os.path.join(folder, "labels.csv"), newline="", encoding="utf-8-sig") as fh:
        labels = list(csv.DictReader(fh))
    for row in labels:
        path = os.path.join(folder, row["file"])
        if not os.path.exists(path):
            print("No photo yet:", row["file"])
            continue
        image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        image.thumbnail((1600, 1600))
        yield {"id": os.path.splitext(row["file"])[0], "condition": row.get("style") or "handwritten", "image": image,
               "truth": {f: row[f].strip() or None for f in GST.fields}}
