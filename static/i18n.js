// Preferenze (lingua, unità di misura, formati carta) e traduzione dell'interfaccia.
// Il testo di partenza è l'italiano: ogni stringa non presente nel dizionario resta in italiano.
const prefs = { lang: "it", bleed: 0, bleed_mode: "existing", icc: "auto" }; // bleed sempre in mm
const LANG_IDX = { en: 0, es: 1, pt: 2, de: 3 };
const T = {
  // barra superiore
  "+ Nuovo lavoro": ["+ New job", "+ Nuevo trabajo", "+ Novo trabalho", "+ Neuer Auftrag"],
  "Apri…": ["Open…", "Abrir…", "Abrir…", "Öffnen…"],
  "Salva": ["Save", "Guardar", "Salvar", "Speichern"],
  "Chiudi": ["Close", "Cerrar", "Fechar", "Schließen"],
  "Dati variabili": ["Variable data", "Datos variables", "Dados variáveis", "Variable Daten"],
  "Impose e pagine": ["Imposition & pages", "Imposición y páginas", "Imposição e páginas", "Ausschießen & Seiten"],
  "Cambia dati": ["Change data", "Cambiar datos", "Alterar dados", "Daten ändern"],
  "Immagini ZIP": ["Images ZIP", "Imágenes ZIP", "Imagens ZIP", "Bilder-ZIP"],
  "Modelli salvati": ["Saved templates", "Plantillas guardadas", "Modelos salvos", "Gespeicherte Vorlagen"],
  "Salva modello": ["Save template", "Guardar plantilla", "Salvar modelo", "Vorlage speichern"],
  "Genera PDF": ["Generate PDF", "Generar PDF", "Gerar PDF", "PDF erzeugen"],
  "Genera e imponi →": ["Generate & impose →", "Generar e imponer →", "Gerar e impor →", "Erzeugen & ausschießen →"],
  "Esporta": ["Export", "Exportar", "Exportar", "Exportieren"],
  "PDF normale": ["Standard PDF", "PDF normal", "PDF normal", "Normales PDF"],
  "PDF/VT (dati variabili)": ["PDF/VT (variable data)", "PDF/VT (datos variables)", "PDF/VT (dados variáveis)", "PDF/VT (variable Daten)"],
  "Profilo colore": ["Color profile", "Perfil de color", "Perfil de cor", "Farbprofil"],
  "Profilo colore PDF/VT": ["PDF/VT color profile", "Perfil de color PDF/VT", "Perfil de cor PDF/VT", "PDF/VT-Farbprofil"],
  "Aggiungi profilo (.icc)…": ["Add profile (.icc)…", "Añadir perfil (.icc)…", "Adicionar perfil (.icc)…", "Profil hinzufügen (.icc)…"],
  "Elimina profilo": ["Delete profile", "Eliminar perfil", "Excluir perfil", "Profil löschen"],
  "Automatico: profilo del PDF, altrimenti sRGB": ["Automatic: the profile of the PDF, otherwise sRGB", "Automático: perfil del PDF, si no sRGB", "Automático: perfil do PDF, senão sRGB", "Automatisch: Profil des PDFs, sonst sRGB"],
  "Un record (o un foglio, se è imposto) per ogni parte del documento. Struttura PDF/VT-1 compatibile, da verificare con il tuo preflight.": ["One record (or one sheet, if imposed) per document part. PDF/VT-1-compatible structure, to be checked with your preflight.", "Un registro (o una hoja, si está imposicionado) por cada parte del documento. Estructura compatible con PDF/VT-1, a verificar con tu preflight.", "Um registo (ou uma folha, se imposto) por cada parte do documento. Estrutura compatível com PDF/VT-1, a verificar com o seu preflight.", "Ein Datensatz (bzw. ein Bogen, falls ausgeschossen) pro Dokumentteil. PDF/VT-1-kompatible Struktur, mit Ihrem Preflight zu prüfen."],
  "Profilo aggiunto": ["Profile added","Perfil añadido","Perfil adicionado","Profil hinzugefügt"],
  "Dati da inserire in ogni parte": ["Data to include in each part","Datos a incluir en cada parte","Dados a incluir em cada parte","In jedem Teil enthaltene Daten"],
  "I dati di origine non sono più disponibili: genera di nuovo il PDF": ["The source data is no longer available: generate the PDF again","Los datos de origen ya no están disponibles: genera el PDF de nuevo","Os dados de origem já não estão disponíveis: gere o PDF novamente","Die Quelldaten sind nicht mehr verfügbar: PDF erneut erzeugen"],
  "Esporta PDF": ["Export PDF", "Exportar PDF", "Exportar PDF", "PDF exportieren"],
  "Condizioni": ["Terms", "Condiciones", "Condições", "Bedingungen"],
  "Preferenze": ["Preferences", "Preferencias", "Preferências", "Einstellungen"],
  "Invita": ["Invite", "Invitar", "Convidar", "Einladen"],
  "Esci": ["Log out", "Salir", "Sair", "Abmelden"],
  "Apri un lavoro salvato (.vdp)": ["Open a saved job (.vdp)", "Abrir un trabajo guardado (.vdp)", "Abrir um trabalho salvo (.vdp)", "Gespeicherten Auftrag öffnen (.vdp)"],
  "Salva il lavoro (.vdp) per riaprirlo e modificarlo": ["Save the job (.vdp) to reopen and edit it", "Guarda el trabajo (.vdp) para reabrirlo y editarlo", "Salve o trabalho (.vdp) para reabri-lo e editá-lo", "Auftrag (.vdp) speichern, um ihn später zu öffnen und zu bearbeiten"],
  "Chiudi il lavoro e libera la memoria": ["Close the job and free memory", "Cerrar el trabajo y liberar memoria", "Fechar o trabalho e liberar memória", "Auftrag schließen und Speicher freigeben"],
  "Rileggi le condizioni d'uso": ["Read the terms of use again", "Releer las condiciones de uso", "Reler as condições de uso", "Nutzungsbedingungen erneut lesen"],
  // barra sopra il lavoro
  "Anteprima": ["Preview", "Vista previa", "Pré-visualização", "Vorschau"],
  "Abbondanza": ["Bleed", "Sangrado", "Sangria", "Beschnitt"],
  "Mostra o nascondi l'anteprima delle pagine": ["Show or hide the page preview", "Mostrar u ocultar la vista previa de las páginas", "Mostrar ou ocultar a pré-visualização das páginas", "Seitenvorschau ein- oder ausblenden"],
  "Mostra dov'è l'abbondanza e la pagina rispetto ai margini": ["Show where the bleed is and the page relative to the margins", "Muestra dónde está el sangrado y la página respecto a los márgenes", "Mostra onde está a sangria e a página em relação às margens", "Zeigt, wo der Beschnitt liegt und die Seite im Verhältnis zu den Rändern"],
  "Facciata": ["Side", "Cara", "Face", "Seite"],
  "foglio": ["sheet", "hoja", "folha", "Bogen"],
  "fronte": ["front", "frente", "frente", "vorne"],
  "retro": ["back", "dorso", "verso", "hinten"],
  "pagine": ["pages", "páginas", "páginas", "Seiten"],
  "Pagina rifilata": ["Trimmed page", "Página recortada", "Página refilada", "Beschnittene Seite"],
  "generata dal programma": ["generated by the program", "generado por el programa", "gerada pelo programa", "vom Programm erzeugt"],
  "già nel PDF": ["already in the PDF", "ya en el PDF", "já no PDF", "bereits im PDF"],
  "Nessuna abbondanza": ["No bleed", "Sin sangrado", "Sem sangria", "Kein Beschnitt"],
  "oltre il rifilo": ["beyond the trim", "más allá del corte", "além do refile", "über den Beschnitt hinaus"],
  "Segni di taglio spenti": ["Crop marks off", "Marcas de corte desactivadas", "Marcas de corte desligadas", "Schnittmarken aus"],
  "Aggiorno…": ["Updating…", "Actualizando…", "Atualizando…", "Aktualisiere…"],
  // monitor sul foglio
  "Monitor: abbondanza, margini e quote sul foglio": ["Monitor: bleed, margins and dimensions on the sheet", "Monitor: sangrado, márgenes y cotas en la hoja", "Monitor: sangria, margens e cotas na folha", "Monitor: Beschnitt, Ränder und Maße auf dem Bogen"],
  "Livelli del monitor": ["Monitor layers", "Capas del monitor", "Camadas do monitor", "Monitor-Ebenen"],
  "Rifilo": ["Trim", "Corte", "Refile", "Endformat"],
  "Margini e interspazio": ["Margins and gap", "Márgenes y espacio", "Margens e espaço", "Ränder und Abstand"],
  "Quote al passaggio del mouse": ["Dimensions on mouse over", "Cotas al pasar el ratón", "Cotas ao passar o mouse", "Maße beim Darüberfahren"],
  "Pagina": ["Page", "Página", "Página", "Seite"],
  "pagina vicina": ["adjacent page", "página contigua", "página vizinha", "Nachbarseite"],
  "Margini": ["Margins", "Márgenes", "Margens", "Ränder"],
  "nessuna": ["none", "ninguno", "nenhuma", "keiner"],
  "sx": ["left", "izq.", "esq.", "links"], "dx": ["right", "der.", "dir.", "rechts"],
  "alto": ["top", "arriba", "topo", "oben"], "basso": ["bottom", "abajo", "base", "unten"],
  "Prova": ["Test", "Prueba", "Teste", "Test"],
  "Crea un PDF di prova con pagine numerate": ["Create a test PDF with numbered pages", "Crear un PDF de prueba con páginas numeradas", "Criar um PDF de teste com páginas numeradas", "Test-PDF mit nummerierten Seiten erstellen"],
  "PDF di prova": ["Test PDF", "PDF de prueba", "PDF de teste", "Test-PDF"],
  "Crea": ["Create", "Crear", "Criar", "Erstellen"],
  "Pagine con il numero in grande e una cornice sul rifilo, per capire subito cosa fanno le impostazioni.": ["Pages with a big number and a frame on the trim, to see at a glance what the settings do.", "Páginas con el número grande y un marco en el corte, para ver al instante qué hacen los ajustes.", "Páginas com o número grande e uma moldura no refile, para ver de imediato o que fazem as configurações.", "Seiten mit großer Nummer und Rahmen am Endformat, um die Wirkung der Einstellungen sofort zu sehen."],
  "Assistente creep…": ["Creep assistant…", "Asistente de creep…", "Assistente de creep…", "Creep-Assistent…"],
  "Assistente creep": ["Creep assistant", "Asistente de creep", "Assistente de creep", "Creep-Assistent"],
  "Grammatura (g/m²)": ["Weight (g/m²)", "Gramaje (g/m²)", "Gramatura (g/m²)", "Flächengewicht (g/m²)"],
  "Volume della carta": ["Paper bulk", "Volumen del papel", "Volume do papel", "Papiervolumen"],
  "Spessore di un foglio": ["Thickness of one sheet", "Grosor de una hoja", "Espessura de uma folha", "Dicke eines Blattes"],
  "Lo spessore si calcola da grammatura × volume; puoi anche scriverlo a mano. Le pagine dei fogli interni si avvicinano al dorso di uno spessore per foglio piegato.": ["Thickness is weight × bulk; you can also type it. Pages of inner sheets move toward the spine by one thickness per folded sheet.", "El grosor se calcula con gramaje × volumen; también puedes escribirlo. Las páginas de las hojas interiores se acercan al lomo un grosor por hoja plegada.", "A espessura é gramatura × volume; também pode digitá-la. As páginas das folhas internas aproximam-se da lombada em uma espessura por folha dobrada.", "Die Dicke ergibt sich aus Gewicht × Volumen; sie kann auch eingegeben werden. Seiten innerer Bogen rücken pro gefalztem Bogen um eine Dicke zum Rücken."],
  "Applica": ["Apply", "Aplicar", "Aplicar", "Anwenden"],
  "Creep per foglio": ["Creep per sheet", "Creep por hoja", "Creep por folha", "Creep pro Bogen"],
  "fogli": ["sheets", "hojas", "folhas", "Bogen"],
  "scorrimento massimo": ["maximum shift", "desplazamiento máximo", "deslocamento máximo", "maximale Verschiebung"],
  "Fondi fronti/retri": ["Merge fronts/backs", "Fusionar frentes/dorsos", "Mesclar frentes/versos", "Vorder-/Rückseiten mischen"],
  "Le prime pagine sono i fronti, le ultime i retri: le alterna": ["The first pages are the fronts, the last ones the backs: interleaves them", "Las primeras páginas son los frentes y las últimas los dorsos: las alterna", "As primeiras páginas são as frentes e as últimas os versos: alterna-as", "Die ersten Seiten sind die Vorderseiten, die letzten die Rückseiten: sie werden abwechselnd gemischt"],
  "Fondi con il file scelto": ["Merge with the chosen file", "Fusionar con el archivo elegido", "Mesclar com o arquivo escolhido", "Mit gewählter Datei mischen"],
  "I fronti sono questo PDF, i retri il file scelto sopra": ["The fronts are this PDF, the backs the file chosen above", "Los frentes son este PDF y los dorsos el archivo elegido arriba", "As frentes são este PDF e os versos o arquivo escolhido acima", "Die Vorderseiten sind dieses PDF, die Rückseiten die oben gewählte Datei"],
  "retri al contrario": ["backs reversed", "dorsos al revés", "versos invertidos", "Rückseiten umgekehrt"],
  "Scegli il file dei retri nel menu sopra": ["Choose the backs file in the menu above", "Elige el archivo de los dorsos en el menú de arriba", "Escolha o arquivo dos versos no menu acima", "Datei der Rückseiten im Menü oben wählen"],
  "Monitor pagine…": ["Page monitor…", "Monitor de páginas…", "Monitor de páginas…", "Seitenmonitor…"],
  "Monitor pagine": ["Page monitor", "Monitor de páginas", "Monitor de páginas", "Seitenmonitor"],
  "Dimensioni, rifilo, abbondanza e rotazione di ogni pagina": ["Size, trim, bleed and rotation of every page", "Tamaño, corte, sangrado y rotación de cada página", "Tamanho, refile, sangria e rotação de cada página", "Größe, Beschnitt und Drehung jeder Seite"],
  "Strumenti sul file": ["File tools", "Herramientas del archivo", "Ferramentas do arquivo", "Dateiwerkzeuge"],
  "Dimensioni pagine…": ["Page sizes…", "Tamaños de página…", "Tamanhos de página…", "Seitengrößen…"],
  "Dimensioni pagine": ["Page sizes", "Tamaños de página", "Tamanhos de página", "Seitengrößen"],
  "Porta tutte le pagine allo stesso formato": ["Bring all pages to the same size", "Lleva todas las páginas al mismo tamaño", "Leve todas as páginas ao mesmo tamanho", "Alle Seiten auf dasselbe Format bringen"],
  "Annulla booklet…": ["Undo booklet…", "Deshacer folleto…", "Desfazer livreto…", "Broschüre auflösen…"],
  "Annulla booklet": ["Undo booklet", "Deshacer folleto", "Desfazer livreto", "Broschüre auflösen"],
  "Da un file già imposto torna alle pagine singole": ["From an already imposed file back to single pages", "De un archivo ya imposto a páginas sueltas", "De um arquivo já imposto para páginas simples", "Aus einer ausgeschossenen Datei zurück zu Einzelseiten"],
  "Dividi in file…": ["Split into files…", "Dividir en archivos…", "Dividir em arquivos…", "In Dateien teilen…"],
  "Dividi in file": ["Split into files", "Dividir en archivos", "Dividir em arquivos", "In Dateien teilen"],
  "Divide il PDF in più file": ["Splits the PDF into several files", "Divide el PDF en varios archivos", "Divide o PDF em vários arquivos", "Teilt das PDF in mehrere Dateien"],
  "Attenzione": ["Warning", "Atención", "Atenção", "Achtung"],
  "formati diversi": ["different sizes", "tamaños distintos", "tamanhos diferentes", "verschiedene Formate"],
  "Tutte le pagine hanno lo stesso formato": ["All pages have the same size", "Todas las páginas tienen el mismo tamaño", "Todas as páginas têm o mesmo tamanho", "Alle Seiten haben dasselbe Format"],
  "Pag.": ["Page", "Pág.", "Pág.", "Seite"],
  "Pagina intera": ["Full page", "Página completa", "Página inteira", "Ganze Seite"],
  "Abbondanza (sx · alto · dx · basso)": ["Bleed (left · top · right · bottom)", "Sangrado (izq. · arriba · der. · abajo)", "Sangria (esq. · topo · dir. · base)", "Beschnitt (links · oben · rechts · unten)"],
  "Box": ["Box", "Box", "Box", "Box"],
  "Rot.": ["Rot.", "Rot.", "Rot.", "Drehung"],
  "Mostrate le prime": ["Showing the first", "Se muestran las primeras", "Mostrando as primeiras", "Angezeigt werden die ersten"],
  "Come la prima pagina": ["Same as the first page", "Como la primera página", "Como a primeira página", "Wie die erste Seite"],
  "Come la pagina più grande": ["Same as the largest page", "Como la página más grande", "Como a maior página", "Wie die größte Seite"],
  "Metodo": ["Method", "Método", "Método", "Methode"],
  "Adatta (scala, nessun taglio)": ["Fit (scale, no cropping)", "Ajustar (escala, sin recorte)", "Ajustar (escala, sem corte)", "Einpassen (skalieren, kein Beschnitt)"],
  "Riempi (scala e taglia i bordi)": ["Fill (scale and crop the edges)", "Rellenar (escala y recorta los bordes)", "Preencher (escala e corta as bordas)", "Füllen (skalieren und Ränder beschneiden)"],
  "Centra senza scalare": ["Center without scaling", "Centrar sin escalar", "Centralizar sem escalar", "Zentrieren ohne Skalierung"],
  "Adatta": ["Fit", "Ajustar", "Ajustar", "Einpassen"], "Riempi": ["Fill", "Rellenar", "Preencher", "Füllen"], "Centra": ["Center", "Centrar", "Centralizar", "Zentrieren"],
  "Metodo di ridimensionamento": ["Resize method", "Método de redimensionado", "Método de redimensionamento", "Skalierungsmethode"],
  "Vale per tutte le pagine del lavoro: utile quando il PDF ha formati misti.": ["Applies to all pages of the job: useful when the PDF has mixed sizes.", "Vale para todas las páginas del trabajo: útil con PDF de tamaños mixtos.", "Vale para todas as páginas do trabalho: útil quando o PDF tem tamanhos mistos.", "Gilt für alle Seiten des Auftrags: nützlich bei gemischten Formaten."],
  "Rimuovi": ["Remove", "Quitar", "Remover", "Entfernen"],
  "Misure non valide": ["Invalid sizes", "Medidas no válidas", "Medidas inválidas", "Ungültige Maße"],
  "Schema": ["Scheme", "Esquema", "Esquema", "Schema"],
  "Riconosciuto": ["Recognized", "Reconocido", "Reconhecido", "Erkannt"],
  "Punto metallico": ["Saddle stitch", "Grapa", "Grampo", "Rückstichheftung"],
  "Brossura (segnature)": ["Perfect binding (signatures)", "Rústica (cuadernillos)", "Brochura (cadernos)", "Klebebindung (Lagen)"],
  "Facciate in ordine di lettura": ["Sides in reading order", "Caras en orden de lectura", "Faces em ordem de leitura", "Seiten in Lesereihenfolge"],
  "Pagine per segnatura": ["Pages per signature", "Páginas por cuadernillo", "Páginas por caderno", "Seiten pro Lage"],
  "Margine da togliere": ["Margin to remove", "Margen a quitar", "Margem a remover", "Zu entfernender Rand"],
  "Ogni facciata viene divisa a metà e le pagine tornano nell'ordine di lettura. Il margine serve se intorno alle facciate ci sono segni di taglio.": ["Each side is split in half and the pages return to reading order. Use the margin if there are crop marks around the sides.", "Cada cara se divide por la mitad y las páginas vuelven al orden de lectura. El margen sirve si hay marcas de corte alrededor.", "Cada face é dividida ao meio e as páginas voltam à ordem de leitura. A margem serve se houver marcas de corte ao redor.", "Jede Seite wird halbiert und die Seiten kommen in Lesereihenfolge zurück. Der Rand ist für Schnittmarken gedacht."],
  "Crea pagine singole": ["Create single pages", "Crear páginas sueltas", "Criar páginas simples", "Einzelseiten erstellen"],
  "punto metallico": ["saddle stitch", "grapa", "grampo", "Rückstichheftung"],
  "brossura": ["perfect binding", "rústica", "brochura", "Klebebindung"],
  "facciate in ordine di lettura": ["sides in reading order", "caras en orden de lectura", "faces em ordem de leitura", "Seiten in Lesereihenfolge"],
  "facciate": ["sides", "caras", "faces", "Seiten"],
  "affidabilità": ["reliability", "fiabilidad", "confiabilidade", "Zuverlässigkeit"],
  "alta": ["high", "alta", "alta", "hoch"], "bassa": ["low", "baja", "baixa", "niedrig"],
  "controlla il risultato": ["check the result", "revisa el resultado", "confira o resultado", "Ergebnis prüfen"],
  "Il file non sembra imposto: le pagine non sono facciate doppie. Puoi comunque scegliere uno schema.": ["The file does not look imposed: pages are not double sides. You can still choose a scheme.", "El archivo no parece imposto: las páginas no son caras dobles. Aun así puedes elegir un esquema.", "O arquivo não parece imposto: as páginas não são faces duplas. Você ainda pode escolher um esquema.", "Die Datei scheint nicht ausgeschossen: die Seiten sind keine Doppelseiten. Ein Schema kann trotzdem gewählt werden."],
  "Pagine singole create": ["Single pages created", "Páginas sueltas creadas", "Páginas simples criadas", "Einzelseiten erstellt"],
  "Ogni N pagine": ["Every N pages", "Cada N páginas", "Cada N páginas", "Alle N Seiten"],
  "oppure intervalli": ["or ranges", "o intervalos", "ou intervalos", "oder Bereiche"],
  "Ogni intervallo, separato da virgola, diventa un file. Con «ogni N» l'ultimo file può avere meno pagine.": ["Each comma-separated range becomes one file. With “every N” the last file may have fewer pages.", "Cada intervalo separado por comas se convierte en un archivo. Con «cada N» el último puede tener menos páginas.", "Cada intervalo separado por vírgula vira um arquivo. Com «a cada N» o último pode ter menos páginas.", "Jeder durch Komma getrennte Bereich wird eine Datei. Bei «alle N» kann die letzte weniger Seiten haben."],
  "Dividi e salva": ["Split and save", "Dividir y guardar", "Dividir e salvar", "Teilen und speichern"],
  "file salvati in": ["files saved in", "archivos guardados en", "arquivos salvos em", "Dateien gespeichert in"],
  "Unisci 2 pagine…": ["Join 2 pages…", "Unir 2 páginas…", "Unir 2 páginas…", "2 Seiten verbinden…"],
  "Unisci 2 pagine": ["Join 2 pages", "Unir 2 páginas", "Unir 2 páginas", "2 Seiten verbinden"],
  "Affianca le pagine a due a due su un'unica pagina": ["Places pages two by two on a single page", "Coloca las páginas de dos en dos en una sola página", "Coloca as páginas duas a duas numa única página", "Platziert Seiten paarweise auf einer Seite"],
  "Disposizione": ["Arrangement", "Disposición", "Disposição", "Anordnung"],
  "Affiancate (sinistra e destra)": ["Side by side (left and right)", "Una al lado de otra (izquierda y derecha)", "Lado a lado (esquerda e direita)", "Nebeneinander (links und rechts)"],
  "Una sopra l'altra": ["One above the other", "Una sobre otra", "Uma sobre a outra", "Übereinander"],
  "Crea pagine doppie da due pagine consecutive, senza segni né spazio. Imposta il layout; poi genera il PDF imposto.": ["Creates double pages from two consecutive pages, with no marks or gap. It sets the layout; then generate the imposed PDF.", "Crea páginas dobles con dos páginas consecutivas, sin marcas ni espacio. Ajusta el diseño; luego genera el PDF impuesto.", "Cria páginas duplas a partir de duas páginas consecutivas, sem marcas nem espaço. Ajusta o layout; depois gere o PDF imposto.", "Erzeugt Doppelseiten aus zwei aufeinanderfolgenden Seiten, ohne Marken und Abstand. Stellt das Layout ein; danach das ausgeschossene PDF erzeugen."],
  "Rotazione": ["Rotation", "Rotación", "Rotação", "Drehung"],
  "Scegli font": ["Choose font", "Elegir fuente", "Escolher fonte", "Schrift wählen"],
  "Scegli il font con l'anteprima": ["Choose the font with a preview", "Elige la fuente con vista previa", "Escolha a fonte com pré-visualização", "Schrift mit Vorschau wählen"],
  "Cerca per nome": ["Search by name", "Buscar por nombre", "Buscar por nome", "Nach Name suchen"],
  "Testo di prova": ["Sample text", "Texto de prueba", "Texto de teste", "Beispieltext"],
  "Dimensione": ["Size", "Tamaño", "Tamanho", "Größe"],
  "Nessun font trovato": ["No font found", "Ninguna fuente encontrada", "Nenhuma fonte encontrada", "Keine Schrift gefunden"],
  "Abbondanza predefinita": ["Default bleed", "Sangrado predeterminado", "Sangria padrão", "Standard-Beschnitt"],
  "Metodo di abbondanza": ["Bleed method", "Método de sangrado", "Método de sangria", "Beschnittmethode"],
  "L'abbondanza deve stare tra 0 e 20 mm": ["Bleed must be between 0 and 20 mm", "El sangrado debe estar entre 0 y 20 mm", "A sangria deve estar entre 0 e 20 mm", "Der Beschnitt muss zwischen 0 und 20 mm liegen"],
  // pannello impostazioni
  "Impose": ["Imposition", "Imposición", "Imposição", "Ausschießen"],
  "Cambia": ["Change", "Cambiar", "Alterar", "Ändern"],
  "nessun file": ["no file", "ningún archivo", "nenhum arquivo", "keine Datei"],
  "Salva sequenza": ["Save sequence", "Guardar secuencia", "Salvar sequência", "Sequenz speichern"],
  "Sequenze salvate": ["Saved sequences", "Secuencias guardadas", "Sequências salvas", "Gespeicherte Sequenzen"],
  "Layout": ["Layout", "Diseño", "Layout", "Layout"],
  "Modo": ["Mode", "Modo", "Modo", "Modus"],
  "Cut & stack": ["Cut & stack", "Cut & stack", "Cut & stack", "Cut & Stack"],
  "N-up": ["N-up", "N-up", "N-up", "N-up"],
  "Step & repeat": ["Step & repeat", "Step & repeat", "Step & repeat", "Step & Repeat"],
  "Punto metallico": ["Saddle stitch", "Grapa", "Grampo", "Rückstichheftung"],
  "Brossura": ["Perfect binding", "Rústica", "Brochura", "Klebebindung"],
  "Tile (poster)": ["Tile (poster)", "Mosaico (póster)", "Mosaico (pôster)", "Kacheln (Poster)"],
  "Solo pagine": ["Pages only", "Solo páginas", "Somente páginas", "Nur Seiten"],
  "Formato": ["Format", "Formato", "Formato", "Format"],
  "F.to personalizzato": ["Custom size", "Formato personalizado", "Formato personalizado", "Eigenes Format"],
  "Orientamento": ["Orientation", "Orientación", "Orientação", "Ausrichtung"],
  "Verticale": ["Portrait", "Vertical", "Vertical", "Hochformat"],
  "Orizzontale": ["Landscape", "Horizontal", "Horizontal", "Querformat"],
  "Larghezza": ["Width", "Ancho", "Largura", "Breite"],
  "Altezza": ["Height", "Alto", "Altura", "Höhe"],
  "Colonne": ["Columns", "Columnas", "Colunas", "Spalten"],
  "Righe": ["Rows", "Filas", "Linhas", "Zeilen"],
  "Interspazio": ["Gap", "Espacio", "Espaço", "Abstand"],
  "Riempi il foglio": ["Fill the sheet", "Rellenar la hoja", "Preencher a folha", "Bogen füllen"],
  "Fronte/retro": ["Duplex", "Doble cara", "Frente e verso", "Duplex"],
  "Segnatura": ["Signature", "Signatura", "Caderno", "Lage"],
  "Creep": ["Creep", "Creep", "Creep", "Creep"],
  "Sovrapposizione": ["Overlap", "Solapamiento", "Sobreposição", "Überlappung"],
  "Margine foglio": ["Sheet margin", "Margen de la hoja", "Margem da folha", "Bogenrand"],
  "Origine": ["Source", "Origen", "Origem", "Quelle"],
  "Già nel PDF": ["Already in the PDF", "Ya en el PDF", "Já no PDF", "Bereits im PDF"],
  "Genera: specchia": ["Generate: mirror", "Generar: reflejar", "Gerar: espelhar", "Erzeugen: spiegeln"],
  "Genera: scala": ["Generate: scale", "Generar: escalar", "Gerar: escalar", "Erzeugen: skalieren"],
  "Segni di taglio": ["Crop marks", "Marcas de corte", "Marcas de corte", "Schnittmarken"],
  "Mostra": ["Show", "Mostrar", "Mostrar", "Anzeigen"],
  "Lunghezza": ["Length", "Longitud", "Comprimento", "Länge"],
  "Spessore pt": ["Thickness pt", "Grosor pt", "Espessura pt", "Stärke pt"],
  "Distanza": ["Distance", "Distancia", "Distância", "Abstand"],
  "Segni di piega": ["Fold marks", "Marcas de plegado", "Marcas de dobra", "Falzmarken"],
  "Rifila, sposta, ridimensiona": ["Trim, shift, resize", "Recortar, mover, redimensionar", "Refilar, mover, redimensionar", "Beschneiden, verschieben, skalieren"],
  "Rifila sinistra": ["Trim left", "Recortar izquierda", "Refilar esquerda", "Links beschneiden"],
  "Rifila destra": ["Trim right", "Recortar derecha", "Refilar direita", "Rechts beschneiden"],
  "Rifila alto": ["Trim top", "Recortar arriba", "Refilar acima", "Oben beschneiden"],
  "Rifila basso": ["Trim bottom", "Recortar abajo", "Refilar abaixo", "Unten beschneiden"],
  "Sposta X": ["Shift X", "Mover X", "Mover X", "X verschieben"],
  "Sposta Y (+ su)": ["Shift Y (up +)", "Mover Y (arriba +)", "Mover Y (para cima +)", "Y verschieben (oben +)"],
  "Nuova L (0=no)": ["New W (0 = no)", "Nuevo ancho (0 = no)", "Nova L (0 = não)", "Neue B (0 = nein)"],
  "Nuova H (0=no)": ["New H (0 = no)", "Nuevo alto (0 = no)", "Nova A (0 = não)", "Neue H (0 = nein)"],
  "Testo e numeri (Bates)": ["Text and numbers (Bates)", "Texto y números (Bates)", "Texto e números (Bates)", "Text und Nummern (Bates)"],
  "Testo": ["Text", "Texto", "Texto", "Text"],
  "Pagine": ["Pages", "Páginas", "Páginas", "Seiten"],
  "Dimensione (pt)": ["Size (pt)", "Tamaño (pt)", "Tamanho (pt)", "Größe (pt)"],
  "Font": ["Font", "Fuente", "Fonte", "Schrift"],
  "Cifre": ["Digits", "Cifras", "Dígitos", "Stellen"],
  "Allineamento": ["Alignment", "Alineación", "Alinhamento", "Ausrichtung"],
  "Sinistra": ["Left", "Izquierda", "Esquerda", "Links"],
  "Centro": ["Center", "Centro", "Centro", "Mitte"],
  "Destra": ["Right", "Derecha", "Direita", "Rechts"],
  "Mascheratura (nastro bianco)": ["Masking (white tape)", "Enmascarado (cinta blanca)", "Máscara (fita branca)", "Abdeckung (weißes Band)"],
  "Sovrapponi PDF": ["Overlay PDF", "Superponer PDF", "Sobrepor PDF", "PDF überlagern"],
  "File": ["File", "Archivo", "Arquivo", "Datei"],
  "Su pagine": ["On pages", "En páginas", "Nas páginas", "Auf Seiten"],
  "Scala": ["Scale", "Escala", "Escala", "Skalierung"],
  "Nessuna": ["None", "Ninguno", "Nenhum", "Keine"],
  "Genera PDF imposto": ["Generate imposed PDF", "Generar PDF impuesto", "Gerar PDF imposto", "Ausgeschossenes PDF erzeugen"],
  "Lavori": ["Jobs", "Trabajos", "Trabalhos", "Aufträge"],
  // pannello pagine
  "Ordina pagine…": ["Arrange pages…", "Ordenar páginas…", "Ordenar páginas…", "Seiten anordnen…"],
  "Abbondanze…": ["Bleed…", "Sangrados…", "Sangrias…", "Beschnitt…"],
  "Elimina": ["Delete", "Eliminar", "Excluir", "Löschen"],
  "Duplica": ["Duplicate", "Duplicar", "Duplicar", "Duplizieren"],
  "Ruota": ["Rotate", "Girar", "Girar", "Drehen"],
  "Inverti": ["Reverse", "Invertir", "Inverter", "Umkehren"],
  "Estrai": ["Extract", "Extraer", "Extrair", "Extrahieren"],
  "Sposta in": ["Move to", "Mover a", "Mover para", "Verschieben nach"],
  "+ Bianca in": ["+ Blank at", "+ En blanco en", "+ Em branco em", "+ Leer bei"],
  "Posizione": ["Position", "Posición", "Posição", "Position"],
  "Quantità": ["Quantity", "Cantidad", "Quantidade", "Anzahl"],
  "Inserisci da file / riordina": ["Insert from file / reorder", "Insertar de archivo / reordenar", "Inserir de arquivo / reordenar", "Aus Datei einfügen / neu ordnen"],
  "Inserisci in posizione": ["Insert at position", "Insertar en posición", "Inserir na posição", "An Position einfügen"],
  "Riordina": ["Reorder", "Reordenar", "Reordenar", "Neu ordnen"],
  "Annulla ultima": ["Undo last", "Deshacer última", "Desfazer última", "Letzte rückgängig"],
  "1-3,5,ultima · pari · dispari": ["1-3,5,last · even · odd", "1-3,5,última · pares · impares", "1-3,5,última · pares · ímpares", "1-3,5,letzte · gerade · ungerade"],
  "pagine del file: tutte": ["file pages: all", "páginas del archivo: todas", "páginas do arquivo: todas", "Dateiseiten: alle"],
  "regola, es. 4 1 2 3": ["rule, e.g. 4 1 2 3", "regla, p. ej. 4 1 2 3", "regra, ex. 4 1 2 3", "Regel, z. B. 4 1 2 3"],
  "di": ["of", "de", "de", "von"],
  "tutte": ["all", "todas", "todas", "alle"],
  "in posizione": ["at position", "en la posición", "na posição", "an Position"],
  "prima di": ["before", "antes de", "antes de", "vor"],
  "Pagine bianche": ["Blank pages", "Páginas en blanco", "Páginas em branco", "Leerseiten"],
  "Inserisci file": ["Insert file", "Insertar archivo", "Inserir arquivo", "Datei einfügen"],
  "Sposta": ["Move", "Mover", "Mover", "Verschieben"],
  "Scegli un PDF": ["Choose a PDF", "Elige un PDF", "Escolha um PDF", "PDF wählen"],
  "Seleziona o scrivi le pagine": ["Select or type the pages", "Selecciona o escribe las páginas", "Selecione ou digite as páginas", "Seiten auswählen oder eingeben"],
  "Seleziona le pagine": ["Select the pages", "Selecciona las páginas", "Selecione as páginas", "Seiten auswählen"],
  "Attendi l'anteprima": ["Wait for the preview", "Espera la vista previa", "Aguarde a pré-visualização", "Auf die Vorschau warten"],
  // finestre
  "Ordina pagine": ["Arrange pages", "Ordenar páginas", "Ordenar páginas", "Seiten anordnen"],
  "Ruota 180°": ["Rotate 180°", "Girar 180°", "Girar 180°", "180° drehen"],
  "Bianca prima": ["Blank before", "En blanco antes", "Em branco antes", "Leer davor"],
  "Ordine automatico": ["Automatic order", "Orden automático", "Ordem automática", "Automatische Reihenfolge"],
  "Annulla": ["Cancel", "Cancelar", "Cancelar", "Abbrechen"],
  "Ripeti": ["Redo", "Rehacer", "Refazer", "Wiederholen"],
  "Clic per selezionare, Maiusc+clic per un intervallo, trascina per spostare una pagina.": ["Click to select, Shift+click for a range, drag to move a page.", "Clic para seleccionar, Mayús+clic para un rango, arrastra para mover una página.", "Clique para selecionar, Shift+clique para um intervalo, arraste para mover uma página.", "Klicken zum Auswählen, Umschalt+Klick für einen Bereich, ziehen zum Verschieben."],
  "Chiudi senza applicare": ["Close without applying", "Cerrar sin aplicar", "Fechar sem aplicar", "Schließen ohne Anwenden"],
  "Applica": ["Apply", "Aplicar", "Aplicar", "Anwenden"],
  "Abbondanze": ["Bleed", "Sangrados", "Sangrias", "Beschnitt"],
  "Misura": ["Size", "Medida", "Medida", "Maß"],
  "Metodo": ["Method", "Método", "Método", "Methode"],
  "Già nel PDF (solo rifilo)": ["Already in the PDF (trim only)", "Ya en el PDF (solo corte)", "Já no PDF (somente refile)", "Bereits im PDF (nur Beschnitt)"],
  "Genera specchiando i bordi": ["Generate by mirroring the edges", "Generar reflejando los bordes", "Gerar espelhando as bordas", "Durch Spiegeln der Ränder erzeugen"],
  "Genera ingrandendo": ["Generate by enlarging", "Generar ampliando", "Gerar ampliando", "Durch Vergrößern erzeugen"],
  "Si applica a tutte le pagine del lavoro.": ["Applies to all pages of the job.", "Se aplica a todas las páginas del trabajo.", "Aplica-se a todas as páginas do trabalho.", "Gilt für alle Seiten des Auftrags."],
  // preferenze
  "Lingua": ["Language", "Idioma", "Idioma", "Sprache"],
  "Unità di misura": ["Units", "Unidades", "Unidades", "Maßeinheit"],
  "Sistema metrico (mm)": ["Metric (mm)", "Sistema métrico (mm)", "Sistema métrico (mm)", "Metrisch (mm)"],
  "Pollici (in)": ["Inches (in)", "Pulgadas (in)", "Polegadas (in)", "Zoll (in)"],
  "Formati carta": ["Paper sizes", "Formatos de papel", "Formatos de papel", "Papierformate"],
  "Europei (A4, A3, SRA3…)": ["European (A4, A3, SRA3…)", "Europeos (A4, A3, SRA3…)", "Europeus (A4, A3, SRA3…)", "Europäisch (A4, A3, SRA3…)"],
  "Inglesi (Letter, Legal, Tabloid…)": ["US/UK (Letter, Legal, Tabloid…)", "Anglosajones (Letter, Legal, Tabloid…)", "Anglo-saxões (Letter, Legal, Tabloid…)", "Angloamerikanisch (Letter, Legal, Tabloid…)"],
  "Font aggiuntivi": ["Additional fonts", "Fuentes adicionales", "Fontes adicionais", "Zusätzliche Schriften"],
  "Carica font…": ["Upload font…", "Cargar fuente…", "Carregar fonte…", "Schrift laden…"],
  "Il testo delle Condizioni d'uso resta in italiano: fa fede la versione italiana.": ["The Terms of Use remain in Italian: the Italian version prevails.", "El texto de las Condiciones de uso permanece en italiano: prevalece la versión italiana.", "O texto das Condições de uso permanece em italiano: prevalece a versão italiana.", "Die Nutzungsbedingungen bleiben auf Italienisch: maßgeblich ist die italienische Fassung."],
};

