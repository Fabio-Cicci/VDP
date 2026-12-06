const $ = s => document.querySelector(s);
let PX = 96 / 25.4; // pixel per mm, in base allo zoom
const state = { pdf: null, data: null, images: null, elements: [], selected: null, me: null, jobIds: [] };
let isDesk = false; // app desktop: un solo lavoro alla volta, salvataggio con dialogo nativo
const hashParams = new URLSearchParams(location.hash.slice(1));
const invite = hashParams.get("invite"), resetToken = hashParams.get("reset");

// textContent/value ovunque: nomi di colonne e file sono input non fidati
function h(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids);
  return e;
}
// Sostituti di prompt() e confirm(): stessa finestra dell'app su server e desktop
function ask(message, value = "", { type = "text", input = true } = {}) {
  const d = $("#askdlg"), i = d.querySelector("input");
  d.querySelector("p").textContent = message;
  i.hidden = !input; i.type = type; i.value = value;
  d.returnValue = "";
  return new Promise(resolve => {
    d.onclose = () => resolve(d.returnValue === "ok" ? (input ? i.value : true) : null);
    d.showModal();
    if (input) i.select();
  });
}
const askYes = async message => (await ask(message, "", { input: false })) === true;
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(t.timer);
  t.timer = setTimeout(() => (t.hidden = true), 6000);
}
async function api(url, body, method) {
  const form = body instanceof FormData;
  const r = await fetch("/api/" + url, {
    method: method || (body ? "POST" : "GET"),
    headers: { "X-Requested-With": "vdp", ...(body && !form ? { "Content-Type": "application/json" } : {}) },
    body: form ? body : body && JSON.stringify(body),
  });
  if (!r.ok) {
    const e = (await r.json().catch(() => ({}))).error || "Errore " + r.status;
    if (r.status === 401 && url !== "login") showAuth();
    if (r.status === 401 && url === "me") throw new Error(e); // verifica di sessione all'avvio: niente avviso
    if (r.status === 402) checkLicense(); // licenza scaduta o revocata durante la sessione
    if (!url.startsWith("impose/")) toast(e); // l'anteprima mostra l'errore sul posto
    throw new Error(e);
  }
  return r.headers.get("content-type").startsWith("image/") ? r.blob() : r.json();
}

function authMode(mode) { // login | forgot | reset
  $("#auth").hidden = mode !== "login";
  $("#forgotform").hidden = mode !== "forgot";
  $("#resetform").hidden = mode !== "reset";
}
let setupMode = false; // desktop, primo avvio: nessun cliente locale ancora
async function probeSetup() {
  const r = await fetch("/api/desktop/setup");
  return r.ok && (await r.json()).needed;
}
async function showAuth() {
  $("#app").hidden = true; $("#wizard").hidden = true;
  setupMode = await probeSetup();
  authMode(resetToken ? "reset" : "login");
  $("#company").hidden = !(invite || setupMode);
  $("#forgot-link").hidden = !!invite || setupMode;
  $("#auth button").textContent = setupMode ? "Crea l'account" : invite ? "Registrati con l'invito" : "Entra";
}
$("#auth").onsubmit = async e => {
  e.preventDefault();
  const b = Object.fromEntries(new FormData(e.target));
  if (setupMode) { await api("desktop/setup", b); setupMode = false; return start(); }
  await api(invite ? "register" : "login", { ...b, token: invite });
  if (invite) location.href = "/"; else start();
};
$("#forgot-link").onclick = e => { e.preventDefault(); authMode("forgot"); };
document.querySelectorAll(".back").forEach(a => a.onclick = e => { e.preventDefault(); location.hash = ""; authMode("login"); });
$("#forgotform").onsubmit = async e => {
  e.preventDefault();
  await api("password/forgot", Object.fromEntries(new FormData(e.target)));
  toast("Se l'indirizzo è registrato, riceverai il link per reimpostare la password");
  authMode("login");
};
$("#resetform").onsubmit = async e => {
  e.preventDefault();
  await api("password/reset", { token: resetToken, password: new FormData(e.target).get("password") });
  location.href = "/"; // torna all'accesso con la nuova password
};

