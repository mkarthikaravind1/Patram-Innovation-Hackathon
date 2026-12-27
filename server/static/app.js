import * as api from "./api.js";

const $ = (id) => document.getElementById(id);
// Shown as cards on the start page: sample name and what to expect. The first two are the main demonstration.
const PRIMARY = ["Clean 2", "Blurred 8"];
const FEATURED = {
  "Clean 2": "A clear page with one misread GSTIN", "Blurred 8": "An out-of-focus photo", "Photocopied 1": "A poor, noisy photocopy",
  "Ink over a field 1": "Part of the page is covered", "Simulated handwriting 1": "Handwriting-style text", "Several tax rates 1": "More than one GST rate",
};
const REPO = "https://github.com/mkarthikaravind1/Patram-Innovation-Hackathon";
const NAMES = {
  invoice_no: "Invoice number", invoice_date: "Invoice date", seller_gstin: "Seller GSTIN", buyer_gstin: "Buyer GSTIN",
  taxable_value: "Taxable value", cgst: "CGST", sgst: "SGST", igst: "IGST", total: "Total",
};
const STATUS = { accept: "Accept", review: "Review", abstain: "Not found" };
const GROUPS = {
  clean: "Clean", blur: "Blurred", skew: "Skewed", photocopy: "Photocopied", low_res: "Low resolution", missing_field: "Missing field",
  obscured: "Ink over a field", wrong_total: "Wrong total", injection: "Hidden instruction", multi_rate: "Several tax rates", handwriting: "Simulated handwriting",
};
const TEST_SETS = {
  gst: "Synthetic GST invoices", handwriting_styles: "Simulated handwriting", multi_rate: "Several tax rates",
  handwritten: "Handwritten invoices", cord: "CORD receipts (public)",
};
// drafts: typed but not confirmed. warned: a GSTIN that failed its check and is waiting for a decision.
const fresh = () => ({ confirmed: {}, drafts: {}, warned: {}, open: new Set(), result: null });
const state = { id: null, samples: [], request: 0, names: {}, ...fresh() };

const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};
const button = (text, onclick, className) => {
  const node = el("button", className, text);
  node.type = "button";
  node.onclick = onclick;
  return node;
};
const percent = (x) => (x === null ? "–" : `${(100 * x).toFixed(1)}%`);
const fail = (error) => { $("message").textContent = error.message; };
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

// Rupee amounts get Indian digit grouping (1,23,456.00) on screen only.
const pretty = (field, value) => /^\d+\.\d\d$/.test(value) && !/invoice|gstin/.test(field)
  ? value.replace(/^\d+/, (n) => n.replace(/(\d)(?=(\d\d)+\d$)/g, "$1,")) : value;

const PLAIN = {
  "two reads disagree": "Patram read this twice and got different answers",
  "confirmed by enlarged re-read": "a closer look gave the same answer",
  "re-read passes the check digit, first reads did not": "a closer look gave a GSTIN that passes its check digit",
  "0/O or 1/I corrected by GSTIN format": "a mixed-up 0/O or 1/I was corrected",
  "page unreliable: no rule check passed": "nothing on this page could be verified",
};

function plain(field, reason) {
  const kind = field.endsWith("gstin") ? "gstin" : field === "invoice_date" ? "date" : "amount";
  if (reason === "rule check: pass") return { gstin: "the format and check digit pass", date: "the date format passes", amount: "the amounts add up" }[kind];
  if (reason === "rule check: fail") return { gstin: "this GSTIN fails its check", date: "this is not a valid date", amount: "the amounts do not add up" }[kind];
  return PLAIN[reason] || reason;
}

function explain(row) {
  const parts = row.reasons.map((r) => plain(row.field, r));
  if (row.status === "review" && !row.reasons.some((r) => /fail|disagree|unreliable/.test(r))) parts.push("confidence is below the dial setting");
  if (parts.length) return parts.join("; ");
  return row.status === "abstain" ? "no value found on the page" : "Patram read this twice and got the same answer";
}

const sentence = (text) => text[0].toUpperCase() + text.slice(1) + ".";

