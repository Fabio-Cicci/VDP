"""Lettura CSV/XLSX: tutto diventa stringa per non perdere gli zeri iniziali."""
import csv
import datetime as dt
import io
import re

from openpyxl import load_workbook

from .engine import _check_digit

MAX_ROWS = 10_000
MAX_COLS = 200
IMAGE_RE = re.compile(r"\.(png|jpe?g|tiff?)$", re.I)
NUMBER_RE = re.compile(r"^-?(\d{1,3}([.,]\d{3})+|\d+)([.,]\d+)?$")


class DataError(ValueError):
    pass


def _cell(c) -> str:
    v = c.value
    if v is None:
        return ""
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = str(int(v)) if float(v).is_integer() else repr(float(v))
        fmt = getattr(c, "number_format", "") or ""
        # formato Excel "00000": ripristina gli zeri visibili all'utente
        return s.zfill(len(fmt)) if fmt and set(fmt) == {"0"} else s
    return str(v)


def _xlsx_rows(raw: bytes):
    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        for row in wb.worksheets[0].iter_rows():
            yield [_cell(c) for c in row]
    finally:
        wb.close()


def _csv_rows(raw: bytes):
    try:
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="strict")  # export tipico di Excel italiano
    head = text.split("\n", 1)[0]
    # il separatore si deduce dall'intestazione: i decimali nelle righe non ingannano
    sep = max(";,\t|", key=head.count)
    yield from csv.reader(io.StringIO(text, newline=""), delimiter=sep)


def read_table(raw: bytes, filename: str) -> tuple[list[str], list[list[str]]]:
    name = filename.lower()
    if not name.endswith((".csv", ".txt", ".xlsx")):
        raise DataError("Formati accettati: .csv, .txt, .xlsx")
    try:
        it = _xlsx_rows(raw) if name.endswith(".xlsx") else _csv_rows(raw)
        header = next(it, None)
        if not header or not any(h.strip() for h in header):
            raise DataError("Intestazione mancante")
        while header and not header[-1].strip():
            header.pop()
        if len(header) > MAX_COLS:
            raise DataError(f"Troppe colonne (max {MAX_COLS})")
        cols: list[str] = []
        for i, h in enumerate(header):
            base = h.strip() or f"colonna_{i + 1}"
            col, n = base, 2
            while col in cols:
                col, n = f"{base}_{n}", n + 1
            cols.append(col)
        rows = []
        for r in it:
            r = (list(r) + [""] * len(cols))[: len(cols)]
            if any(v.strip() for v in r):
                rows.append(r)
                if len(rows) > MAX_ROWS:
                    raise DataError(f"Troppi record (max {MAX_ROWS})")
    except DataError:
        raise
    except Exception as e:
        raise DataError("File dati illeggibile") from e
    if not rows:
        raise DataError("Nessun record")
    return cols, rows


def _symbology(values: list[str]) -> str:
    """EAN/UPC solo se tutte le cifre di controllo tornano, altrimenti Code128."""
    lengths = {len(x) for x in values}
    if len(lengths) == 1 and all(_check_digit(x[:-1]) == x[-1] for x in values):
        return {8: "ean8", 12: "upca", 13: "ean13"}.get(lengths.pop(), "code128")
    return "code128"


def suggest(values: list[str]) -> dict:
    v = [x.strip() for x in values if x.strip()][:500]
    out = {"type": "text", "decimal_in": ","}
    if not v:
        return out
    if all(IMAGE_RE.search(x) for x in v):
        return {**out, "type": "image"}
    if all(x.isascii() and x.isdigit() and len(x) in (8, 12, 13, 14) for x in v):
        return {**out, "type": "barcode", "symbology": _symbology(v)}
    leading_zero = any(re.match(r"^0\d", x) for x in v)
    if not leading_zero and all(NUMBER_RE.match(x) for x in v):
        if not any("," in x for x in v) and any(re.search(r"\.\d{1,2}$|\.\d{4,}$", x) for x in v):
            out["decimal_in"] = "."
        return {**out, "type": "number"}
    return out


def analyze(raw: bytes, filename: str) -> dict:
    cols, rows = read_table(raw, filename)
    return {
        "records": len(rows),
        "columns": [
            {"name": c, "sample": rows[0][i], **suggest([r[i] for r in rows])}
            for i, c in enumerate(cols)
        ],
    }
