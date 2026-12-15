"""Browser reale contro API, worker e SQLite veri."""
from pikepdf import Pdf
import os
import re
import sys
import time
from email import message_from_bytes, policy
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen import canvas

from app.admin import create_invite
from app.engine import MM

out = Path(os.environ["OUT"])
c = canvas.Canvas(str(out / "biglietto.pdf"), pagesize=(90 * MM, 55 * MM))
c.setFillColorCMYK(0.8, 0.5, 0, 0.1)
c.rect(0, 40 * MM, 90 * MM, 15 * MM, fill=1, stroke=0)
c.setFillColorCMYK(0, 0, 0, 1)
c.drawString(5 * MM, 5 * MM, "Evento di prova")
c.save()
rows = "".join(f"Ospite {i};{i * 1234},5;800{i:07d}\n" for i in range(1, 10001))
(out / "dati.csv").write_text("nome;importo;codice\n" + rows)

with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": 1400, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(create_invite("test@example.com"))
    page.fill("[name=email]", "test@example.com")
    page.fill("[name=password]", "password-di-prova")
    page.fill("#company", "Tipografia Prova")
    page.click("#auth button")
    expect(page.locator("#quota")).to_contain_text("Tipografia Prova")
    # percorso guidato: PDF, poi dati, poi si apre l'editor
    expect(page.locator("#step1")).to_be_visible()
    page.screenshot(path=str(out / "wizard1.png"))
    page.set_input_files("#wz-pdf", str(out / "biglietto.pdf"))
    expect(page.locator("#step2")).to_be_visible()
    page.wait_for_function("document.querySelector('#wz-thumb').naturalWidth > 0")
    page.screenshot(path=str(out / "wizard2.png"))
    page.set_input_files("#wz-data", str(out / "dati.csv"))
    # passo «Campi»: attiva/escludi e tipo
    expect(page.locator("#step3")).to_be_visible()
    expect(page.locator("#maprows tr")).to_have_count(3)
    page.screenshot(path=str(out / "wizard3.png"))
    page.click("#map-ok")
    expect(page.locator("#wizard")).to_be_hidden()
    expect(page.locator("#pdfname")).to_contain_text("biglietto")
    expect(page.locator("#columns .field")).to_have_count(3)
    page.wait_for_function("document.querySelector('#bg').naturalWidth > 0")
    page.evaluate("document.querySelectorAll('#columns details').forEach(d => d.open = true)")  # i gruppi partono chiusi
    box = page.locator("#stage").bounding_box()
    at = lambda fx, fy: {"x": box["width"] * fx, "y": box["height"] * fy}
    drops = [("#columns .field >> nth=0", 0.05, 0.2), ("#columns .field >> nth=1", 0.05, 0.45),
             ("#columns .field >> nth=2", 0.4, 0.45), ("[data-counter]", 0.38, 0.2)]
    for source, x, y in drops:
        page.drag_and_drop(source, "#stage", target_position=at(x, y))
    expect(page.locator(".el")).to_have_count(4)
    # il terzo campo è numerico nel file: diventa barcode dal pannello proprietà
    page.locator(".el").nth(2).click(position={"x": 5, "y": 5})
    page.locator("#props label", has_text="Tipo").locator("select").select_option("barcode")
    page.screenshot(path=str(out / "editor.png"))
    page.click("#preview")
    expect(page.locator("#preview")).to_have_attribute("aria-pressed", "true")
    page.wait_for_timeout(500)
    page.screenshot(path=str(out / "preview.png"))
    page.click("#preview")
    expect(page.locator("#preview")).to_have_attribute("aria-pressed", "false")
    # righelli e guida trascinata dal righello; copia e incolla
    page.click("#rulers")
    expect(page.locator("#rulerx")).to_be_visible()
    rx = page.locator("#rulerx").bounding_box()
    page.mouse.move(rx["x"] + 40, rx["y"] + 9)
    page.mouse.down()
    page.mouse.move(rx["x"] + 40, rx["y"] + 120, steps=4)
    page.mouse.up()
    expect(page.locator(".guide.y")).to_have_count(1)
    page.locator(".el").first.click(position={"x": 5, "y": 5})
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    expect(page.locator(".el")).to_have_count(5)
    page.keyboard.press("Delete")
    expect(page.locator(".el")).to_have_count(4)
    page.click("#rulers")
    # pannello Output (nessun oggetto selezionato): un solo file per il PDF/VT
    page.keyboard.press("Escape")
    expect(page.locator("#preflight")).to_contain_text("10000 record", timeout=20_000)
    page.screenshot(path=str(out / "editor-preflight.png"))
    start = time.time()
    page.click("#generate")
    if page.locator("#warndlg").is_visible():
        page.click("#warnok")
    expect(page.locator("#right .job").first).to_contain_text("pronto", timeout=400_000)
    print(f"VDP 10000 record: {time.time() - start:.0f}s")
    # il documento deriva da dati variabili: l'esportazione propone PDF/VT, una parte per record
    page.locator("#right .job [data-save]").first.click()
    expect(page.locator("#vtdlg")).to_be_visible()
    page.check("#vtdlg [name=vtmode][value=vt]")
    page.locator("#vtcols input").first.check()
    with page.expect_download(timeout=120_000) as d:
        page.click("#vtok")
    d.value.save_as(out / "vt.pdf")
    with Pdf.open(out / "vt.pdf") as vt_pdf:
        parts = vt_pdf.Root.DPartRoot.DPartRootNode.DParts[0]
        assert len(parts) == len(vt_pdf.pages) == 10000, len(parts)
        assert int(parts[-1].DPM.VDPStudio.Record) == 10000
    # abbondanze nell'editor: il rifilo compare e gli oggetti lo seguono
    page.fill("#zoom", "200")
    page.press("#zoom", "Enter")
    before = page.locator(".el").first.bounding_box()["x"] - page.locator("#stage").bounding_box()["x"]
    page.keyboard.press("Escape")
    page.click("#inspTabs [data-tab=doc]")
    page.locator("#props button", has_text="Abbondanze del PDF").click()
    page.select_option("#bleeddlg [name=mode]", "mirror")
    page.click("#bleeddlg button.primary")
    expect(page.locator("#pdfname")).to_contain_text("biglietto_abb3", timeout=20_000)
    expect(page.locator("#trim")).to_be_visible()
    after = page.locator(".el").first.bounding_box()["x"] - page.locator("#stage").bounding_box()["x"]
    assert abs(after - before - 3 * 96 / 25.4 * 2) < 3, (before, after)
    # testo libero attorno al segnaposto
    page.locator(".el").first.click(position={"x": 5, "y": 5})
    page.fill("#props textarea", "Gentile <<nome>> €!")
    expect(page.locator(".el").first).to_have_text("Gentile <<nome>> €!")
    page.locator(".el", has_text="<<numeratore>>").click(position={"x": 5, "y": 5})
    page.fill("#props textarea", "Pass n. <<numeratore>>")
    page.click("#preview")
    expect(page.locator("#preview")).to_have_attribute("aria-pressed", "true", timeout=20_000)
    page.wait_for_timeout(800)
    page.screenshot(path=str(out / "testo-abbondanze.png"))
    page.click("#preview")
    expect(page.locator("#preview")).to_have_attribute("aria-pressed", "false")
    # output imposto: n-up 2×2 con righe capovolte, vista foglio con navigazione
    page.keyboard.press("Escape")
    page.locator("#props label", has_text="Tipo").locator("select").select_option("nup")
    page.locator("#props label", has_text="Rotazione 180").locator("input").check()
    page.click("#vsheet")
    expect(page.locator("#sheetview .slot")).to_have_count(4, timeout=20_000)
    expect(page.locator("#sidecount")).to_contain_text("/ 2500")
    page.wait_for_timeout(1500)
    page.screenshot(path=str(out / "foglio-nup.png"))
    page.click("#snext")
    expect(page.locator("#sideno")).to_have_value("2")
    page.click("#vpage")
    page.locator("#props label", has_text="Tipo").locator("select").select_option("none")
    page.click("#menubtn")
    page.click("#save")
    page.fill("#askdlg input", "Modello à €")  # accenti ed euro fino al database
    page.click("#askdlg [value=ok]")
    expect(page.locator("#tpl")).to_contain_text("Modello à €")
    # nuovo lavoro dal modello salvato; annullando si torna a quello aperto
    page.click("#menubtn")
    page.click("#newjob")
    page.click("#wz-cancel")
    expect(page.locator(".el")).to_have_count(4)
    page.click("#menubtn")
    page.click("#newjob")
    page.select_option("#wz-tpl", label="Modello à €")
    page.set_input_files("#wz-data", str(out / "dati.csv"))
    page.click("#map-ok")
    expect(page.locator("#wizard")).to_be_hidden()
    expect(page.locator(".el")).to_have_count(4)
    page.click("#zoomfit")
    page.wait_for_timeout(800)
    page.screenshot(path=str(out / "editor-nuovo.png"))
    # output imposto e diviso: punto metallico con segnatura, due file da 5000 record e report .txt
    job = page.evaluate("""async () => (await (await fetch('/api/jobs', {method: 'POST', headers: {'X-Requested-With': 'vdp'},
        body: JSON.stringify({...payload(), output: {mode: 'saddle', sheet_w: 210, sheet_h: 148, sheets: 2, bleed: 0, marks: false},
          split: 5000, name: 'Libretto_{numero}', accepted: ['avviso di prova']})})).json()).id""")
    for _ in range(300):
        jobs = page.evaluate("async () => (await fetch('/api/jobs')).json()")
        mine = next(j for j in jobs if j["id"] == job)
        if mine["status"] in ("done", "failed"):
            break
        time.sleep(1)
    assert mine["status"] == "done", mine
    meta = page.evaluate(f"async () => (await (await fetch('/api/assets')).json()).find(a => a.id === '{mine['output_id']}').meta")
    assert [x["name"] for x in [meta["first_part"], *meta["parts"]]] == ["Libretto_001.pdf", "Libretto_002.pdf"], meta
    assert meta["imposed"] and "Punto metallico" in meta["report"] and "avviso di prova" in meta["report"], meta["report"]
    assert "pagine bianche" in meta["report"], meta["report"]  # 1 pagina per record → libretti da 4
    report = page.evaluate(f"async () => (await fetch('/api/assets/{mine['output_id']}/report')).text()")
    assert report == meta["report"]
    # quota: altri lavori completano le 50.000 pagine, l'ultimo è rifiutato
    over = page.evaluate("""async () => { const r = [];
        for (let i = 0; i < 5; i++) r.push((await fetch('/api/jobs', {method: 'POST', headers: {'X-Requested-With': 'vdp'},
          body: JSON.stringify({pdf_id: state.pdf.id, data_id: state.data.id, spec: {elements: state.elements}})})).status);
        return r }""")
    print("quota:", over)
    assert over[-1] == 402, over
    assert page.evaluate("async () => (await fetch('/api/logout', {method: 'POST'})).status") == 403
    # recupero password: il link arriva nella casella (qui: trasporto file), poi si accede con la nuova
    page.context.clear_cookies()
    page.goto(os.environ["BASE_URL"] + "/")
    page.click("#forgot-link")
    page.fill("#forgotform [name=email]", "test@example.com")
    page.click("#forgotform button")
    expect(page.locator("#toast")).to_contain_text("riceverai")
    mails = list(Path(os.environ["MAIL_OUTBOX"]).glob("*.eml"))
    assert len(mails) == 1, mails
    token = re.search(r"#reset=([\w-]+)", message_from_bytes(mails[0].read_bytes(), policy=policy.default).get_content()).group(1)
    page.goto("about:blank")  # come un link da email: pagina nuova, non solo cambio di hash
    page.goto(f"{os.environ['BASE_URL']}/#reset={token}")
    page.fill("#resetform [name=password]", "nuova-password-123")
    page.click("#resetform button")
    page.fill("#auth [name=email]", "test@example.com")
    page.fill("#auth [name=password]", "nuova-password-123")
    page.click("#auth button")
    expect(page.locator("#quota")).to_contain_text("Tipografia Prova")
    assert not errors, errors
print("E2E OK")
