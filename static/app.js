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
async function savePdf(id, name = "") {
  const desk = window.pywebview?.api;
  if (!desk) return h("a", { href: `/api/assets/${id}/download`, download: "" }).click();
  const r = await desk.save_pdf(id, name);
  if (r.error) toast(r.error); else if (r.saved) toast("PDF salvato in " + r.saved);
}
// Esporta: nome e divisione del file; il PDF/VT è proposto solo se il documento deriva da dati variabili
function exportDialog(info) {
  const d = $("#vtdlg"), opts = $("#vtopts"), sel = d.querySelector("[name=vtprofile]");
  const split = () => d.querySelector("[name=expsplit]:checked").value === "split";
  const vtOn = () => info.eligible && d.querySelector("[name=vtmode]:checked").value === "vt";
  d.querySelector("[name=expname]").value = state.docName || DOC_NAME;
  d.querySelector("[name=expsplit][value=whole]").checked = true;
  d.querySelector("[name=vtmode][value=pdf]").checked = true;
  $("#vtmodes").hidden = !info.eligible;
  opts.hidden = true;
  const sync = () => {
    opts.hidden = !vtOn();
    $("#expsplit").hidden = vtOn(); // un PDF/VT è un unico file
    d.querySelector("[name=exppages]").disabled = !split();
  };
  sync();
  if (info.eligible) {
    fillProfileSelect(sel, info.profiles, prefs.icc);
    if (info.source_profile) sel.options[0].textContent = `${t("Automatico: profilo del PDF, altrimenti sRGB")} — ${info.source_profile}`;
    const box = $("#vtcols");
    box.replaceChildren(...(info.columns.length ? [h("b", {}, t("Dati da inserire in ogni parte")), h("br")] : []),
      ...info.columns.slice(0, 20).flatMap(c => [h("label", { className: "chk" }, h("input", { type: "checkbox", value: c }), " " + c), " "]));
    if (!info.data_ok) box.textContent = t("I dati di origine non sono più disponibili: genera di nuovo il PDF");
  }
  d.onchange = sync;
  d.returnValue = "";
  return new Promise(resolve => {
    d.onclose = () => {
      if (d.returnValue !== "ok") return resolve(null);
      const name = d.querySelector("[name=expname]").value.trim() || DOC_NAME;
      const pages = split() ? Math.max(1, Math.round(Number(d.querySelector("[name=exppages]").value)) || 1) : 0;
      resolve(vtOn() ? { vt: true, name, profile: sel.value, columns: [...$("#vtcols").querySelectorAll("input:checked")].map(i => i.value) }
        : { vt: false, name, pages });
    };
    d.showModal();
  });
}
$("#vtok").onclick = () => $("#vtdlg").close("ok");
$("#vtcancel").onclick = () => $("#vtdlg").close();
// Export normale: il PDF intero o diviso ogni N pagine, più il report .txt
async function saveOutputs(id, name, pages) {
  const desk = window.pywebview?.api;
  if (desk?.save_outputs) {
    const r = await desk.save_outputs(id, name, pages);
    if (r.error) toast(r.error);
    else if (r.saved) toast(`${r.files} file e report salvati in ${r.saved}` + (r.replaced ? ` (${r.replaced} sostituiti)` : ""));
    return;
  }
  await loadAssets();
  const meta = known.find(a => a.id === id)?.meta || {};
  const ids = [id, ...(meta.parts || []).map(p => p.id)];
  for (const pid of ids) h("a", { href: `/api/assets/${pid}/download`, download: "" }).click();
  if (meta.report) h("a", { href: `/api/assets/${id}/report`, download: "" }).click();
}
async function exportPdf(id) {
  let info = {};
  try { info = await api(`vt/info?asset=${id}`); } catch { /* senza informazioni: PDF normale */ }
  const c = await exportDialog(info);
  if (!c) return;
  if (!c.vt) return saveOutputs(id, c.name, c.pages);
  try {
    const r = await api("vt/export", { asset: id, columns: c.columns, profile: c.profile });
    if (r.warnings.length) toast(r.warnings.join(" · "));
    await savePdf(r.id, c.name);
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

