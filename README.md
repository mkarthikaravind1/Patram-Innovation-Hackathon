# Patram Trust: knowing which invoice answers to trust

Patram Innovision Hackathon, Track 3. Patram 1.5 reads an invoice, and every field comes back as **accept**, **review** or **abstain**, so uncertain answers are visible instead of silently approved.

## How it works
1. **Two reads:** Patram reads the page twice with different prompts.
2. **Confidence:** each field keeps the lowest token probability in its value.
3. **Rules:** GSTIN format and check digit, valid date, and taxable value + tax = total.
4. **Re-read:** fields that disagree or fail a rule are cropped, enlarged and read again.
5. **Tax lines:** if the amounts still don't add up, Patram lists each tax line, and the code adds them. They are used only if they match the total exactly.
6. **Decision:** a threshold tuned on the dev split decides what is accepted. A field that fails a rule is never accepted.

Patram does all the reading. The rules only judge its answers.

## Reproduce the results
No GPU needed. This recomputes every number from the saved Patram reads in `results/` and prints the tables:

```bash
pip install -r requirements.txt
python scripts/evaluate.py
```

To read all the pages again with Patram, use a GPU with 16 GB (tested on a T4 with 4-bit weights), accept the model's terms on Hugging Face, set `HF_TOKEN` and run `pip install -r requirements-gpu.txt`. This takes about 2.5 hours and writes to a new folder:

```bash
bash scripts/run_all.sh results_new
```

To read your own invoice (needs the GPU setup):

```bash
python scripts/read_one.py path/to/invoice.jpg
```

## Demo
```bash
python -m server.app          # replays saved Patram reads, no GPU needed
python -m server.app --gpu    # also reads your own images
```
Open http://127.0.0.1:8000. The trust dial changes how cautious the system is and shows the measured effect on the test pages. A person corrects only the flagged fields, then downloads the verified data. The Results tab shows the numbers from `results/*_report.json`.

To build the same page as a static site with no server, for example for Cloudflare Pages:
```bash
python scripts/build_static_demo.py    # writes demo_site/ and demo_site.zip
```
It replays the saved GST test, handwriting and multi-rate reads. The browser works out status, trade-off and GSTIN checks with the same logic as the Python code. Reading new invoices still needs the GPU server.

## Data
- **Synthetic GST invoices:** nine conditions (clean, blur, skew, photocopy, low resolution, missing field, obscured field, wrong total, injected instruction). One layout appears only in the test split. GSTINs are built so they cannot belong to a real taxpayer.
- **CORD v2** (NAVER CLOVA, CC BY 4.0): public receipt benchmark, used for evaluation only.
- **Simulated handwriting:** 24 made-up invoices rendered in 12 handwriting fonts with paper and camera effects (`handwriting_styles/`, made by `scripts/make_handwriting_styles.py`). These are not real handwriting and are reported separately.
- **Several tax rates:** 12 synthetic invoices with two or three rates and sometimes a round-off line, reported separately.

## How results are counted
- Thresholds are chosen on dev (the lowest that lets no wrong answer through there) and reported on test. What was fixed before scoring and what was added later is listed under Results.
- "To person" includes both review and abstain, except fields that are truly absent and reported absent.
- The 95% upper bound (Wilson interval, per field) shows how high the true error rate could plausibly be. Fields on one page are not fully independent, so treat it as a guide.
- On CORD, a value given where the benchmark has no label counts as wrong.

## Results
Thresholds were tuned on 54 separate pages. None of the pages below were used for tuning.

| Test set | Pages | Patram alone: wrong | Full system: accepted | Full system: wrong | Error among accepted (95% upper bound) |
|---|---|---|---|---|---|
| Synthetic GST invoices | 126 | 194 (19.5%) | 74.8% | 1 | 0.1% (0.8%) |
| Simulated handwriting | 24 | 48 (25.3%) | 76.0% | 0 | 0.0% (2.7%) |
| Several tax rates | 12 | 41 (38.0%) | 98.9% | 0 | 0.0% (4.1%) |
| CORD receipts (public) | 80 | 50 (25.3%) | 62.0% | 10 | 8.1% (14.2%) |

What each step adds, on the 126 GST invoices:

| Step | Accepted | Wrong among accepted |
|---|---|---|
| Patram alone | 100.0% | 194 |
| + token confidence | 38.7% | 0 |
| + two prompts must agree | 41.5% | 1 |
| + GSTIN, date and total checks | 65.1% | 2 |
| + enlarged re-read of doubtful fields | 72.2% | 2 |
| + tax lines added up one by one | 74.8% | 1 |

![Accuracy against human review](results/gst_tradeoff.png)

**What we learned:** trust comes from rules the document itself must satisfy, not from model confidence. GST invoices have a check digit and a sum, and errors fall to 0.1%. Receipts have only a weak sum rule, and errors stay at 8.1%.

### Known failures
- One misread GSTIN happened to pass the check digit. For random errors, about 1 in 36 would.
- On CORD, 8 of the 10 wrong answers are values Patram gave where the benchmark has no label. The other 2 are misreads.
- Heavily photocopied pages are mostly sent to a person (10.6% accepted).
- The GST invoices are synthetic and the handwriting is rendered from fonts, so real scans may behave differently.

### Changed after first scoring the test set
The first five steps were fixed before the GST test set was scored. These were added later, after trying invoices from outside our data:
- **The tax-line step**, for invoices with several tax rates. It is the last row above, so its effect can be seen separately. Its first prompt contained example amounts, and Patram copied them from unreadable pages. The prompt now has none, and all its reads were repeated.
- Nothing is accepted unless at least one rule passes on the page.
- `2.430` is read as 2,430, and `23 - Jan - 2025` is read as a date.
- Small images are enlarged before reading.
- Impossible dates such as `2025-99-99` now fail the date check.

Apart from the tax-line step, none of these changes any number above.

## Layout
- `patram_trust/`: library (schemas and rules, reading, decisions, metrics, data)
- `scripts/`: command-line steps
- `server/`: web API (`app.py`), framework-free demo logic (`service.py`) and the page (`static/`)
- `tests/`: `pip install -r requirements-dev.txt`, then `pytest`. No GPU needed; they use a simulated reader

## AI assistance
AI tools assisted with coding and documentation. Patram 1.5 does all the document reading.

## Licence
Code: MIT. Patram 1.5 weights: Apache 2.0, from `bharatgenai/Patram1.5-7B`. CORD v2: CC BY 4.0, NAVER CLOVA.
