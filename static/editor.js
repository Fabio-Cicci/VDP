// Editor: barre laterali, righelli e guide magnetiche, oggetti, proprietà, preflight, output imposto.
// Tutte le misure degli oggetti sono in mm dall'angolo alto sinistro della pagina come appare.
const TYPES = { text: "Testo", number: "Numero", barcode: "Codice a barre", image: "Immagine" };
const FORMATS = { "": "Testo così com'è", 2: "1.234,50", 0: "1.234" };
// il PDF si genera sempre intero: la divisione per pagine si sceglie all'esportazione
const WHOLE = 100000, DOC_NAME = "Nuovo documento";
const FORMAT_BASE = { decimal: ",", pad: 0, prefix: "", suffix: "" };
const OUTPUTS = { none: "Standard (pagine come il PDF)", cut_stack: "Cut and stack", nup: "N-up", saddle: "Punto metallico" };
const SHEETS = { "320x450": "SRA3 320 × 450", "297x420": "A3 297 × 420", "330x487": "330 × 487", "350x500": "350 × 500", "210x297": "A4 210 × 297", custom: "Personalizzato" };
const DEFAULT_OUTPUT = { mode: "none", sheet_w: 320, sheet_h: 450, cols: 2, rows: 2, gap: 0, rotate_rows: false,
  signature: false, sheets: 8, bleed: 0, marks: true, mark_length: 5, mark_offset: 3, mark_width: 0.25 };
Object.assign(state, { output: { ...DEFAULT_OUTPUT }, export: { name: "{lavoro}_{numero}", split: WHOLE },
  guides: { x: [], y: [] }, view: "page", side: 0 });
const ui = { tab: "object", lastSel: null, zoom: "fit", rulers: false, magnet: 0, trim: true, preview: false, clip: null, check: null };

