const $ = (id) => document.getElementById(id);
const kinds = ["Light", "Switch", "Circuit", "Wire"];
const colors = ["#087f70", "#8654ce", "#1477ce", "#1179a0"];
const names = ["Lights", "Switches", "Circuit IDs", "Wire segments"];
const icons = [
  '<circle cx="12" cy="11" r="7"/><path d="M9 18v2h6v-2M10 23h4M12 1V0M2 11H0M22 11h2"/>',
  '<rect x="4" y="2" width="16" height="20" rx="4"/><path d="M12 6v6m-2 5h4"/>',
  '<path d="M3 4h7v6H3zM14 14h7v6h-7zM10 7h8v7M6 10v7h8"/>',
  '<circle cx="4" cy="18" r="3"/><circle cx="20" cy="6" r="3"/><path d="M7 18h5V6h5"/>',
];
let state,
  active = 0,
  ratio = 1,
  start = null,
  hidden = false,
  timer,
  editing;
const escapeText = (value) =>
  String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
const pending = (a) => a.reason && !a.confirmed;
const dot = (color) => '<i style="background:' + color + '"></i>';
const api = () => "/api/" + state.id;

function message(text) {
  clearTimeout(timer);
  $("toast").textContent = text;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 5000);
}
async function request(url, method = "GET", data) {
  const opts = { method };
  if (data instanceof FormData) opts.body = data;
  else if (data) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(data);
  }
  const r = await fetch(url, opts);
  if (!r.ok)
    throw Error(
      r.status === 413 ? "File exceeds 25 MB" : (await r.text()).slice(0, 160),
    );
  return r.json();
}
async function run(title, work) {
  $("progress").textContent = title;
  $("busy").showModal();
  try {
    await work();
  } catch (e) {
    message(e.message);
    if (!state)
      $("empty").textContent = "Could not open drawing. Try a new upload.";
  } finally {
    $("busy").close();
  }
}
$("busy").oncancel = (e) => e.preventDefault();
async function show(s) {
  state = s;
  $("work").hidden = false;
  $("empty").hidden = true;
  const options = await request("/api/sheets");
  savedSheets = options;
  $("history").replaceChildren(
    ...options.map((r) => new Option(r.project + " / " + r.rev, r.id)),
  );
  $("history").value = s.id;
  $("title").textContent = s.project + "  /  Rev " + s.rev;
  $("path").textContent =
    s.source +
    "   ·   Page " +
    s.page +
    (s.locked ? "   ·   Read only" : "   ·   Draft");
  $("excel").href = api() + "/excel";
  $("sheet").src = api() + "/image";
  $("marks").setAttribute("viewBox", [0, 0, s.width, s.height].join(" "));
  $("settings").disabled = $("mode").disabled = s.locked;
  hidden = false;
  $("visibility").textContent = "Hide marks";
  fit();
  tab(0);
}
async function analyzeAndMeasure(title, loadSheet, width = "") {
  let ready = false;
  await run(title, async () => {
    const drawing = await loadSheet();
    await show(drawing);
    if (drawing.locked || drawing.scale) return;
    try {
      await $("sheet").decode();
    } catch {
      if (!$("sheet").complete || !$("sheet").naturalWidth) {
        message("Preview unavailable. Use Set building width once the drawing loads.");
        return;
      }
    }
    ready = state === drawing;
  });
  if (ready) openWidth(width);
}
let savedSheets = [];
function openUpload(retry = false) {
  const form = $("uploadForm");
  form.reset();
  const stored = retry && !state.source.toLowerCase().endsWith(".pdf");
  $("uploadTitle").textContent = retry
    ? "Run detection again"
    : "Analyze drawing";
  $("retryNote").hidden = !retry;
  $("retryNote").textContent =
    (stored
      ? "Using the saved image. "
      : "Select the original PDF to preserve the text layer. ") +
    "The previous revision stays available. Review edits and calibration do not carry over.";
  $("filePicker").hidden = stored;
  form.elements.file.disabled = stored;
  const target = $("target");
  target.replaceChildren(new Option("New drawing", ""));
  for (const name of new Set(savedSheets.map(row => row.project))) {
    target.add(new Option("Update " + name, name));
  }
  target.value = retry ? state.project : "";
  target.onchange = () => {
    $("versionNote").textContent = target.value
      ? "The previous version will become read-only."
      : "A new drawing uses its file name. Choose Update to compare versions.";
  };
  target.onchange();
  $("pageRow").hidden = true;
  form.elements.file.onchange = () => {
    $("pageRow").hidden = !/\.pdf$/i.test(form.elements.file.value);
    form.elements.page.value = retry && !$("pageRow").hidden ? state.page : 1;
  };
  $("upload").showModal();
}
$("uploadForm").onsubmit = async (e) => {
  e.preventDefault();
  const data = new FormData(e.target);
  if (e.target.elements.file.disabled) {
    try {
      const response = await fetch(api() + "/image");
      if (!response.ok) throw Error();
      data.set("file", await response.blob(), "saved-" + state.id + ".png");
    } catch {
      $("retryNote").textContent =
        "Unable to read saved image. Try uploading the original.";
      return;
    }
  }
  $("upload").close();
  await analyzeAndMeasure("Analyzing drawing",
    () => request("/api/sheets", "POST", data), $("uploadWidth").value);
};
$("history").onchange = (e) =>
  run("Opening revision", async () =>
    show(await request("/api/" + e.target.value)),
  );
