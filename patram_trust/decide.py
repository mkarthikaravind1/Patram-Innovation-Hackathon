"""Turn raw reads into a value, a trust score and a status for each field. No model needed."""
from itertools import product

from .schemas import FAIL, PASS, UNKNOWN

ACCEPT, REVIEW, ABSTAIN = "accept", "review", "abstain"
METHODS = ("raw", "confidence", "agreement", "rules", "full", "complete")
FINAL = METHODS[-1]
DESCRIPTIONS = {
    "raw": "Patram alone, every answer accepted",
    "confidence": "+ token confidence",
    "agreement": "+ two prompts must agree",
    "rules": "+ GSTIN, date and total checks",
    "full": "+ enlarged re-read of doubtful fields",
    "complete": "+ tax lines added up one by one",
}


def _verified(score, rule):
    if rule == FAIL:
        return 0.0
    # Passing a rule is stronger evidence than the model's own confidence.
    return 0.9 + 0.1 * score if rule == PASS else score


def _edits(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def _reconcile(schema, value, reads):
    """If the reads disagree on amounts, use the only combination of values Patram read that adds up."""
    group = schema.sum_group
    if not group or schema.rules(value)[group[0]] == PASS:
        return None
    options = [list(dict.fromkeys(n[f] for _, n in reads if f in n)) for f in group]
    good = [dict(zip(group, combo)) for combo in product(*options)
            if all(schema.rules({**value, **dict(zip(group, combo))})[f] == PASS
                   for f, v in zip(group, combo) if v is not None) and combo[0] is not None]
    return good[0] if len(good) == 1 else None


def _from_tax_lines(schema, reads, seen):
    """Add up the listed tax lines and keep them only if taxable value + taxes + round-off equals the total exactly."""
    lines = reads.get("d", {}).get("lines", [])
    sums = {k: round(sum(l["amount"] for l in lines if l["kind"] == k), 2) for k in ("cgst", "sgst", "igst", "round_off")}
    taxes = sums["cgst"] + sums["sgst"] + sums["igst"]
    if taxes <= 0 or sums["cgst"] != sums["sgst"] or abs(sums["round_off"]) > 1:
        return None
    options = {f: {n[f] for _, n in seen if n.get(f)} for f in ("taxable_value", "total")}
    good = []
    for taxable, total in product(options["taxable_value"], options["total"]):
        try:
            if abs(float(taxable) + taxes + sums["round_off"] - float(total)) < 0.015:
                good.append((taxable, total))
        except ValueError:
            pass
    if len(good) != 1:
        return None
    conf = min(l["conf"] for l in lines)
    values = {"taxable_value": good[0][0], "total": good[0][1]}
    scores = {f: max(r["conf"][f] for r, n in seen if n.get(f) == v) for f, v in values.items()}
    for k in ("cgst", "sgst", "igst"):
        values[k], scores[k] = (f"{sums[k]:.2f}" if sums[k] else None), conf
    return values, scores


def amounts_verified(reads, schema):
    values = {f: i["value"] for f, i in score_fields(reads, schema, "full").items()}
    return schema.rules(values)[schema.sum_group[0]] == PASS


def score_fields(reads, schema, method=FINAL):
    """Return {field: {value, score, reasons}}. value None means not found; score 0 is never accepted."""
    a, b, c = reads["a"], reads["b"], reads["c"]
    na, nb = schema.normalise(a["values"]), schema.normalise(b["values"])
    checked = method in ("rules", "full", "complete")
    proved = set()
    printed = na
    if checked:
        na, nb = schema.repair(na), schema.repair(nb)
    value, score, reasons, settled = dict(na), {}, {f: [] for f in schema.fields}, set()
    for f in schema.fields:
        if na[f] != printed[f]:
            reasons[f].append("0/O or 1/I corrected by GSTIN format")
    for f in schema.fields:
        if method == "raw":
            score[f] = 1.0
        elif method == "confidence":
            score[f] = a["conf"][f]
        elif na[f] == nb[f]:
            score[f] = min(a["conf"][f], b["conf"][f])
        else:
            score[f] = 0.0
            reasons[f].append("two reads disagree")

    if method in ("full", "complete"):
        reread = c["values"]
        nc = schema.repair(schema.normalise(reread))
        for f in reread:
            if nc[f] is None:
                continue
            backers = [r["conf"][f] for r, n in ((a, na), (b, nb)) if n[f] == nc[f]]
            if backers:
                value[f], score[f] = nc[f], min(c["conf"][f], max(backers))
                reasons[f].append("confirmed by enlarged re-read")

        # A re-read that passes the check digit beats two reads that fail it, if it differs by at most two
        # characters. A bigger difference could be an invented GSTIN.
        for f in schema.repairs:
            new = nc.get(f)
            if new and value[f] and new != value[f] and _edits(new, value[f]) <= 2:
                if schema.rules(value)[f] == FAIL and schema.rules({**value, f: new})[f] == PASS:
                    value[f], score[f] = new, c["conf"][f]
                    reasons[f].append("re-read passes the check digit, first reads did not")

        seen = [(a, na), (b, nb), (c, {f: nc[f] for f in reread})]
        fixed = _reconcile(schema, value, seen)
        for f, v in (fixed or {}).items():
            if v != value[f] or score[f] == 0:
                reasons[f].append("chosen because the amounts add up")
            value[f], settled = v, settled | {f}
            if v is not None:
                score[f] = max(r["conf"][f] for r, n in seen if n.get(f, "") == v)

        listed = _from_tax_lines(schema, reads, seen) if method == "complete" and schema.sum_group else None
        if listed and schema.rules(value)[schema.sum_group[0]] != PASS:
            for f, v in listed[0].items():
                value[f], score[f] = v, listed[1][f]
                reasons[f] = ["tax lines added up one by one match the total"]
            proved = set(listed[0])
            settled |= proved

    if checked:
        rules = {**schema.rules(value), **{f: PASS for f in proved}}
        for f in schema.fields:
            score[f] = _verified(score[f], rules[f]) if score[f] > 0 else 0.0
            if rules[f] != UNKNOWN:
                reasons[f].append(f"rule check: {rules[f]}")
        passed = any(r == PASS for r in rules.values())
        if not passed and (schema.needs_proof or sum(r == FAIL for r in rules.values()) >= 2):
            # Nothing on the page could be verified, so fields without a rule of their own aren't trusted either.
            for f in schema.fields:
                if rules[f] == UNKNOWN and value[f] is not None:
                    score[f] = 0.0
                    reasons[f].append("page unreliable: no rule check passed")

    # If only one read found a value, it isn't safe to call the field missing.
    out = {}
    for f in schema.fields:
        contested = f not in settled and method not in ("raw", "confidence") and value[f] is None and (na[f] or nb[f])
        out[f] = {"value": value[f], "score": round(score[f], 4), "reasons": reasons[f], "contested": bool(contested)}
    return out


def status(item, threshold):
    if item["value"] is None:
        return REVIEW if item["contested"] else ABSTAIN
    return ACCEPT if item["score"] > 0 and item["score"] >= threshold else REVIEW


def decide(reads, schema, threshold, method=FINAL):
    items = score_fields(reads, schema, method)
    return {f: {"value": i["value"], "status": status(i, threshold), "score": i["score"], "reasons": i["reasons"]}
            for f, i in items.items()}
