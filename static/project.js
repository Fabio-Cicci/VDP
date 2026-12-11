// File di lavoro .vdp (solo app desktop): Salva e Apri con i dialoghi di sistema.
// I file sono riferimenti {$asset: id}: l'app li copia nello ZIP e all'apertura li reimporta con nuovi id.
const desk = () => window.pywebview?.api;
const ref = a => (a ? { $asset: a.id } : null);

function projectState() {
  return {
    editor: {
      pdf: ref(state.pdf), data: ref(state.data), images: ref(state.images), elements: state.elements,
      columnTypes: state.data?.meta.columns.map(c => c.type) ?? [],
      columnEnabled: state.data?.meta.columns.map(c => c.enabled !== false) ?? [],
      output: state.output, export: state.export, guides: state.guides,
      page: pageNo(), record: Number($("#record").value) || 1, docName: state.docName,
    },
  };
}

async function restoreProject(p) {
  const e = p.editor || {};
  Object.assign(state, { pdf: e.pdf, data: e.data, images: e.images, elements: e.elements || [], selected: null, jobIds: [] });
  e.columnTypes?.forEach((t, i) => state.data?.meta.columns[i] && (state.data.meta.columns[i].type = t));
  e.columnEnabled?.forEach((on, i) => state.data?.meta.columns[i] && (state.data.meta.columns[i].enabled = on));
  Object.assign(state, { output: { ...DEFAULT_OUTPUT, ...e.output }, export: { name: "{lavoro}_{numero}", split: 500, ...e.export },
    guides: e.guides || { x: [], y: [] }, side: 0 });
  setDocName(e.docName);
  await loadAssets();
  $("#wizard").hidden = true;
  if (state.pdf && state.data) {
    $("#page").value = e.page || 1; $("#record").value = e.record || 1;
    columns(); thumbs(); view("page"); schedule();
  } else openWizard();
  files(); updateButtons();
}

async function saveProject() {
  if (!desk()) return toast("Salvataggio del lavoro disponibile nell'app desktop");
  if (!state.pdf) return toast("Niente da salvare: carica prima un PDF");
  const r = await desk().save_project(projectState(), state.docName || DOC_NAME);
  if (r.error) return toast(r.error);
  if (!r.saved) return;
  setDocName(r.saved.replace(/^.*[\\/]/, "").replace(/\.vdp$/i, "")); // il nome scelto diventa quello del documento
  toast("Lavoro salvato in " + r.saved);
}

async function openProject() {
  if (!desk()) return toast("Apertura dei lavori disponibile nell'app desktop");
  if ((state.pdf || state.jobIds.length) && !(await askYes("Aprire un altro lavoro? Quello aperto verrà chiuso e i PDF non esportati andranno persi."))) return;
  const picked = await desk().pick_project(); // prima la scelta: annullando, il lavoro aperto resta com'è
  if (!picked.path) return;
  await api("desktop/close", {});
  Object.assign(state, { pdf: null, data: null, images: null, elements: [], selected: null, jobIds: [] });
  toast("Apertura del lavoro…");
  const r = await desk().open_project();
  if (r.error) { toast(r.error); await loadAssets(); return openWizard(); }
  await restoreProject(r.project);
  toast("Lavoro aperto: " + r.name);
}

// .vdp trascinato nella finestra: come «Apri…», ma il file arriva come caricamento
async function openDropped(file) {
  if ((state.pdf || state.jobIds.length) && !(await askYes("Aprire un altro lavoro? Quello aperto verrà chiuso e i PDF non esportati andranno persi."))) return;
  toast("Apertura del lavoro…");
  await api("desktop/close", {});
  Object.assign(state, { pdf: null, data: null, images: null, elements: [], selected: null, jobIds: [] });
  try {
    const body = new FormData();
    body.append("file", file);
    const r = await api("desktop/open", body);
    await restoreProject(r.project);
    toast("Lavoro aperto: " + r.name);
  } catch { await loadAssets(); openWizard(); }
}

$("#saveproject").onclick = saveProject;
for (const b of document.querySelectorAll(".openproject")) b.onclick = openProject;