const tr = new WeakMap(); // nodo di testo -> { it: originale italiano, shown: testo mostrato }
const ATTRS = ["placeholder", "title", "aria-label"];
const t = s => (prefs.lang === "it" ? s : T[s]?.[LANG_IDX[prefs.lang]] ?? s);

function translateText(n) {
  const cur = n.data, rec = tr.get(n);
  const it = rec && cur === rec.shown ? rec.it : cur; // testo cambiato da fuori: è un nuovo originale
  const core = it.trim();
  if (!core) return;
  const out = it.replace(core, t(core));
  if (out !== cur) n.data = out;
  tr.set(n, { it, shown: out });
}
const trAttr = new WeakMap(); // elemento -> { attributo: { it, shown } }
function translateAttrs(el) {
  for (const a of ATTRS) {
    if (!el.hasAttribute?.(a)) continue;
    const recs = trAttr.get(el) || {}, rec = recs[a], cur = el.getAttribute(a);
    const it = rec && cur === rec.shown ? rec.it : cur;
    const out = t(it);
    if (out !== cur) el.setAttribute(a, out);
    recs[a] = { it, shown: out }; trAttr.set(el, recs);
  }
}
function translate(root = document.body) {
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = w.currentNode; n; n = w.nextNode()) {
    if (n.nodeType === 3) { if (n.parentNode.closest("#terms, script, style")) continue; translateText(n); }
    else translateAttrs(n);
  }
}
new MutationObserver(ms => {
  if (prefs.lang === "it") return;
  for (const m of ms) {
    if (m.type === "characterData") m.target.parentNode && !m.target.parentNode.closest("#terms") && translateText(m.target);
    else for (const n of m.addedNodes) n.nodeType === 3 ? translateText(n) : n.nodeType === 1 && translate(n);
  }
}).observe(document.body, { childList: true, subtree: true, characterData: true });

