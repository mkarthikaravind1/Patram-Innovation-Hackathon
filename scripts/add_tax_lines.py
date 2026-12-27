"""GPU step: add the tax-line read to saved results where the amounts didn't add up. Keeps a .bak copy."""
import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from patram_trust import handwritten, synthetic
from patram_trust.decide import amounts_verified
from patram_trust.reading import TAX_PROMPT_VERSION, add_tax_lines
from patram_trust.schemas import GST


def upgrade(reader, path, images):
    with open(path) as fh:
        rows = [json.loads(line) for line in fh]
    if not os.path.exists(path + ".bak"):
        shutil.copy(path, path + ".bak")
    todo = {r["id"]: r for r in rows if r["reads"].get("d", {}).get("prompt") != TAX_PROMPT_VERSION and not amounts_verified(r["reads"], GST)}
    print(os.path.basename(path), "pages to read:", len(todo), flush=True)
    for item in images:
        row = todo.get(item["id"])
        if row is None:
            continue
        add_tax_lines(reader, item["image"], GST, row["reads"])
        print(item["id"], row["reads"]["d"]["text"].replace("\n", " / ")[:160], flush=True)
        with open(path + ".tmp", "w") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in rows)
        os.replace(path + ".tmp", path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    a = ap.parse_args()
    from patram_trust.patram import PatramReader
    reader = PatramReader()
    upgrade(reader, f"{a.results}/gst_dev.jsonl", synthetic.dataset("dev", 6))
    upgrade(reader, f"{a.results}/gst_test.jsonl", synthetic.dataset("test", 14))
    upgrade(reader, f"{a.results}/handwriting_styles_test.jsonl", handwritten.dataset("handwriting_styles"))