const LICENSE_TEXT = {
  none: "Inserisci la chiave di licenza per attivare l'app.",
  trial: "Versione di prova.",
  expired: "Periodo di prova terminato: app in sola lettura. Inserisci la chiave di licenza per continuare.",
  invalid: "Licenza non valida: reinserisci la chiave.",
  readonly: "Licenza non verificabile da oltre 60 giorni: app in sola lettura. Connettiti a internet per rinnovarla.",
};
// Solo nella versione desktop: sul server l'endpoint non esiste e il banner resta nascosto
async function checkLicense() {
  const r = await fetch("/api/desktop/license");
  if (!r.ok) return;
  const { state, days_left } = await r.json();
  const box = $("#license");
  box.hidden = state === "active";
  box.querySelector("p").textContent = state === "trial"
    ? `Versione di prova: ${days_left === 1 ? "ultimo giorno" : `ancora ${days_left} giorni`}. Inserisci la chiave per attivare la licenza.`
    : LICENSE_TEXT[state] || "";
  box.querySelector("form").hidden = state === "readonly";
  box.classList.toggle("trial", state === "trial");
  setReadOnly(!["active", "trial"].includes(state));
}
// Sola lettura: disattiva i comandi di scrittura (.wr) e il contenuto dell'area di lavoro
function setReadOnly(on) {
  document.body.classList.toggle("readonly", on);
  document.querySelectorAll("#app header .wr").forEach(e => (e.inert = on));
  document.querySelectorAll("#app > *:not(header):not(#license)").forEach(e => (e.inert = on));
}
$("#licform").onsubmit = async e => {
  e.preventDefault();
  const key = e.target.key.value.trim();
  try { await api("desktop/license/activate", { key }); e.target.reset(); await checkLicense(); toast("Licenza attivata"); }
  catch { /* errore già mostrato da api() */ }
};
// ---- Condizioni d'uso (solo desktop). Il server rifiuta comunque le scritture finché non sono accettate.
async function showTerms(mustAccept) {
  const box = $("#terms"), text = $("#terms-text");
  if (!text.childElementCount) text.innerHTML = await (await fetch("/static/termini.html")).text(); // file nostro
  const boxes = ["#terms-ok", "#terms-risk", "#terms-specific"].map(id => $(id));
  for (const b of boxes) { b.checked = false; b.disabled = true; }
  $("#terms-accept").disabled = true;
  for (const id of ["#terms-accept-box", "#terms-hint", "#terms-decline", "#terms-accept"]) $(id).hidden = !mustAccept;
  $("#terms-close").hidden = mustAccept;
  text.scrollTop = 0;
  box.hidden = false;
  text.focus();
  // le caselle si attivano solo dopo aver scorso tutto il testo
  const read = () => {
    if (text.scrollTop + text.clientHeight < text.scrollHeight - 8) return;
    for (const b of boxes) b.disabled = false;
    $("#terms-hint").textContent = "Spunta tutte e tre le caselle per accettare.";
  };
  text.onscroll = read;
  read(); // finestra abbastanza alta da mostrare tutto
  const all = () => ($("#terms-accept").disabled = !boxes.every(b => b.checked));
  for (const b of boxes) b.onchange = all;
  $("#terms-copy").onclick = async () => {
    const r = await window.pywebview?.api?.save_terms?.();
    if (r?.error) toast(r.error); else if (r?.saved) toast("Copia salvata in " + r.saved);
  };
  return new Promise(resolve => {
    $("#terms-close").onclick = () => { box.hidden = true; resolve(); };
    $("#terms-accept").onclick = async () => {
      const { version } = await (await fetch("/api/desktop/terms")).json();
      await api("desktop/terms", { version, risk: $("#terms-risk").checked, specific: $("#terms-specific").checked });
      box.hidden = true; resolve();
    };
    $("#terms-decline").onclick = () => {
      if (window.pywebview?.api?.quit) return window.pywebview.api.quit();
      $("#terms-hint").textContent = "Senza accettare le condizioni non è possibile usare VDP.";
    };
  });
}
async function ensureTerms() {
  const r = await fetch("/api/desktop/terms");
  if (r.ok && !(await r.json()).accepted) await showTerms(true);
}
$("#termsbtn").onclick = () => showTerms(false);