async function save(changes) {
  await run("Saving review", async () => {
    const { items, version, expected, scale } = state;
    state = await request(api(), "PUT", {
      items,
      version,
      expected,
      scale,
      ...changes,
    });
    tab(active);
  });
}
function tab(index) {
  active = index;
  $("mode").value = "Inspect";
  start = null;
  const s = state;
  const flags =
    s.items.filter(pending).length + s.regions.filter((r) => !r.checked).length;
  $("stats").innerHTML = [0, 1, 2, 3]
    .map((i) => {
      const color = colors[i];
      return (
        '<div class="card"><svg viewBox="0 0 24 24" fill="none" stroke="' +
        color +
        '" stroke-width="1.8" style="background:' +
        color +
        '14">' +
        icons[i] +
        "</svg><small>" +
        names[i] +
        "</small><b>" +
        s.bom[i].quantity +
        "</b></div>"
      );
    })
    .join("");
  $("review").textContent = "Review (" + flags + ")";
  $("changes").textContent = "Changes (" + s.changes.length + ")";
  document
    .querySelectorAll("nav button")
    .forEach((b, i) => b.classList.toggle("active", i === index));
  let html = s.checks
    .map((t) => '<div class="warn">' + escapeText(t) + "</div>")
    .join("");
  if (!index) {
    html += "<h2>Bill of materials</h2><p>Includes unconfirmed detections.</p>";
    html +=
      "<table><tr><th>Item</th><th>Qty</th><th>Unit</th><th>Flags</th></tr>";
    s.bom.forEach((r, i) => {
      html +=
        "<tr><td>" +
        dot(colors[i] || colors[3]) +
        r.material +
        "</td><td>" +
        r.quantity +
        "</td><td>" +
        r.unit +
        "</td><td>" +
        r.pending +
        "</td></tr>";
    });
    html += "</table>";
    if (!s.locked)
      html += '<button class="row" onclick="openWidth()">Set building width <b>→</b></button>';
    if (flags)
      html +=
        '<button class="row warn" onclick="tab(1)">' +
        flags +
        " items need review <b>→</b></button>";
    if (!s.locked)
      html +=
        '<button class="row" onclick="checkCounts()">Check against schedule <b>→</b></button>';
    if (!s.locked)
      html +=
        '<button class="row" id="rerun" onclick="openUpload(true)">Run detection again <b>↻</b></button>';
    if (Object.keys(s.expected).length && !s.checks.length)
      html += '<div class="ok">All entered counts match.</div>';
    html +=
      "<p>" +
      (s.scale
        ? "Calibrated at " +
          s.scale.toFixed(5) +
          " m/px. Length excludes drops and slack."
        : "Use Calibrate to measure routes in metres.") +
      "</p>";
    const ids = [
      ...new Set(
        s.items.filter((a) => a.kind === "Circuit").map((a) => a.name),
      ),
    ];
    if (ids.length)
      html += "<p>Circuit IDs · " + escapeText(ids.join(", ")) + "</p>";
  } else if (index === 1) {
    html +=
      "<h2>Review detections</h2><p>Select any result to inspect it. Scores above 80% are auto-accepted. Lower scores, 80% and unscored items need review.</p>";
    if (s.regions.length) {
      html +=
        "<h2>Drawing areas</h2><p>Pink boxes mark possible blur. Check the original before clearing a warning.</p>";
      for (const r of s.regions) {
        html +=
          '<button class="row region" onclick="reviewArea(' +
          r.pos +
          ')"><span>' +
          dot(r.checked ? "#087f70" : "#be185d") +
          escapeText(r.reason) +
          "<small>Area " +
          (r.pos + 1) +
          " · " +
          (r.checked ? "Checked" : "Inspect") +
          "</small></span>⌖</button>";
      }
      html += "<h2>Components</h2>";
    }
    const rows = s.items
      .map((a, i) => ({ a, i }))
      .sort((u, v) => Number(!!pending(v.a)) - Number(!!pending(u.a)));
    for (const { a, i } of rows) {
      const reason = a.confirmed ? (a.reason === "Auto-accepted" ? a.reason : "Checked") : a.reason || "Detected";
      html +=
        '<button class="row" onclick="edit(' +
        i +
        ')"><span>' +
        dot(pending(a) ? "#e38b15" : colors[kinds.indexOf(a.kind)]) +
        "#" +
        (i + 1) +
        " " +
        a.kind +
        " " +
        escapeText(a.name) +
        "<small>" +
        escapeText(reason) +
        "</small></span>" +
        (a.score === null
          ? a.reason === "Manual"
            ? "Manual"
            : a.end
              ? "Traced"
              : "Shape"
          : a.score + "%") +
        "</button>";
    }
  } else {
    html +=
      "<h2>" +
      (s.parent
        ? "Rev " + escapeText(s.previous) + " → " + escapeText(s.rev)
        : "First revision") +
      "</h2>";
    html +=
      "<p>" +
      (s.parent
        ? "Compare aligned sheets. Dashed marks show previous locations."
        : "Upload another version with this sheet ID to compare.") +
      "</p>";
    s.changes.forEach((c, i) => {
      const a = c.new || c.old;
      html +=
        '<button class="row" onclick="locateChange(' +
        i +
        ')"><span>' +
        dot(changeColor(c.status)) +
        c.status +
        " " +
        a.kind +
        " " +
        escapeText(a.name) +
        "</span>⌖</button>";
    });
  }
  $("panel").innerHTML =
    s.notes
      .map((t) => '<div class="warn">' + escapeText(t) + "</div>")
      .join("") + html;
  $("panel").scrollTop = 0;
  draw();
}
function changeColor(status) {
  return { Added: "#079865", Removed: "#db4153", Modified: "#8554d4" }[status];
}
function draw() {
  const s = state;
  let svg = "";
  function shape(a, color, id, old = false) {
    const attr =
      ' stroke="' +
      color +
      '" stroke-width="' +
      (a.end ? 7 : 4) +
      '" ' +
      (old ? 'stroke-dasharray="8 5" ' : "") +
      (id >= 0 ? 'data-id="' + id + '"' : "");
    if (a.end)
      return (
        '<line x1="' +
        a.x +
        '" y1="' +
        a.y +
        '" x2="' +
        a.end[0] +
        '" y2="' +
        a.end[1] +
        '" opacity=".65" ' +
        attr +
        "/>"
      );
    const w = a.kind === "Circuit" ? 82 : Math.max(a.size + 12, 32),
      h = a.kind === "Circuit" ? 40 : w;
    return (
      '<rect x="' +
      (a.x - w / 2) +
      '" y="' +
      (a.y - h / 2) +
      '" width="' +
      w +
      '" height="' +
      h +
      '" rx="7" fill="' +
      color +
      '" fill-opacity=".1" ' +
      attr +
      "/>"
    );
  }
  if (active === 2) {
    s.changes.forEach((c) => {
      if (c.old) svg += shape(c.old, "#db4153", -1, true);
      if (c.new) svg += shape(c.new, changeColor(c.status), -1);
    });
    $("legend").innerHTML = ["Added", "Removed", "Modified"]
      .map((k) => "<span>" + dot(changeColor(k)) + k + "</span>")
      .join("");
  } else {
    for (const wire of [true, false])
      s.items.forEach((a, i) => {
        if (!!a.end === wire)
          svg += shape(
            a,
            pending(a) && (!wire || a.reason.includes("crossing"))
              ? "#e38b15"
              : colors[kinds.indexOf(a.kind)],
            i,
          );
      });
    $("legend").innerHTML = [...kinds, "Review"]
      .map((k, i) => "<span>" + dot(colors[i] || "#e38b15") + k + "</span>")
      .join("");
  }
  if (active !== 2) {
    for (const r of s.regions.filter((r) => !r.checked)) {
      svg +=
        '<rect pointer-events="none" stroke="#be185d" fill="#be185d" fill-opacity=".08" stroke-width="4" stroke-dasharray="9 5" x="' +
        (r.x - r.w / 2) +
        '" y="' +
        (r.y - r.h / 2) +
        '" width="' +
        r.w +
        '" height="' +
        r.h +
        '"/>';
    }
    const joints = new Map();
    for (const a of s.items.filter((a) => a.end)) {
      for (const coords of [[a.x, a.y], a.end]) {
        const k = coords.join(",");
        joints.set(k, (joints.get(k) || 0) + 1);
      }
    }
    for (const [key, count] of joints) {
      const [x, y] = key.split(",");
      if (count >= 3)
        svg +=
          '<circle pointer-events="none" cx="' +
          x +
          '" cy="' +
          y +
          '" r="10" fill="white" stroke="' +
          (count > 3 ? "#e38b15" : "#1179a0") +
          '" stroke-width="5"/>';
    }
  }
  if (start)
    svg +=
      '<circle cx="' +
      start[0] +
      '" cy="' +
      start[1] +
      '" r="8" fill="#e38b15"/>';
  $("marks").innerHTML = hidden ? "" : svg;
  const mode = $("mode").value;
  $("hint").textContent =
    mode === "Inspect"
      ? active === 2
        ? "Select a change to zoom to its location."
        : "Click a mark to review it. Use the tool menu to add missing items."
      : mode === "Calibrate"
        ? "Click both ends of a known distance."
        : mode === "Draw wire"
          ? "Click the start and end of one straight segment."
          : "Click on the drawing to place the item.";
}
function toggleMarks() {
  hidden = !hidden;
  $("visibility").textContent = hidden ? "Show marks" : "Hide marks";
  draw();
}
function resize() {
  $("paper").style.width = state.width * ratio + "px";
  $("paper").style.height = state.height * ratio + "px";
  $("percent").textContent = Math.round(ratio * 100) + "%";
  $("percent").title = "Fit drawing";
}
function fit() {
  const v = $("viewport");
  ratio = Math.min(
    (v.clientWidth - 36) / state.width,
    (v.clientHeight - 36) / state.height,
  );
  resize();
}
function zoom(delta) {
  ratio = Math.min(5, Math.max(0.08, ratio + delta));
  resize();
}
function locate(a) {
  ratio = Math.max(ratio, 1.25);
  resize();
  const v = $("viewport");
  v.scrollLeft = a.x * ratio - v.clientWidth / 2 + 18;
  v.scrollTop = a.y * ratio - v.clientHeight / 2 + 18;
}
function locateChange(i) {
  const c = state.changes[i];
  locate(c.new || c.old);
}
function edit(i) {
  editing = i;
  const a = state.items[i];
  $("editTitle").textContent = a.kind + " #" + (i + 1);
  $("info").textContent =
    (a.confirmed ? (a.reason === "Auto-accepted" ? a.reason : "Checked") : a.reason || "Detected") +
    " · x " +
    a.x +
    ", y " +
    a.y;
  $("kind").replaceChildren(
    ...(a.end ? ["Wire"] : kinds.slice(0, 3)).map((k) => new Option(k, k)),
  );
  $("kind").value = a.kind;
  $("name").value = a.name;
  $("remove").hidden = $("confirm").hidden = state.locked;
  $("kind").disabled = $("name").disabled = state.locked;
  locate(a);
  $("edit").showModal();
}
$("editForm").onsubmit = (e) => {
  e.preventDefault();
  const items = structuredClone(state.items);
  const a = items[editing];
  a.kind = $("kind").value;
  a.name = $("name").value.trim();
  if (a.kind === "Circuit" && !a.name) return $("name").focus();
  a.confirmed = true;
  a.reason = "Manual";
  a.score = null;
  $("edit").close();
  save({ items });
};
$("remove").onclick = () => {
  if (!confirm("Remove this detection?")) return;
  $("edit").close();
  save({ items: state.items.filter((a, i) => i !== editing) });
};
function checkCounts() {
  $("fields").innerHTML = kinds
    .map(
      (k, i) =>
        "<label>" +
        names[i] +
        '<input type="number" min="0" name="' +
        k +
        '" value="' +
        (state.expected[k] ?? "") +
        '"></label>',
    )
    .join("");
  $("expected").showModal();
}
$("countForm").onsubmit = (e) => {
  e.preventDefault();
  const expected = {};
  for (const [k, v] of new FormData(e.target))
    if (v !== "") expected[k] = Number(v);
  $("expected").close();
  save({ expected });
};
$("mode").onchange = () => {
  const mode = $("mode").value;
  if (active === 2) tab(0);
  $("mode").value = mode;
  start = null;
  hidden = false;
  $("visibility").textContent = "Hide marks";
  draw();
};
$("marks").onclick = async (e) => {
  const mode = $("mode").value;
  if (mode === "Inspect") {
    if (e.target.hasAttribute("data-id")) edit(Number(e.target.dataset.id));
    return;
  }
  const rect = $("marks").getBoundingClientRect();
  const p = [
    Math.floor((e.clientX - rect.left) / ratio),
    Math.floor((e.clientY - rect.top) / ratio),
  ];
  if (!mode.startsWith("Add") && !start) {
    start = p;
    draw();
    return;
  }
  const [x, y] = start || p;
  start = null;
  draw();
  if (mode === "Calibrate") {
    const metres = Number(prompt("Known distance in metres"));
    const pixels = Math.hypot(x - p[0], y - p[1]);
    if (metres > 0 && pixels > 1) save({ scale: metres / pixels });
    return;
  }
  const kind =
    mode === "Draw wire"
      ? "Wire"
      : kinds.find((k) => mode.endsWith(k.toLowerCase()));
  const name = kind === "Circuit" ? prompt("Circuit ID") : "";
  if (kind === "Circuit" && !/^L-[0-9]{2}$/.test(name || ""))
    return message("Use a circuit ID such as L-01.");
  const item = {
    kind,
    name,
    x,
    y,
    size: 32,
    score: null,
    confirmed: true,
    reason: "Manual",
    end: kind === "Wire" ? p : null,
  };
  save({ items: [...state.items, item] });
};
window.onresize = () => {
  if (state) fit();
};
window.onbeforeprint = () => {
  if (state) tab(0);
};
request("/api/sheets")
  .then((rows) =>
    rows.length
      ? analyzeAndMeasure("Opening workspace", () => request("/api/" + rows[0].id))
      : openUpload(),
  )
  .catch((e) => message(e.message));