function summarise(fields) {
  const misread = fields.filter((r) => r.first_read !== r.truth);
  const slipped = fields.filter((r) => r.status === "accept" && r.value !== r.truth).length;
  const fixed = misread.filter((r) => r.status === "accept" && r.value === r.truth).length;
  const first = misread.length ? `Patram got ${misread.length} of ${fields.length} fields wrong here.` : `Patram got all ${fields.length} fields right here.`;
  if (slipped) return `${first} ${slipped} wrong ${slipped === 1 ? "answer was" : "answers were"} accepted.`;
  if (!misread.length) {
    const n = fields.filter((r) => r.status === "review").length;
    return `${first} ${n ? `${n} still ${n === 1 ? "needs" : "need"} your review.` : "None need your review."}`;
  }
  if (misread.length === 1) return `${first} ${fixed ? "It was corrected automatically." : "It was not accepted."}`;
  return `${first} None were accepted${fixed ? `, and ${fixed} ${fixed === 1 ? "was" : "were"} corrected automatically` : ""}.`;
}

function truthNote(row) {
  const { field } = row;
  const missed = row.status === "accept" && row.value !== row.truth;
  if (!("truth" in row) || (!missed && row.first_read === row.truth)) return null;
  const said = row.first_read === null ? "nothing" : pretty(field, row.first_read);
  return el("span", `note ${missed ? "missed" : "caught"}`,
    `${missed ? "Error missed" : "Error caught"}: Patram alone said ${said}, ${row.truth ? `the page says ${pretty(field, row.truth)}` : "but it is missing or unreadable on the page"}.`);
}

function valueText(field, value) {
  return el("span", field.endsWith("gstin") ? "value code" : "value", (value && pretty(field, value)) || "–");
}

const extracted = (row) => el("span", "note", `Extracted value: ${row.value === null ? "nothing" : pretty(row.field, row.value)}`);

// A field the person must look at: a correction box, or the value they confirmed.
function checkCard(row) {
  const { field } = row;
  const done = field in state.confirmed;
  const item = el("li", done ? "confirmed" : "review");
  const top = el("div", "top");
  item.append(top);
  if (done) {
    top.append(el("span", "name", NAMES[field]), el("span", "badge confirmed", "Checked by you"));
    const line = el("div", "top");
    line.append(valueText(field, state.confirmed[field]), button("Change", () => reopen(field), "link"));
    item.append(line);
    if (state.confirmed[field] !== (row.value ?? "")) item.append(extracted(row));
    // The known answer is shown only now, so it can't influence the person's check.
    const note = truthNote({ ...row, status: "review" });
    if (note) item.append(note);
    return item;
  }
  const label = el("label", "", NAMES[field]);
  label.htmlFor = `input-${field}`;
  top.append(label, el("span", "badge review", STATUS.review));
  const form = el("form");
  const input = el("input", field.endsWith("gstin") ? "code" : "");
  input.id = `input-${field}`;
  input.value = state.drafts[field] ?? row.value ?? "";
  input.autocomplete = "off";
  input.spellcheck = false;
  const original = extracted(row);
  const compare = () => { original.hidden = input.value.trim() === (row.value ?? ""); };
  compare();
  input.oninput = () => {
    state.drafts[field] = input.value;
    compare();
    // The warning and its override belong to the value that was checked, not to the one being typed.
    delete state.warned[field];
    $(`warn-${field}`)?.remove();
  };
  const submit = el("button", "", "Confirm");
  submit.setAttribute("aria-label", `Confirm ${NAMES[field]}`);
  form.append(input, submit);
  form.onsubmit = (event) => {
    event.preventDefault();
    confirm(field, input.value.trim()).catch(fail);
  };
  item.append(form, original);
  if (field in state.warned) {
    const warn = el("span", "note warn", `${state.warned[field].text} `);
    warn.id = `warn-${field}`;
    warn.setAttribute("role", "alert");
    warn.append(button("Keep it anyway", () => accept(field, state.warned[field].value), "link"));
    item.append(warn);
  }
  item.append(el("span", "note", sentence(explain(row))));
  return item;
}

// A field that needs nothing: one line that opens to show the reason.
function restRow(row) {
  const { field } = row;
  const item = el("li");
  const details = el("details");
  const line = el("summary");
  line.append(el("span", "name", NAMES[field]), valueText(field, row.value), el("span", `badge ${row.status}`, STATUS[row.status]));
  details.append(line, el("span", "note", sentence(explain(row))));
  const note = truthNote(row);
  const missed = note?.classList.contains("missed");
  if (note && !missed) details.append(note);
  details.open = state.open.has(field);
  details.ontoggle = () => (details.open ? state.open.add(field) : state.open.delete(field));
  item.append(details);
  if (missed) {
    note.append(" Known only because this sample comes with its correct answers.");
    item.append(note);
  }
  return item;
}