const round = v => Math.round(v * 10) / 10;
const place = (d, b) => Object.assign(d.style, { left: b.x * PX + "px", top: b.y * PX + "px", width: b.w * PX + "px", height: b.h * PX + "px" });
const pageNo = () => Number($("#page").value) || 1;
const pageMeta = () => state.pdf?.meta.pages[pageNo() - 1];
const activeColumns = () => (state.data?.meta.columns || []).filter(c => c.enabled !== false);
const ic = d => `<svg class="i" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
function select(options, value, onchange) {
  const s = h("select", {}, ...Object.entries(options).map(([v, t]) => h("option", { value: v }, t)));
  s.value = value; s.onchange = () => onchange(s.value);
  return s;
}

// ---- nome del documento: proposto a Salva ed Esporta
state.docName = DOC_NAME;
$("#docname").oninput = e => { state.docName = e.target.value; title(); };
$("#docname").onblur = e => { state.docName = e.target.value = e.target.value.trim() || DOC_NAME; };
const setDocName = name => { state.docName = $("#docname").value = name || DOC_NAME; title(); };
function title() {
  $("#doctitle b").textContent = state.docName || DOC_NAME;
  $("#doctitle small").textContent = state.pdf ? `${state.pdf.name}${state.data ? ` · ${state.data.name === COPIES ? "copie" : "dati"}: ${state.data.meta.records} record` : ""}` : "—";
}

// ---- menu dell'applicazione (nuovo, apri, salva, chiudi, preferenze): si apre dal pulsante della barra strumenti
$("#menubtn").onclick = e => { e.stopPropagation(); $("#appmenu").classList.toggle("open"); };
document.addEventListener("click", e => {
  const m = $("#appmenu");
  if (m.classList.contains("open") && (!m.contains(e.target) || (e.target.closest("button, .btn, a") && !e.target.closest("select")))) m.classList.remove("open");
});
document.addEventListener("keydown", e => { if (e.key === "Escape") $("#appmenu").classList.remove("open"); });
$("#sidebtn").onclick = () => $("#togleft").click();

// ---- barre laterali collassabili
for (const [btn, side, open, shut] of [["#togleft", "left", "◀", "▶"], ["#togright", "right", "▶", "◀"]]) {
  $(btn).onclick = () => {
    const off = $("#eview").classList.toggle("no" + side);
    $(btn).textContent = off ? shut : open;
    if (ui.zoom === "fit") setTimeout(refreshView, 60);
  };
}

// ---- file e campi
function files() {
  $("#copies").hidden = state.data?.name !== COPIES; // dati generati: si cambia solo il numero di copie
  $("#remap").hidden = !state.data || state.data.name === COPIES;
  $("#pdfname").textContent = state.pdf?.name || "—";
  recShow(); title();
  $("#dataname").textContent = state.data ? (state.data.name === COPIES ? "Copie" : state.data.name) : "—";
  $("#pdfcount").textContent = state.pdf ? `${state.pdf.meta.pages.length} pag.` : "";
  $("#datacount").textContent = state.data ? `${state.data.meta.records} record` : "";
  $("#imgname").textContent = state.images?.name || "Nessuna immagine";
  $("#imgname").classList.toggle("none", !state.images);
  const p = state.pdf?.meta.pages[0];
  $("#files").textContent = p ? `${state.pdf.meta.pages.length} pag. · ${p.trim[2].toFixed(1)} × ${p.trim[3].toFixed(1)} mm`
    + (state.pdf.meta.pages.some(x => x.rotate) ? " · pagine ruotate" : "") : "";
  updateButtons();
}
// campi del file dati raggruppati per tipo; ogni gruppo si apre con la linguetta (lo stato resta tra i ridisegni)
const GROUPS = { text: "Testo", number: "Numeri", image: "Immagini", barcode: "Codici a barre" };
const openGroups = new Set();
function columns() {
  const list = state.data.meta.columns.map((c, i) => [c, i]).filter(([c]) => c.enabled !== false);
  const groups = Object.entries(GROUPS).map(([type, label]) => {
    const items = list.filter(([c]) => c.type === type);
    if (!items.length) return null;
    const box = h("details", {}, h("summary", {}, `${label} `, h("small", {}, String(items.length))),
      ...items.map(([c, i]) => {
        const d = h("div", { className: "field", draggable: true, title: `${c.name}: ${c.sample}` }, h("b", {}, c.name), h("small", {}, TYPES[c.type]));
        d.dataset.type = c.type;
        d.ondragstart = e => e.dataTransfer.setData("text/plain", String(i));
        return d;
      }));
    box.className = "fgroup"; box.open = openGroups.has(type);
    box.ontoggle = () => (box.open ? openGroups.add(type) : openGroups.delete(type));
    return box;
  }).filter(Boolean);
  $("#columns").replaceChildren(...(groups.length ? groups : [h("p", { className: "hint" }, "Nessun campo attivo.")]));
}
$("[data-counter]").ondragstart = e => e.dataTransfer.setData("text/plain", "counter");
$("[data-static=text]").ondragstart = e => e.dataTransfer.setData("text/plain", "text");

// cambio del PDF: gli oggetti restano; avviso se il nuovo file ha meno pagine
$("#up-pdf").onchange = async e => {
  const f = new FormData(), file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  f.append("file", file);
  const next = await uploadPdf(f);
  if (next.meta.warnings?.length) toast(next.meta.warnings.join(" · "));
  const lost = state.elements.filter(el => el.page > next.meta.pages.length).length;
  if (lost) toast(`${lost} oggetti su pagine che il nuovo PDF non ha`);
  state.pdf = next;
  if (pageNo() > next.meta.pages.length) $("#page").value = 1;
  files(); loadAssets(); refreshView(); thumbs(); schedule();
};
$("#up-data").onchange = async e => {
  const f = new FormData(), file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  f.append("file", file);
  const next = await api("upload/data", f);
  loadAssets();
  mapFields(next, () => { state.data = next; $("#record").value = 1; columns(); files(); schedule(); });
};
$("#up-images").onchange = async e => {
  const f = new FormData(), file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  f.append("file", file);
  state.images = await api("upload/images", f);
  files(); loadAssets(); schedule();
};
$("#remap").onclick = () => mapFields(state.data, () => { columns(); draw(); schedule(); }, true);

// ---- zoom, righelli, guide
function fitScale(w, h) {
  const area = $("#viewport");
  return Math.max(0.3, Math.min(14, (area.clientWidth - 60) / w, (area.clientHeight - 50) / h));
}
function setZoom(z) {
  ui.zoom = z;
  if (z !== "fit") $("#zoom").value = Math.round(z * 100);
  refreshView();
}
$("#zoomin").onclick = () => setZoom(Math.min(8, (ui.zoom === "fit" ? PX / (96 / 25.4) : ui.zoom) * 1.25));
$("#zoomout").onclick = () => setZoom(Math.max(0.1, (ui.zoom === "fit" ? PX / (96 / 25.4) : ui.zoom) / 1.25));
$("#zoom").onchange = () => setZoom(Math.max(0.1, Math.min(8, Number($("#zoom").value) / 100 || 1)));
$("#zoomfit").onclick = () => setZoom("fit");
function toggle(btn, key, after) {
  $(btn).onclick = () => {
    ui[key] = !ui[key];
    $(btn).classList.toggle("on", ui[key]);
    $(btn).setAttribute("aria-pressed", ui[key]);
    after();
  };
}
toggle("#rulers", "rulers", () => showPage());
// guide: 0 nascoste, 1 visibili, 2 visibili e magnetiche
const MAGNET = ["Guide: spente. Clic per mostrarle", "Guide: visibili. Clic per renderle magnetiche", "Guide magnetiche: gli oggetti si agganciano a guide, rifilo e bordi. Clic per spegnerle"];
function applyMagnet() {
  const b = $("#magnet");
  b.classList.toggle("on", ui.magnet > 0); b.classList.toggle("half", ui.magnet === 1);
  b.setAttribute("aria-pressed", ui.magnet === 2 ? "true" : ui.magnet === 1 ? "mixed" : "false");
  b.title = MAGNET[ui.magnet];
  $("#guides").hidden = ui.preview || !ui.magnet;
}
$("#magnet").onclick = () => { ui.magnet = (ui.magnet + 1) % 3; applyMagnet(); };
applyMagnet();
toggle("#trimtog", "trim", () => showPage());

function showPage() {
  if (!state.pdf) return;
  const p = pageMeta();
  if (!p) { $("#page").value = 1; return showPage(); }
  PX = ui.zoom === "fit" ? fitScale(p.w, p.h) : 96 / 25.4 * ui.zoom;
  if (ui.zoom === "fit") $("#zoom").value = Math.round(PX / (96 / 25.4) * 100);
  $("#pagecount").textContent = "/ " + state.pdf.meta.pages.length;
  $("#statustxt").replaceChildren(...[`Pagina ${pageNo()} di ${state.pdf.meta.pages.length}`, `${p.trim[2].toFixed(1)} × ${p.trim[3].toFixed(1)} mm`,
    (p.bleed && Math.abs(p.bleed[2] - p.trim[2]) > .1) ? `Abbondanza ${((p.bleed[2] - p.trim[2]) / 2).toFixed(1)} mm` : ""].filter(Boolean).map(t => h("span", {}, t)));
  const [tx, ty, tw, th] = p.trim;
  const bleeds = tx > 0.1 || ty > 0.1 || p.w - tw > 0.1;
  $("#trim").hidden = !bleeds || !ui.trim;
  place($("#trim"), { x: tx, y: ty, w: tw, h: th });
  const b = p.bleed || p.trim;
  $("#bleedbox").hidden = !ui.trim || (Math.abs(b[2] - tw) < 0.1 && Math.abs(b[3] - th) < 0.1);
  place($("#bleedbox"), { x: b[0], y: b[1], w: b[2], h: b[3] });
  if (!ui.preview) Object.assign($("#bg"), { src: `/api/assets/${state.pdf.id}/page/${pageNo()}` });
  Object.assign($("#bg"), { width: Math.round(p.w * PX), height: Math.round(p.h * PX) });
  $("#stage").classList.toggle("withrulers", ui.rulers);
  rulers(p); guides();
  for (const t of document.querySelectorAll("#strip figure")) t.classList.toggle("on", Number(t.dataset.page) === pageNo());
}
function rulers(p) {
  for (const [id, horiz] of [["#rulerx", true], ["#rulery", false]]) {
    const c = $(id);
    c.hidden = !ui.rulers;
    if (!ui.rulers) continue;
    const len = (horiz ? p.w : p.h) * PX, dpr = devicePixelRatio || 1, T = 18;
    c.width = (horiz ? len : T) * dpr; c.height = (horiz ? T : len) * dpr;
    Object.assign(c.style, { width: (horiz ? len : T) + "px", height: (horiz ? T : len) + "px" });
    const g = c.getContext("2d");
    g.scale(dpr, dpr);
    g.fillStyle = "#f7f8fb"; g.fillRect(0, 0, horiz ? len : T, horiz ? T : len);
    g.strokeStyle = "#98a2b3"; g.fillStyle = "#5f6b7e"; g.font = "9px sans-serif"; g.lineWidth = 1;
    const step = PX >= 3 ? 1 : PX >= 1 ? 5 : 10, label = PX >= 4 ? 10 : PX >= 1.5 ? 20 : 50;
    for (let mm = 0; mm <= (horiz ? p.w : p.h); mm += step) {
      const at = Math.round(mm * PX) + 0.5, size = mm % label === 0 ? T : mm % 5 === 0 ? T / 2 : T / 4;
      g.beginPath();
      if (horiz) { g.moveTo(at, T); g.lineTo(at, T - size); } else { g.moveTo(T, at); g.lineTo(T - size, at); }
      g.stroke();
      if (mm % label === 0 && mm) {
        if (horiz) g.fillText(mm, at + 2, 9);
        else { g.save(); g.translate(9, at + 2); g.rotate(-Math.PI / 2); g.fillText(mm, -g.measureText(mm).width - 2, 0); g.restore(); }
      }
    }
  }
}
// guida: dal righello orizzontale nasce una guida orizzontale (y), dal verticale una verticale (x)
function guides() {
  const box = $("#guides");
  box.replaceChildren(...["x", "y"].flatMap(axis => state.guides[axis].map((v, i) => {
    const g = h("div", { className: "guide " + axis, title: "Trascina per spostare, fuori dalla pagina per eliminare" });
    Object.assign(g.style, axis === "x" ? { left: v * PX + "px" } : { top: v * PX + "px" });
    g.onpointerdown = e => dragGuide(e, axis, i);
    return g;
  })));
}
function dragGuide(e, axis, index) {
  e.preventDefault(); e.stopPropagation();
  const stage = $("#stage").getBoundingClientRect(), p = pageMeta();
  if (index < 0) { state.guides[axis].push(0); index = state.guides[axis].length - 1; }
  const move = m => {
    const v = axis === "x" ? (m.clientX - stage.left) / PX : (m.clientY - stage.top) / PX;
    state.guides[axis][index] = round(v);
    guides();
  };
  const up = () => {
    removeEventListener("pointermove", move); removeEventListener("pointerup", up);
    const v = state.guides[axis][index];
    if (v < 0 || v > (axis === "x" ? p.w : p.h)) state.guides[axis].splice(index, 1);
    guides();
  };
  move(e);
  addEventListener("pointermove", move); addEventListener("pointerup", up);
}
$("#rulerx").onpointerdown = e => dragGuide(e, "y", -1);
$("#rulery").onpointerdown = e => dragGuide(e, "x", -1);

// aggancio magnetico: bordi e centro dell'oggetto su guide, rifilo, bordi pagina e altri oggetti
function snapLines(el) {
  const p = pageMeta(), [tx, ty, tw, th] = p.trim;
  const xs = [0, p.w, tx, tx + tw, p.w / 2, ...state.guides.x], ys = [0, p.h, ty, ty + th, p.h / 2, ...state.guides.y];
  for (const o of state.elements) {
    if (o === el || o.page !== el.page) continue;
    xs.push(o.box.x, o.box.x + o.box.w); ys.push(o.box.y, o.box.y + o.box.h);
  }
  return { xs, ys };
}
function snap(value, size, lines) {
  if (ui.magnet < 2) return value;
  const tol = 6 / PX;
  let best = null;
  for (const off of [0, size / 2, size]) {
    for (const l of lines) {
      const d = l - (value + off);
      if (Math.abs(d) <= tol && (best === null || Math.abs(d) < Math.abs(best))) best = d;
    }
  }
  return best === null ? value : round(value + best);
}

// ---- oggetti
$("#stage").ondragover = e => e.preventDefault();
$("#stage").ondrop = e => {
  e.preventDefault();
  const key = e.dataTransfer.getData("text/plain");
  const col = /^\d+$/.test(key) ? state.data?.meta.columns[key] : null;
  if (!state.pdf || (!col && !["counter", "text"].includes(key))) return toast("Carica prima il PDF e i dati");
  const r = $("#layer").getBoundingClientRect();
  const type = col ? col.type : key;
  const content = col ? `<<${col.name}>>` : key === "counter" ? "<<numeratore>>" : "Testo";
  // testo e numeri: il riquadro contiene solo la variabile (o il valore d'esempio, se più lungo)
  const size = { barcode: [45, 18], image: [30, 30] }[type] || fitBox(col && col.sample.length > content.length ? col.sample : content, 11);
  const font = state.me.fonts.includes("DejaVuSans") ? "DejaVuSans" : state.me.fonts[0];
  const el = {
    page: pageNo(), type, source: col ? col.name : "",
    content,
    box: { x: round((e.clientX - r.left) / PX), y: round((e.clientY - r.top) / PX), w: size[0], h: size[1] },
    style: { font, size: 11, cmyk: [0, 0, 0, 100], align: "left", valign: "top", min_size: 6, leading: 1.2 },
    format: { thousands: type === "number" ? "." : "", decimal: ",", decimals: 2, decimal_in: col?.decimal_in || ",", pad: type === "counter" ? 4 : 0, prefix: "", suffix: "" },
    counter: { start: 1, end: state.data?.meta.records, step: 1, repeat: 1, scope: "record" }, symbology: col?.symbology || "code128", show_text: true,
    overflow: "shrink", wrap: false, rotate: 0, fit: "contain", border: 0, module: 0, min_module: 0.25,
  };
  fitHeight(el);
  state.elements.push(el);
  select1(el);
};
// ingombro minimo di una riga di testo (mm): larghezza misurata + margine, altezza = interlinea
function fitBox(text, pt) {
  const c = (fitBox.ctx ??= document.createElement("canvas").getContext("2d"));
  c.font = `${pt}pt sans-serif`;
  const w = c.measureText(text).width * 25.4 / 96 * 1.1 + 2;
  return [Math.max(10, Math.ceil(w * 2) / 2), Math.round((pt * 1.2 * 25.4 / 72 + 1.5) * 10) / 10];
}
// altezza minima (mm) per non tagliare il contenuto: righe × corpo × interlinea, più un margine
function minHeight(el) {
  if (el.type === "image") return 5;
  if (el.type === "barcode") return el.show_text === false ? 6 : 10;
  const st = el.style || {}, lines = el.wrap ? (el.content || "").split("\n").length : 1;
  return Math.round(((st.size || 11) * (st.leading || 1.2) * lines * 25.4 / 72 + 1) * 10) / 10;
}
// il riquadro troppo basso si adatta; true se è cambiato
function fitHeight(el) {
  const min = minHeight(el);
  if (!el || el.box.h >= min) return false;
  el.box.h = min;
  return true;
}
function select1(el) { state.selected = el; draw(); props(); }
function changed() { if (state.selected && fitHeight(state.selected)) coords(); draw(); schedule(); }

// valori predefiniti per gli oggetti di modelli e lavori salvati prima delle nuove proprietà
function defaults(e) {
  if (!e.content && e.type !== "image") e.content = `<<${e.type === "counter" ? "numeratore" : e.source}>>`;
  e.style ??= {}; e.counter ??= { start: 1, step: 1, repeat: 1 };
  Object.assign(e, { rotate: Number(e.rotate) || 0, fit: e.fit || "contain", wrap: !!e.wrap, border: e.border || 0,
    module: e.module || 0, min_module: e.min_module ?? 0.25 });
  e.counter.scope ??= "record";
  e.style.valign ??= "top"; e.style.leading ??= 1.2; e.style.min_size ??= 6; e.style.color_mode ??= "cmyk";
}
function draw() {
  state.elements.forEach(defaults);
  $("#layer").replaceChildren(...state.elements.filter(e => e.page === pageNo()).map(el => {
    const handle = h("i");
    const label = el.type === "image" ? `<<${el.source}>>` : el.content;
    const d = h("div", { className: "el" + (el === state.selected ? " on" : "") }, label, handle);
    d.dataset.type = el.type;
    const st = el.style || {};
    Object.assign(d.style, { fontWeight: st.bold ? 800 : "", fontStyle: st.italic ? "italic" : "",
      textAlign: st.align === "justify" ? "justify" : st.align || "left", textDecoration: [st.underline && "underline", st.strike && "line-through"].filter(Boolean).join(" ") });
    if (el.rotate) d.dataset.rot = el.rotate;
    place(d, el.box);
    d.onpointerdown = e => {
      e.preventDefault();
      const resize = e.target === handle, from = { ...el.box }, x = e.clientX, y = e.clientY;
      const lines = snapLines(el);
      state.selected = el;
      for (const n of $("#layer").children) n.classList.toggle("on", n === d);
      props();
      d.setPointerCapture(e.pointerId);
      d.onpointermove = m => {
        const dx = (m.clientX - x) / PX, dy = (m.clientY - y) / PX;
        if (resize) {
          const w = snap(from.x + Math.max(3, from.w + dx), 0, lines.xs) - from.x;
          const hh = snap(from.y + Math.max(3, from.h + dy), 0, lines.ys) - from.y;
          Object.assign(el.box, { w: Math.max(3, round(w)), h: Math.max(minHeight(el), round(hh)) });
        } else Object.assign(el.box, { x: snap(round(from.x + dx), el.box.w, lines.xs), y: snap(round(from.y + dy), el.box.h, lines.ys) });
        place(d, el.box);
        coords();
      };
      d.onpointerup = () => { d.onpointermove = null; props(); schedule(); };
    };
    return d;
  }));
  if (!state.selected) props();
}

// copia, incolla, elimina, sposta con le frecce (fuori dai campi di testo)
document.addEventListener("keydown", e => {
  if ($("#app").hidden || !$("#wizard").hidden || document.querySelector("dialog[open]")) return;
  if (e.target.closest("input, textarea, select, [contenteditable]")) return;
  const mod = e.metaKey || e.ctrlKey, el = state.selected;
  if (mod && e.key.toLowerCase() === "c" && el) { ui.clip = structuredClone(el); toast("Oggetto copiato"); e.preventDefault(); }
  else if (mod && e.key.toLowerCase() === "x" && el) { ui.clip = structuredClone(el); remove(el); e.preventDefault(); }
  else if (mod && e.key.toLowerCase() === "v" && ui.clip) {
    const copy = structuredClone(ui.clip);
    const same = state.elements.some(o => o.page === pageNo() && o.box.x === copy.box.x && o.box.y === copy.box.y);
    Object.assign(copy, { page: pageNo() });
    if (same) Object.assign(copy.box, { x: round(copy.box.x + 5), y: round(copy.box.y + 5) });
    ui.clip = structuredClone(copy); // incolla ancora: scala di 5 mm
    state.elements.push(copy); select1(copy); schedule(); e.preventDefault();
  } else if (mod && e.key.toLowerCase() === "d" && el) {
    const copy = structuredClone(el);
    Object.assign(copy.box, { x: round(copy.box.x + 5), y: round(copy.box.y + 5) });
    state.elements.push(copy); select1(copy); schedule(); e.preventDefault();
  } else if ((e.key === "Delete" || e.key === "Backspace") && el) { remove(el); e.preventDefault(); }
  else if (e.key.startsWith("Arrow") && el) {
    const step = e.shiftKey ? 5 : 0.5;
    const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
    Object.assign(el.box, { x: round(el.box.x + d[0]), y: round(el.box.y + d[1]) });
    draw(); coords(); schedule(); e.preventDefault();
  } else if (e.key === "Escape" && el) { state.selected = null; draw(); }
});
function remove(el) { state.elements = state.elements.filter(e => e !== el); state.selected = null; changed(); }
$("#layer").addEventListener("pointerdown", e => { if (e.target === $("#layer")) { state.selected = null; draw(); } });

// ---- pannello destro
const row = (label, node) => h("label", {}, label, node);
function input(label, obj, key, type = "text", extra = {}) {
  const { unit, ...attrs } = extra;
  const i = h("input", { type, step: "any", ...attrs });
  if (type === "checkbox") i.checked = !!obj[key]; else i.value = obj[key] ?? "";
  i.onchange = () => {
    obj[key] = type === "checkbox" ? i.checked : type === "number" ? Number(i.value) : i.value;
    changed(); if (type === "checkbox") props();
  };
  return row(label, type === "number" ? numField(i, unit || "") : i);
}
// senza file dati le copie sono il numero di valori tra inizio e fine del numeratore
function counterInput(label, el, key, extra) {
  const r = input(label, el.counter, key, "number", extra), i = r.lastChild, apply = i.onchange;
  i.onchange = () => { apply(); syncCopies(el.counter); };
  return r;
}
async function syncCopies({ start, end, step, repeat }) {
  if (state.data?.name !== COPIES || !Number.isFinite(end)) return;
  const n = (Math.floor((end - start) / step) + 1) * repeat;
  if (!Number.isInteger(n) || n < 1 || n > 100000) return toast("Valore finale non valido: servono da 1 a 100000 copie");
  if (n === state.data.meta.records) return;
  state.data = await uploadCopies(n);
  if (Number($("#record").value) > n) $("#record").value = 1;
  columns(); files(); loadAssets(); schedule();
}
function choice(label, obj, key, opts, after = props) {
  return row(label, select(opts, obj[key], v => { obj[key] = /^-?\d+(\.\d+)?$/.test(v) && typeof obj[key] === "number" ? Number(v) : v; changed(); after(); }));
}
function pairRow(...fields) {
  return h("div", { className: "colrow" }, ...fields.map(([label, obj, key, icon]) => {
    const l = input(label, obj, key, "number");
    l.title = l.ariaLabel = label;
    const mark = h("span", {}); mark.innerHTML = icon.startsWith("<") ? ic(icon) : icon;
    l.replaceChildren(mark, l.lastChild);
    return l;
  }));
}
// pulsanti a icona per scelte brevi (allineamento) e per gli stili on/off
function seg(obj, key, opts) {
  const box = h("div", { className: "segrow" });
  for (const [v, title, icon] of opts) {
    const b = h("button", { type: "button", title, ariaLabel: title, className: obj[key] === v ? "on" : "" });
    b.innerHTML = icon.startsWith("<") ? ic(icon) : icon;
    b.onclick = () => { obj[key] = v; changed(); props(); };
    box.append(b);
  }
  return box;
}
function flags(obj, opts) {
  return h("div", { className: "segrow" }, ...opts.map(([key, title, label]) => {
    const b = h("button", { type: "button", title, ariaLabel: title, className: obj[key] ? "on" : "" });
    b.innerHTML = label;
    b.onclick = () => { obj[key] = !obj[key]; changed(); props(); };
    return b;
  }));
}
const ICON = { x: '<path d="M3 4v16M3 12h14M13 8l4 4-4 4"/>', y: '<path d="M4 3h16M12 3v14M8 13l4 4 4-4"/>',
  w: '<path d="M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4"/>', h: '<path d="M12 3v18M8 7l4-4 4 4M8 17l4 4 4-4"/>' };
const ALIGN = [["left", "Allinea a sinistra", '<path d="M4 6h16M4 10h10M4 14h16M4 18h10"/>'],
  ["center", "Centra", '<path d="M4 6h16M7 10h10M4 14h16M7 18h10"/>'], ["right", "Allinea a destra", '<path d="M4 6h16M10 10h10M4 14h16M10 18h10"/>'],
  ["justify", "Giustifica", '<path d="M4 6h16M4 10h16M4 14h16M4 18h16"/>']];
const VALIGN = [["top", "In alto", '<path d="M4 4h16M12 8v12M8 12l4-4 4 4"/>'], ["middle", "Al centro", '<path d="M4 12h16M12 3v5M12 16v5"/>'],
  ["bottom", "In basso", '<path d="M4 20h16M12 4v12M8 12l4 4 4-4"/>']];
const ROT = { 0: "0°", 90: "90°", 180: "180°", 270: "270°" };

function cmykRow(arr) { return pairRow(...["C", "M", "Y", "K"].map((n, i) => [n + " %", arr, i, n])); }
function colorBlock(st, title = "Colore") {
  st.rgb ??= [0, 0, 0];
  const out = [h("h3", {}, title), choice("Modello", st, "color_mode", { cmyk: "CMYK (stampa)", rgb: "RGB (solo anteprima)" })];
  out.push((st.color_mode || "cmyk") === "rgb" ? pairRow(...["R", "G", "B"].map((n, i) => [n, st.rgb, i, n])) : cmykRow(st.cmyk));
  if ((st.color_mode || "cmyk") !== "rgb") out.push(input("Tinta piatta (nome)", st, "spot"));
  return out;
}
function background(st) {
  st.bg_cmyk ??= [0, 0, 0, 0];
  const out = [input("Sfondo pieno", st, "background", "checkbox")];
  if (st.background) out.push(cmykRow(st.bg_cmyk));
  return out;
}
function fontRow(style) {
  const info = state.me.font_info || {};
  const src = { program: "Programma", system: "Sistema", uploaded: "Caricato", accepted: "Licenza accettata" };
  const groups = {};
  for (const n of state.me.fonts) (groups[src[info[n]?.source] || "Altri"] ??= []).push(n);
  const s = h("select", {}, ...Object.entries(groups).map(([g, names]) => h("optgroup", { label: g }, ...names.map(n => h("option", { value: n }, n)))));
  s.value = style.font; s.onchange = () => { style.font = s.value; changed(); props(); };
  const b = h("button", { type: "button", className: "fontpick", title: t("Scegli il font con l'anteprima") }, "Aa");
  b.onclick = async () => { const f = await chooseFont(style.font); if (f) { style.font = f; changed(); props(); } };
  return row("Font", h("span", { className: "fontsel" }, s, b));
}

// campo numerico con unità e pulsanti ▲▼ disegnati dall'app (uguali su ogni sistema)
function numField(i, unit = "") {
  const up = h("button", { type: "button", tabIndex: -1, ariaLabel: "Aumenta" }, "▲"), down = h("button", { type: "button", tabIndex: -1, ariaLabel: "Diminuisci" }, "▼");
  const bump = dir => () => { dir > 0 ? i.stepUp() : i.stepDown(); i.dispatchEvent(new Event("change")); };
  up.onclick = bump(1); down.onclick = bump(-1);
  const wrap = h("span", { className: "numf" }, i, ...(unit ? [h("em", {}, unit)] : []), h("span", { className: "stp" }, up, down));
  // larghezza = caratteri del valore più lungo previsto + 2 di abbondanza; l'unità resta sempre dopo il campo
  const fit = () => wrap.style.setProperty("--n", Math.max(3, String(i.value).length, String(i.max || "").length, String(i.min || "").length) + 2);
  fit(); i.addEventListener("input", fit); i.addEventListener("change", fit);
  return wrap;
}
function coords() {
  const el = state.selected;
  if (!el || ui.tab !== "object") return $("#coords").replaceChildren();
  const f = (label, key) => {
    const i = h("input", { type: "number", step: "0.1", value: el.box[key] });
    i.onchange = () => { el.box[key] = Number(i.value); changed(); };
    return row(label, numField(i, "mm"));
  };
  $("#coords").replaceChildren(h("h2", {}, "Posizione"), f("X", "x"), f("Y", "y"), f("Larghezza", "w"), f("Altezza", "h"));
}

// ispettore a schede: Oggetto (selezione), Documento (PDF di base), Output (imposizione)
for (const b of document.querySelectorAll("#inspTabs button")) b.onclick = () => { ui.tab = b.dataset.tab; props(); };
function props() {
  const el = state.selected, box = $("#props");
  if (el !== ui.lastSel) { ui.lastSel = el; ui.tab = el ? "object" : ui.tab === "object" ? "output" : ui.tab; }
  if (!el && ui.tab === "object") ui.tab = "output";
  for (const b of document.querySelectorAll("#inspTabs button")) b.classList.toggle("on", b.dataset.tab === ui.tab);
  for (const f of document.querySelectorAll("#columns .field")) f.classList.toggle("sel", !!el && f.querySelector("b").textContent === el.source);
  coords();
  if (ui.tab === "doc") return box.replaceChildren(...documentPanel());
  if (ui.tab === "output" || !el) return box.replaceChildren(...outputPanel());
  el.style ??= {}; el.counter ??= { start: 1, step: 1, repeat: 1 }; el.format ??= { ...FORMAT_BASE, thousands: "", decimals: 2, decimal_in: "," };
  const st = el.style;
  st.cmyk ??= [0, 0, 0, 100];
  const out = [h("h2", {}, el.type === "counter" ? "Numeratore" : el.source ? `Campo ${el.source}` : "Testo")];
  if (el.type !== "image") {
    const area = h("textarea", { value: el.content });
    area.oninput = () => { el.content = area.value; changed(); };
    const fields = { "": "Inserisci campo…", numeratore: "numeratore", ...Object.fromEntries(activeColumns().map(c => [c.name, c.name])) };
    const add = select(fields, "", name => {
      if (!name) return;
      area.setRangeText(`<<${name}>>`, area.selectionStart, area.selectionEnd, "end");
      el.content = area.value; add.value = ""; changed();
    });
    out.push(row("Testo (<<campo>>)", add), area);
  }
  if (el.type !== "counter") out.push(row("Tipo", select(TYPES, el.type, v => {
    el.type = v;
    // il riquadro di testo è minimo: cambiando tipo prende l'ingombro adatto
    const min = { barcode: [45, 15], image: [30, 30] }[v];
    if (min) { el.box.w = Math.max(el.box.w, min[0]); el.box.h = Math.max(el.box.h, min[1]); }
    changed(); props();
  })));
  const textual = ["text", "number", "counter"].includes(el.type);
  if (textual) {
    out.push(h("h3", {}, "Carattere"), fontRow(st),
      flags(st, [["bold", "Grassetto", "<b>B</b>"], ["italic", "Corsivo", "<i>I</i>"], ["underline", "Sottolineato", "<u>U</u>"], ["strike", "Barrato", "<s>S</s>"]]),
      input("Dimensione", st, "size", "number", { min: 1, unit: "pt" }), input("Interlinea (× dimensione)", st, "leading", "number", { min: 0.5, step: 0.05 }),
      input("Spaziatura", st, "tracking", "number", { step: 0.1, min: -20, max: 100, unit: "pt" }),
      choice("Maiuscole", st, "case", { none: "Come nel testo", upper: "MAIUSCOLE", lower: "minuscole", smallcaps: "Maiuscoletto" }),
      h("h3", {}, "Paragrafo"), seg(st, "align", ALIGN), seg(st, "valign", VALIGN),
      input("A capo automatico", el, "wrap", "checkbox"),
      choice("Se non entra", el, "overflow", { shrink: "Riduci fino al minimo", error: "Segnala errore" }));
    if (el.overflow !== "error") out.push(input("Dimensione minima (pt)", st, "min_size", "number", { min: 1 }));
  }
  if (el.type === "image") {
    out.push(h("h3", {}, "Immagine"), choice("Adattamento", el, "fit", { contain: "Contieni", fill: "Riempi (deforma)", cover: "Ritaglia" }),
      seg(st, "align", ALIGN.slice(0, 3)), seg(st, "valign", VALIGN), input("Bordo (pt)", el, "border", "number", { min: 0, step: 0.25 }));
    if (el.border) out.push(...colorBlock(st, "Colore del bordo"));
    out.push(h("p", { className: "hint" }, "JPG, PNG o TIFF. Sotto 150 dpi errore, sotto 300 dpi avviso."));
  }
  if (el.type === "barcode") {
    out.push(h("h3", {}, "Codice a barre"), choice("Simbologia", el, "symbology", Object.fromEntries(state.me.barcodes.map(b => [b, b.toUpperCase()]))),
      input("Testo leggibile", el, "show_text", "checkbox"),
      input("Modulo mm (0 = adatta)", el, "module", "number", { min: 0, step: 0.01 }),
      input("Modulo minimo mm", el, "min_module", "number", { min: 0, step: 0.01 }));
  }
  if (textual || el.type === "barcode") out.push(...colorBlock(st, el.type === "barcode" ? "Colore barre" : "Colore"));
  out.push(...background(st));
  out.push(choice("Rotazione", el, "rotate", ROT));
  // formato numerico per ogni segnaposto del testo libero (colonne non numeriche comprese)
  const placeholders = !textual ? [] : [...new Set([...el.content.matchAll(/<<([^<>]+)>>/g)].map(m => m[1].trim()))]
    .filter(n => n !== "numeratore" && !(el.type === "number" && n === el.source));
  for (const n of placeholders) {
    const cur = el.formats?.[n];
    const decimalIn = (state.data?.meta.columns || []).find(c => c.name === n)?.decimal_in || ",";
    out.push(row(`<<${n}>> formato`, select(FORMATS, cur ? String(cur.decimals) : "", v => {
      el.formats = { ...el.formats };
      if (v === "") delete el.formats[n];
      else el.formats[n] = { ...FORMAT_BASE, thousands: ".", decimals: Number(v), decimal_in: decimalIn };
      changed(); props();
    })));
  }
  if (el.type === "number") {
    out.push(h("h3", {}, "Numero"), input("Caratteri minimi (0001)", el.format, "pad", "number", { min: 0 }),
      choice("Separatore migliaia", el.format, "thousands", { "": "Nessuno", ".": "Punto", ",": "Virgola", " ": "Spazio" }),
      choice("Decimale", el.format, "decimal", { ",": "Virgola", ".": "Punto" }),
      input("N. decimali", el.format, "decimals", "number", { min: 0, max: 6 }),
      choice("Decimale nel file", el.format, "decimal_in", { ",": "Virgola", ".": "Punto" }),
      input("Colore se negativo", st, "neg_color", "checkbox"));
    if (st.neg_color) { st.neg_cmyk ??= [0, 100, 100, 0]; out.push(cmykRow(st.neg_cmyk)); }
  }
  const counts = el.type !== "image" && el.content.includes("<<numeratore>>");
  if (counts) {
    out.push(h("h3", {}, "Numeratore"), counterInput("Valore iniziale", el, "start"), counterInput("Valore finale", el, "end"), counterInput("Incremento", el, "step", { min: 1 }),
      counterInput("Ripeti per record", el, "repeat", { min: 1 }),
      choice("Ambito", el.counter, "scope", { record: "Un numero per record", page: "Un numero per pagina" }),
      input("Cifre minime (0001)", el.format, "pad", "number", { min: 0 }),
      choice("Migliaia", el.format, "thousands", { "": "Nessuno", ".": "Punto" }),
      input("Prefisso", el.format, "prefix"), input("Suffisso", el.format, "suffix"),
      h("p", { className: "hint" }, "Riparte dal valore iniziale a ogni lavoro."));
  }
  const del = h("button", { type: "button" }, "Elimina oggetto");
  del.onclick = () => remove(el);
  const dup = h("button", { type: "button", title: "Duplica (Ctrl/Cmd+D)" }, "Duplica");
  dup.onclick = () => { const c = structuredClone(el); c.box.x = round(c.box.x + 5); c.box.y = round(c.box.y + 5); state.elements.push(c); select1(c); schedule(); };
  box.replaceChildren(...out, h("div", { className: "row" }, dup, del));
}

// ---- output: tipo, foglio, abbondanza, segni di taglio, esportazione
function outputPanel() {
  const o = state.output;
  const set = (key, v) => { o[key] = v; schedule(); if (state.view === "sheet") sheetView(); };
  const num = (label, key, opts = {}) => {
    const i = h("input", { type: "number", step: "any", ...opts, value: o[key] });
    i.onchange = () => { set(key, Number(i.value)); props(); };
    return row(label, numField(i));
  };
  const flag = (label, key) => {
    const i = h("input", { type: "checkbox", checked: !!o[key] });
    i.onchange = () => { set(key, i.checked); props(); };
    return row(label, i);
  };
  const out = [h("h2", {}, "Output"), row("Tipo", select(OUTPUTS, o.mode, v => { set("mode", v); props(); }))];
  if (o.mode !== "none") {
    const key = `${o.sheet_w}x${o.sheet_h}`;
    out.push(row("Foglio", select(SHEETS, SHEETS[key] ? key : "custom", v => {
      if (v !== "custom") { const [w, hh] = v.split("x").map(Number); o.sheet_w = w; o.sheet_h = hh; set("sheet_w", w); }
      props();
    })), h("div", { className: "colrow" }, num("L", "sheet_w", { min: 20, title: "Larghezza mm" }), num("A", "sheet_h", { min: 20, title: "Altezza mm" })));
    const swap = h("button", { type: "button", title: "Ruota il foglio" }, "⟲ Orientamento");
    swap.onclick = () => { [o.sheet_w, o.sheet_h] = [o.sheet_h, o.sheet_w]; set("sheet_w", o.sheet_w); props(); };
    out.push(swap);
  }
  if (o.mode === "cut_stack" || o.mode === "nup") {
    out.push(h("div", { className: "colrow" }, num("Col.", "cols", { min: 1, max: 50, step: 1, title: "Colonne" }), num("Righe", "rows", { min: 1, max: 50, step: 1 })),
      num("Spazio tra pagine mm", "gap", { min: 0 }));
    if (o.mode === "nup") out.push(flag("Rotazione 180° per riga", "rotate_rows"));
    if (o.mode === "cut_stack") out.push(h("p", { className: "hint" }, "Pagine per pila = pagine ÷ posizioni del foglio, calcolato dal programma."));
  }
  if (o.mode === "saddle") {
    out.push(flag("Segnatura", "signature"));
    if (o.signature) out.push(num("Fogli per fascicolo", "sheets", { min: 1, max: 64, step: 1 }));
    out.push(h("p", { className: "hint" }, o.signature ? `${o.sheets * 4} pagine per fascicolo. Un libretto per record, pagine portate al multiplo di 4.`
      : "Un unico fascicolo con tutte le pagine del record. Pagine portate al multiplo di 4."));
  }
  if (o.mode !== "none") {
    out.push(h("h3", {}, "Abbondanza e segni"), num("Abbondanza mm", "bleed", { min: 0, max: 20 }), flag("Segni di taglio", "marks"));
    if (o.marks) out.push(h("div", { className: "colrow" }, num("Lungh.", "mark_length", { min: 0.5, title: "Lunghezza mm" }), num("Dist.", "mark_offset", { min: 0, title: "Distanza dal rifilo mm" })),
      num("Spessore pt", "mark_width", { min: 0.05, step: 0.05 }));
  }
  return out;
}
function documentPanel() {
  const bleedBtn = h("button", { type: "button", title: "Definisce o genera le abbondanze del PDF di base" }, "Abbondanze del PDF…");
  bleedBtn.onclick = () => $("#bleedbtn").click();
  const p = state.pdf?.meta.pages[0];
  return [h("h2", {}, "PDF di base"),
    ...(p ? [row("Pagine", h("b", {}, String(state.pdf.meta.pages.length))), row("Formato", h("b", {}, `${p.trim[2].toFixed(1)} × ${p.trim[3].toFixed(1)} mm`))] : []),
    bleedBtn, ...boxInfo(),
    h("p", { className: "hint" }, "Nome e posizione del file si scelgono all'esportazione.")];
}
function boxInfo() {
  const p = pageMeta();
  if (!p?.boxes) return [];
  const mm = v => (v / (72 / 25.4)).toFixed(1);
  const rows = Object.entries(p.boxes).map(([k, b]) => h("tr", {}, h("td", {}, k), h("td", {}, `${mm(b[2] - b[0])} × ${mm(b[3] - b[1])}`)));
  return [h("details", {}, h("summary", {}, `Box della pagina ${pageNo()}` + (p.rotate ? ` · ruotata ${p.rotate}°` : "")),
    h("table", { className: "boxes" }, ...rows))];
}

// ---- pagine (miniature in basso)
function thumbs() {
  if (!state.pdf) return $("#strip").replaceChildren();
  $("#strip").replaceChildren(...state.pdf.meta.pages.map((p, i) => {
    const f = h("figure", { title: `Pagina ${i + 1} · doppio clic per aprirla` },
      h("img", { src: `/api/assets/${state.pdf.id}/page/${i + 1}?dpi=24`, loading: "lazy", alt: "" }), h("figcaption", {}, String(i + 1)));
    f.dataset.page = i + 1;
    f.classList.toggle("on", i + 1 === pageNo());
    f.ondblclick = () => { $("#page").value = i + 1; state.selected = null; view("page"); };
    return f;
  }));
}
$("#page").onchange = () => { state.selected = null; ui.preview ? previewRecord() : (showPage(), draw()); };
$("#pprev").onclick = () => { $("#page").value = Math.max(1, pageNo() - 1); $("#page").onchange(); };
$("#pnext").onclick = () => { $("#page").value = Math.min(state.pdf?.meta.pages.length || 1, pageNo() + 1); $("#page").onchange(); };

// ---- anteprima con i dati
async function previewRecord() {
  showPage();
  const blob = await api("preview", { ...payload(), record: Number($("#record").value), page: pageNo() });
  URL.revokeObjectURL($("#bg").src);
  $("#bg").src = URL.createObjectURL(blob);
}
function setPreview(on) {
  ui.preview = on;
  $("#preview").classList.toggle("on", on);
  $("#preview").setAttribute("aria-pressed", on);
  $("#preview").title = on ? "Torna all'editor" : "Anteprima con i dati del record"; // stesso pulsante: la barra non cambia mai
  $("#layer").hidden = on; applyMagnet();
  if (on) previewRecord().catch(() => setPreview(false)); else showPage();
}
$("#preview").onclick = () => (state.view === "sheet" ? sheetView() : setPreview(!ui.preview));
const recValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
Object.defineProperty($("#record"), "value", { get() { return recValue.get.call(this); }, set(v) { recValue.set.call(this, v); recShow(); } });
const recTotal = () => state.data?.meta.records || 1;
function recShow() { $("#recshow").value = `${Number($("#record").value) || 1}/${recTotal()}`; }
function recGo(n) {
  n = Math.min(recTotal(), Math.max(1, Math.trunc(n) || 1));
  $("#record").value = n;
  $("#record").onchange();
}
$("#rprev").onclick = () => recGo(Number($("#record").value) - 1);
$("#rnext").onclick = () => recGo(Number($("#record").value) + 1);
$("#recshow").onfocus = e => { e.target.value = $("#record").value; e.target.select(); };
$("#recshow").onblur = recShow;
$("#recshow").onkeydown = e => { if (e.key === "Enter") { recGo(Number(e.target.value)); e.target.blur(); } };
$("#record").onchange = () => { if (ui.preview) previewRecord(); if (state.view === "sheet") sheetView(); };
function editor() { setPreview(false); }

// ---- vista foglio: geometria dal server, pagine come anteprime dei record
$("#vpage").onclick = () => view("page");
$("#vsheet").onclick = () => view("sheet");
function view(v) {
  state.view = v;
  $("#vpage").classList.toggle("on", v === "page"); $("#vsheet").classList.toggle("on", v === "sheet");
  $("#stage").hidden = v === "sheet"; $("#sheetview").hidden = v !== "sheet";
  $("#pagenav").hidden = v === "sheet"; $("#sheetnav").hidden = v !== "sheet";
  for (const id of ["#rulers", "#magnet", "#trimtog"]) $(id).disabled = v === "sheet";
  ui.zoom = "fit"; // pagina e foglio hanno scale diverse: si riparte adattati alla finestra
  if (v === "sheet") sheetView(); else { showPage(); draw(); }
}
const sheetCache = new Map();
let sheetToken = 0;
async function sheetView() {
  if (!state.pdf || !state.data) return;
  const token = ++sheetToken;
  const g = await api("sheet", { pdf_id: state.pdf.id, data_id: state.data.id, output: outputPayload(), split: WHOLE, side: state.side })
    .catch(() => null);
  if (!g || token !== sheetToken) return;
  state.side = g.side;
  $("#sideno").value = g.side + 1; $("#sidecount").textContent = "/ " + g.sides;
  const [sw, sh] = g.sheet, k = ui.zoom === "fit" ? fitScale(sw, sh) : 96 / 25.4 * ui.zoom;
  $("#zoom").value = Math.round(k / (96 / 25.4) * 100);
  const box = h("div", { className: "sheet" });
  Object.assign(box.style, { width: sw * k + "px", height: sh * k + "px" });
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${sw} ${sh}`);
  const line = (x1, y1, x2, y2, cls) => { const l = document.createElementNS(svg.namespaceURI, "line"); Object.entries({ x1, y1, x2, y2, class: cls }).forEach(([a, v]) => l.setAttribute(a, v)); svg.append(l); };
  const specKey = JSON.stringify(state.elements);
  for (const s of g.slots) {
    const [x, y, w, hh] = s.box;
    const cell = h("div", { className: "slot" + (s.page == null ? " blank" : "") });
    Object.assign(cell.style, { left: x * k + "px", top: y * k + "px", width: w * k + "px", height: hh * k + "px" });
    if (s.rotate) cell.style.transform = "rotate(180deg)";
    if (s.page == null) cell.textContent = "bianca";
    else {
      cell.title = `Record ${s.record} · pagina ${s.page}`;
      const img = h("img", { alt: "" });
      // la pagina dell'anteprima comprende l'abbondanza: si ritaglia al rifilo
      const p = state.pdf.meta.pages[s.page - 1], [tx, ty, tw, th] = p.trim;
      Object.assign(img.style, { width: p.w / tw * 100 + "%", height: p.h / th * 100 + "%", left: -tx / tw * 100 + "%", top: -ty / th * 100 + "%" });
      const key = `${specKey}|${state.data.id}|${state.images?.id}|${s.record}|${s.page}`;
      if (!sheetCache.has(key)) {
        if (sheetCache.size > 60) sheetCache.clear();
        sheetCache.set(key, api("preview", { ...payload(), record: s.record, page: s.page, dpi: 72 }).then(b => URL.createObjectURL(b)).catch(() => ""));
      }
      sheetCache.get(key).then(u => { if (u) img.src = u; });
      cell.append(img, h("small", {}, `${s.record}·${s.page}`));
    }
    box.append(cell);
  }
  if (g.marks) {
    const [bx, by, bw, bh] = g.block, off = g.mark_offset, len = g.mark_length;
    const xs = [...new Set(g.slots.flatMap(s => [s.box[0], s.box[0] + s.box[2]]))];
    const ys = [...new Set(g.slots.flatMap(s => [s.box[1], s.box[1] + s.box[3]]))];
    for (const x of xs) { line(x, by - off, x, by - off - len, "mark"); line(x, by + bh + off, x, by + bh + off + len, "mark"); }
    for (const y of ys) { line(bx - off, y, bx - off - len, y, "mark"); line(bx + bw + off, y, bx + bw + off + len, y, "mark"); }
    if (g.fold) { line(sw / 2, 0, sw / 2, by - 1, "fold"); line(sw / 2, by + bh + 1, sw / 2, sh, "fold"); }
  }
  box.append(svg);
  const info = h("p", { className: "hint" }, `Foglio ${sw.toFixed(0)} × ${sh.toFixed(0)} mm · ${g.sides} facciate per il primo file (${g.records} record)`);
  $("#sheetview").replaceChildren(box, info, ...g.warnings.map(w => h("p", { className: "warn" }, w)));
}
$("#sideno").onchange = () => { state.side = Math.max(0, Number($("#sideno").value) - 1); sheetView(); };
$("#sprev").onclick = () => { state.side = Math.max(0, state.side - 1); sheetView(); };
$("#snext").onclick = () => { state.side += 1; sheetView(); };
function refreshView() { if (state.view === "sheet") sheetView(); else { showPage(); draw(); } }

