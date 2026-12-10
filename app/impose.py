"""Imposizione: n-up, cut & stack, step & repeat, punto metallico, brossura, tile, sole pagine."""
from pathlib import Path
from typing import Literal

from pikepdf import Array, Dictionary, Name, Pdf
from pydantic import Field

from .engine import MM, RenderError
from .pages import Builder, Content


class Impose(Content):
    mode: Literal["none", "nup", "cut_stack", "step_repeat", "saddle", "perfect", "tile"] = "cut_stack"
    sheet_w: float = Field(320, ge=20, le=2000)  # mm
    sheet_h: float = Field(450, ge=20, le=2000)
    cols: int = Field(2, ge=1, le=50)
    rows: int = Field(2, ge=1, le=50)
    gap: float = Field(0, ge=0, le=100)
    duplex: bool = False
    signature: int = Field(16, ge=4, le=64, multiple_of=4)
    creep: float = Field(0, ge=0, le=2)  # mm per foglio piegato
    overlap: float = Field(10, ge=0, le=100)  # tile
    margin: float = Field(10, ge=0, le=100)  # tile
    marks: bool = True
    mark_length: float = Field(5, gt=0, le=30)  # mm
    mark_width: float = Field(0.25, gt=0, le=3)  # pt
    mark_offset: float = Field(3, ge=0, le=30)  # mm dal rifilo
    fold_marks: bool = True
    rotate_rows: bool = False  # n-up: righe alterne ruotate di 180°
    sheets: int = Field(0, ge=0, le=64)  # punto metallico: fogli per fascicolo (segnatura); 0 = fascicolo unico
    record_pages: int = Field(0, ge=0, le=20_000)  # punto metallico: un libretto per record di N pagine