function applyPrefs() {
  document.documentElement.lang = prefs.lang;
  translate();
}

async function loadPrefs() {
  let saved = {};
  try { saved = await (await fetch("/api/desktop/prefs")).json(); } catch { /* server: niente file locale */ }
  if (!saved.lang) { try { saved = JSON.parse(localStorage.getItem("vdp-prefs")) || {}; } catch { saved = {}; } }
  for (const k of Object.keys(prefs)) if (saved[k] !== undefined) prefs[k] = saved[k];
  applyPrefs();
}
async function savePrefs() {
  try { localStorage.setItem("vdp-prefs", JSON.stringify(prefs)); } catch { /* facoltativo */ }
  if (isDesk) await api("desktop/prefs", prefs).catch(() => {});
}

const prefsdlg = $("#prefsdlg");
$("#prefsbtn").onclick = () => {
  for (const k of Object.keys(prefs)) prefsdlg.querySelector(`[name=${k}]`).value = prefs[k];
  fillProfiles(prefs.icc);
  prefsdlg.showModal();
};
prefsdlg.addEventListener("change", e => {
  if (!e.target.name) return;
  if (e.target.name === "bleed") {
    const mm = Number(e.target.value);
    if (!(mm >= 0 && mm <= 20)) return toast(t("L'abbondanza deve stare tra 0 e 20 mm"));
    prefs.bleed = Math.round(mm * 100) / 100;
  } else prefs[e.target.name] = e.target.value;
  applyPrefs(); savePrefs();
});
$("#prefsok").onclick = () => prefsdlg.close();

