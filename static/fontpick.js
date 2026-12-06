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

// restituisce il nome scelto, o null se si annulla
function chooseFont(current) {
  $("#fontsearch").value = "";
  fontRows(current);
  fontdlg.showModal();
  fontdlg.querySelector(".frow.on")?.scrollIntoView({ block: "center" });
  return new Promise(resolve => { fontResolve = resolve; });
}
fontdlg.addEventListener("close", () => { const r = fontResolve; fontResolve = null; r?.(null); });
$("#fontcancel").onclick = () => fontdlg.close();
$("#fontsearch").oninput = () => fontRows(null);
$("#fontsample").oninput = () => { for (const s of document.querySelectorAll("#fontlist .fsample")) s.textContent = $("#fontsample").value || s.previousSibling.textContent; };
$("#fontsize").oninput = () => fontdlg.style.setProperty("--fsize", $("#fontsize").value + "px");
