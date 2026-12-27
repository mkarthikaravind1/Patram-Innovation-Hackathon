"""Demo logic with no web framework, so another front end or a mobile app can reuse it."""
import json
import os

from patram_trust import synthetic
from patram_trust.decide import ABSTAIN, ACCEPT, DESCRIPTIONS, FINAL, REVIEW, score_fields, status
from patram_trust.metrics import flatten, pick_threshold, summarise
from patram_trust.reading import read_document
from patram_trust.schemas import GST

ROOT = os.path.join(os.path.dirname(__file__), "..")
SOURCES = ("gst_test", "gst_dev", "handwriting_styles_test", "handwritten_test", "multi_rate_test")
REPORTS = ("gst", "handwriting_styles", "multi_rate", "handwritten", "cord")


def _load(path):
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


class TrustService:
    def __init__(self, results, reader=None):
        self.reader = reader
        self.results_dir = results
        data = {s: _load(os.path.join(results, f"{s}.jsonl")) for s in SOURCES}
        self.dev = data["gst_dev"]
        if not self.dev:
            raise SystemExit(f"{results}/gst_dev.jsonl is needed to set the acceptance threshold")
        self.threshold = pick_threshold(flatten(self.dev, GST, FINAL), 0.0)
        self.measured_on = "test" if data["gst_test"] else "tuning"
        measured = data["gst_test"] or self.dev
        self.measured_pages = len(measured)
        self.items = {m: flatten(measured, GST, m) for m in ("raw", FINAL)}
        self.rows = {r["id"]: r for r in measured + data["handwriting_styles_test"] + data["handwritten_test"] + data["multi_rate_test"]}

    def samples(self):
        return [{"id": i, "group": "handwriting" if i.startswith(("style_", "hand_")) else r["condition"]}
                for i, r in self.rows.items()]

    def image(self, sample_id):
        if sample_id not in self.rows:
            raise KeyError(sample_id)
        for folder in ("handwriting_styles", "handwritten"):
            path = os.path.join(ROOT, folder, f"{sample_id}.jpg")
            if os.path.exists(path):
                from PIL import Image
                return Image.open(path).convert("RGB")
        if sample_id.startswith("multi-"):
            return next(p["image"] for p in synthetic.multi_rate(int(sample_id[-2:]) + 1) if p["id"] == sample_id)
        split, condition, layout, n = sample_id.split("-")
        return synthetic.make_invoice((0 if split == "dev" else 100_000) + int(n), condition, layout)[0]

    def sample(self, sample_id, threshold):
        row = self.rows[sample_id]
        return self._result(row["reads"], threshold, GST.normalise(row["truth"]))

    def read(self, image, threshold):
        return self._result(read_document(self.reader, image, GST), threshold)

    def _result(self, reads, threshold, truth=None):
        first = GST.normalise(reads["a"]["values"])
        fields = []
        for f, i in score_fields(reads, GST).items():
            row = {"field": f, "value": i["value"], "status": status(i, threshold), "score": i["score"],
                   "reasons": i["reasons"], "first_read": first[f]}
            if truth is not None:
                row["truth"] = truth[f]
            fields.append(row)
        warning = None
        if not any("rule check: pass" in r["reasons"] for r in fields):
            no_gstin = not any(first[f] for f in ("seller_gstin", "buyer_gstin"))
            warning = ("No GSTIN was found, so this may not be a GST invoice. " if no_gstin else "") + \
                "Nothing on this page could be verified, so every value needs your check."
        return {"warning": warning, "fields": fields, "counts": {s: sum(r["status"] == s for r in fields) for s in (ACCEPT, REVIEW, ABSTAIN)}}

    def tradeoff(self, threshold):
        keep = ("accepted_share", "person_share", "silent_errors", "accepted", "fields")
        pick = lambda s: {k: s[k] for k in keep}
        return {"full": pick(summarise(self.items[FINAL], threshold)), "raw": pick(summarise(self.items["raw"], 0.0)),
                "pages": self.measured_pages, "measured_on": self.measured_on}

    def results(self):
        """Numbers for the Results page, read from the reports that scripts/evaluate.py writes."""
        out = []
        for name in REPORTS:
            path = os.path.join(self.results_dir, f"{name}_report.json")
            if not os.path.exists(path):
                continue
            with open(path) as fh:
                r = json.load(fh)
            out.append({"name": name, "test_pages": r["test_pages"], "raw": r["methods"]["raw"], "full": r["methods"][FINAL],
                        "steps": [{"label": DESCRIPTIONS[m], "accepted_share": s["accepted_share"], "silent_errors": s["silent_errors"]}
                                  for m, s in r["methods"].items()],
                        "conditions": [{"name": c, "raw_errors": s["raw"]["silent_errors"], "accepted_share": s["full"]["accepted_share"],
                                        "silent_errors": s["full"]["silent_errors"]} for c, s in r["conditions"].items()]})
        return out

    @staticmethod
    def check(values):
        clean = GST.normalise(values)
        return {"values": clean, "rules": GST.rules(clean)}