$("settings").onclick = () => $("config").showModal();
$("traceForm").onsubmit = async (e) => {
  e.preventDefault();
  $("config").close();
  let lines;
  await run("Tracing wire paths", async () => {
    lines = await request(api() + "/trace", "POST", {
      version: state.version,
      layer: $("layer").value,
    });
  });
  if (!lines) return;
  const keep = state.items.filter((a) => !a.end || a.confirmed);
  if (
    confirm(
      "Replace " +
        (state.items.length - keep.length) +
        " unconfirmed segments with " +
        lines.length +
        " newly traced segments? Checked and manual segments will stay.",
    )
  ) {
    await save({ items: keep.concat(lines) });
  }
};

async function reviewArea(i) {
  const r = state.regions[i];
  if (hidden) toggleMarks();
  locate(r);
  $("areaTitle").textContent = "Area " + (i + 1) + " · " + r.reason;
  $("areaInfo").textContent =
    "Centre (" + r.x + ", " + r.y + ") · " + r.w + " × " + r.h + " pixels";
  const canvas = $("detail");
  const ctx = canvas.getContext("2d");
  const scale = Math.min(530 / r.w, 300 / r.h);
  const width = canvas.width / scale,
    height = canvas.height / scale;
  await $("sheet").decode();
  ctx.fillStyle = "white";
  ctx.fillRect(0, 0, 640, 400);
  ctx.drawImage(
    $("sheet"),
    r.x - width / 2,
    r.y - height / 2,
    width,
    height,
    0,
    0,
    640,
    400,
  );
  ctx.strokeStyle = "#be185d";
  ctx.lineWidth = 3;
  ctx.strokeRect(
    320 - (r.w * scale) / 2,
    200 - (r.h * scale) / 2,
    r.w * scale,
    r.h * scale,
  );
  $("areaToggle").hidden = state.locked;
  $("areaToggle").textContent = r.checked ? "Reopen" : "Mark checked";
  $("areaToggle").onclick = () => {
    const regions = structuredClone(state.regions);
    regions[i].checked = !r.checked;
    $("area").close();
    save({ regions });
  };
  $("area").showModal();
}

