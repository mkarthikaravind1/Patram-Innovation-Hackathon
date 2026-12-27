"""Render made-up invoices in handwriting fonts with natural wobble, paper and camera effects. Simulated, not real writing."""
import argparse
import csv
import glob
import os
import random
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from patram_trust.schemas import GST
from patram_trust.synthetic import fake_gstin

W, H = 1200, 1500
INKS = [(25, 35, 120), (20, 20, 25), (30, 50, 150), (45, 45, 55)]
ITEMS = ["Pen", "Notebook", "Bulb", "Wire", "Rice", "Sugar", "Paint", "Brush", "Soap", "Bucket", "Cable", "Tape", "Lamp", "Fan"]


def content(rng, special):
    interstate, rate = rng.random() < 0.25, rng.choice([5, 12, 18])
    items = [(n, rng.randint(1, 12), rng.randint(2, 90) * 10) for n in rng.sample(ITEMS, rng.choice([2, 3]))]
    paise = sum(q * r for _, q, r in items) * 100
    half = round(paise * rate / 200)
    total = paise + 2 * half + (rng.choice([-1, 1]) * rng.randint(5, 40) * 100 if special == "wrong_total" else 0)
    money = lambda p: f"{p / 100:.2f}"
    truth = {"invoice_no": rng.choice(["A{}", "{}", "HW/{}"]).format(rng.randint(101, 9999)),
             "invoice_date": f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/2026",
             "seller_gstin": fake_gstin(rng, "33"), "buyer_gstin": fake_gstin(rng, "29" if interstate else "33"),
             "taxable_value": money(paise), "cgst": "" if interstate else money(half),
             "sgst": "" if interstate else money(half), "igst": money(2 * half) if interstate else "", "total": money(total)}
    if special in truth:
        truth[special] = ""
    return items, rate, truth


def font_for(path, cap_height):
    probe = ImageFont.truetype(path, 100)
    box = probe.getbbox("H")
    return ImageFont.truetype(path, round(100 * cap_height / (box[3] - box[1])))


def write(ink, font, x, y, text, rng):
    """Draw one letter at a time on the ink layer, each with its own tilt, drop and pressure."""
    slope, drop = rng.uniform(-0.012, 0.012), 0.0
    for ch in text:
        advance = font.getlength(ch)
        if ch != " ":
            pad = font.size
            tile = Image.new("L", (int(advance + 2 * pad), 3 * pad), 0)
            ImageDraw.Draw(tile).text((pad, pad), ch, font=font, fill=rng.randint(205, 255))
            tile = tile.rotate(rng.gauss(0, 1.6), resample=Image.BICUBIC)
            drop = 0.7 * drop + rng.gauss(0, 1.1)
            at = (int(x - pad), int(y - pad + drop))
            old = ink.crop((*at, at[0] + tile.width, at[1] + tile.height))
            ink.paste(Image.fromarray(np.maximum(np.asarray(old), np.asarray(tile))), at)
        x += advance + rng.gauss(0.6, 0.7)
        y += slope * advance
    return x


def page(path, items, rate, t, layout, rng):
    ink, f = Image.new("L", (W, H), 0), font_for(path, 27)
    put = lambda x, y, s: write(ink, f, x + rng.uniform(-6, 6), y, s, rng)
    step, left, y = 62, 110, 70
    put(430, y, "TAX INVOICE")
    lines = [("Seller: Sample Traders", True), ("GSTIN: " + t["seller_gstin"], True)]
    meta = [("Invoice No: " + t["invoice_no"], t["invoice_no"]), ("Date: " + t["invoice_date"], t["invoice_date"])]
    buyer = [("Buyer: Demo Stores", True), ("Buyer GSTIN: " + t["buyer_gstin"], t["buyer_gstin"])]
    for text, shown in (lines + meta + buyer if layout == 0 else meta + buyer + [("Seller: Sample Traders", True), ("Seller GSTIN: " + t["seller_gstin"], True)]):
        if shown:
            y += step
            put(left, y, text)
    y += step
    cols = (left, 480, 650, 870)
    for row in [("Item", "Qty", "Rate", "Amount")] + [(n, str(q), f"{r:.2f}", f"{q * r:.2f}") for n, q, r in items]:
        y += step
        for x, v in zip(cols, row):
            put(x, y, v)
    y += step // 2
    for label, key in [("Taxable value", "taxable_value"), (f"CGST {rate / 2:g}%", "cgst"), (f"SGST {rate / 2:g}%", "sgst"),
                       (f"IGST {rate}%", "igst"), ("Total", "total")]:
        if t[key]:
            y += step
            put(480, y, label)
            put(870, y, t[key])
    return np.asarray(ink)


def photograph(ink, rng):
    g = np.random.default_rng(rng.randint(0, 2**31))
    paper = np.full((H, W, 3), rng.choice([(250, 249, 244), (246, 243, 232), (252, 252, 252)]), np.uint8)
    if rng.random() < 0.7:
        for y in range(112, H, 62):
            cv2.line(paper, (0, y), (W, y), (185, 200, 225), 2)
        cv2.line(paper, (85, 0), (85, H), (235, 170, 170), 2)
    alpha = cv2.GaussianBlur(ink, (0, 0), 0.8)[..., None].astype(np.float32) / 255 * rng.uniform(0.82, 0.97)
    img = paper * (1 - alpha) + np.array(rng.choice(INKS), np.float32) * alpha
    j = lambda: rng.uniform(15, 60)
    dst = np.float32([[j(), j()], [W - j(), j()], [W - j(), H - j()], [j(), H - j()]])
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [W, 0], [W, H], [0, H]]), dst)
    img = cv2.warpPerspective(img.astype(np.float32), m, (W, H), flags=cv2.INTER_LINEAR, borderValue=rng.choice([(95, 75, 60), (70, 72, 78), (140, 120, 100)]))
    a, b = np.meshgrid(np.linspace(-1, 1, W, dtype=np.float32), np.linspace(-1, 1, H, dtype=np.float32))
    img *= (rng.uniform(0.84, 0.97) + rng.uniform(-0.13, 0.13) * a + rng.uniform(-0.13, 0.13) * b)[..., None]
    img = cv2.GaussianBlur(img, (0, 0), rng.uniform(0.5, 1.1)) + g.normal(0, rng.uniform(2, 5), (H, W, 1)).astype(np.float32)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonts", required=True, help="folder of handwriting .ttf files")
    ap.add_argument("--out", default="handwriting_styles")
    a = ap.parse_args()
    fonts = sorted(glob.glob(os.path.join(a.fonts, "*.ttf")))
    special = {3: "wrong_total", 8: "buyer_gstin", 13: "invoice_date", 18: "invoice_no", 20: "wrong_total"}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "labels.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, ["file", "style", *GST.fields])
        w.writeheader()
        for k in range(2 * len(fonts)):
            rng = random.Random(7000 + k)
            path = fonts[k % len(fonts)]
            style = os.path.splitext(os.path.basename(path))[0]
            items, rate, truth = content(rng, special.get(k))
            name = f"style_{k + 1:02d}_{style}.jpg"
            photograph(page(path, items, rate, truth, k // len(fonts), rng), rng).save(os.path.join(a.out, name), quality=88)
            w.writerow({"file": name, "style": style, **truth})
