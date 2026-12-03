"use strict";

const get = (id) => document.getElementById(id);
const state = {library: null, capture: null, current: null, point: null, view: "original", exchange: null, order: null};
const sourcePath = (id) => "/api/captures/" + encodeURIComponent(id);
const runPath = (id) => "/api/results/" + encodeURIComponent(id);
const scientific = (number) => {
  if (!Number.isFinite(number)) return "Unavailable";
  if (number !== 0 && (Math.abs(number) < .001 || Math.abs(number) >= 1000000)) return number.toExponential(4);
  return new Intl.NumberFormat("en", {maximumSignificantDigits: 6}).format(number);
};

async function api(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "The measurement request failed.");
  return body;
}
function send(url, body) {
  return api(url, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
}
function sendFile(url, field) {
  const input = get(field).files[0];
  if (!input) throw new Error("Select a local ZIP file.");
  const form = new FormData();
  form.append("file", input, input.name);
  return api(url, {method: "POST", body: form});
}
function status(message, error = false) {
  get("status").textContent = message;
  get("status").classList.toggle("error", error);
}
function action(id, callback, event = "click") {
  get(id).addEventListener(event, async (entry) => {
    entry.preventDefault();
    try {
      await callback(entry);
    } catch (error) {
      status(error.message, true);
    }
  });
}
function listOptions(id, choices, selected) {
  const box = get(id);
  box.replaceChildren(...choices.map(([value, title]) => new Option(title, value)));
  const preferred = String(selected);
  if (choices.some(([value]) => String(value) === preferred)) box.value = preferred;
}
function tile(name, active, callback) {
  const entry = document.createElement("button");
  entry.className = "tile";
  entry.textContent = name;
  entry.setAttribute("aria-current", active ? "true" : "false");
  entry.addEventListener("click", async () => {
    try { await callback(); } catch (error) { status(error.message, true); }
  });
  return entry;
}
function link(id, url) {
  const target = get(id);
  target.hidden = !url;
  if (url) target.href = url;
  else target.removeAttribute("href");
}

function renderLibrary() {
  const catalog = state.library;
  if (!catalog) return;
  listOptions("sample", (catalog.samples || []).map((record) => [record.id, record.title]), get("sample").value);
  const old = get("operation").value;
  listOptions("operation", (catalog.operations || []).map((record) => [record.id, record.title]), old);
  const captureId = state.capture?.id;
  const resultId = state.current?.id;
  get("captures").replaceChildren(...catalog.captures.map((item) =>
    tile(item.title, item.id === captureId, () => chooseCapture(item))));
  get("saved").replaceChildren(...catalog.saved.map((item) =>
    tile(item.label || item.operation, item.id === resultId, () => chooseSaved(item.id))));
  get("saved-count").textContent = catalog.saved.length;
  renderOrders(catalog);
  renderOperation();
}

function renderOrders(catalog) {
  const orders = catalog.work_orders || [];
  get("order-count").textContent = orders.length;
  get("orders").replaceChildren(...orders.map((item) => {
    const entry = document.createElement("button");
    entry.className = "tile";
    entry.textContent = item.label;
    entry.addEventListener("click", () => openOrder(item.id));
    return entry;
  }));
}

function orderCaptureChoices() {
  const blank = ["", "(not bound)"];
  const choices = [blank].concat((state.library.captures || []).map((item) => [item.id, item.title]));
  for (const id of ["order-face-a", "order-face-b", "order-installed-a", "order-installed-b", "edge-package"]) {
    listOptions(id, choices, get(id).value);
  }
}

async function openOrder(identity) {
  state.order = await api(runOrder(identity));
  get("order-dialog").showModal();
  orderCaptureChoices();
  const doc = state.order;
  get("order-label").value = doc.label;
  get("order-face-a").value = doc.bindings.face_a || "";
  get("order-face-b").value = doc.bindings.face_b || "";
  get("order-installed-a").value = doc.bindings.installed_a || "";
  get("order-installed-b").value = doc.bindings.installed_b || "";
  get("order-detail").hidden = false;
  get("order-title").textContent = doc.label;
  get("order-document").textContent = JSON.stringify(doc.stages, null, 2);
  get("order-status").textContent = "Reopened order " + identity;
}
const runOrder = (identity) => "/api/orders/" + encodeURIComponent(identity);

async function orderStage(path, body = {}) {
  if (!state.order || !state.order.id) throw new Error("Create or open a work order first.");
  const data = await send(runOrder(state.order.id) + path, body);
  state.order = data.document;
  get("order-document").textContent = JSON.stringify(state.order.stages, null, 2);
  get("order-status").textContent = path.slice(1) + " recomputed from the bound originals.";
  await refresh();
}

async function refresh() {
  state.library = await api("/api/library");
  renderLibrary();
}
function configureCapture(record, settings = {}) {
  state.capture = record;
  const label = record.provenance === "procedural-inert" ? "Procedural teaching observation" : "Scanner export";
  get("provenance").textContent = label + " · " + record.probe;
  get("capture-title").textContent = record.title;
  get("capture-note").textContent = record.source_note;
  listOptions("frequency", record.frequencies_ghz.map((hz) => [hz, hz + " GHz"]),
              settings.frequency_ghz ?? (record.frequencies_ghz.includes(5) ? 5 : record.frequencies_ghz[0]));
  listOptions("sweep", record.sweeps.map((name, index) => [index, name + " · " + record.sweep_direction[index]]), settings.sweep ?? 0);
  get("show-support").disabled = false;
  const base = sourcePath(record.id);
  link("original-download", base + "/original");
  link("stage-download", base + "/recorded/stage.csv");
  link("terminal-download", base + "/recorded/termination.csv");
}
function opt() {
  return state.library?.operations?.find((record) => record.id === get("operation").value);
}
function renderOperation() {
  const operation = opt();
  if (!operation) return;
  const selected = get("return-capture").value;
  const alternatives = state.library.captures.filter((record) => record.id !== state.capture?.id);
  listOptions("return-capture", alternatives.map((record) => [record.id, record.title]), selected);
  const scanner = ["source-quality", "paired-quality"].includes(operation.id);
  get("check-selection").hidden = !scanner;
  if (scanner) {
    const tools = state.library.checks.filter((entry) => entry.pair === operation.pair);
    listOptions("check-kind", tools.map((entry) => [entry.id, entry.title]), get("check-kind").value);
  }
  get("operation-hint").textContent = operation.hint;
  get("return-selection").hidden = !operation.pair;
  get("run-measure").disabled = !state.capture || (operation.pair && alternatives.length === 0);
}
function clearFinding() {
  state.current = null;
  get("show-result").disabled = true;
  get("finding-wrap").hidden = true;
  get("result-detail").hidden = true;
  get("finding-status").textContent = "";
  get("finding-name").value = "";
}
async function chooseCapture(capture) {
  configureCapture(capture);
  clearFinding();
  state.point = null;
  get("point-readout").textContent = "Select a measured cell to inspect its original reading.";
  link("patch-download", null);
  switchView("original");
  renderLibrary();
  status("Loaded original " + capture.source_sha256.slice(0,12) + ".");
}
function axes() {
  return new URLSearchParams({frequency_ghz: get("frequency").value, sweep: get("sweep").value, channel: get("channel").value});
}
function switchView(kind) {
  if ((kind === "result" && !state.current) || (kind === "support" && !state.capture)) return;
  state.view = kind;
  for (const key of ["original", "support", "result"]) get("show-" + key).setAttribute("aria-pressed", kind === key ? "true" : "false");
  get("layer").hidden = kind !== "result";
  get("marker").hidden = true;
  let path = "/preview.png";
  if (kind === "result") path = runPath(state.current.id) + "/image/" + get("layer").value;
  else if (state.capture) {
    const params = axes();
    if (kind === "support") params.set("mask", "1");
    path = sourcePath(state.capture.id) + "/preview.png?" + params.toString();
  }
  const selected = state.current?.result?.layers.find((one) => one.id === get("layer").value);
  get("legend").hidden = kind !== "result" || !selected || selected.palette === "zones";
  if (!get("legend").hidden) {
    const palettes = {
      sequential: "#101626,#293c6b,#49709b,#74babf,#d8f4da",
      diverging: "#0d6990,#41b9cf,#e0edf2,#ed8f6c,#a32e50",
      magnitude: "#101026,#3e2874,#a8457f,#f18e5e,#ffe2a2",
      gray: "#0d131f,#455065,#98a6be,#eff4fa",
      phase: "#ee7c63,#e1c468,#70c6a4,#5aa6de,#9378df,#c9619e,#ee7c63"
    };
    get("legend-low").textContent = scientific(selected.display_min);
    get("legend-high").textContent = scientific(selected.display_max) + " " + selected.unit;
    get("legend-gradient").style.background = "linear-gradient(to right," + palettes[selected.palette] + ")";
  }
  get("profile-download").hidden = kind !== "result" || selected?.width !== state.capture?.physical_grid.width ||
     selected?.height !== state.capture?.physical_grid.height;
  const image = get("scan-image");
  image.src = path;
  image.alt = kind === "result" ? get("layer").selectedOptions[0]?.textContent || "Processed scan" : "Original measured raster";
}
function showFacts(summary) {
  get("complete-facts").textContent = JSON.stringify(summary, null, 2);
  const values = Object.entries(summary).filter(([key,value]) =>
    key !== "primary_metric" && (typeof value === "number" || (typeof value === "string" && value.length < 65)));
  const items = values.slice(0,10).map(([key, value]) => {
    const card = document.createElement("div");
    card.className = "fact";
    card.textContent = key.replaceAll("_"," ");
    const reading = document.createElement("span");
    reading.textContent = typeof value === "number" ? scientific(value) : value;
    card.append(reading);
    return card;
  });
  get("key-facts").replaceChildren(...items);
}

function showFinding(data) {
  state.current = data;
  const result = data.result;
  const metric = result.summary.primary_metric;
  const base = runPath(data.id);
  get("finding-wrap").hidden = false;
  get("result-detail").hidden = false;
  get("show-result").disabled = false;
  get("metric-label").textContent = metric.label;
  get("metric-value").textContent = scientific(metric.value);
  get("metric-unit").textContent = metric.unit;
  get("finding-name").value = data.label || "";
  get("finding-status").textContent = data.status === "saved" ? "Saved with original observations." : "Preview";
  get("finding-wrap").dataset.findingId = data.id;
  listOptions("layer", result.layers.map((one) => [one.id, one.title]), result.layers[0]?.id);
  showFacts(result.summary);
  link("report-download", base + "/report.csv");
  link("values-download", base + "/values.zip");
  link("evidence-download", data.status === "saved" ? base + "/evidence.zip" : null);
  switchView("result");
}
async function chooseSaved(identity) {
  const data = await api(runPath(identity));
  const source = state.library.captures.find((item) => item.id === data.capture_id);
  if (!source) throw new Error("The saved result has no matching observation in the library.");
  configureCapture(source, data.options);
  get("operation").value = data.operation;
  get("options").value = JSON.stringify(data.options, null, 2);
  state.point = null;
  showFinding(data);
  renderLibrary();
  if (data.repeat_capture_id) get("return-capture").value = data.repeat_capture_id;
  if (data.options.check) get("check-kind").value = data.options.check;
  status("Reopened original result and observation.");
}
async function measure() {
  const chosen = opt();
  if (!state.capture || !chosen) return;
  const button = get("run-measure");
  button.disabled = true;
  status("Measuring original scanner observations…");
  try {
    const options = JSON.parse(get("options").value || "{}");
    if (!options || Array.isArray(options) || typeof options !== "object") throw new Error("Enter measurement settings as one JSON object.");
    options.frequency_ghz = Number(get("frequency").value);
    options.sweep = Number(get("sweep").value);
    if (state.point && state.view !== "result") options.point = state.point;
    if (!get("check-selection").hidden) options.check = get("check-kind").value;
    const request = {capture_id: state.capture.id, operation: chosen.id, options};
    if (chosen.pair) request.repeat_capture_id = get("return-capture").value;
    const data = await send("/api/measure", request);
    showFinding(data);
    status("Measured on retained original data.");
  } finally {
    renderOperation();
  }
}

async function inspectPixel(event) {
  if (!state.capture) return;
  const image = get("scan-image");
  if (!image.naturalWidth || !image.naturalHeight) return;
  const target = image.getBoundingClientRect();
  const x = Math.min(image.naturalWidth-1, Math.floor((event.clientX-target.x)*image.naturalWidth/target.width));
  const y = Math.min(image.naturalHeight-1, Math.floor((event.clientY-target.y)*image.naturalHeight/target.height));
  if (x < 0 || y < 0) return;
  const point = [x,y];
  const cursor = get("marker");
  cursor.hidden = false;
  cursor.style.left = ((x+.5)*100/image.naturalWidth) + "%";
  cursor.style.top = ((y+.5)*100/image.naturalHeight) + "%";
  const params = axes();
  params.set("column", x); params.set("row", y);
  if (state.view === "result") {
    const base = runPath(state.current.id);
    const result = await api(base + "/point/" + get("layer").value + "?" + params.toString());
    get("point-readout").textContent = [x,y].join(", ") + " · " +
      (result.value === null ? result.reasons.join(", ") : scientific(result.value) + " " + result.unit);
    link("patch-download", null);
    return;
  }
  state.point = point;
  const base = sourcePath(state.capture.id);
  const reading = await api(base + "/point?" + params.toString());
  const code = reading.receiver_iq ? "I/Q " + reading.receiver_iq.map(scientific).join(", ") : "I/Q missing";
  const gap = Number.isFinite(reading.actual_gap_um) ? "gap " + scientific(reading.actual_gap_um) + " µm" : "height missing";
  get("point-readout").textContent = reading.position_um.map(scientific).join(", ") + " µm · " + code + " · " + gap +
    " · row clock " + scientific(reading.row_clock.elapsed_s) + " s";
  link("patch-download", base + "/window.zip?" + params.toString());
}

action("profile-download", async () => {
  const url = runPath(state.current.id) + "/profile/" + get("layer").value;
  const answer = await fetch(url, {method:"POST", headers:{"Content-Type":"application/json"},
                                   body:JSON.stringify({download:true})});
  if (!answer.ok) {
    const error = await answer.json();
    throw new Error(error.error || "The transect could not be downloaded.");
  }
  const file = URL.createObjectURL(await answer.blob());
  const target = document.createElement("a");
  target.href = file;
  target.download = state.current.id + "-transect.csv";
  target.click();
  window.setTimeout(() => URL.revokeObjectURL(file),2000);
});
action("open-sample", async () => {
  const data = await send("/api/samples", {id: get("sample").value});
  await refresh();
  await chooseCapture(data.capture);
});
action("upload", async () => {
  const data = await sendFile("/api/captures", "capture-file");
  get("capture-file").value = "";
  await refresh();
  await chooseCapture(data.capture);
}, "submit");
action("refresh-library", refresh);
action("operation", async () => { renderOperation(); }, "change");
for (const id of ["frequency", "sweep", "channel"]) action(id, async () => {switchView("original");}, "change");
for (const tab of ["original", "support", "result"]) action("show-" + tab, async () => {switchView(tab);});
action("layer", async () => {switchView("result");}, "change");
action("scan-image", inspectPixel);
action("run-measure", measure);
action("save", async () => {
  const current = await send(runPath(state.current.id) + "/save", {label: get("finding-name").value});
  await refresh();
  showFinding(current);
  status("Saved finding and numerical evidence.");
}, "submit");
action("reproduce", async () => {
  const replica = await send(runPath(state.current.id) + "/reproduce", {});
  if (!replica.ok) throw new Error("Reproduction differs from frozen output.");
  get("finding-status").textContent = "Reproduced from original observations.";
  status("Reproduced frozen results.");
});
action("exchange-open", async () => {get("exchange").showModal();});
action("evidence-file", async () => {get("restore-exchange").disabled = true; state.exchange = null;}, "change");
action("inspect-exchange", async () => {
  const result = await sendFile("/api/exchange/inspect", "evidence-file");
  state.exchange = result;
  get("restore-exchange").disabled = !result.replay.ok;
  get("exchange-status").textContent = "Verified " + result.label + " · " + result.sha256.slice(0,12);
});
action("restore-exchange", async () => {
  const result = await sendFile("/api/exchange/restore", "evidence-file");
  await refresh();
  await chooseSaved(result.result.id);
  get("exchange").close();
});

const DEFAULT_ORDER_SETTINGS = {
  frequency_ghz: 5.0, physical_thickness_um: 1.12, fiducial_tolerance: 0.05,
  fiducials_face_a: [{xy: [6, 4], nominal_mark_level: 0.83}, {xy: [58, 8], nominal_mark_level: 0.58}],
  zones_face_a: [[19, 16, 24, 22], [41, 24, 47, 29]], screening_length_um: 0.60,
  retreat_bounds_um: [0.04, 0.35], depth_bounds_um: [0.08, 1.04], maximum_fit_rms_uS: 2.0,
  valid_gap_um: [0.10, 1.90], minimum_contrast_uS: 12.0, port_native_window: [13, 15, 19, 21],
  minimum_reflection_difference: 0.10, minimum_window_cells: 6, certified_open_tolerance: 0.05
};
action("order-create", async () => {
  state.order = null;
  get("order-detail").hidden = true;
  get("order-status").textContent = "";
  get("order-settings").value = JSON.stringify(DEFAULT_ORDER_SETTINGS, null, 2);
  orderCaptureChoices();
  get("order-dialog").showModal();
});
action("order-save", async () => {
  const settings = JSON.parse(get("order-settings").value || "{}");
  const data = await send("/api/orders", {
    label: get("order-label").value, specimen: "laminate-mount-bench", settings,
    face_a_capture_id: get("order-face-a").value || null,
    face_b_capture_id: get("order-face-b").value || null,
    installed_a_capture_id: get("order-installed-a").value || null,
    installed_b_capture_id: get("order-installed-b").value || null});
  state.order = data.document;
  state.order.id = data.order_id;
  get("order-detail").hidden = false;
  get("order-title").textContent = state.order.label;
  get("order-status").textContent = data.created ? "Order created and stored." : "Existing order reopened.";
  await refresh();
});
action("stage-reconcile", () => orderStage("/reconcile"));
action("stage-delivery", () => orderStage("/delivery", {adopted_mounted_face: null}));
action("stage-endfixture", () => orderStage("/end-fixture"));
action("stage-confirm", () => orderStage("/confirm"));
action("edge-bind", async () => {
  const captureId = get("edge-package").value;
  if (!captureId) throw new Error("Choose an end-fixture package to bind.");
  await orderStage("/bindings", {stage: "end_fixture", binding: "edge_packages",
                                 face: get("edge-face").value, capture_id: captureId});
  await orderStage("/end-fixture");
});
refresh().catch((error) => status(error.message, true));