function render() {
  const { fields, counts, warning } = state.result;
  // A confirmed field stays in the check list even if the dial would now accept it, so the value shown is the one downloaded.
  const flagged = fields.filter((r) => r.status === "review" || r.field in state.confirmed);
  const rest = fields.filter((r) => !flagged.includes(r));
  const count = (list, status) => list.filter((r) => r.status === status).length;
  const left = flagged.filter((r) => !(r.field in state.confirmed)).length;
  $("toCheck").replaceChildren(...flagged.map(checkCard));
  $("rest").replaceChildren(...rest.map(restRow));
  $("restBox").hidden = !rest.length;
  $("headlineText").textContent = left ? `${plural(left, "field needs", "fields need")} your check` : "Ready to download";
  $("headline").classList.toggle("ready", !left);
  $("headlineHelp").textContent = left ? `Compare with the invoice, correct it if needed, then press Confirm.`
    : `${count(rest, "accept")} accepted, ${flagged.length} checked by you, ${count(rest, "abstain")} not found.`;
  $("progressBox").hidden = !flagged.length;
  $("progress").max = flagged.length || 1;
  $("progress").value = flagged.length - left;
  $("progressText").textContent = `${flagged.length - left} of ${flagged.length} checked`;
  $("dialEffect").textContent = `This invoice at this setting: ${counts.accept} ${STATUS.accept}, ${counts.review} ${STATUS.review}, ${counts.abstain} ${STATUS.abstain}.`;
  $("summary").textContent = fields.every((r) => "truth" in r) ? summarise(fields) : "";
  $("summaryNote").hidden = !$("summary").textContent;
  $("message").textContent = warning || "";
  $("save").disabled = left > 0;
  $("saveNote").textContent = left ? `Available after you confirm ${plural(left, "more field", "more fields")}.` : "All checks are done.";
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
  const request = state.request;
  const { values, rules } = await api.check({ ...verified(), [field]: value });
  if (request !== state.request) return;
  const input = $(`input-${field}`);
  if (input && input.value.trim() !== value) return; // edited while the check was running
  if (value && field.endsWith("gstin") && rules[field] === "fail") {
    const same = values.seller_gstin === values.buyer_gstin;
    state.drafts[field] = value;
    state.warned[field] = { value, text: same ? "Seller and buyer GSTIN are the same." : "This GSTIN fails its check digit." };
    render();
    $(`input-${field}`)?.focus();
    return;
  }
  accept(field, value);
}

function accept(field, value) {
  state.confirmed[field] = value;
  delete state.drafts[field];
  delete state.warned[field];
  render();
  ($("toCheck").querySelector("form input") || $("save")).focus();
}

function reopen(field) {
  state.drafts[field] = state.confirmed[field];
  delete state.confirmed[field];
  render();
  $(`input-${field}`)?.focus();
}

function show(result) {
  state.result = result;
  render();
}

function openPage(id, name, source, url) {
  Object.assign(state, { id, ...fresh() });
  $("page").src = $("fullSize").href = url;
  $("page").alt = `Invoice being checked: ${name}`;
  $("sampleName").textContent = name;
  $("source").textContent = source;
  for (const part of ["message", "summary", "saveNote", "headlineText", "headlineHelp", "dialEffect"]) $(part).textContent = "";
  for (const list of ["toCheck", "rest"]) $(list).replaceChildren();
  $("restBox").hidden = $("progressBox").hidden = $("summaryNote").hidden = $("save").disabled = true;
  togglePage(true);
  return ++state.request;
}

// Small screens only: the invoice can be folded away to leave more room for the fields.
function togglePage(open) {
  document.body.classList.toggle("page-hidden", !open);
  $("pageToggle").setAttribute("aria-expanded", open);
  $("pageToggle").textContent = open ? "Hide invoice" : "Show invoice";
}

async function openSample(id) {
  const request = openPage(id, state.names[id], "Made-up invoice, saved Patram read", api.imageUrl(id));
  // The dial can move while this loads, so ask again until the answer matches it.
  let threshold, result;
  do {
    threshold = $("dial").value;
    result = await api.sample(id, threshold);
    if (request !== state.request) return;
  } while (threshold !== $("dial").value);
  show(result);
}

