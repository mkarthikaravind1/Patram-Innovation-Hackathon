import json
import os
import random
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]
from evaluate import evaluate, load
from read_dataset import load_done, run

from patram_trust import cord, handwritten, synthetic
from patram_trust.decide import decide, score_fields, status
from patram_trust.metrics import pick_threshold
from patram_trust.reading import parse, parse_tax_lines, prompt_tax_lines, read_document
from patram_trust.schemas import CORD, GST, cord_rules, fix_gstin_shapes, norm_money, valid_gstin


class FakeReader:
    """Simulates a model that sometimes swaps a character. Checks code paths only, not real accuracy."""

    def __init__(self, truth, error_rate=0.0, seed=0):
        self.truth, self.rate, self.rng = truth, error_rate, random.Random(seed)

    def read(self, image, prompt):
        as_json = "JSON" in prompt
        text, spans = "", []
        for f in [f for f in self.truth if f in prompt]:
            v, p = self.truth[f], self.rng.uniform(0.7, 1)
            if v and self.rng.random() < self.rate:
                i = self.rng.randrange(len(v))
                v, p = v[:i] + self.rng.choice("0123456789") + v[i + 1:], self.rng.uniform(0.2, 0.9)
            piece = (f'"{f}": ' + json.dumps(v) + ",\n") if as_json else f"{f}: {v or 'null'}\n"
            spans.append((len(text), len(text) + len(piece), p))
            text += piece
        return text, spans


def test_gstin():
    assert valid_gstin("27AAPFU0939F1ZV")
    assert not valid_gstin("27AAPFU0939F1ZW")
    assert not valid_gstin("33GGZXPP8864R1Z9")


def test_every_single_character_error_in_a_gstin_is_caught():
    g = synthetic.fake_gstin(random.Random(1), "33")
    for i in range(15):
        for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            assert c == g[i] or not valid_gstin(g[:i] + c + g[i + 1:])


def test_parse_formats():
    f = ["invoice_no", "total", "igst"]
    a = parse('```json\n{"invoice_no": "A/1", "total": "1,200.00", "igst": null}\n```', f)
    b = parse("invoice_no: A/1\ntotal: 1,200.00\nigst: null", f)
    c = parse('{"invoice_no": "A/1", "total": 1200.00, "igst": null}', f)
    for r in (a, b, c):
        v = {k: x[0] for k, x in r.items()}
        assert v["invoice_no"] == "A/1" and v["igst"] == "null" and v["total"].replace(",", "") == "1200.00"


def test_confidence_covers_the_whole_value_only():
    for text in ('{"invoice_no": "A/1", "total": "51.80"}', '{"invoice_no": "A/1", "total": 51.80, "igst": null}',
                 "invoice_no: A/1\ntotal: 51.80\nigst: null"):
        _, start, end = parse(text, ["total"])["total"]
        assert text[start:end].strip('"') == "51.80"


def test_perfect_reader_accepts_all_and_wrong_total_goes_to_review():
    for condition, layout in [("clean", "split"), ("clean", "boxed"), ("clean", "stacked"), ("wrong_total", "split")]:
        for seed in range(20):
            img, truth = synthetic.make_invoice(seed, condition, layout)
            out = decide(read_document(FakeReader(truth), img, GST), GST, 0.5)
            for f, r in out.items():
                money = f in ("taxable_value", "cgst", "sgst", "igst", "total")
                want = "abstain" if truth[f] is None else "review" if condition == "wrong_total" and money else "accept"
                assert r["status"] == want, (condition, f, r)


def test_doubled_letter_is_not_accepted():
    _, truth = synthetic.make_invoice(3, "clean", "split")
    bad = dict(truth, seller_gstin=truth["seller_gstin"][:6] + truth["seller_gstin"][5:])
    reads = read_document(FakeReader(bad), synthetic.Image.new("RGB", (100, 130)), GST)
    assert status(score_fields(reads, GST, "agreement")["seller_gstin"], 0.5) == "accept"
    assert decide(reads, GST, 0.5)["seller_gstin"]["status"] == "review"


def test_one_sided_null_is_reviewed():
    r = lambda v: {"values": {**{f: None for f in GST.fields}, "invoice_no": v}, "conf": {f: 0.9 for f in GST.fields}}
    out = decide({"a": r(None), "b": r("A1"), "c": {"values": {"invoice_no": None}, "conf": {"invoice_no": 0.9}}}, GST, 0.1)
    assert out["invoice_no"]["status"] == "review" and out["total"]["status"] == "abstain"


def test_cord_truth():
    g = {"gt_parse": {"sub_total": {"subtotal_price": "50.000", "tax_price": ["5.000"]}, "total": [{"total_price": "55.000"}]}}
    assert cord.truth_from(json.dumps(g)) == {"subtotal": "50.000", "tax": "5.000", "total": "55.000"}
    assert cord.truth_from('{"gt_parse": {}}') == {"subtotal": None, "tax": None, "total": None}


