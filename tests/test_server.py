import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from patram_trust import synthetic
from server.app import create_app
from server.service import TrustService
from tests.test_trust import FakeReader

RESULTS = os.path.join(os.path.dirname(__file__), "..", "results")


def client(reader=None):
    return TestClient(create_app(TrustService(RESULTS, reader)))


def test_every_sample_opens():
    c = client()
    info = c.get("/api/info").json()
    assert not info["uploads"] and info["samples"]
    for s in info["samples"][::7] + info["samples"][-1:]:
        assert len(c.get(f"/api/samples/{s['id']}", params={"threshold": 0.857}).json()["fields"]) == 9
        assert c.get(f"/api/samples/{s['id']}/image").headers["content-type"] == "image/jpeg"
    assert c.get("/api/samples/nope?threshold=1").status_code == 404
    assert c.get("/").status_code == 200


def test_upload():
    image, truth = synthetic.make_invoice(1, "clean", "split")
    data = io.BytesIO()
    image.save(data, "PNG")
    c = client(FakeReader(truth))
    out = c.post("/api/read?threshold=0.5", content=data.getvalue()).json()
    assert out["counts"]["review"] == 0
    assert c.post("/api/read?threshold=0.5", content=b"not an image").status_code == 400
    assert client().post("/api/read?threshold=0.5", content=data.getvalue()).status_code == 503


def test_dial_and_check():
    c = client()
    loose, strict = (c.get(f"/api/tradeoff?threshold={t}").json()["full"] for t in (0, 0.99))
    assert loose["accepted_share"] > strict["accepted_share"]
    assert c.post("/api/check", json={"seller_gstin": "27AAPFU0939F1ZV"}).json()["rules"]["seller_gstin"] == "pass"


def test_results_come_from_the_reports():
    sets = {s["name"]: s for s in client().get("/api/results").json()}
    with open(os.path.join(RESULTS, "gst_report.json")) as fh:
        report = json.load(fh)
    assert sets["gst"]["full"] == report["methods"]["complete"] and sets["gst"]["raw"] == report["methods"]["raw"]
    assert {"gst", "cord", "handwriting_styles", "multi_rate"} <= set(sets)


def test_oversized_upload_is_refused():
    assert client(FakeReader({})).post("/api/read?threshold=0.5", content=b"0" * 15_000_001).status_code == 413