// The outer faces of long vertical walls are candidates, not the page edges.
function suggestSpan(canvas) {
  const {width:w, height:h} = canvas;
  const data = canvas.getContext("2d").getImageData(0,0,w,h).data;
  const density = new Float32Array(w);
  for (let i=0; i<w*h; i++) {
    const j = 4*i;
    const r=data[j], g=data[j+1], b=data[j+2];
    if (Math.max(r,g,b)<195 && Math.max(r,g,b)-Math.min(r,g,b)<55)
      density[i%w]++;
  }
  const bands=[];
  for (let x=0; x<w;) {
    if (density[x] < h*.24) { x++; continue; }
    const left=x;
    while (x<w && density[x]>=h*.24) x++;
    if (x-left>=Math.max(2,w*.0015) && left>1 && x<w-1)
      bands.push([left,x]);
  }
  if (bands.length<2) return [];
  const left=bands[0][0], right=bands[bands.length-1][1];
  return right-left>=w*.35 ? [left,right] : [];
}

let edges=[], movingEdge=null, routePixels=0;
const widthCanvas=$("widthPlan");
function openWidth(width = "") {
  const image=$("sheet");
  if (!image.complete || !image.naturalWidth) return message("Wait for the drawing to load.");

  widthCanvas.width=state.width;
  widthCanvas.height=state.height;
  widthCanvas.getContext("2d").drawImage(image,0,0,state.width,state.height);
  edges=suggestSpan(widthCanvas);
  movingEdge=null;
  routePixels=state.items.reduce((total,a)=>a.kind==="Wire" && a.end
    ? total+Math.hypot(a.end[0]-a.x,a.end[1]-a.y) : total,0);
  $("widthForm").reset();
  $("widthMetres").value=width;
  $("widthDialog").showModal();
  paintWidth();
}

