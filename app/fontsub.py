"""Trova il font installato più simile a quello mancante in un PDF.

Ordine: tabella di equivalenze (metriche compatibili prima, poi affini),
poi similarità del nome, poi euristica serif/sans/mono sui nomi.
"""
import difflib
import re
from pathlib import Path

# Nome normalizzato (vedi _family) -> candidati in ordine di preferenza.
# Arial/Times/Courier: Croscore (Arimo/Tinos/Cousine) e Liberation sono metric-compatible.
# Calibri/Cambria/Georgia: Carlito/Caladea/Gelasio sono metric-compatible.
# Myriad, Minion, Garamond: nessun clone metrico libero; scelti per affinità di disegno.
TABLE: dict[str, tuple[str, ...]] = {
    "arial": ("Arimo", "LiberationSans"),
    "helvetica": ("Arimo", "LiberationSans"),
    "helveticaneue": ("SourceSansPro", "Arimo"),
    "timesnewroman": ("Tinos", "LiberationSerif"),
    "times": ("Tinos", "LiberationSerif"),
    "couriernew": ("Cousine", "LiberationMono"),
    "courier": ("Cousine", "LiberationMono"),
    "calibri": ("Carlito", "Arimo"),
    "cambria": ("Caladea", "Tinos"),
    "georgia": ("Gelasio", "Tinos"),
    "garamond": ("EBGaramond", "Tinos"),
    "adobegaramond": ("EBGaramond", "Tinos"),
    "myriad": ("SourceSansPro", "Arimo"),
    "univers": ("SourceSansPro", "Arimo"),
    "frutiger": ("SourceSansPro", "Arimo"),
    "minion": ("SourceSerifPro", "Tinos"),
    "utopia": ("SourceSerifPro", "Tinos"),
    "sabon": ("EBGaramond", "SourceSerifPro"),
    "verdana": ("DejaVuSans", "Arimo"),
    "consolas": ("SourceCodePro", "Cousine"),
    "menlo": ("SourceCodePro", "Cousine"),
    "monaco": ("SourceCodePro", "Cousine"),
}

SUFFIXES = ("psmt", "mt", "ps", "std", "pro", "regular", "book", "medium")
BOLD_RE = re.compile(r"bold|black|heavy|semibold|demi", re.I)
ITALIC_RE = re.compile(r"italic|oblique|it$", re.I)
STYLE_KEYS = {"regular": "regular", "bold": "bold", "italic": "italic", "it": "italic",
              "bolditalic": "bolditalic", "boldit": "bolditalic"}


def _family(name: str) -> str:
    """'ABCDEF+TimesNewRomanPS-BoldItalicMT' -> 'timesnewroman'. Rimuove suffissi tipografici."""
    base = re.sub(r"^[A-Z]{6}\+", "", name).split("-")[0].split(",")[0]
    k = re.sub(r"[^a-z]", "", base.lower())
    changed = True
    while changed:
        changed = False
        for suf in SUFFIXES:
            if k.endswith(suf) and len(k) - len(suf) >= 4:
                k, changed = k[: -len(suf)], True
    return k


def _style(pdf_name: str, bold_hint: bool, italic_hint: bool) -> str:
    """Stile richiesto: dal nome o dal descrittore del PDF (peso, angolo di italic)."""
    bold = bold_hint or bool(BOLD_RE.search(pdf_name))
    italic = italic_hint or bool(ITALIC_RE.search(pdf_name))
    if bold and italic:
        return "bolditalic"
    return "bold" if bold else "italic" if italic else "regular"


def _variants(available: dict[str, Path]) -> dict[str, dict[str, str]]:
    """famiglia normalizzata -> {stile: stem}. Riconosce -Regular, -Bold, -It, -BoldItalic, o nome senza stile."""
    out: dict[str, dict[str, str]] = {}
    for stem in available:
        fam, sep, sty = stem.rpartition("-")
        if not sep:
            fam, sty = stem, "regular"
        style = STYLE_KEYS.get(re.sub(r"[^a-z]", "", sty.lower()))
        if style:
            out.setdefault(_family(fam), {})[style] = stem
    return out


def _pick(family: str, style: str, variants: dict[str, dict[str, str]]) -> str | None:
    styles = variants.get(family)
    if not styles:
        return None
    for s in (style, "regular"):  # stile esatto, altrimenti base
        if s in styles:
            return styles[s]
    return next(iter(styles.values()))


def suggest(pdf_name: str, available: dict[str, Path], bold: bool = False, italic: bool = False) -> dict | None:
    """Miglior font installato per un font mancante, con il motivo della scelta."""
    variants = _variants(available)
    fam = _family(pdf_name)
    style = _style(pdf_name, bold, italic)

    candidates = list(next((v for k, v in TABLE.items() if _family(k) == fam), ()))
    reason = "tabella di equivalenze"
    if not candidates:
        close = difflib.get_close_matches(fam, [_family(k) for k in TABLE], n=1, cutoff=0.8)
        if close:
            candidates, reason = list(next(v for k, v in TABLE.items() if _family(k) == close[0])), "nome simile"
    if not candidates:
        close = difflib.get_close_matches(fam, variants, n=1, cutoff=0.75)
        if close:
            candidates, reason = [close[0]], "nome simile"
    if not candidates:
        # euristica sul nome: serif, mono o sans
        if re.search(r"serif|times|roman|garamond|minion|georgia|mincho|book", pdf_name, re.I):
            candidates, reason = ["Tinos", "SourceSerifPro"], "euristica (serif)"
        elif re.search(r"mono|courier|code|consol", pdf_name, re.I):
            candidates, reason = ["Cousine", "SourceCodePro"], "euristica (mono)"
        else:
            candidates, reason = ["Arimo", "SourceSansPro"], "euristica (sans)"

    for c in candidates:
        stem = _pick(_family(c), style, variants)
        if stem:
            return {"font": stem, "reason": reason, "style": style}
    return None
