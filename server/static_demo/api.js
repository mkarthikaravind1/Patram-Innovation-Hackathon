// Static version of ../static/api.js. Python saved each field's value and score in data/demo.json;
// status, warnings, trade-off and GSTIN checks are worked out here with the same logic as
// server/service.py, patram_trust/decide.py, metrics.py and schemas.py.
const load = (path) => fetch(path).then((r) => {
  if (!r.ok) throw new Error(`Could not load ${path} (${r.status})`);
  return r.json();
});
let demo;
const data = () => (demo ??= load("data/demo.json").catch((error) => { demo = undefined; throw error; }));

// decide.py: status
const status = (i, threshold) => {
  if (i.value === null) return i.contested ? "review" : "abstain";
  return i.score > 0 && i.score >= threshold ? "accept" : "review";
};

// metrics.py: summarise
function summarise(items, threshold) {
  let fields = 0, accepted = 0, wrong = 0;
  for (const i of items) {
    const s = status(i, threshold);
    if (s === "abstain" && i.truth === null) continue;
    fields += 1;
    if (s === "accept") {
      accepted += 1;
      if (i.value !== i.truth) wrong += 1;
    }
  }
  return { accepted_share: fields ? accepted / fields : 0, person_share: fields ? 1 - accepted / fields : 0, silent_errors: wrong, accepted, fields };
}

export const info = async () => {
  const d = await data();
  return { threshold: d.threshold, uploads: false, samples: d.samples.map(({ id, group }) => ({ id, group })) };
};
export const results = () => load("data/results.json");
export const imageUrl = (id) => `images/${id}.jpg`;
export const read = async () => { throw new Error("Reading new invoices needs a GPU."); };

export async function sample(id, threshold) {
  const row = (await data()).samples.find((s) => s.id === id);
  if (!row) throw new Error("Unknown sample");
  const counts = { accept: 0, review: 0, abstain: 0 };
  const fields = row.fields.map(({ contested, ...f }) => {
    const s = status({ ...f, contested }, Number(threshold));
    counts[s] += 1;
    return { ...f, status: s };
  });
  let warning = null;
  if (!fields.some((f) => f.reasons.includes("rule check: pass"))) {
    const gstin = fields.some((f) => f.field.endsWith("gstin") && f.first_read);
    warning = (gstin ? "" : "No GSTIN was found, so this may not be a GST invoice. ") +
      "Nothing on this page could be verified, so every value needs your check.";
  }
  return { warning, fields, counts };
}

export async function tradeoff(threshold) {
  const d = await data();
  const measured = d.samples.filter((s) => s.measured);
  const items = measured.flatMap((s) => s.fields);
  const raw = items.map((i) => ({ value: i.first_read, truth: i.truth, score: 1, contested: false }));
  return { full: summarise(items, Number(threshold)), raw: summarise(raw, 0), pages: measured.length, measured_on: d.measured_on };
}

// schemas.py: reading typed values. WS and \p{Nd} are what Python's \s and \d match.
const WS = "\\t-\\r\\x1c- \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const re = (source, flags = "") => new RegExp(source.replaceAll("\\s", WS).replaceAll("\\d", "\\p{Nd}"), `u${flags}`);
const TRIM = re("^[\\s]+|[\\s]+$", "g"), SPACES = re("[\\s]+", "g"), GSTIN_GAPS = re("[\\s\\-]", "g"), DATE_GAPS = re("[\\s]*([\\-/.])[\\s]*", "g");
const THOUSANDS_COMMA = re("(?<![\\d.,])(\\d{1,3}(?:\\.\\d{3})+),(\\d{2})(?!\\d)", "g");
const THOUSANDS_DOT = re("(?<![\\d.,])\\d{1,3}(?:\\.\\d{3})+(?![\\d.])", "g");
const AMOUNT = re("\\d[\\d,]*(?:\\.\\d+)?");
const NULLS = new Set(["", "null", "none", "n/a", "na", "-", "not found", "not present", "unreadable"]);
const isNull = (v) => v === null || v === undefined || NULLS.has(v.replace(TRIM, "").toLowerCase());

// Digits of other scripts sit in runs of ten, so the distance from the start of the run gives the value.
const asciiDigits = (s) => s.replace(/\p{Nd}/gu, (c) => {
  let start = c.codePointAt(0);
  if (start < 128) return c;
  const end = start;
  while (/\p{Nd}/u.test(String.fromCodePoint(start - 1))) start -= 1;
  return String((end - start) % 10);
});

const normText = (v) => (isNull(v) ? null : v.replace(SPACES, "").toUpperCase());
const normGstin = (v) => (isNull(v) ? null : v.replace(GSTIN_GAPS, "").toUpperCase());

const MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const SHORT = MONTHS.map((m) => m.slice(0, 3));
const D = "(3[01]|[12]\\d|0[1-9]|[1-9])", M = "(1[0-2]|0[1-9]|[1-9])", Y = "(\\d{4})";
const DAY_FIRST = [`${D}-${M}-${Y}`, `${D}/${M}/${Y}`, `${D}\\.${M}\\.${Y}`, `${D} (${SHORT.join("|")}) ${Y}`, `${D}-(${SHORT.join("|")})-${Y}`,
  `${D} (${MONTHS.join("|")}) ${Y}`, `${D}/${M}/(\\d{2})`, `${D}-${M}-(\\d{2})`].map((s) => re(`^${s}$`, "i"));