def test_resume_and_evaluate(tmp_path):
    class Router:
        def read(self, image, prompt):
            return self.now.read(image, prompt)

    def rows(split, n, router):
        for i, r in enumerate(synthetic.dataset(split, n)):
            router.now = FakeReader(r["truth"], 0.06, i)
            yield r

    router = Router()
    paths = {}
    for split, n in (("dev", 6), ("test", 9)):
        paths[split] = str(tmp_path / f"gst_{split}.jsonl")
        run(router, rows(split, n, router), GST, paths[split])
    total = len(load(paths["test"]))
    with open(paths["test"], "a") as fh:
        fh.write('{"id": "cut off')
    assert len(load_done(paths["test"])) == total == 81
    rep = evaluate(load(paths["dev"]), load(paths["test"]), 0.01, str(tmp_path), "gst")
    m = rep["methods"]
    assert m["full"]["error_rate"] < m["raw"]["error_rate"] and m["full"]["accepted_share"] >= m["rules"]["accepted_share"] - 0.05


def test_fields_without_rules_are_not_trusted_on_an_unreliable_page():
    """Values from the first real pilot: a blurred page where the year was misread twice."""
    a = {"invoice_no": "GST-2024-000001", "invoice_date": "2024-06-14", "seller_gstin": "33ABCDE1234F567890",
         "buyer_gstin": "29ABCDE1234F567890", "taxable_value": "62449.00", "cgst": "12449.00", "sgst": "12449.00",
         "igst": "12449.00", "total": "72549.00"}
    conf = {f: 0.5502 for f in a}
    reads = {"a": {"values": a, "conf": conf}, "b": {"values": dict(a, invoice_date="2026-06-14"), "conf": conf},
             "c": {"values": {"invoice_date": "2024-06-14"}, "conf": conf}}
    assert decide(reads, GST, 0.5)["invoice_date"]["status"] == "review"
    good = dict(a, seller_gstin="27AAPFU0939F1ZV")
    reads["a"]["values"], reads["b"]["values"] = good, dict(good, invoice_date="2026-06-14")
    assert decide(reads, GST, 0.5)["invoice_date"]["status"] == "accept"


def _reads(a, b, c=None, conf=0.8):
    wrap = lambda v: {"values": v, "conf": {f: conf for f in v}}
    return {"a": wrap(a), "b": wrap(b), "c": wrap(c or {})}


PAGE = {"invoice_no": "A1", "invoice_date": "2026-01-01", "seller_gstin": "27AAPFU0939F1ZV", "buyer_gstin": None,
        "taxable_value": "58526.00", "cgst": "1463.15", "sgst": "1463.15", "igst": None, "total": "61452.30"}


def test_gstin_shape_fix_on_pilot_values():
    for read, truth in [("33B0MXA5217Y1ZU", "33BOMXA5217Y1ZU"), ("330KQXE6959I1ZU", "33OKQXE6959I1ZU"),
                        ("33NZTXG745701ZP", "33NZTXG7457O1ZP"), ("330FFXY1858L1Z2", "33OFFXY1858L1Z2")]:
        assert fix_gstin_shapes(read) == truth
    for read in ("33EHGXL4844S1Z9", "33VGPPX1017Q1ZR", "29BVXG9768V1Z8", "33GGZXPP8864R1Z9"):
        assert fix_gstin_shapes(read) == read


def test_repeated_tax_is_settled_by_the_sum():
    out = decide(_reads(dict(PAGE, igst="1463.15"), PAGE, {"cgst": "1463.15", "igst": None}), GST, 0.5)
    assert out["igst"]["status"] == "abstain" and out["total"]["status"] == out["cgst"]["status"] == "accept"


def test_sum_never_rescues_a_printed_mismatch_or_agreed_error():
    for bad in (dict(PAGE, total="61453.90"), dict(PAGE, igst="1463.15")):
        out = decide(_reads(bad, bad, bad), GST, 0.01)
        assert {out[f]["status"] for f in ("taxable_value", "cgst", "sgst", "total")} == {"review"}


def test_valid_reread_replaces_a_failing_gstin_only_if_close():
    a = dict(PAGE, buyer_gstin="33MHKKXU3805C1ZR")
    out = decide(_reads(a, a, {"buyer_gstin": "33MHKXU3805C1ZR"}), GST, 0.76)
    assert out["buyer_gstin"]["value"] == "33MHKXU3805C1ZR" and out["buyer_gstin"]["status"] == "accept"
    out = decide(_reads(a, a, {"buyer_gstin": synthetic.fake_gstin(random.Random(5), "29")}), GST, 0.76)
    assert out["buyer_gstin"]["status"] == "review"


def test_empty_fields_do_not_set_the_threshold():
    item = lambda v, t, s: {"value": v, "truth": t, "score": s, "contested": False}
    assert pick_threshold([item("x", "y", 0.74), item(None, None, 0.75), item("z", "z", 0.86)], 0) == 0.86


