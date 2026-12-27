"""Document types: which fields to read, how to compare them, and which rules verify them."""
import re
import string
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

CHARS = string.digits + string.ascii_uppercase
GSTIN_RE = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
DATE_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%y")
NULLS = {"", "null", "none", "n/a", "na", "-", "not found", "not present", "unreadable"}
PASS, FAIL, UNKNOWN = "pass", "fail", "unknown"


def gstin_check_digit(first14):
    total = 0
    for i, c in enumerate(first14):
        v = CHARS.index(c) * (i % 2 + 1)
        total += v // 36 + v % 36
    return CHARS[(36 - total % 36) % 36]


def valid_gstin(v):
    return bool(GSTIN_RE.fullmatch(v)) and (1 <= int(v[:2]) <= 38 or v[:2] == "97") and gstin_check_digit(v[:14]) == v[14]


def fix_gstin_shapes(v):
    """In positions that must be a letter, 0 and 1 can only be O and I, and the reverse for digits."""
    if v is None or len(v) != 15:
        return v
    to_letter, to_digit = str.maketrans("01", "OI"), str.maketrans("OI", "01")
    fixed = v[:2].translate(to_digit) + v[2:7].translate(to_letter) + v[7:11].translate(to_digit) + v[11].translate(to_letter) + v[12:]
    return fixed if valid_gstin(fixed) else v


def _is_null(v):
    return v is None or str(v).strip().lower() in NULLS


def norm_text(v):
    return None if _is_null(v) else re.sub(r"\s+", "", str(v)).upper()


def norm_gstin(v):
    return None if _is_null(v) else re.sub(r"[\s\-]", "", str(v)).upper()


def norm_date(v):
    if _is_null(v):
        return None
    s = re.sub(r"\s*([-/.])\s*", r"\1", re.sub(r"\s+", " ", str(v)).strip())
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    return s.upper()


def norm_money(v):
    if _is_null(v):
        return None
    s = str(v).replace(" ", "")
    s = re.sub(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+),(\d{2})(?!\d)", lambda m: m[1].replace(".", "") + "." + m[2], s)
    # Rupee amounts never have three decimals, so 2.430 is a thousands separator.
    s = re.sub(r"(?<![\d.,])\d{1,3}(?:\.\d{3})+(?![\d.])", lambda m: m.group(0).replace(".", ""), s)
    m = re.search(r"\d[\d,]*(?:\.\d+)?", s)
    return f"{float(m.group(0).replace(',', '')):.2f}" if m else s.upper()


def norm_digits(v):
    if _is_null(v):
        return None
    d = re.sub(r"\D", "", re.sub(r"[.,]00$", "", str(v).strip()))
    return d or str(v).strip().upper()


@dataclass(frozen=True)
class Schema:
    name: str
    document: str
    fields: dict[str, str]
    normalisers: dict[str, Callable]
    rules: Callable[[dict], dict]
    # Part of the page (top, bottom as fractions) to enlarge when a field needs another look.
    regions: dict[str, tuple[float, float]]
    # Fields whose allowed characters are fixed by position, and fields tied together by one sum.
    repairs: dict[str, Callable] = field(default_factory=dict)
    sum_group: tuple[str, ...] = ()
    # Accept nothing unless at least one rule passes, which also stops other document types.
    needs_proof: bool = False

    def repair(self, values):
        return {f: self.repairs[f](v) if f in self.repairs else v for f, v in values.items()}

    def normalise(self, raw):
        return {f: self.normalisers[f](raw.get(f)) for f in self.fields}


def _is_iso_date(v):
    try:
        return datetime.strptime(v, "%Y-%m-%d").date().isoformat() == v
    except ValueError:
        return False


def _number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def gst_rules(v):
    out = {f: UNKNOWN for f in v}
    for f in ("seller_gstin", "buyer_gstin"):
        if v[f] is not None:
            out[f] = PASS if valid_gstin(v[f]) else FAIL
    if v["seller_gstin"] and v["seller_gstin"] == v["buyer_gstin"]:
        out["seller_gstin"] = out["buyer_gstin"] = FAIL
    if v["invoice_date"] is not None and not _is_iso_date(v["invoice_date"]):
        out["invoice_date"] = FAIL

    money = ("taxable_value", "cgst", "sgst", "igst", "total")
    present = [f for f in money if v[f] is not None]
    n = {f: _number(v[f]) for f in present}
    for f in present:
        if n[f] is None:
            out[f] = FAIL
    has_tax = v["igst"] is not None or (v["cgst"] is not None and v["sgst"] is not None)
    if v["taxable_value"] is not None and v["total"] is not None and has_tax and None not in n.values():
        gap = abs(sum(n[f] for f in present if f != "total") - n["total"])
        halves_match = v["cgst"] == v["sgst"]
        # Up to Rs. 1 may be a round-off line, so it neither confirms nor rejects.
        state = PASS if gap < 0.015 and halves_match else UNKNOWN if gap <= 1 and halves_match else FAIL
        for f in present:
            out[f] = state
    return out


def cord_rules(v):
    out = {f: UNKNOWN for f in v}
    n = {f: int(v[f]) if v[f] and v[f].isdigit() else None for f in v}
    sub, tax, total = n["subtotal"], n["tax"], n["total"]
    if None not in (sub, tax, total) and abs(sub + tax - total) <= 1:
        return {f: PASS for f in v}
    if tax and total and tax >= total:
        out["tax"] = FAIL
        # Tax above the total means cash or change lines were mixed up, so the total is suspect too.
        if tax > total:
            out["total"] = FAIL
    if tax is None and sub is not None and sub == total:
        # Often the total copied into an unprinted subtotal; the numbers can't tell the two apart.
        out["subtotal"] = FAIL
    return out


GST = Schema(
    name="gst_invoice",
    document="Indian GST invoice",
    fields={"invoice_no": "invoice or bill number", "invoice_date": "invoice date",
            "seller_gstin": "GSTIN of the seller", "buyer_gstin": "GSTIN of the buyer",
            "taxable_value": "total taxable value before tax", "cgst": "CGST amount", "sgst": "SGST amount",
            "igst": "IGST amount", "total": "final invoice total"},
    normalisers={"invoice_no": norm_text, "invoice_date": norm_date, "seller_gstin": norm_gstin,
                 "buyer_gstin": norm_gstin, **{f: norm_money for f in ("taxable_value", "cgst", "sgst", "igst", "total")}},
    rules=gst_rules,
    regions={**{f: (0.0, 0.5) for f in ("invoice_no", "invoice_date", "seller_gstin", "buyer_gstin")},
             **{f: (0.35, 1.0) for f in ("taxable_value", "cgst", "sgst", "igst", "total")}},
    repairs={"seller_gstin": fix_gstin_shapes, "buyer_gstin": fix_gstin_shapes},
    sum_group=("taxable_value", "cgst", "sgst", "igst", "total"),
    needs_proof=True,
)

CORD = Schema(
    name="cord",
    document="shop receipt",
    fields={"subtotal": "subtotal amount before tax", "tax": "tax amount", "total": "final total amount"},
    normalisers={f: norm_digits for f in ("subtotal", "tax", "total")},
    rules=cord_rules,
    regions={f: (0.35, 1.0) for f in ("subtotal", "tax", "total")},
)

SCHEMAS = {s.name: s for s in (GST, CORD)}