// Salva e Chiudi restano grigi finché non c'è un lavoro aperto
function updateButtons() {
  for (const id of ["#saveproject", "#closejob"]) $(id).disabled = !(state.pdf || state.jobIds.length);
}
async function start() {
  state.me = await api("me");
  await checkLicense();
  $("#auth").hidden = true; $("#app").hidden = false;
  const desk = await fetch("/api/desktop/setup").then(r => r.ok ? r.json() : null).catch(() => null);
  isDesk = !!desk;
  document.body.classList.toggle("desk", isDesk);
  if (isDesk) await ensureTerms(); // prima di qualunque operazione sui file
  // ogni avvio parte pulito: lo stato dell'editor non sopravvive alla chiusura, i file rimasti sarebbero orfani
  if (isDesk) await api("desktop/close", {});
  // desktop di prova senza credenziali: un solo utente locale, niente inviti né uscita
  for (const id of ["#logout", "#wz-logout"]) $(id).hidden = !!desk?.auto;
  $("#invite").hidden = state.me.role !== "owner" || !!desk?.auto;
  $("#fontrow").hidden = state.me.role !== "owner";
  quota(); loadJobs();
  await loadPrefs();
  await Promise.all([loadTemplates(), loadAssets()]);
  updateButtons();
  openWizard();
}
$("#up-font").onchange = async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  const f = new FormData();
  f.append("file", file);
  try {
    const r = await api("fonts", f);
    state.me.fonts = r.fonts;
    toast(`Font caricato: ${r.font}`);
  } catch (err) { toast(err); }
};
function quota() {
  const m = state.me;
  $("#quota").textContent = `${m.name} · ${m.used_pages}/${m.month_pages} pagine · ${Math.round(m.used_storage / 1048576)} MB`;
}

for (const kind of ["data", "images"]) {
  $("#up-" + kind).onchange = async e => {
    const f = new FormData();
    if (!e.target.files[0]) return;
    f.append("file", e.target.files[0]);
    e.target.value = "";
    state[kind] = kind === "pdf" ? await uploadPdf(f) : await api("upload/" + kind, f);
    if (state[kind].meta?.warnings?.length) toast(state[kind].meta.warnings.join(" · "));
    if (kind === "pdf") { state.elements = []; state.selected = null; $("#page").value = 1; showPage(); }
    if (kind === "data") columns();
    files(); loadAssets(); draw();
  };
}
// PDF protetto: chiede la password e riprova. Non viene memorizzata né salvata nel browser.
async function uploadPdf(f) {
  for (let pw = "", i = 0; ; i++) {
    f.set("password", pw);
    try { return await api("upload/pdf", f); }
    catch (err) {
      if (!/protetto/.test(err.message) || i === 2) throw err;
      pw = (await ask("PDF protetto da password. Inserisci la password:", "", { type: "password" })) ?? "";
      if (!pw) throw err;
    }
  }
}
function files() {
  $("#copies").hidden = state.data?.name !== COPIES; // dati generati: si cambia solo il numero di copie
  $("#files").textContent = [state.pdf?.name, state.data && `${state.data.name} (${state.data.meta.records} record)`,
    state.images?.name].filter(Boolean).join(" · ") || "Carica PDF e dati.";
  updateButtons();
}