function widthScale() {
  const span=Math.abs(edges[1]-edges[0]);
  const metres=$("widthMetres").valueAsNumber;
  const scale=metres/span;
  return span>=2 && scale>0 && scale<10000 ? scale : null;
}

function updateLength() {
  const scale=widthScale();
  $("widthApply").disabled=!scale;
  $("widthResult").textContent=scale
    ? routePixels ? "Total wire route ≈ "+(routePixels*scale).toFixed(2)+" m"
      : "No wire routes detected. Apply the scale now and draw missing wires later."
    : "Mark both outside walls and enter the building width.";
}

function paintWidth() {
  const ctx=widthCanvas.getContext("2d");
  const {width:w,height:h}=widthCanvas;
  ctx.drawImage($("sheet"),0,0,w,h);
  ctx.lineWidth=2*w/Math.max(1,widthCanvas.getBoundingClientRect().width);
  ctx.strokeStyle="#cf3d13";
  if (edges.length===2) {
    const left=Math.min(...edges), right=Math.max(...edges);
    ctx.fillStyle="rgba(10,30,50,.2)";
    ctx.fillRect(0,0,left,h);
    ctx.fillRect(right,0,w-right,h);
  }
  for (const x of edges) {
    ctx.beginPath();
    ctx.moveTo(x,0);
    ctx.lineTo(x,h);
    ctx.stroke();
  }
  $("widthHelp").textContent=edges.length===2
    ? "Check that the red lines touch the outside walls. Drag either line to adjust."
    : edges.length ? "Click the opposite outside wall." : "Click the left and right outside walls.";
  updateLength();
}

function positionEdge(e) {
  const rect=widthCanvas.getBoundingClientRect();
  return Math.max(0,Math.min(widthCanvas.width,(e.clientX-rect.left)*widthCanvas.width/rect.width));
}

widthCanvas.onpointerdown=e=>{
  const x=positionEdge(e);
  movingEdge=edges.length<2 ? edges.length : Number(Math.abs(x-edges[1])<Math.abs(x-edges[0]));
  widthCanvas.setPointerCapture(e.pointerId);
  edges[movingEdge]=x;
  paintWidth();
};
widthCanvas.onpointermove=e=>{
  if (movingEdge===null) return;
  edges[movingEdge]=positionEdge(e);
  paintWidth();
};
widthCanvas.onlostpointercapture=()=>{ movingEdge=null; };
$("widthReset").onclick=()=>{ edges=[]; paintWidth(); };
$("widthMetres").oninput=updateLength;
$("widthForm").onsubmit=e=>{
  e.preventDefault();
  const scale=widthScale();
  if (!scale) return;
  $("widthDialog").close();
  save({scale});
};