// ---- preflight: in tempo reale (con pausa) e su richiesta
function outputPayload() {
  const o = state.output;
  if (o.mode === "none") return { mode: "none" };
  const { signature, ...rest } = o;
  return { ...rest, sheets: o.mode === "saddle" && signature ? o.sheets : 0 };
}
const payload = () => {
  if (!state.pdf || !state.data) { toast("Carica PDF e dati"); throw new Error("incompleto"); }
  return { pdf_id: state.pdf.id, data_id: state.data.id, images_id: state.images?.id, spec: { elements: state.elements } };
};
function schedule() {
  clearTimeout(ui.check);
  if (state.pdf && state.data) ui.check = setTimeout(() => runPreflight().catch(() => {}), 1200);
}
let lastCheck = null, checkToken = 0;
async function runPreflight() {
  if (!state.pdf || !state.data) return null;
  const token = ++checkToken;
  $("#preflight").classList.add("busy");
  try {
    const r = await api("preflight", { ...payload(), output: outputPayload(), split: WHOLE });
    if (token === checkToken) { lastCheck = r; showCheck(r); }
    return r;
  } finally { $("#preflight").classList.remove("busy"); }
}
function showCheck(r) {
  const i = r.info, items = [];
  if (!r.errors.length && !r.warnings.length) items.push(h("p", { className: "ok" }, "✓ Nessun problema"));
  items.push(...r.errors.map(e => h("p", { className: "err" }, e)), ...r.warnings.map(w => h("p", { className: "warn" }, w)));
  items.push(h("p", { className: "hint" }, `${i.records} record · ${i.pages} pagine (${i.pages_per_record} per record) · ${i.objects} oggetti`
    + (i.sheets ? ` · ${i.sheets} facciate per file` : "") + ` · ${i.files} file`));
  $("#preflight").replaceChildren(...items);
}
$("#runcheck").onclick = () => runPreflight().catch(() => {});

