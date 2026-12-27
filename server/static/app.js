import * as api from "./api.js";

const $ = (id) => document.getElementById(id);
const NAMES = {
  invoice_no: "Invoice number", invoice_date: "Invoice date", seller_gstin: "Seller GSTIN", buyer_gstin: "Buyer GSTIN",
  taxable_value: "Taxable value", cgst: "CGST", sgst: "SGST", igst: "IGST", total: "Total",
};
const STATUS = { accept: "Accept", review: "Review", abstain: "Not found" };
const GROUPS = {
  clean: "Clean", blur: "Blurred", skew: "Skewed", photocopy: "Photocopied", low_res: "Low resolution", missing_field: "Missing field",
  obscured: "Ink over a field", wrong_total: "Wrong total", injection: "Hidden instruction", multi_rate: "Several tax rates", handwriting: "Simulated handwriting",
};
const state = { id: null, result: null, confirmed: {}, uploaded: false, request: 0 };

const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

const PLAIN = {
  "two reads disagree": "the two reads disagree",
  "confirmed by enlarged re-read": "an enlarged re-read gave the same value",
  "rule check: pass": "passes its rule check",
  "rule check: fail": "fails its rule check",
  "page unreliable: no rule check passed": "nothing on this page could be verified",
};

function explain(row) {
  if (row.reasons.length) {
    const text = row.reasons.map((r) => PLAIN[r] || r).join("; ");
    return row.status === "review" && !/fail|disagree|verified/.test(text) ? `${text}; confidence is below the dial setting` : text;
  }
  if (row.status === "review") return "confidence is below the dial setting";
  return row.status === "abstain" ? "no value found in either read" : "both reads agree with high confidence";
}

function fieldRow(row) {
  const done = row.field in state.confirmed;
  const item = el("li", done ? "confirmed" : row.status);
  item.append(el("span", "name", NAMES[row.field]), el("span", "badge", done ? "Checked by you" : STATUS[row.status]));
  if (row.status === "review" && !done) {
    const form = el("form");
    const input = el("input");
    input.value = row.value ?? "";
    input.setAttribute("aria-label", `Correct ${NAMES[row.field]}`);
    form.append(input, el("button", "", "Confirm"));
    form.onsubmit = (event) => {
      event.preventDefault();
      confirm(row.field, input.value.trim());
    };
    item.append(form);
  } else {
    item.append(el("span", "value", (done ? state.confirmed[row.field] : row.value) || "–"));
  }
  item.append(el("span", "why", explain(row)));
  if ("truth" in row && row.first_read !== row.truth) {
    const caught = row.status !== "accept" || row.value === row.truth;
    item.append(el("span", caught ? "caught" : "missed",
      `${caught ? "Error caught" : "Error missed"}: Patram alone said ${row.first_read ?? "nothing"}, ${row.truth ? `the page says ${row.truth}` : "but it is missing or unreadable on the page"}`));
  }
  return item;
}

function render() {
  const { fields, counts } = state.result;
  $("fields").replaceChildren(...fields.map(fieldRow));
  $("counts").replaceChildren(...Object.keys(STATUS).map((s) => el("span", s, `${counts[s]} ${STATUS[s].toLowerCase()}`)));
  $("message").textContent = state.result.warning || "";
  $("save").disabled = fields.some((r) => r.status === "review" && !(r.field in state.confirmed));
}

const verified = () =>
  Object.fromEntries(state.result.fields.map((r) => [r.field, r.field in state.confirmed ? state.confirmed[r.field] || null : r.value]));

const report = () => {
  const values = verified();
  return Object.fromEntries(state.result.fields.map((r) => [r.field, {
    value: values[r.field],
    checked_by: r.field in state.confirmed ? "person" : "system",
    system_status: r.status,
    patram_first_read: r.first_read,
  }]));
};

async function confirm(field, value) {
  const { rules } = await api.check({ ...verified(), [field]: value });
  const isGstin = field.endsWith("gstin");
  if (value && isGstin && rules[field] === "fail" && !window.confirm("This GSTIN fails its check digit. Keep it anyway?")) return;
  state.confirmed[field] = value;
  render();
}

function show(result) {
  state.result = result;
  render();
}

async function openSample(id) {
  const request = ++state.request;
  Object.assign(state, { id, confirmed: {}, uploaded: false });
  $("page").src = api.imageUrl(id);
  $("source").textContent = "Made-up invoice, saved Patram read";
  $("message").textContent = "";
  const result = await api.sample(id, $("dial").value);
  if (request === state.request) show(result);
}

async function openUpload(file) {
  const request = ++state.request;
  Object.assign(state, { id: null, confirmed: {}, uploaded: true, file });
  $("page").src = URL.createObjectURL(file);
  $("source").textContent = "Your image, read live";
  $("fields").replaceChildren();
  $("counts").replaceChildren();
  $("save").disabled = true;
  $("message").textContent = "Patram is reading the page two or three times. This takes about 30 seconds.";
  try {
    const result = await api.read(file, $("dial").value);
    if (request !== state.request) return;
    $("message").textContent = "";
    show(result);
  } catch (error) {
    if (request === state.request) $("message").textContent = error.message;
  }
}

async function moveDial() {
  const threshold = $("dial").value;
  const t = await api.tradeoff(threshold);
  if (threshold !== $("dial").value) return;
  const set = t.measured_on === "test" ? "test pages never used for tuning" : "tuning pages";
  $("dialText").textContent = Number(threshold) === state.recommended ? "recommended setting" : "";
  $("tradeoff").textContent = `At this setting, on ${t.pages} ${set}: ${Math.round(100 * t.full.accepted_share)}% of fields accepted, ` +
    `${t.full.silent_errors} wrong among them. Patram alone: ${t.raw.silent_errors} wrong.`;
  if (state.id) {
    const id = state.id;
    const result = await api.sample(id, threshold);
    if (id === state.id && threshold === $("dial").value) show(result);
  }
}

function download() {
  const link = el("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(report(), null, 2)], { type: "application/json" }));
  link.download = "invoice_verified.json";
  link.click();
  URL.revokeObjectURL(link.href);
}

async function start() {
  const info = await api.info();
  state.recommended = Math.round(info.threshold / 0.005 + 0.499) * 0.005;
  state.recommended = Number(state.recommended.toFixed(3));
  $("dial").value = state.recommended;
  const groups = Map.groupBy ? Map.groupBy(info.samples, (s) => s.group) : info.samples.reduce((m, s) => m.set(s.group, [...(m.get(s.group) || []), s]), new Map());
  for (const [group, samples] of groups) {
    const box = el("optgroup");
    box.label = GROUPS[group] || group;
    samples.forEach((s, n) => box.append(new Option(`${box.label} ${n + 1}`, s.id)));
    $("sample").append(box);
  }
  if (!info.uploads) $("uploadLabel").hidden = true;
  $("sample").onchange = (event) => openSample(event.target.value);
  $("upload").onchange = (event) => event.target.files[0] && openUpload(event.target.files[0]);
  $("dial").oninput = moveDial;
  $("save").onclick = download;
  await openSample($("sample").value);
  await moveDial();
}

start().catch((error) => { $("message").textContent = error.message; });