def booklet(pages: list):
    """Facciate 2-up di una segnatura: (fronte sx, dx), (retro sx, dx), ..."""
    p = pages + [None] * (-len(pages) % 4)
    n = len(p)
    for i in range(n // 4):
        yield [p[n - 1 - 2 * i], p[2 * i]]
        yield [p[2 * i + 1], p[n - 2 - 2 * i]]


def _booklets(total: int, o: Impose) -> list[list]:
    """Pagine di ogni libretto: uno per record (dati variabili) o uno solo. Bianche fino al multiplo di 4."""
    per = o.record_pages if o.mode == "saddle" and o.record_pages else total
    out = []
    for s in range(0, total, max(per, 1)):
        group = list(range(s, min(s + per, total)))
        out.append(group + [None] * (-len(group) % 4) if o.mode == "saddle" else group)
    return out


def notes(total: int, o: Impose) -> list[str]:
    """Avvisi dell'output imposto: pagine bianche aggiunte, ultimo foglio o fascicolo incompleto."""
    out = []
    if o.mode == "saddle":
        books = _booklets(total, o)
        blanks = sum(g.count(None) for g in books)
        if blanks:
            per = len(books[0])
            out.append(f"Aggiunte {blanks} pagine bianche: ogni libretto arriva a {per} pagine (multiplo di 4)"
                       if len(books) > 1 else f"Aggiunte {blanks} pagine bianche: il libretto arriva a {per} pagine")
        if o.sheets:
            per = o.sheets * 4
            last = len(books[0]) % per
            if last:
                out.append(f"Ultimo fascicolo incompleto: {last // 4} fogli su {o.sheets}"
                           + (" in ogni libretto" if len(books) > 1 else ""))
    elif o.mode in ("cut_stack", "nup"):
        slots = o.cols * o.rows
        leaves = -(-total // (2 if o.duplex else 1))
        empty = -leaves % slots
        if empty and o.mode == "cut_stack":
            out.append(f"Pagine non divisibili per le posizioni del foglio: {empty} posizioni bianche nelle pile")
        elif empty:
            out.append(f"Ultimo foglio incompleto: {empty} posizioni vuote su {slots}")
    if o.mode != "none" and o.marks and o.mark_offset < o.bleed:
        out.append("I segni di taglio partono dentro l'abbondanza: aumenta la distanza")
    return out


def preview_geometry(total: int, w: float, h: float, o: Impose, n: int) -> dict:
    """Facciata n senza PDF: posizioni delle pagine (indice 0..total-1 o None) sul foglio, in mm dall'alto.
    w, h: formato al rifilo in mm. Stessi calcoli di Layout, per l'anteprima del foglio nell'editor."""
    cols, rows, sides, _ = plan(total, o)
    if not sides:
        raise RenderError("Nessuna facciata")
    n = max(0, min(n, len(sides) - 1))
    reach = max(o.bleed, o.mark_offset + o.mark_length if o.marks else 0)
    if o.mode == "none":
        sw, sh = w + 2 * reach, h + 2 * reach
        slots = [{"page": sides[n][0], "box": [reach, reach, w, h], "rotate": 0}]
        block = [reach, reach, w, h]
    else:
        gap = 0 if o.mode in ("saddle", "perfect") else o.gap
        sw, sh = o.sheet_w, o.sheet_h
        mx, my = (sw - cols * w - (cols - 1) * gap) / 2, (sh - rows * h - (rows - 1) * gap) / 2
        if min(mx, my) < reach - 0.01:
            raise RenderError(f"Il layout non entra nel foglio: servono almeno "
                              f"{sw - 2 * mx + 2 * reach:.1f} × {sh - 2 * my + 2 * reach:.1f} mm")
        slots = []
        for k, i in enumerate(sides[n]):
            r, c = divmod(k, cols)
            rot = 180 if o.mode == "nup" and o.rotate_rows and r % 2 else 0
            slots.append({"page": i, "box": [round(mx + c * (w + gap), 3), round(my + r * (h + gap), 3), w, h],
                          "rotate": rot})
        block = [round(mx, 3), round(my, 3), round(sw - 2 * mx, 3), round(sh - 2 * my, 3)]
    return {"sides": len(sides), "side": n, "sheet": [round(sw, 3), round(sh, 3)], "slots": slots, "block": block,
            "bleed": o.bleed, "marks": o.marks, "mark_offset": o.mark_offset, "mark_length": o.mark_length,
            "fold": o.mode in ("saddle", "perfect"), "warnings": notes(total, o)}


def plan(total: int, o: Impose):
    """Restituisce (colonne, righe, facciate con gli indici pagina, foglio di piega per facciata)."""
    if o.mode in ("saddle", "perfect"):
        sides, folds = [], []
        for booklet_pages in _booklets(total, o):
            size = len(booklet_pages) if o.mode == "saddle" and not o.sheets else \
                o.sheets * 4 if o.mode == "saddle" else o.signature
            for s in range(0, len(booklet_pages), max(size, 1)):
                group = list(booklet(booklet_pages[s : s + size]))
                sides += group
                folds += [i // 2 for i in range(len(group))]
        return 2, 1, sides, folds
    if o.mode in ("none", "tile"):
        return 1, 1, [[i] for i in range(total)], [0] * total
    slots, per_leaf = o.cols * o.rows, 2 if o.duplex else 1
    leaves = -(-total // per_leaf)

    def page(leaf, side):
        i = leaf * per_leaf + side
        return i if leaf < leaves and i < total else None

    if o.mode == "step_repeat":
        groups = [[leaf] * slots for leaf in range(leaves)]
    elif o.mode == "nup":
        groups = [[s * slots + k for k in range(slots)] for s in range(-(-leaves // slots))]
    else:
        sheets = -(-leaves // slots)
        # dopo il taglio, le pile impilate restano in sequenza
        groups = [[k * sheets + s for k in range(slots)] for s in range(sheets)]
    sides = []
    for g in groups:
        sides.append([page(leaf, 0) for leaf in g])
        if o.duplex:
            back = [page(leaf, 1) for leaf in g]
            # voltata sul lato lungo: sul retro le colonne si specchiano
            sides.append([back[r * o.cols + o.cols - 1 - c] for r in range(o.rows) for c in range(o.cols)])
    return o.cols, o.rows, sides, [0] * len(sides)


class Layout:
    """Un lavoro di impose. Costruisce solo le facciate richieste: l'anteprima resta leggera."""

    def __init__(self, resolve, o: Impose):
        self.o = o
        self.out = Pdf.new()
        try:
            self.b = Builder(self.out, resolve, o)
            self.total = len(self.b.seq)
            self.cols, self.rows, sides, folds = plan(self.total, o)
            self.w, self.h = self.b.geometry(0)
            if o.mode == "tile":
                self._tiles()
            else:
                self.sides = [(s, f, 0, 0) for s, f in zip(sides, folds)]
                if o.mode != "none":
                    self._check_fit()
        except Exception:
            self.close()
            raise
        self.warnings: set[str] = set()
        if o.marks and o.mark_offset < o.bleed:
            self.warnings.add("I segni di taglio partono dentro l'abbondanza: aumenta la distanza")

    def close(self):
        if hasattr(self, "b"):
            self.b.close()
        self.out.close()

    @property
    def reach(self) -> float:
        """Spazio richiesto fuori dal rifilo."""
        o = self.o
        return max(o.bleed, o.mark_offset + o.mark_length if o.marks else 0) * MM

    def _check_fit(self):
        o = self.o
        folded = o.mode in ("saddle", "perfect")
        self.gap = 0 if folded else o.gap * MM
        sw, sh = o.sheet_w * MM, o.sheet_h * MM
        self.mx = (sw - self.cols * self.w - (self.cols - 1) * self.gap) / 2
        self.my = (sh - self.rows * self.h - (self.rows - 1) * self.gap) / 2
        if min(self.mx, self.my) < self.reach - 0.01:
            need_w = (sw - 2 * self.mx + 2 * self.reach) / MM
            need_h = (sh - 2 * self.my + 2 * self.reach) / MM
            raise RenderError(f"Il layout non entra nel foglio: servono almeno {need_w:.1f} × {need_h:.1f} mm")

    def _tiles(self):
        o = self.o
        self.aw, self.ah = (o.sheet_w - 2 * o.margin) * MM, (o.sheet_h - 2 * o.margin) * MM
        sx, sy = self.aw - o.overlap * MM, self.ah - o.overlap * MM
        if min(sx, sy) <= 10:
            raise RenderError("Foglio troppo piccolo per margini e sovrapposizione")
        self.sides = []
        for i in range(self.total):
            w, h = self.b.geometry(i)
            nx = max(1, -int(-(w - o.overlap * MM - 0.01) // sx))
            ny = max(1, -int(-(h - o.overlap * MM - 0.01) // sy))
            self.sides += [([i], 0, x * sx, y * sy) for y in range(ny) for x in range(nx)]
            if len(self.sides) > 20_000:
                raise RenderError("Troppi riquadri")

    def _marks(self, xs, ys, box, sw, sh):
        """Segni di taglio all'esterno del blocco box=(x1, y1, x2, y2)."""
        o = self.o
        off, ln = o.mark_offset * MM, o.mark_length * MM
        x1, y1, x2, y2 = box
        ops = [f"q 1 1 1 1 K {o.mark_width:.3f} w"]
        for x in sorted(set(xs)):
            for y, d in ((y1, -1), (y2, 1)):
                ops.append(f"{x:.4f} {y + d * off:.4f} m {x:.4f} {y + d * (off + ln):.4f} l S")
        for y in sorted(set(ys)):
            for x, d in ((x1, -1), (x2, 1)):
                ops.append(f"{x + d * off:.4f} {y:.4f} m {x + d * (off + ln):.4f} {y:.4f} l S")
        return ops + ["Q"]

    def _place(self, ops, xo, i, x, y, clip, rotate=0):
        cell = self.b.cell(i)
        if cell.short:
            self.warnings.add("Il file non contiene tutta l'abbondanza richiesta: usa specchia o scala")
        name = f"/P{len(xo)}"
        xo[name] = cell.form
        cx1, cy1, cx2, cy2 = clip
        m = f"-1 0 0 -1 {x + self.w:.4f} {y + self.h:.4f}" if rotate == 180 else f"1 0 0 1 {x:.4f} {y:.4f}"
        ops.append(f"q {cx1:.4f} {cy1:.4f} {cx2 - cx1:.4f} {cy2 - cy1:.4f} re W n {m} cm {name} Do Q")

    def _same_size(self, i):
        w, h = self.b.geometry(i)
        if abs(w - self.w) > 0.5 or abs(h - self.h) > 0.5:
            raise RenderError(f"Pagina {i + 1} di formato diverso: usa «Ridimensiona pagine»")

    def add_side(self, n: int):
        o = self.o
        side, fold, ox, oy = self.sides[n]
        ops, xo = [], {}
        bleed = o.bleed * MM
        if o.mode == "none":
            i = side[0]
            w, h = self.b.geometry(i)
            pad = self.reach
            sw, sh = w + 2 * pad, h + 2 * pad
            self._place(ops, xo, i, pad, pad, (pad - bleed, pad - bleed, pad + w + bleed, pad + h + bleed))
            if o.marks:
                ops += self._marks([pad, pad + w], [pad, pad + h], (pad, pad, pad + w, pad + h), sw, sh)
            trim, outer = (pad, pad, pad + w, pad + h), bleed
            slots, block = [(pad, pad, w, h, i)], (pad, pad, pad + w, pad + h)
        elif o.mode == "tile":
            i = side[0]
            w, h = self.b.geometry(i)
            sw, sh, m = o.sheet_w * MM, o.sheet_h * MM, o.margin * MM
            x, y = m - ox, sh - m - h + oy  # riquadri dall'alto a sinistra
            clip = (max(m, x - bleed), max(m, y - bleed), min(sw - m, x + w + bleed), min(sh - m, y + h + bleed))
            self._place(ops, xo, i, x, y, clip)
            if o.marks and m >= (o.mark_offset + o.mark_length) * MM:
                ops += self._marks([m, sw - m], [m, sh - m], (m, m, sw - m, sh - m), sw, sh)
            trim, outer = None, 0
            slots, block = [(x, y, w, h, i)], (m, m, sw - m, sh - m)
        else:
            sw, sh = o.sheet_w * MM, o.sheet_h * MM
            slots = []
            xs = [self.mx + c * (self.w + self.gap) for c in range(self.cols)]
            ys = [self.my + r * (self.h + self.gap) for r in range(self.rows)]
            inner = min(bleed, self.gap / 2)  # l'abbondanza non invade la pagina vicina
            folded = o.mode in ("saddle", "perfect")
            for k, i in enumerate(side):
                if i is None:
                    continue
                self._same_size(i)
                r, c = divmod(k, self.cols)
                x, y = xs[c], ys[self.rows - 1 - r]
                clip = (x - (bleed if c == 0 else inner),
                        y - (bleed if r == self.rows - 1 else inner),
                        x + self.w + (bleed if c == self.cols - 1 else inner),
                        y + self.h + (bleed if r == 0 else inner))
                # creep: le pagine dei fogli interni si avvicinano al dorso
                shift = fold * o.creep * MM * (1 if c == 0 else -1) if folded else 0
                rot = 180 if o.mode == "nup" and o.rotate_rows and r % 2 else 0  # righe alterne capovolte
                self._place(ops, xo, i, x + shift, y, clip, rot)
                slots.append((x + shift, y, self.w, self.h, i))
            block = (self.mx, self.my, sw - self.mx, sh - self.my)
            if o.marks:
                ops += self._marks([v for x in xs for v in (x, x + self.w)],
                                   [v for y in ys for v in (y, y + self.h)], block, sw, sh)
                if folded and o.fold_marks:
                    off, ln, mid = o.mark_offset * MM, o.mark_length * MM, sw / 2
                    ops.append(f"q 1 1 1 1 K {o.mark_width:.3f} w [2 2] 0 d")
                    for y, d in ((block[1], -1), (block[3], 1)):
                        ops.append(f"{mid:.4f} {y + d * off:.4f} m {mid:.4f} {y + d * (off + ln):.4f} l S")
                    ops.append("Q")
            trim, outer = None, 0
        self.geo = self._geometry(sw, sh, slots, block)
        page = self.out.add_blank_page(page_size=(sw, sh))
        page.obj.Resources = Dictionary(XObject=Dictionary(xo))
        page.obj.Contents = self.out.make_stream("\n".join(ops).encode())
        if trim:
            page.obj[Name.TrimBox] = Array(trim)
            page.obj[Name.BleedBox] = Array([trim[0] - outer, trim[1] - outer, trim[2] + outer, trim[3] + outer])

    def _geometry(self, sw, sh, slots, block) -> dict:
        """Posizione di pagine, rifili e segni sull'ultima facciata costruita, in mm con origine in alto a sinistra."""
        o = self.o

        def box(x, y, w, h):
            return [round(x / MM, 3), round((sh - y - h) / MM, 3), round(w / MM, 3), round(h / MM, 3)]

        reach = (o.mark_offset + o.mark_length) * MM if o.marks else 0
        return {"sheet": [round(sw / MM, 3), round(sh / MM, 3)], "bleed": o.bleed, "marks": o.marks,
                "mark_offset": o.mark_offset, "mark_length": o.mark_length,
                "block": box(block[0], block[1], block[2] - block[0], block[3] - block[1]),
                "marks_box": box(block[0] - reach, block[1] - reach, block[2] - block[0] + 2 * reach, block[3] - block[1] + 2 * reach),
                "slots": [{"page": i + 1, "box": box(x, y, w, h)} for x, y, w, h, i in slots]}

    def info(self) -> dict:
        o = self.o
        return {"pages": self.total, "sides": len(self.sides), "w": self.w / MM, "h": self.h / MM,
                "warnings": sorted(self.warnings), "duplex": o.duplex or o.mode in ("saddle", "perfect")}


def impose(resolve, dst: Path, o: Impose, progress=lambda done: None):
    if isinstance(resolve, (str, Path)):
        path = resolve
        resolve = lambda doc: path  # un solo documento
    job = Layout(resolve, o)
    try:
        count = len(job.sides)
        job.b.prepare(range(job.total))
        for n in range(count):
            job.add_side(n)
            if n % 100 == 0:
                progress(min(job.total, (n + 1) * job.total // count))
        job.out.save(dst)
    finally:
        job.close()
