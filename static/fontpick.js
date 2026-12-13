// Finestra «Scegli font»: una riga per font, scritta nel proprio carattere. I font si caricano solo quando la riga è visibile.
const fontdlg = $("#fontdlg");
let fontResolve = null, fontObserver = null;
const fontLoaded = new Map(); // nome -> famiglia CSS (o null se non caricabile)

function loadPreview(name, row) {
  if (!fontLoaded.has(name)) {
    const family = "vdp-prev-" + fontLoaded.size;
    const face = new FontFace(family, `url(/api/fonts/file?name=${encodeURIComponent(name)})`);
    fontLoaded.set(name, face.load().then(f => { document.fonts.add(f); return family; }).catch(() => null));
  }
  fontLoaded.get(name).then(family => {
    if (family) row.querySelector(".fsample").style.fontFamily = `"${family}"`;
    else row.classList.add("nofont");
  });
}

function fontRows(current) {
  const filter = $("#fontsearch").value.trim().toLowerCase();
  const names = state.me.fonts.filter(n => n.toLowerCase().includes(filter));
  fontObserver?.disconnect();
  fontObserver = new IntersectionObserver(es => {
    for (const e of es) if (e.isIntersecting) { fontObserver.unobserve(e.target); loadPreview(e.target.dataset.name, e.target); }
  }, { root: $("#fontlist"), rootMargin: "300px" });
  $("#fontlist").replaceChildren(...names.map(n => {
    const row = h("div", { className: "frow" + (n === current ? " on" : ""), role: "option", tabIndex: 0 },
      h("small", {}, n), h("div", { className: "fsample" }, $("#fontsample").value || n));
    row.dataset.name = n;
    row.onclick = () => finishFont(n);
    row.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); finishFont(n); } };
    fontObserver.observe(row);
    return row;
  }));
  if (!names.length) $("#fontlist").replaceChildren(h("p", { className: "hint" }, t("Nessun font trovato")));
}
function finishFont(name) { const r = fontResolve; fontResolve = null; fontdlg.close(); r?.(name); }

async function refreshFonts(current) {
  let r;
  try { r = await api("fonts/refresh", {}, "POST"); } catch { return; }
  if (r.fonts.length === state.me.fonts.length && r.fonts.every((n, i) => n === state.me.fonts[i])) return;
  Object.assign(state.me, { fonts: r.fonts, font_info: r.font_info });
  if (fontdlg.open) fontRows(current);
}

// restituisce il nome scelto, o null se si annulla
function chooseFont(current) {
  $("#fontsearch").value = "";
  fontRows(current);
  fontdlg.showModal();
  fontdlg.querySelector(".frow.on")?.scrollIntoView({ block: "center" });
  refreshFonts(current); // font attivati dopo l'avvio: l'elenco si aggiorna da solo, senza bloccare la finestra
  return new Promise(resolve => { fontResolve = resolve; });
}
fontdlg.addEventListener("close", () => { const r = fontResolve; fontResolve = null; r?.(null); });
$("#fontcancel").onclick = () => fontdlg.close();
$("#fontsearch").oninput = () => fontRows(null);
$("#fontsample").oninput = () => { for (const s of document.querySelectorAll("#fontlist .fsample")) s.textContent = $("#fontsample").value || s.previousSibling.textContent; };
$("#fontsize").oninput = () => fontdlg.style.setProperty("--fsize", $("#fontsize").value + "px");

// Font installati ma esclusi dai menu per la licenza: si elencano, si avvisa e solo dopo la conferma si rendono disponibili
const lockdlg = $("#lockdlg"), licdlg = $("#licdlg");
let locked = [], lockedPick = null;

function lockRows() {
  const filter = $("#locksearch").value.trim().toLowerCase();
  const rows = locked.filter(f => (f.name + f.family).toLowerCase().includes(filter));
  $("#lockadd").disabled = !rows.some(f => f.name === lockedPick?.name);
  $("#locklist").replaceChildren(...rows.map(f => {
    const row = h("div", { className: "frow" + (f.name === lockedPick?.name ? " on" : ""), role: "option", tabIndex: 0 },
      h("b", {}, f.family), " ", h("small", {}, [f.bold && "grassetto", f.italic && "corsivo"].filter(Boolean).join(", ") || "regular"),
      h("br"), h("small", {}, f.name));
    const pick = () => { lockedPick = f; lockRows(); };
    row.onclick = pick;
    row.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } };
    return row;
  }));
  if (!rows.length) $("#locklist").replaceChildren(h("p", { className: "hint" }, t("Nessun font bloccato dalla licenza")));
}

async function openLocked() {
  try { locked = (await api("fonts/restricted")).fonts; } catch { return; }
  lockedPick = null;
  $("#locksearch").value = "";
  lockRows();
  lockdlg.showModal();
}

$("#fontlocked").onclick = () => { fontdlg.close(); openLocked(); };
$("#lockcancel").onclick = () => lockdlg.close();
$("#locksearch").oninput = lockRows;
$("#lockadd").onclick = () => {
  $("#licname").textContent = `${lockedPick.family} (${lockedPick.name})`;
  $("#lictext").textContent = lockedPick.license; $("#lictext").hidden = !lockedPick.license;
  $("#licurl").textContent = lockedPick.url; $("#licurl").hidden = !lockedPick.url;
  licdlg.showModal();
};
$("#licno").onclick = () => licdlg.close();
$("#licok").onclick = async () => {
  licdlg.close();
  try {
    const r = await api("fonts/restricted", { name: lockedPick.name, accept: true });
    Object.assign(state.me, { fonts: r.fonts, font_info: r.font_info });
    locked = locked.filter(f => f.name !== r.font); lockedPick = null; lockRows();
    toast(`Font disponibile: ${r.font}`);
  } catch { /* api() ha già mostrato l'errore */ }
};