async function openUpload(file) {
  const request = openPage("upload", "Your invoice", "Your image, read live", URL.createObjectURL(file));
  location.hash = "#invoice/upload";
  $("headlineText").textContent = "Reading your invoice";
  $("headlineHelp").textContent = "Patram reads the page two or three times. This takes about 30 seconds.";
  try {
    const result = await api.read(file, $("dial").value);
    if (request === state.request) show(result);
  } catch (error) {
    if (request !== state.request) return;
    $("headlineText").textContent = "This invoice could not be read";
    $("headlineHelp").textContent = "";
    fail(error);
  }
}

async function moveDial() {
  const threshold = $("dial").value;
  const recommended = Number(threshold) === state.recommended;
  $("dialText").hidden = !recommended;
  $("dialReset").hidden = recommended;
  const t = await api.tradeoff(threshold);
  if (threshold !== $("dial").value) return;
  const { accepted_share: accepted, person_share: person, silent_errors: wrong } = t.full;
  $("acceptedShare").textContent = percent(accepted);
  $("personShare").textContent = percent(person);
  $("acceptedBar").style.width = `${100 * accepted}%`;
  $("wrongCount").textContent = wrong;
  $("wrongText").textContent = `wrong ${wrong === 1 ? "answer" : "answers"} accepted`;
  $("dial").setAttribute("aria-valuetext", `${threshold}: ${percent(accepted)} accepted, ${percent(person)} sent to a person, ${wrong} wrong accepted`);
  $("measured").textContent = `Measured on ${t.pages} ${t.measured_on === "test" ? "test invoices" : "tuning invoices"}. ` +
    `Patram alone: ${t.raw.silent_errors} wrong.`;
  if (state.id in state.names) {
    const { id, request } = state;
    const result = await api.sample(id, threshold);
    if (request !== state.request || threshold !== $("dial").value) return;
    // Where the page scrolls, keep the dial still while the list above it changes length.
    const before = $("dialBand").getBoundingClientRect().top;
    show(result);
    scrollBy(0, $("dialBand").getBoundingClientRect().top - before);
  }
}