const TYPES = { text: "Testo", number: "Numero", barcode: "Codice a barre", image: "Immagine" };
const FORMATS = { "": "Testo così com'è", 2: "1.234,50", 0: "1.234" };
const FORMAT_BASE = { decimal: ",", pad: 0, prefix: "", suffix: "" };
function select(options, value, onchange) {
  const s = h("select", {}, ...Object.entries(options).map(([v, t]) => h("option", { value: v }, t)));
  s.value = value; s.onchange = () => onchange(s.value);
  return s;
}
function columns() {
  $("#columns").replaceChildren(...state.data.meta.columns.map((c, i) => {
    const d = h("div", { className: "field", draggable: true }, h("b", {}, c.name), h("small", {}, c.sample),
      select(TYPES, c.type, v => (c.type = d.dataset.type = v)));
    d.dataset.type = c.type;
    d.ondragstart = e => e.dataTransfer.setData("text/plain", String(i));
    return d;
  }));
}
$("[data-counter]").ondragstart = e => e.dataTransfer.setData("text/plain", "counter");

const pageNo = () => Number($("#page").value) || 1;
function showPage() {
  if (!state.pdf) return;
  const p = state.pdf.meta.pages[pageNo() - 1];
  if (!p) { $("#page").value = 1; return showPage(); }
  const zoom = $("#zoom").value, area = $("#main");
  PX = zoom === "fit" ? Math.max(1, Math.min(14, (area.clientWidth - 70) / p.w, (area.clientHeight - 130) / p.h))
    : 96 / 25.4 * Number(zoom);
  const [tx, ty, tw, th] = p.trim;
  const bleeds = tx > 0.1 || ty > 0.1 || p.w - tw > 0.1;
  $("#trim").hidden = !bleeds;
  place($("#trim"), { x: tx, y: ty, w: tw, h: th });
  Object.assign($("#bg"), { src: `/api/assets/${state.pdf.id}/page/${pageNo()}`, width: Math.round(p.w * PX), height: Math.round(p.h * PX) });
  editor();
}
$("#page").onchange = () => { state.selected = null; showPage(); draw(); };
$("#zoom").onchange = () => { showPage(); draw(); };

$("#stage").ondragover = e => e.preventDefault();
$("#stage").ondrop = e => {
  e.preventDefault();
  const key = e.dataTransfer.getData("text/plain");
  const col = state.data?.meta.columns[key];
  if (!state.pdf || (!col && key !== "counter")) return toast("Carica prima il PDF e i dati");
  const r = $("#layer").getBoundingClientRect();
  const type = col ? col.type : "counter";
  const size = { barcode: [45, 18], image: [30, 30] }[type] || [50, 7];
  state.elements.push({
    page: pageNo(), type, source: col ? col.name : "", content: `<<${col ? col.name : "numeratore"}>>`,
    box: { x: round((e.clientX - r.left) / PX), y: round((e.clientY - r.top) / PX), w: size[0], h: size[1] },
    style: { font: state.me.fonts.includes("DejaVuSans") ? "DejaVuSans" : state.me.fonts[0], size: 11, cmyk: [0, 0, 0, 100], align: "left" },
    format: { thousands: type === "number" ? "." : "", decimal: ",", decimals: 2, decimal_in: col?.decimal_in || ",", pad: type === "counter" ? 4 : 0, prefix: "", suffix: "" },
    counter: { start: 1, step: 1, repeat: 1 }, symbology: col?.symbology || "code128", show_text: true, overflow: "shrink",
  });
  state.selected = state.elements.at(-1);
  draw(); props();
};
const round = v => Math.round(v * 10) / 10;
const place = (d, b) => Object.assign(d.style, { left: b.x * PX + "px", top: b.y * PX + "px", width: b.w * PX + "px", height: b.h * PX + "px" });