function confirmWarnings(list) {
  const d = $("#warndlg");
  $("#warnlist").replaceChildren(...list.map(w => h("li", {}, w)));
  d.returnValue = "";
  return new Promise(resolve => { d.onclose = () => resolve(d.returnValue === "ok"); d.showModal(); });
}
$("#warnok").onclick = () => $("#warndlg").close("ok");
$("#warnno").onclick = () => $("#warndlg").close();

$("#generate").onclick = async () => {
  const r = await runPreflight();
  if (!r) return toast("Carica PDF e dati");
  if (r.errors.length) {
    if ($("#eview").classList.contains("noleft")) $("#togleft").click();
    return toast(`Export bloccato: ${r.errors.length} errori nel preflight`);
  }
  if (r.warnings.length && !(await confirmWarnings(r.warnings))) return;
  queued(await api("jobs", { ...payload(), output: outputPayload(), split: WHOLE, name: state.docName, accepted: r.warnings }));
};
function queued({ id }) { state.jobIds.push(id); toast("PDF in preparazione: poi premi Esporta PDF"); refresh(); }

// ---- passo «Campi»: attiva/escludi e tipo di ogni campo riconosciuto
function mapFields(dataAsset, done, inEditor = false) {
  if (dataAsset.name === COPIES) return done();
  const cols = dataAsset.meta.columns.map(c => ({ ...c, enabled: c.enabled !== false }));
  $("#maprows").replaceChildren(...cols.map(c => {
    const on = h("input", { type: "checkbox", checked: c.enabled });
    on.onchange = () => (c.enabled = on.checked);
    const tr = h("tr", {}, h("td", {}, on), h("td", {}, h("b", {}, c.name)), h("td", {}, h("small", {}, c.sample)),
      h("td", {}, select(TYPES, c.type, v => (c.type = v))));
    return tr;
  }));
  $("#wizard").hidden = false;
  $("#wz-cancel").hidden = !inEditor && !(state.pdf && state.data);
  step(3);
  $("#map-back").onclick = () => (inEditor ? ($("#wizard").hidden = true) : step(2));
  $("#map-ok").onclick = () => {
    if (!cols.some(c => c.enabled)) return toast("Attiva almeno un campo");
    cols.forEach((c, i) => Object.assign(dataAsset.meta.columns[i], { enabled: c.enabled, type: c.type }));
    if (inEditor) $("#wizard").hidden = true;
    done();
  };
}