const YEAR_FIRST = re(`^${Y}-${M}-${D}$`);

function isoDate(year, month, day) {
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const last = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
  if (year < 1 || day > last) return null;
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function normDate(v) {
  if (isNull(v)) return null;
  const s = v.replace(SPACES, " ").replace(TRIM, "").replace(DATE_GAPS, "$1");
  let m = s.match(YEAR_FIRST);
  if (m) return isoDate(...m.slice(1).map((x) => Number(asciiDigits(x)))) ?? s.toUpperCase();
  for (const format of DAY_FIRST) {
    m = s.match(format);
    if (!m) continue;
    const name = m[2].toLowerCase();
    const month = MONTHS.findIndex((x) => x === name || x.slice(0, 3) === name) + 1 || Number(m[2]);
    const digits = asciiDigits(m[3]);
    const year = digits.length === 2 ? Number(digits) + (Number(digits) <= 68 ? 2000 : 1900) : Number(digits);
    return isoDate(year, month, Number(asciiDigits(m[1]))) ?? s.toUpperCase();
  }
  return s.toUpperCase();
}

// Python's :.2f rounds exact halves to even; toFixed rounds them up.
function twoDecimals(x) {
  if (x >= 1e21) return Number.isFinite(x) ? `${BigInt(x)}.00` : "inf";
  const half = { 0.125: "12", 0.375: "38", 0.625: "62", 0.875: "88" }[x % 1];
  return half ? `${Math.floor(x)}.${half}` : x.toFixed(2);
}

function normMoney(v) {
  if (isNull(v)) return null;
  const s = v.replaceAll(" ", "").replace(THOUSANDS_COMMA, (_, whole, paise) => `${whole.replaceAll(".", "")}.${paise}`)
    .replace(THOUSANDS_DOT, (whole) => whole.replaceAll(".", ""));
  const m = s.match(AMOUNT);
  return m ? twoDecimals(Number(asciiDigits(m[0].replaceAll(",", "")))) : s.toUpperCase();
}

const MONEY = ["taxable_value", "cgst", "sgst", "igst", "total"];
const NORMALISE = {
  invoice_no: normText, invoice_date: normDate, seller_gstin: normGstin, buyer_gstin: normGstin,
  ...Object.fromEntries(MONEY.map((f) => [f, normMoney])),
};

// schemas.py: rules
const CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
function validGstin(v) {
  if (!/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(v)) return false;
  const region = Number(v.slice(0, 2));
  if (!((region >= 1 && region <= 38) || region === 97)) return false;
  let total = 0;
  for (let i = 0; i < 14; i += 1) {
    const x = CHARS.indexOf(v[i]) * ((i % 2) + 1);
    total += Math.floor(x / 36) + (x % 36);
  }
  return CHARS[(36 - (total % 36)) % 36] === v[14];
}

function isIsoDate(v) {
  const m = v.match(/^([0-9]{4})-([0-9]{2})-([0-9]{2})$/);
  return Boolean(m) && m[2] >= "01" && m[2] <= "12" && m[3] >= "01" && isoDate(Number(m[1]), Number(m[2]), Number(m[3])) === v;
}

// Python's float() also reads these words.
const number = (v) => {
  const word = v.match(/^([+-]?)(INF|INFINITY|NAN)$/i);
  if (word) return /NAN/i.test(word[2]) ? NaN : word[1] === "-" ? -Infinity : Infinity;
  return /^[0-9]+\.[0-9]{2}$/.test(v) ? Number(v) : null;
};

// Python's sum() keeps track of rounding error, which matters when a gap is exactly one rupee.
function sum(numbers) {
  let total = 0, lost = 0;
  for (const x of numbers) {
    const next = total + x;
    lost += Math.abs(total) >= Math.abs(x) ? (total - next) + x : (x - next) + total;
    total = next;
  }
  return lost && Number.isFinite(lost) ? total + lost : total;
}

function rules(v) {
  const out = Object.fromEntries(Object.keys(v).map((f) => [f, "unknown"]));
  for (const f of ["seller_gstin", "buyer_gstin"]) if (v[f] !== null) out[f] = validGstin(v[f]) ? "pass" : "fail";
  if (v.seller_gstin && v.seller_gstin === v.buyer_gstin) out.seller_gstin = out.buyer_gstin = "fail";
  if (v.invoice_date !== null && !isIsoDate(v.invoice_date)) out.invoice_date = "fail";
  const present = MONEY.filter((f) => v[f] !== null);
  const n = Object.fromEntries(present.map((f) => [f, number(v[f])]));
  for (const f of present) if (n[f] === null) out[f] = "fail";
  const hasTax = v.igst !== null || (v.cgst !== null && v.sgst !== null);
  if (v.taxable_value !== null && v.total !== null && hasTax && !Object.values(n).includes(null)) {
    const gap = Math.abs(sum(present.filter((f) => f !== "total").map((f) => n[f])) - n.total);
    const halves = v.cgst === v.sgst;
    const result = gap < 0.015 && halves ? "pass" : gap <= 1 && halves ? "unknown" : "fail";
    for (const f of present) out[f] = result;
  }
  return out;
}

export async function check(values) {
  const clean = Object.fromEntries(Object.entries(NORMALISE).map(([f, normalise]) => [f, normalise(values[f])]));
  return { values: clean, rules: rules(clean) };
}