// profili colore per il PDF/VT: «automatico» usa quello del PDF, altrimenti sRGB incorporato
function fillProfileSelect(sel, profiles, current) {
  sel.replaceChildren(new Option(t("Automatico: profilo del PDF, altrimenti sRGB"), "auto"), new Option("sRGB", "srgb"),
    ...profiles.map(p => new Option(`${p.name} (${p.space})`, p.id)));
  sel.value = [...sel.options].some(o => o.value === current) ? current : "auto";
}
async function fillProfiles(current) {
  $("#iccrow").hidden = state.me?.role !== "owner";
  try { fillProfileSelect(prefsdlg.querySelector("[name=icc]"), (await api("icc")).profiles, current); }
  catch { fillProfileSelect(prefsdlg.querySelector("[name=icc]"), [], current); }
  $("#iccdel").hidden = !/^[0-9a-f]{32}$/.test(prefsdlg.querySelector("[name=icc]").value);
}
prefsdlg.querySelector("[name=icc]").addEventListener("change", e => { $("#iccdel").hidden = !/^[0-9a-f]{32}$/.test(e.target.value); });
$("#up-icc").onchange = async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  const f = new FormData();
  f.append("file", file);
  try {
    const r = await api("icc", f);
    prefs.icc = r.added.id; savePrefs();
    fillProfiles(prefs.icc);
    toast(t("Profilo aggiunto") + `: ${r.added.name}`);
  } catch { /* api() ha già mostrato l'errore */ }
};
$("#iccdel").onclick = async () => {
  const id = prefs.icc;
  if (!/^[0-9a-f]{32}$/.test(id)) return;
  await api("icc", { id }, "DELETE");
  prefs.icc = "auto"; savePrefs(); fillProfiles("auto");
};