function draw() {
  // modelli salvati prima dei segnaposto
  for (const e of state.elements) if (!e.content && e.type !== "image") e.content = `<<${e.type === "counter" ? "numeratore" : e.source}>>`;
  $("#layer").replaceChildren(...state.elements.filter(e => e.page === pageNo()).map(el => {
    const handle = h("i");
    const d = h("div", { className: "el" + (el === state.selected ? " on" : "") },
      el.type === "image" ? `<<${el.source}>>` : el.content, handle);
    d.dataset.type = el.type;
    place(d, el.box);
    d.onpointerdown = e => {
      e.preventDefault();
      const resize = e.target === handle, from = { ...el.box }, x = e.clientX, y = e.clientY;
      state.selected = el;
      for (const n of $("#layer").children) n.classList.toggle("on", n === d);
      props();
      d.setPointerCapture(e.pointerId);
      d.onpointermove = m => {
        const dx = (m.clientX - x) / PX, dy = (m.clientY - y) / PX;
        if (resize) Object.assign(el.box, { w: Math.max(3, round(from.w + dx)), h: Math.max(3, round(from.h + dy)) });
        else Object.assign(el.box, { x: round(from.x + dx), y: round(from.y + dy) });
        place(d, el.box);
      };
      d.onpointerup = () => { d.onpointermove = null; props(); };
    };
    return d;
  }));
  if (!state.selected) props();
}

