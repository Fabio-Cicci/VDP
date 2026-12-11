// Nuovo lavoro: 1) PDF  2) Excel/CSV  3) editor. Il lavoro aperto resta intatto fino al passo 3.
let draft = {};

function openWizard() {
  draft = { elements: [] };
  $("#wizard").hidden = false;
  $("#wz-cancel").hidden = !(state.pdf && state.data);
  $("#wz-tpl").value = "";
  step(1);
}
function step(n) {
  for (const k of [1, 2, 3]) $("#step" + k).hidden = n !== k;
  for (const li of document.querySelectorAll(".steps li")) {
    li.className = Number(li.dataset.step) === n ? "now" : Number(li.dataset.step) < n ? "done" : "";
  }
  if (n !== 2) return;
  $("#wz-thumb").src = `/api/assets/${draft.pdf.id}/page/1`;
  $("#wz-name").textContent = draft.pdf.name;
  const p = draft.pdf.meta.pages[0];
  $("#wz-size").textContent = `${draft.pdf.meta.pages.length} pag. · ${p.trim[2].toFixed(1)} × ${p.trim[3].toFixed(1)} mm`;
}

async function receive(zone, file) {
  if (!file || zone.classList.contains("busy")) return;
  if (/\.vdp$/i.test(file.name)) return openDropped(file);
  const kind = zone.dataset.kind, owner = draft;
  zone.classList.add("busy");
  try {
    const body = new FormData();
    body.append("file", file);
    const result = await api("upload/" + kind, body);
    if (owner !== draft) return; // procedura annullata durante il caricamento
    draft[kind] = result;
    loadAssets();
    kind === "pdf" ? step(2) : mapFields(result, () => { if (owner === draft) openJob(); });
  } catch { /* il messaggio è già mostrato da api() */ }
  finally { zone.classList.remove("busy"); }
}

function openJob() {
  Object.assign(state, { pdf: draft.pdf, data: draft.data, images: null, elements: draft.elements, selected: null });
  $("#page").value = $("#record").value = 1;
  setDocName(DOC_NAME);
  $("#wizard").hidden = true;
  state.guides = { x: [], y: [] }; state.side = 0;
  if (draft.output) state.output = draft.output;
  columns(); files(); thumbs(); view("page"); schedule();
  const names = new Set(["numeratore", ...state.data.meta.columns.map(c => c.name)]);
  const missing = new Set(state.elements.flatMap(e => e.type === "image" ? [e.source]
    : [...(e.content || `<<${e.source || "numeratore"}>>`).matchAll(/<<([^<>]+)>>/g)].map(m => m[1].trim()))
    .filter(n => !names.has(n)));
  if (missing.size) toast("Colonne del modello assenti nel file: " + [...missing].join(", "));
}

for (const zone of document.querySelectorAll(".drop")) {
  const input = zone.querySelector("input");
  input.onchange = () => { receive(zone, input.files[0]); input.value = ""; };
  zone.ondragover = e => { e.preventDefault(); zone.classList.add("over"); };
  zone.ondragleave = () => zone.classList.remove("over");
  zone.ondrop = e => { e.preventDefault(); zone.classList.remove("over"); receive(zone, e.dataTransfer.files[0]); };
}
// un file lasciato fuori dal riquadro non deve far uscire dall'applicazione
for (const type of ["dragover", "drop"]) $("#wizard").addEventListener(type, e => e.preventDefault());

$("#wz-tpl").onchange = () => {
  const t = saved.find(t => t.id === $("#wz-tpl").value);
  if (!t) return;
  const pdf = known.find(a => a.id === t.pdf_id);
  if (!pdf) return toast("Il PDF del modello è scaduto");
  draft = { pdf, elements: structuredClone(t.spec.elements) };
  step(2);
};
$("#wz-back").onclick = openWizard;

// Senza file dati: una tabella di sole copie (colonna "copia" 1..N), basta per il numeratore.
// Stesso percorso di un file caricato: anteprima, generazione e quote non cambiano.
const COPIES = "copie.csv";
const copiesFile = n => new File(["copia\n" + Array.from({ length: n }, (_, i) => i + 1).join("\n") + "\n"], COPIES, { type: "text/csv" });
async function uploadCopies(n) {
  const body = new FormData();
  body.append("file", copiesFile(n));
  return api("upload/data", body);
}
$("#wz-nodata").onsubmit = async e => {
  e.preventDefault();
  const owner = draft;
  const data = await uploadCopies(1); // le copie si fissano poi con il valore finale del numeratore
  if (owner !== draft) return;
  draft.data = data;
  loadAssets(); openJob();
};
$("#copies").onclick = async () => {
  const n = Number(await ask("Numero di copie", state.data.meta.records, { type: "number" }));
  if (!Number.isInteger(n) || n < 1) return;
  state.data = await uploadCopies(n);
  $("#record").value = 1;
  columns(); files(); loadAssets(); schedule();
};
$("#wz-cancel").onclick = () => ($("#wizard").hidden = true);
$("#wz-logout").onclick = () => $("#logout").click();
// desktop: il nuovo lavoro chiude quello aperto (uno solo in memoria); sul server si può tornare indietro
$("#newjob").onclick = () => (isDesk && (state.pdf || state.jobIds.length) ? closeWork() : openWizard());
let resizing;
addEventListener("resize", () => {
  clearTimeout(resizing);
  resizing = setTimeout(() => { if (ui.zoom === "fit" && !$("#app").hidden && state.pdf) refreshView(); }, 200);
});

// avvio: dopo il caricamento di tutti gli script
if (invite) showAuth(); else start().catch(() => {});
