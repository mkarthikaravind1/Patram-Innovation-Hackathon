import math

from .decide import ABSTAIN, ACCEPT, score_fields, status


def upper_bound(errors, n, z=1.96):
    """Upper end of the 95% Wilson interval for an error rate."""
    if n == 0:
        return None
    p = errors / n
    return (p + z * z / (2 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def flatten(rows, schema, method):
    items = []
    for r in rows:
        truth = schema.normalise(r["truth"])
        for f, i in score_fields(r["reads"], schema, method).items():
            items.append({"doc": r["id"], "condition": r["condition"], "field": f, "truth": truth[f], **i})
    return items


def summarise(items, threshold):
    """Fields that are absent and reported absent are counted separately, so they can't inflate acceptance."""
    n = accepted = wrong = not_found = missed = 0
    for i in items:
        s = status(i, threshold)
        if s == ABSTAIN and i["truth"] is None:
            not_found += 1
            continue
        n += 1
        if s == ACCEPT:
            accepted += 1
            wrong += i["value"] != i["truth"]
        elif s == ABSTAIN:
            missed += 1
    return {"fields": n, "accepted": accepted, "silent_errors": wrong, "to_person": n - accepted,
            "accepted_share": accepted / n if n else 0.0, "person_share": 1 - accepted / n if n else 0.0,
            "error_rate": wrong / accepted if accepted else 0.0, "error_upper_95": upper_bound(wrong, accepted),
            "correctly_not_found": not_found, "abstained_but_present": missed}


def thresholds(items):
    return sorted({i["score"] for i in items if i["score"] > 0 and i["value"] is not None} | {1.01})


def pick_threshold(items, target):
    """Lowest-review threshold on the dev split whose error rate meets the target."""
    ok = [(summarise(items, t)["accepted_share"], -t) for t in thresholds(items)
          if summarise(items, t)["error_rate"] <= target]
    return -max(ok)[1]