function props() {
  const el = state.selected, box = $("#props");
  if (!el) return box.replaceChildren("Seleziona un oggetto.");
  const row = (label, node) => h("label", {}, label, node);
  const input = (label, obj, key, type = "text") => {
    const i = h("input", { type, step: "any" });
    if (type === "checkbox") i.checked = obj[key]; else i.value = obj[key] ?? ""; // campi facoltativi (es. tinta piatta): vuoti, non "undefined"
    i.onchange = () => {
      obj[key] = type === "checkbox" ? i.checked : type === "number" ? Number(i.value) : i.value;
      draw();
    };
    return row(label, i);
  };
  const ic = d => `<svg class="i" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const ICON = { x: '<path d="M3 4v16M3 12h14M13 8l4 4-4 4"/>', y: '<path d="M4 3h16M12 3v14M8 13l4 4 4-4"/>',
    w: '<path d="M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4"/>', h: '<path d="M12 3v18M8 7l4-4 4 4M8 17l4 4 4-4"/>' };
  // valori affiancati su una riga, con icona (o lettera) al posto del nome
  const pairRow = (...fields) => h("div", { className: "colrow" }, ...fields.map(([label, obj, key, icon]) => {
    const l = input(label, obj, key, "number");
    l.title = l.ariaLabel = label;
    const mark = h("span", {}); mark.innerHTML = icon.startsWith("<") ? ic(icon) : icon;
    l.replaceChildren(mark, l.lastChild);
    return l;
  }));
  const choice = (label, obj, key, opts) => row(label, select(opts, obj[key], v => { obj[key] = v; draw(); props(); }));
  const same = list => Object.fromEntries(list.map(v => [v, v]));
  const fontRow = style => {
    const s = select(same(state.me.fonts), style.font, v => { style.font = v; draw(); props(); });
    const b = h("button", { type: "button", className: "fontpick", title: t("Scegli il font con l'anteprima") }, "Aa");
    b.onclick = async () => { const f = await chooseFont(style.font); if (f) { style.font = f; draw(); props(); } };
    return row("Font", h("span", { className: "fontsel" }, s, b));
  };
  const out = [h("p", {}, el.type === "counter" ? "Numeratore" : el.source)];
  if (el.type !== "image") {
    const area = h("textarea", { value: el.content });
    area.oninput = () => { el.content = area.value; draw(); };
    const fields = { "": "Inserisci campo…", numeratore: "numeratore",
      ...Object.fromEntries((state.data?.meta.columns || []).map(c => [c.name, c.name])) };
    const add = select(fields, "", name => {
      if (!name) return;
      area.setRangeText(`<<${name}>>`, area.selectionStart, area.selectionEnd, "end");
      el.content = area.value; add.value = ""; draw();
    });
    out.push(row("Testo (<<campo>>)", add), area);
  }
  if (el.type !== "counter") out.push(row("Tipo", select(TYPES, el.type, v => {
    el.type = v;
    if (v === "barcode") el.box.h = Math.max(el.box.h, 15);
    draw(); props();
  })));
  out.push(pairRow(["X mm", el.box, "x", ICON.x], ["Y mm", el.box, "y", ICON.y]),
    pairRow(["Larghezza", el.box, "w", ICON.w], ["Altezza", el.box, "h", ICON.h]));
  const textual = ["text", "number", "counter"].includes(el.type);
  if (textual) {
    out.push(fontRow(el.style), input("Dimensione (pt)", el.style, "size", "number"),
      choice("Allineamento", el.style, "align", { left: "Sinistra", center: "Centro", right: "Destra" }),
      choice("Se non entra", el, "overflow", { shrink: "Riduci", wrap: "A capo", error: "Segnala errore" }),
      );
  }
  if (textual || el.type === "barcode") {
    out.push(pairRow(...["C", "M", "Y", "K"].map((n, i) => [n + " %", el.style.cmyk, i, n])));
    out.push(input("Tinta piatta (nome)", el.style, "spot"));
  }
  // formato numerico per ogni segnaposto del testo libero (colonne non numeriche comprese)
  const placeholders = [...new Set([...el.content.matchAll(/<<([^<>]+)>>/g)].map(m => m[1].trim()))]
    .filter(n => n !== "numeratore" && !(el.type === "number" && n === el.source)); // il numero principale ha i suoi controlli
  for (const n of placeholders) {
    const cur = el.formats?.[n];
    const decimalIn = (state.data?.meta.columns || []).find(c => c.name === n)?.decimal_in || ",";
    out.push(row(`<<${n}>> formato`, select(FORMATS, cur ? String(cur.decimals) : "", v => {
      el.formats = { ...el.formats };
      if (v === "") delete el.formats[n];
      else el.formats[n] = { ...FORMAT_BASE, thousands: ".", decimals: Number(v), decimal_in: decimalIn };
      draw(); props();
    })));
  }
  if (el.type === "number") {
    out.push(choice("Migliaia", el.format, "thousands", { "": "Nessuno", ".": "Punto", ",": "Virgola", " ": "Spazio" }),
      choice("Decimale", el.format, "decimal", { ",": "Virgola", ".": "Punto" }),
      input("N. decimali", el.format, "decimals", "number"),
      choice("Decimale nel file", el.format, "decimal_in", { ",": "Virgola", ".": "Punto" }));
  }
  const counts = el.type !== "image" && el.content.includes("<<numeratore>>");
  if (el.type === "number" || counts) out.push(input("Cifre minime (0001)", el.format, "pad", "number"));
  if (counts) {
    out.push(input("Inizio", el.counter, "start", "number"), input("Passo", el.counter, "step", "number"),
      input("Ripeti per record", el.counter, "repeat", "number"),
      choice("Migliaia", el.format, "thousands", { "": "Nessuno", ".": "Punto" }));
  }
  if (el.type === "barcode") out.push(choice("Simbologia", el, "symbology", same(state.me.barcodes)), input("Testo leggibile", el, "show_text", "checkbox"));
  const del = h("button", {}, "Elimina oggetto");
  del.onclick = () => { state.elements = state.elements.filter(e => e !== el); state.selected = null; draw(); };
  box.replaceChildren(...out, del);
}

const payload = () => {
  if (!state.pdf || !state.data) { toast("Carica PDF e dati"); throw new Error("incompleto"); }
  return { pdf_id: state.pdf.id, data_id: state.data.id, images_id: state.images?.id, spec: { elements: state.elements } };
};
function editor() { $("#layer").hidden = false; $("#edit").hidden = true; }
$("#edit").onclick = showPage;
$("#preview").onclick = async () => {
  const blob = await api("preview", { ...payload(), record: Number($("#record").value), page: pageNo() });
  URL.revokeObjectURL($("#bg").src);
  $("#bg").src = URL.createObjectURL(blob);
  $("#layer").hidden = true; $("#edit").hidden = false;
};
$("#generate").onclick = async () => queued(await api("jobs", payload()));
function queued({ id }) { state.jobIds.push(id); toast("PDF in preparazione: poi premi Esporta PDF"); refresh(); }

$("#save").onclick = async () => {
  if (!state.pdf) return toast("Carica un PDF");
  const name = await ask("Nome del modello");
  if (name) { await api("templates", { name, pdf_id: state.pdf.id, spec: { elements: state.elements } }); loadTemplates(); }
};
let saved = [], known = [];
async function loadTemplates() {
  saved = (await api("templates")).filter(t => !t.name.startsWith("job "));
  for (const [id, label] of [["#tpl", "Modelli salvati"], ["#wz-tpl", "un modello salvato…"]]) {
    $(id).replaceChildren(h("option", { value: "" }, label), ...saved.map(t => h("option", { value: t.id }, t.name)));
  }
}
$("#tpl").onchange = () => {
  const t = saved.find(t => t.id === $("#tpl").value);
  const pdf = t && known.find(a => a.id === t.pdf_id);
  if (!pdf) return t && toast("Il PDF del modello è scaduto");
  Object.assign(state, { pdf, elements: structuredClone(t.spec.elements), selected: null });
  $("#page").value = 1; showPage(); draw(); files();
};
async function loadAssets() {
  known = await api("assets");
}
$("#bleedbtn").onclick = () => {
  if (!state.pdf) return toast("Carica un PDF");
  const f = $("#bleeddlg form");
  if (prefs.bleed >= 0.5) f.elements.mm.value = prefs.bleed;
  f.elements.mode.value = prefs.bleed_mode;
  $("#bleeddlg").showModal();
};
$("#bleeddlg").onclose = async () => {
  if ($("#bleeddlg").returnValue !== "ok") return;
  const f = $("#bleeddlg form");
  const next = await api("bleed", { pdf_id: state.pdf.id, mode: f.elements.mode.value, mm: Number(f.elements.mm.value) });
  // gli oggetti restano fermi rispetto al rifilo
  for (const el of state.elements) {
    const a = state.pdf.meta.pages[el.page - 1].trim, b = next.meta.pages[el.page - 1].trim;
    Object.assign(el.box, { x: round(el.box.x + b[0] - a[0]), y: round(el.box.y + b[1] - a[1]) });
  }
  state.pdf = next;
  showPage(); draw(); files(); loadAssets();
};

let outputs = 0, lastJobs = [];
// desktop: solo i PDF del lavoro aperto
const currentJobs = () => (isDesk ? lastJobs.filter(j => state.jobIds.includes(j.id)) : lastJobs);
async function loadJobs() {
  lastJobs = await api("jobs");
  const jobs = currentJobs();
  const list = jobs.map(j => {
    const label = { queued: "in coda", running: `${Math.round(100 * j.done / j.pages)}%`, done: "pronto", failed: "errore" }[j.status];
    const d = h("div", { className: "job" }, `${j.kind} · ${j.pages} pag. · ${label} `);
    if (j.output_id) {
      const b = h("button", { type: "button", className: "link" }, isDesk ? "Esporta…" : "Scarica");
      b.dataset.save = j.output_id; // delega: i nodi sono clonati nei due pannelli
      d.append(b);
    }
    if (j.error) d.append("\n" + j.error);
    return d;
  });
  for (const box of document.querySelectorAll(".jobs")) box.replaceChildren(...list.map(d => d.cloneNode(true)));
  const n = jobs.filter(j => j.output_id).length;
  if (n !== outputs) { outputs = n; loadAssets(); }
}
async function refresh() { loadJobs(); state.me = await api("me"); quota(); }
setInterval(() => !$("#app").hidden && !document.hidden && loadJobs(), 3000);

$("#invite").onclick = async () => {
  const email = await ask("Email da invitare", "", { type: "email" });
  if (!email) return;
  const { token } = await api("invites", { email });
  await ask("Copia e invia questo link (valido 7 giorni)", `${location.origin}/#invite=${token}`);
};
$("#logout").onclick = async () => { await api("logout", {}); showAuth(); };