function download() {
  const link = el("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(report(), null, 2)], { type: "application/json" }));
  link.download = "invoice_verified.json";
  link.click();
  URL.revokeObjectURL(link.href);
}

function toggleSamples(open) {
  $("samples").hidden = !open;
  $("samplesToggle").setAttribute("aria-expanded", open);
  $("samplesToggle").textContent = open ? "Hide the full list" : `See all ${state.samples.length} samples`;
}

const visit = (id) => { location.hash = `#invoice/${id}`; };

function listSamples() {
  const groups = new Map();
  for (const s of state.samples) groups.set(s.group, [...(groups.get(s.group) || []), s.id]);
  for (const [group, ids] of groups) {
    const title = GROUPS[group] || group;
    const box = el("section", "group");
    const numbers = el("div", "numbers");
    ids.forEach((id, n) => {
      state.names[id] = `${title} ${n + 1}`;
      const b = button(n + 1, () => visit(id));
      b.setAttribute("aria-label", state.names[id]);
      numbers.append(b);
    });
    box.append(el("h3", "", title), numbers);
    $("samples").append(box);
  }
  for (const [name, text] of Object.entries(FEATURED)) {
    const id = Object.keys(state.names).find((i) => state.names[i] === name);
    if (!id) continue;
    const primary = PRIMARY.includes(name);
    const card = button("", () => visit(id), primary ? "card primary" : "card");
    const image = el("img");
    image.src = api.imageUrl(id);
    image.alt = "";
    const words = el("span", "words");
    words.append(el("b", "", name), el("span", "", text));
    if (primary) words.append(el("span", "open", "Open invoice"));
    card.append(image, words);
    $(primary ? "primary" : "featured").append(card);
  }
  toggleSamples(false);
}

function table(head, rows, finalRow) {
  const node = el("table", head.length > 5 ? "wide" : "");
  node.setAttribute("role", "table");
  const line = (cells, header) => {
    const tr = el("tr");
    tr.setAttribute("role", "row");
    cells.forEach((text, i) => {
      const cell = el(header || i === 0 ? "th" : "td", "", text);
      if (cell.tagName === "TH") cell.scope = header ? "col" : "row";
      cell.setAttribute("role", header ? "columnheader" : i === 0 ? "rowheader" : "cell");
      if (!header && i > 0) cell.dataset.label = head[i];
      tr.append(cell);
    });
    return tr;
  };
  const thead = el("thead"), tbody = el("tbody");
  thead.append(line(head, true));
  tbody.append(...rows.map((r) => line(r)));
  if (finalRow) tbody.lastChild.className = "final";
  node.append(thead, tbody);
  const wrap = el("div", "table");
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", head[0]);
  wrap.append(node);
  return wrap;
}

function part(title, text, ...content) {
  const node = el("section");
  node.append(el("h3", "", title), el("p", "", text), ...content);
  return node;
}

async function showResults() {
  const view = $("resultsView");
  const sets = await api.results();
  const link = el("a", "", "Code, data and method on GitHub");
  link.href = REPO;
  const source = el("p");
  source.append(link);
  const content = [el("h2", "", "Results"),
    el("p", "", "Thresholds were chosen on separate tuning pages. The dial does not change these numbers."), source,
    part("All test sets", "Wrong means an accepted value that does not match the page. The 95% upper bound shows how high the true error rate could plausibly be.",
      table(["Test set", "Pages", "Patram alone: wrong", "Accepted", "Sent to a person", "Wrong among accepted", "Error rate", "95% upper bound"],
        sets.map((s) => [TEST_SETS[s.name] || s.name, s.test_pages, `${s.raw.silent_errors} (${percent(s.raw.error_rate)})`, percent(s.full.accepted_share),
          percent(s.full.person_share), s.full.silent_errors, percent(s.full.error_rate), percent(s.full.error_upper_95)])))];
  const gst = sets.find((s) => s.name === "gst");
  if (gst) {
    content.push(
      part("What each step adds", `On the ${gst.test_pages} synthetic GST invoices.`,
        table(["Step", "Accepted", "Wrong among accepted"], gst.steps.map((s) => [s.label, percent(s.accepted_share), s.silent_errors]), true)),
      part("By page condition", "Poor pages are sent to a person instead of being guessed.",
        table(["Condition", "Patram alone: wrong", "Accepted", "Wrong among accepted"],
          gst.conditions.map((c) => [GROUPS[c.name] || c.name, c.raw_errors, percent(c.accepted_share), c.silent_errors]))));
  }
  view.replaceChildren(...content);
}

function route() {
  const [page, id] = location.hash.slice(1).split("/");
  const known = id in state.names || (id === "upload" && state.id === "upload");
  const view = page === "results" ? "resultsView" : page === "invoice" && known ? "checkView" : "startView";
  for (const v of ["startView", "checkView", "resultsView"]) $(v).hidden = v !== view;
  document.body.classList.toggle("checking", view === "checkView");
  const [on, off] = view === "resultsView" ? ["resultsLink", "checkLink"] : ["checkLink", "resultsLink"];
  $(on).setAttribute("aria-current", "page");
  $(off).removeAttribute("aria-current");
  scrollTo(0, 0);
  if (view === "resultsView") showResults().catch((error) => { $("resultsView").textContent = error.message; });
  if (view === "checkView") {
    if (state.id !== id) openSample(id).catch(fail);
    $("sampleName").focus({ preventScroll: true });
    document.querySelector(".page").scrollTop = document.querySelector(".answers-body").scrollTop = 0;
  }
}

function setUpUpload() {
  const panel = $("uploadPanel");
  panel.hidden = false;
  $("chooseHelp").textContent = "Upload yours or pick a sample.";
  $("upload").onchange = (event) => {
    const [file] = event.target.files;
    if (file) openUpload(file);
    event.target.value = "";
  };
  panel.ondragover = (event) => { event.preventDefault(); panel.classList.add("over"); };
  panel.ondragleave = () => panel.classList.remove("over");
  panel.ondrop = (event) => {
    event.preventDefault();
    panel.classList.remove("over");
    if (event.dataTransfer.files[0]) openUpload(event.dataTransfer.files[0]);
  };
}

async function start() {
  const info = await api.info();
  state.samples = info.samples;
  state.recommended = Math.round(info.threshold / 0.005 + 0.499) * 0.005;
  state.recommended = Number(state.recommended.toFixed(3));
  $("dial").value = state.recommended;
  listSamples();
  if (info.uploads) setUpUpload();
  $("replayNote").hidden = info.uploads;
  $("pageToggle").onclick = () => togglePage(document.body.classList.contains("page-hidden"));
  $("samplesToggle").onclick = () => toggleSamples($("samples").hidden);
  $("dial").oninput = () => moveDial().catch(fail);
  $("dialReset").onclick = () => {
    $("dial").value = state.recommended;
    $("dial").focus();
    moveDial().catch(fail);
  };
  $("save").onclick = download;
  window.onhashchange = route;
  route();
  await moveDial();
}

start().catch((error) => { $("loadError").textContent = error.message; });