def test_cord_rules():
    r = lambda s, t, x: cord_rules({"subtotal": s, "tax": t, "total": x})
    assert set(r("18181", "1818", "20000").values()) == {"pass"}
    assert r("20000", None, "20000") == {"subtotal": "fail", "tax": "unknown", "total": "unknown"}
    assert r("30000", "50000", "20000")["total"] == "fail"
    assert r("20000", "20000", "20000") == {"subtotal": "unknown", "tax": "fail", "total": "unknown"}
    assert set(r("194726", "20446", "224908").values()) == {"unknown"}


def test_handwritten_loader(tmp_path):
    head = "file," + ",".join(GST.fields)
    (tmp_path / "labels.csv").write_text(head + "\nhand_01.jpg,A1,01-02-2026,,,100.00,9.00,9.00,,118.00\nhand_02.jpg" + "," * 9 + "\n")
    synthetic.Image.new("RGB", (3000, 2000), "white").save(tmp_path / "hand_01.jpg")
    rows = list(handwritten.dataset(str(tmp_path)))
    assert len(rows) == 1 and rows[0]["image"].size == (1600, 1067)
    assert rows[0]["truth"]["buyer_gstin"] is None and rows[0]["truth"]["total"] == "118.00"


def test_thousands_separators():
    for text, want in [("2.430", "2430.00"), ("1.234.567", "1234567.00"), ("1,20,920.00", "120920.00"), ("210.00", "210.00"),
                       ("Rs. 6776.50", "6776.50"), ("12.5", "12.50"), ("2.430,50", "2430.50")]:
        assert norm_money(text) == want, text


def test_nothing_is_accepted_without_proof():
    page = {**{f: None for f in GST.fields}, "invoice_no": "008272", "total": "2.430"}
    out = decide(_reads(page, page, conf=0.99), GST, 0.5)
    assert out["total"]["value"] == "2430.00" and out["total"]["status"] == out["invoice_no"]["status"] == "review"


RAGA = {"invoice_no": "INV26", "invoice_date": "31/03/2020", "seller_gstin": "33AAAGP0685F1ZH", "buyer_gstin": "33AQZPS2365E1ZE",
        "taxable_value": "60,600.00", "cgst": "2,800.00", "sgst": "2,800.00", "igst": "1,015.00", "total": "68,230.50"}
RAGA_LINES = "CGST | 14% | 2,800.00\nSGST | 14% | 2,800.00\nCGST | 2.5% | 1,015.00\nSGST | 2.5% | 1,015.00\nROUND OFF | | 0.50"


def test_several_tax_rates_are_added_up():
    reads = _reads(RAGA, RAGA, RAGA)
    assert decide(reads, GST, 0.86)["cgst"]["status"] == "review"
    reads["d"] = {"lines": parse_tax_lines(RAGA_LINES, [(0, len(RAGA_LINES), 0.9)])}
    out = decide(reads, GST, 0.86)
    assert (out["cgst"]["value"], out["sgst"]["value"], out["igst"]["value"]) == ("3815.00", "3815.00", None)
    assert out["igst"]["status"] == "abstain" and {out[f]["status"] for f in ("cgst", "sgst", "taxable_value", "total")} == {"accept"}
    assert decide(reads, GST, 0.86, "full")["cgst"]["status"] == "review"
    reads["d"]["lines"] = reads["d"]["lines"][:3]
    assert decide(reads, GST, 0.86)["cgst"]["status"] == "review"


def test_tax_line_parsing():
    got = parse_tax_lines("- IGST | 3% | 3.00\nIGST | 12% | 60.00\nCGST | 9%\nRound Off | | -0.16\nTotal | | 968.00", [])
    assert [(l["kind"], l["amount"]) for l in got] == [("igst", 3.0), ("igst", 60.0), ("round_off", -0.16)]


def test_spaced_date():
    assert GST.normalise({"invoice_date": "23 - Jan - 2025"})["invoice_date"] == "2025-01-23"


def test_tax_prompt_has_no_example_amounts():
    """Patram copied example amounts back from unreadable pages, so the prompt must not contain any."""
    assert not any(c.isdigit() for c in prompt_tax_lines())


def test_multi_rate_truth_adds_up():
    pages = list(synthetic.multi_rate(12))
    assert {p["truth"]["igst"] is None for p in pages} == {True, False}
    for p in pages:
        assert set(GST.rules(GST.normalise(p["truth"])).values()) & {"pass", "unknown"} and "fail" not in GST.rules(GST.normalise(p["truth"])).values()


def test_impossible_dates_fail():
    for text, state in [("2025-99-99", "fail"), ("31/02/2026", "fail"), ("28/02/2026", "unknown")]:
        assert GST.rules(GST.normalise({"invoice_date": text}))["invoice_date"] == state