// Salva: nel desktop un dialogo nativo sceglie dove; un link di download sostituirebbe la pagina (WKWebView)
async function savePdf(id) {
  const desk = window.pywebview?.api;
  if (!desk) return h("a", { href: `/api/assets/${id}/download`, download: "" }).click();
  const r = await desk.save_pdf(id);
  if (r.error) toast(r.error); else if (r.saved) toast("PDF salvato in " + r.saved);
}
// Esporta: il PDF/VT è proposto solo se il documento deriva da dati variabili
function vtDialog(info) {
  const d = $("#vtdlg"), opts = $("#vtopts");
  const sel = d.querySelector("[name=vtprofile]");
  fillProfileSelect(sel, info.profiles, prefs.icc);
  const auto = sel.options[0];
  if (info.source_profile) auto.textContent = `${t("Automatico: profilo del PDF, altrimenti sRGB")} — ${info.source_profile}`;
  d.querySelector("[name=vtmode][value=pdf]").checked = true;
  opts.hidden = true;
  const box = $("#vtcols");
  box.replaceChildren(...(info.columns.length ? [h("b", {}, t("Dati da inserire in ogni parte")), h("br")] : []),
    ...info.columns.slice(0, 20).flatMap(c => [h("label", { className: "chk" }, h("input", { type: "checkbox", value: c }), " " + c), " "]));
  if (!info.data_ok) box.textContent = t("I dati di origine non sono più disponibili: genera di nuovo il PDF");
  d.onchange = e => { if (e.target.name === "vtmode") opts.hidden = e.target.value !== "vt"; };
  d.returnValue = "";
  return new Promise(resolve => {
    d.onclose = () => {
      if (d.returnValue !== "ok") return resolve(null);
      const vt = d.querySelector("[name=vtmode]:checked").value === "vt";
      resolve(vt ? { vt, profile: sel.value, columns: [...box.querySelectorAll("input:checked")].map(i => i.value) } : { vt });
    };
    d.showModal();
  });
}
$("#vtok").onclick = () => $("#vtdlg").close("ok");
$("#vtcancel").onclick = () => $("#vtdlg").close();
async function exportPdf(id) {
  let info = {};
  try { info = await api(`vt/info?asset=${id}`); } catch { /* senza informazioni: PDF normale */ }
  if (!info.eligible) return savePdf(id);
  const c = await vtDialog(info);
  if (!c) return;
  if (!c.vt) return savePdf(id);
  try {
    const r = await api("vt/export", { asset: id, columns: c.columns, profile: c.profile });
    if (r.warnings.length) toast(r.warnings.join(" · "));
    await savePdf(r.id);
    loadAssets();
  } catch { /* api() ha già mostrato l'errore */ }
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-save]");
  if (b) exportPdf(b.dataset.save);
});
$("#savepdf").onclick = async () => {
  await loadJobs();
  const j = currentJobs()[0]; // il più recente
  if (!j) return toast("Genera prima il PDF");
  if (j.status === "failed") return toast(j.error || "Generazione non riuscita");
  if (!j.output_id) return toast("PDF in preparazione: attendi qualche secondo");
  exportPdf(j.output_id);
};
// Chiudi: un solo lavoro in memoria. Nel desktop cancella i file del lavoro; sul server azzera solo la vista
async function closeWork() {
  if ((state.pdf || state.jobIds.length) && !(await askYes("Chiudere il lavoro? I PDF non esportati andranno persi."))) return;
  if (isDesk) await api("desktop/close", {});
  Object.assign(state, { pdf: null, data: null, images: null, elements: [], selected: null, jobIds: [] });
  await loadAssets(); loadJobs();
  openWizard();
}
$("#closejob").onclick = closeWork;

