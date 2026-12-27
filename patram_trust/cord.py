"""CORD v2 receipts (public benchmark). Used for evaluation only, never for training."""
import json


def _first(node, key):
    if isinstance(node, list):
        node = node[0] if node else {}
    value = node.get(key) if isinstance(node, dict) else None
    return value[0] if isinstance(value, list) and value else value or None


def truth_from(ground_truth):
    g = json.loads(ground_truth)["gt_parse"]
    return {"subtotal": _first(g.get("sub_total"), "subtotal_price"), "tax": _first(g.get("sub_total"), "tax_price"),
            "total": _first(g.get("total"), "total_price")}


def dataset(split, limit):
    from datasets import load_dataset
    rows = load_dataset("naver-clova-ix/cord-v2", split="validation" if split == "dev" else "test")
    for n, r in enumerate(rows.select(range(min(limit, len(rows))))):
        yield {"id": f"cord-{split}-{n:03d}", "condition": "cord", "image": r["image"].convert("RGB"),
               "truth": truth_from(r["ground_truth"])}
