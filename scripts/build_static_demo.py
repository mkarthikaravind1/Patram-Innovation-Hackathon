"""Build demo_site/ and demo_site.zip: the demo page with saved reads, for a static host such as Cloudflare Pages."""
import json
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from patram_trust.decide import score_fields
from patram_trust.schemas import GST
from server.service import TrustService

OUT = os.path.join(ROOT, "demo_site")
FORBIDDEN = re.compile(r"hf_[A-Za-z0-9]{8,}|HF_TOKEN|[A-Za-z]:\\\\?Users|/home/|/Users/|/kaggle/|import torch|cuda", re.I)


def demo_data(service):
    measured = {i["doc"] for i in service.items["raw"]}
    samples = []
    for s in service.samples():
        row = service.rows[s["id"]]
        first, truth = GST.normalise(row["reads"]["a"]["values"]), GST.normalise(row["truth"])
        fields = [{"field": f, **i, "first_read": first[f], "truth": truth[f]} for f, i in score_fields(row["reads"], GST).items()]
        samples.append({**s, "measured": s["id"] in measured, "fields": fields})
    return {"threshold": service.threshold, "measured_on": service.measured_on, "samples": samples}


def write_json(name, value):
    with open(os.path.join(OUT, "data", name), "w", encoding="utf-8") as fh:
        json.dump(value, fh, separators=(",", ":"))


def main():
    service = TrustService(os.path.join(ROOT, "results"))
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    for folder in ("data", "images"):
        os.makedirs(os.path.join(OUT, folder))
    for name in ("index.html", "style.css", "app.js"):
        shutil.copyfile(os.path.join(ROOT, "server", "static", name), os.path.join(OUT, name))
    shutil.copyfile(os.path.join(ROOT, "server", "static_demo", "api.js"), os.path.join(OUT, "api.js"))
    data = demo_data(service)
    write_json("demo.json", data)
    write_json("results.json", service.results())
    for s in data["samples"]:
        service.image(s["id"]).save(os.path.join(OUT, "images", f"{s['id']}.jpg"), "JPEG", quality=88)

    files = sorted(os.path.relpath(os.path.join(b, f), OUT).replace(os.sep, "/") for b, _, fs in os.walk(OUT) for f in fs)
    for name in files:
        if not name.endswith(".jpg"):
            with open(os.path.join(OUT, name), encoding="utf-8") as fh:
                if FORBIDDEN.search(fh.read()):
                    sys.exit(f"{name} contains a token, local path or GPU code, so no zip was made")
    with zipfile.ZipFile(OUT + ".zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name in files:
            z.write(os.path.join(OUT, name), name)
    print(f"{len(data['samples'])} samples, {len(files)} files, zip {os.path.getsize(OUT + '.zip') / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
