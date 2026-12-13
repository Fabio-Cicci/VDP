# VDP

Applicazione per la stampa a **dati variabili** (PDF base + Excel/CSV → PDF con un record per pagina, PDF/VT, codici a barre, numeratori).
Fa parte della stessa famiglia di prodotti di **Impose** (repository `Fabio-Cicci/Impose`), che si occupa dell'imposizione e della gestione delle pagine.
Il nome è provvisorio. Le due applicazioni condividono piattaforma (accesso, clienti, licenze, quote, font, app desktop) e sono ora codice separato: ciascuna ha il proprio repository, test e build.

## Distribuzione

Solo app desktop (macOS 13+, Windows): nessun server, nessun Docker. La versione web non è più mantenuta.

## Flusso di lavoro

1. **PDF**: tutte le box (MediaBox, CropBox, TrimBox, BleedBox, ArtBox) e la rotazione di ogni pagina restano nei metadati del lavoro. Le pagine ruotate sono accettate e restano ruotate nel PDF finale; le coordinate partono dall'angolo alto sinistro della pagina come appare.
2. **Dati** (facoltativi): .xlsx, .csv, .txt, .xml (un elemento per record; DTD ed entità rifiutate). «Avanti senza dati» crea una sola copia: il numero di copie segue il valore iniziale e finale del numeratore.
3. **Campi**: per ogni campo riconosciuto si sceglie se usarlo e il tipo (testo, numero, codice a barre, immagine), poi «Valida».
4. **Editor**: barra sinistra (file con «Cambia», campi, Testo e Numeratore trascinabili, preflight), centro (vista Pagina/Foglio, anteprima del record, righelli con guide magnetiche, zoom, miniature delle pagine con doppio clic), barra destra (coordinate e attributi dell'oggetto; senza selezione: output ed esportazione). Le barre si comprimono. Ctrl/Cmd+C, V, X, D, Canc e frecce sugli oggetti.

- **Testo**: font (programma, sistema, caricati, con finestra di prova), grassetto/corsivo dalla famiglia (stile mancante: avviso e stile più vicino), sottolineato, barrato, interlinea, spaziatura, maiuscole/minuscole/maiuscoletto, allineamento orizzontale (anche giustificato) e verticale, a capo automatico, riduzione automatica fino a una dimensione minima (6 pt), rotazione, sfondo.
- **Numero**: caratteri minimi, separatore migliaia, decimali, colore dei negativi. **Numeratore**: inizio, incremento, ripetizione, ambito per record o per pagina, cifre, prefisso/suffisso; riparte a ogni lavoro.
- **Codice a barre**: simbologia, testo leggibile, modulo fisso o adattato, modulo minimo (0,25 mm) con avviso, colore e sfondo.
- **Immagine**: JPG, PNG, TIFF; contieni, riempi o ritaglia; allineamento, rotazione, bordo. Sotto 150 dpi errore, sotto 300 avviso; immagine mancante: avviso e oggetto vuoto.
- **Colore**: CMYK (predefinito), RGB solo con avviso, tinta piatta come Separation.
- **Preflight**: in tempo reale e su richiesta. Gli errori bloccano l'export (anche lato server), gli avvisi si accettano con «Prosegui» e finiscono nel report.
- **Output**: standard, cut and stack (pile = pagine ÷ posizioni, bianche con avviso), n-up (rotazione 180° per righe alterne), punto metallico (un libretto per record, multiplo di 4 con bianche; «Segnatura» = fogli per fascicolo, 8 predefiniti, fascicoli in sequenza). Abbondanza e segni di taglio come in Impose. Vista Foglio con navigazione tra le facciate del primo file.
- **Esportazione**: nome file con `{lavoro}`, `{numero}`, `{da}`, `{a}`; un file ogni 500 record (modificabile); report `.txt` con stato, record, pagine, file e avvisi accettati. Nel desktop i file e il report vanno nella cartella scelta. Il PDF/VT è disponibile per l'output standard in un solo file.

## Limiti attuali

- Barcode: Code128, GS1-128, Code39, EAN-13/8, UPC-A, ITF, QR. Mancano DataMatrix, PDF417, Aztec (richiedono libzint).
- I font non incorporati nel PDF caricato vengono segnalati all'upload con un font installato simile (tabella di equivalenze Arial→Arimo, Times→Tinos, Courier→Cousine, Calibri→Carlito, Cambria→Caladea, Georgia→Gelasio, Garamond→EB Garamond, Myriad→Source Sans; poi similarità del nome). Non bloccano il lavoro.
- Font caricati dal titolare (solo .ttf, licenza che consente l'incorporamento) sono condivisi da tutta l'installazione, non per tenant: usare solo font di cui si possiede la licenza. Inclusi Arimo, Tinos, Cousine, Gelasio, EB Garamond, Carlito e Caladea (SIL OFL 1.1 o equivalente, metriche compatibili con Arial/Times/Courier/Georgia/Garamond/Calibri/Cambria), più i font Adobe Source Sans, Serif e Code Pro (SIL OFL 1.1, cartella `fonts-ofl/`). Gli Adobe Fonts del Creative Cloud non sono inclusi: la loro licenza non ne consente l'uso sul server.
- Tinte piatte come colore Separation con CMYK di riferimento; .xls non supportato.
- Maiuscoletto simulato (maiuscole al 75%), non quello del font. L'anteprima del foglio riguarda il primo file della suddivisione.
- Generare le abbondanze riscrive il PDF e ne appiattisce la rotazione: il preflight segnala le box cambiate rispetto all'import.
- PDF/VT: struttura PDF/VT-1 (base PDF/X-4, DPart per record) non validata con un preflight commerciale: verificare prima dell'uso in produzione.
- L'imposizione non è in questa app: sta in Impose. Qui resta solo il motore interno (`app/impose.py`, `app/pages.py`) per normalizzare i PDF caricati e generare le abbondanze.
- Pagamenti non collegati; i limiti si cambiano nella tabella `plans`.
- Un utente appartiene a un solo cliente.
- Dopo un reset password le sessioni già aperte restano valide fino alla scadenza (12 h).
- Recupero password via Gmail: il link vale un'ora. Senza `GMAIL_*` la richiesta risponde 503.
- Il rendering di anteprima gira nel processo API.

## Test

`sh tests/run.sh` (SQLite, poppler-utils, Playwright).

## Licenze desktop

- Chiave di firma: `python -m app.license_server keygen` genera la coppia. Il seed va in `LICENSE_PRIVATE_KEY` solo sul server; la chiave pubblica va nel client.
- Creare una licenza: `python -m app.license_server create --tenant <uuid> --seats 3 --days 365` (la chiave si mostra una volta sola).
- Installazioni attive: `python -m app.license_server seats <chiave>`; per liberarne una: `free <chiave> <prefisso>`.
- Area web: `https://<dominio>/licenze` mostra le installazioni attive della chiave e permette di liberarne una (la chiave fa da credenziale).
- Prova offline: 10 giorni dal primo avvio senza collegarsi al server (`VDP_TRIAL_DAYS`, 0 = nessuna prova). Un orologio riportato indietro chiude la prova. Limite: cancellando la cartella dati (database compreso) la prova riparte.
- Accesso automatico (versione di prova): niente credenziali, si entra con un titolare locale e una password casuale mai mostrata. `VDP_AUTO_LOGIN=0` riattiva la schermata di accesso per la versione definitiva.
- Desktop: un solo lavoro in memoria. **Salva** chiede dove salvare il PDF generato (dialogo nativo, `window.pywebview.api.save_pdf`); **Chiudi** e **Nuovo lavoro** cancellano i file del lavoro aperto, come ogni avvio. Niente modelli né sequenze salvati.
- Lavori salvati (desktop): **Salva** crea un file `.vdp` (ZIP con `project.json` e tutti i file usati: PDF, dati, immagini); **Apri…** lo reimporta con gli stessi controlli del caricamento e ripristina l'editor. **Esporta PDF** salva il PDF generato.
- Font: oltre a quelli del progetto (`fonts-ofl/`, incluso il predefinito DejaVuSans) si usano i font installati sul computer o sul server (macOS: `/System/Library/Fonts`, `/Library/Fonts`, `~/Library/Fonts`; Windows: cartelle Fonts di sistema e dell'utente; Linux: `/usr/share/fonts`). Formati: TrueType (`.ttf`, `.ttc`) e OpenType CFF (`.otf`, `.otc`). I CFF si incorporano con i contorni originali (sottoinsieme CFF, `FontFile3 /Type1C`, a 1000 unità per em): ReportLab impagina con un proxy TrueType senza contorni (in `fonts-cache/`) e `engine.embed_cff` lo sostituisce nel PDF. I CFF a CID, i CFF2 (variabili) e i font oltre 30.000 glifi non sono incorporabili così: i CID si convertono in TrueType (errore massimo 1/1000 em), gli altri sono esclusi, come i font con licenza "solo anteprima". `FONT_DIRS` (separatore `os.pathsep`) sostituisce l'elenco.
- Senza licenza attiva l'app è in sola lettura: i comandi di scrittura sono disattivati e il server risponde 402.
- Token firmato valido 60 giorni dall'ultimo rinnovo online; oltre, il client passa in sola lettura.
- Limiti noti: un token già emesso resta valido fino alla sua scadenza anche se la licenza viene revocata; l'area `/licenze` non ha limite di tentativi per IP (la chiave ha circa 79 bit di entropia, ma da aggiungere un rate limit prima della produzione).

## Versione desktop

- Backend SQLite (schema `db/schema_sqlite.sql`): nessuna RLS, un solo cliente per installazione. Le quote usano gli stessi limiti del piano `invite`.
- Lanciatore: `app/desktop.py` (pywebview). Primo avvio: creazione dell'account titolare dalla schermata di accesso.
- Build: `python packaging/build_desktop.py` su macOS per macOS, su Windows per Windows (PyInstaller non fa cross-compile).
- Test: `sh tests/run.sh` include `tests/desktop_smoke.py`.

## Licenza

Copyright (c) 2026 Fabio Cicci. **Tutti i diritti riservati.** Il codice è pubblico solo per consultazione:
copia, modifica, distribuzione e uso richiedono l'autorizzazione scritta del titolare. Testo completo in [LICENSE](LICENSE).

Componenti di terze parti, ciascuno con la propria licenza: font in `fonts-ofl/` (SIL OFL 1.1; DejaVu: licenza Bitstream Vera), ReportLab (BSD),
pikepdf (MPL 2.0), qpdf e OpenSSL (Apache 2.0), PDFium/pypdfium2 (BSD/Apache 2.0), Starlette e Uvicorn (BSD),
pywebview (BSD), PyInstaller (GPL con eccezione per i programmi compilati).
