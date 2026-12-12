"""Genera design/editor.svg dall'interfaccia reale: avvia il backend desktop, porta l'editor in uno stato
tipico con Playwright e converte il DOM (box, bordi, testi, icone) in elementi SVG modificabili.
Uso: python3 design/render_editor.py [larghezza altezza]   (dalla radice del repository)"""
import json, os, sys, tempfile, urllib.request
from pathlib import Path

W, H = (int(a) for a in sys.argv[1:3]) if len(sys.argv) > 2 else (1440, 900)
home = tempfile.mkdtemp()
os.environ["VDP_HOME"] = home
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from reportlab.pdfgen import canvas
from playwright.sync_api import sync_playwright
from app import desktop, terms
from app.engine import MM

pdf = Path(home) / "biglietto.pdf"
c = canvas.Canvas(str(pdf), pagesize=(90 * MM, 55 * MM))
c.setFillColorCMYK(0.8, 0.5, 0, 0.1); c.rect(0, 40 * MM, 90 * MM, 15 * MM, fill=1, stroke=0)
c.setFillColorCMYK(0, 0, 0, 1); c.drawString(5 * MM, 5 * MM, "Evento di prova"); c.save()
(Path(home) / "clienti.csv").write_text("nome;importo;codice\n" + "".join(f"Ospite {i};{i * 1234},5;800{i:07d}\n" for i in range(1, 251)))

EXTRACT = r"""
() => {
  const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const num = v => Math.round(v * 100) / 100;
  const clr = c => (!c || c === "transparent" || /rgba\(.*, 0\)$/.test(c)) ? null : c;
  let defs = [], id = 0;
  const visible = (el, cs) => cs.display !== "none" && cs.visibility !== "hidden" && Number(cs.opacity) > 0;
  function box(el, cs, r) {
    let out = "";
    const bg = clr(cs.backgroundColor);
    const rad = Math.min(parseFloat(cs.borderTopLeftRadius) || 0, r.width / 2, r.height / 2);
    const bw = ["Top", "Right", "Bottom", "Left"].map(s => parseFloat(cs["border" + s + "Width"]) || 0);
    const bc = ["Top", "Right", "Bottom", "Left"].map(s => clr(cs["border" + s + "Color"]));
    const uniform = bw.every(w => w === bw[0]) && bc.every(c => c === bc[0]) && bw[0] > 0 && cs.borderTopStyle !== "none";
    const dash = cs.borderTopStyle === "dashed" ? ' stroke-dasharray="4 3"' : cs.borderTopStyle === "dotted" ? ' stroke-dasharray="1 2"' : "";
    if (cs.boxShadow !== "none") {
      for (const sh of cs.boxShadow.split(/,(?![^(]*\))/)) {
        const m = sh.trim().match(/^(rgba?\([^)]+\))\s+(-?[\d.]+)px\s+(-?[\d.]+)px\s+([\d.]+)px(?:\s+(-?[\d.]+)px)?/);
        if (!m || sh.includes("inset")) continue;
        const [, col, dx, dy, blur, spread = 0] = m, sp = +spread, fid = "f" + (++id);
        if (+blur > 0) defs.push(`<filter id="${fid}" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="${+blur / 2}"/></filter>`);
        const hid = "h" + (++id);
        defs.push(`<clipPath id="${hid}"><path clip-rule="evenodd" d="M-1000 -1000H5000V5000H-1000Z M${num(r.left + rad)} ${num(r.top)}H${num(r.right - rad)}Q${num(r.right)} ${num(r.top)} ${num(r.right)} ${num(r.top + rad)}V${num(r.bottom - rad)}Q${num(r.right)} ${num(r.bottom)} ${num(r.right - rad)} ${num(r.bottom)}H${num(r.left + rad)}Q${num(r.left)} ${num(r.bottom)} ${num(r.left)} ${num(r.bottom - rad)}V${num(r.top + rad)}Q${num(r.left)} ${num(r.top)} ${num(r.left + rad)} ${num(r.top)}Z"/></clipPath>`);
        out += `<g clip-path="url(#${hid})"><rect x="${num(r.left + +dx - sp)}" y="${num(r.top + +dy - sp)}" width="${num(r.width + 2 * sp)}" height="${num(r.height + 2 * sp)}" rx="${rad + sp}" fill="${col}"${+blur > 0 ? ` filter="url(#${fid})"` : ""}/></g>`;
      }
    }
    if (bg || uniform) {
      const i = uniform ? bw[0] / 2 : 0;
      out += `<rect x="${num(r.left + i)}" y="${num(r.top + i)}" width="${num(r.width - 2 * i)}" height="${num(r.height - 2 * i)}" rx="${num(Math.max(0, rad - i))}" fill="${bg || "none"}"` +
        (uniform ? ` stroke="${bc[0]}" stroke-width="${bw[0]}"${dash}` : "") + "/>";
    }
    const three = !uniform && rad > 0 && bw[0] > 0 && bw[0] === bw[1] && bw[0] === bw[2] && bc[0] === bc[1] && bc[0] === bc[2] && cs.borderTopStyle !== "none";
    if (three) {
      const cid = "c" + (++id), i = bw[0] / 2;
      defs.push(`<clipPath id="${cid}"><rect x="${num(r.left)}" y="${num(r.top)}" width="${num(r.width)}" height="${num(r.height)}" rx="${rad}"/></clipPath>`);
      out += `<rect x="${num(r.left + i)}" y="${num(r.top + i)}" width="${num(r.width - bw[0])}" height="${num(r.height - bw[0])}" rx="${num(Math.max(0, rad - i))}" fill="none" stroke="${bc[0]}" stroke-width="${bw[0]}"/>`;
      if (bw[3] > 0 && bc[3]) out += `<rect x="${num(r.left)}" y="${num(r.top)}" width="${bw[3]}" height="${num(r.height)}" fill="${bc[3]}" clip-path="url(#${cid})"/>`;
    } else if (!uniform) {
      const lines = [[bw[0], bc[0], r.left, r.top + bw[0] / 2, r.right, r.top + bw[0] / 2], [bw[2], bc[2], r.left, r.bottom - bw[2] / 2, r.right, r.bottom - bw[2] / 2],
        [bw[3], bc[3], r.left + bw[3] / 2, r.top, r.left + bw[3] / 2, r.bottom], [bw[1], bc[1], r.right - bw[1] / 2, r.top, r.right - bw[1] / 2, r.bottom]];
      for (const [w, c, x1, y1, x2, y2] of lines) if (w > 0 && c && cs.borderTopStyle !== "none") out += `<line x1="${num(x1)}" y1="${num(y1)}" x2="${num(x2)}" y2="${num(y2)}" stroke="${c}" stroke-width="${w}"/>`;
    }
    return out;
  }
  function textAttrs(cs) {
    let a = `font-family="${esc("'Segoe UI', Inter, sans-serif")}" font-size="${parseFloat(cs.fontSize)}" font-weight="${cs.fontWeight}" fill="${cs.color}"`;
    if (cs.fontStyle !== "normal") a += ` font-style="${cs.fontStyle}"`;
    if (cs.letterSpacing !== "normal" && parseFloat(cs.letterSpacing)) a += ` letter-spacing="${parseFloat(cs.letterSpacing)}"`;
    if (cs.textDecorationLine && cs.textDecorationLine !== "none") a += ` text-decoration="${cs.textDecorationLine}"`;
    return a;
  }
  const xform = (t, cs) => cs.textTransform === "uppercase" ? t.toUpperCase() : cs.textTransform === "lowercase" ? t.toLowerCase() : t;
  function drawText(str, rect, cs, anchor = "start") {
    const fs = parseFloat(cs.fontSize), y = rect.top + rect.height / 2 + fs * 0.35;
    const x = anchor === "middle" ? rect.left + rect.width / 2 : rect.left;
    return `<text x="${num(x)}" y="${num(y)}" ${textAttrs(cs)}${anchor !== "start" ? ` text-anchor="${anchor}"` : ""} xml:space="preserve">${esc(str)}</text>`;
  }
  function textNode(node, cs) {
    const s = node.nodeValue; if (!s || !s.trim()) return "";
    const lines = []; const range = document.createRange();
    for (let i = 0; i < s.length; i++) {
      range.setStart(node, i); range.setEnd(node, i + 1);
      const rs = range.getClientRects(); if (!rs.length) continue;
      const r = rs[0];
      const last = lines[lines.length - 1];
      if (last && Math.abs(r.top - last.top) < 3) { last.text += s[i]; last.right = r.right; } else lines.push({ text: s[i], left: r.left, top: r.top, right: r.right, height: r.height });
    }
    if (cs.textOverflow === "ellipsis" && node.parentElement) {
      const pr = node.parentElement.getBoundingClientRect(), lim = pr.right - parseFloat(cs.paddingRight);
      for (const l of lines) if (l.right > lim + 0.5) {
        const per = (l.right - l.left) / l.text.length, keep = Math.max(1, Math.floor((lim - l.left) / per) - 1);
        l.text = l.text.slice(0, keep) + "…";
      }
    }
    return lines.map(l => ({ ...l, text: xform(l.text.replace(/\s+$/, ""), cs) })).filter(l => l.text.trim())
      .map(l => drawText(l.text, { left: l.left, top: l.top, width: l.right - l.left, height: l.height }, cs)).join("");
  }
  function control(el, cs, r) {
    const pad = k => parseFloat(cs["padding" + k]) + parseFloat(cs["border" + k + "Width"]);
    const inner = { left: r.left + pad("Left"), top: r.top + pad("Top"), width: r.width - pad("Left") - pad("Right"), height: r.height - pad("Top") - pad("Bottom") };
    const tag = el.tagName;
    if (tag === "INPUT" && ["checkbox", "radio"].includes(el.type)) {
      const on = el.checked, accent = "#0d9488", rr = el.type === "radio";
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2, s = Math.min(r.width, r.height);
      let o = rr ? `<circle cx="${cx}" cy="${cy}" r="${s / 2 - .5}" fill="${on ? "#fff" : "#fff"}" stroke="${on ? accent : "#767676"}"/>` + (on ? `<circle cx="${cx}" cy="${cy}" r="${s / 4}" fill="${accent}"/>` : "")
        : `<rect x="${r.left + .5}" y="${r.top + .5}" width="${s - 1}" height="${s - 1}" rx="3" fill="${on ? accent : "#fff"}" stroke="${on ? accent : "#767676"}"/>` + (on ? `<path d="M${r.left + s * .25} ${cy} l${s * .2} ${s * .2} l${s * .35} -${s * .4}" stroke="#fff" stroke-width="1.8" fill="none"/>` : "");
      return o;
    }
    if (tag === "INPUT" && ["file", "hidden", "range", "color"].includes(el.type)) return "";
    let val = "", ph = false;
    if (tag === "SELECT") val = el.selectedOptions[0]?.text || "";
    else if (tag === "TEXTAREA" || tag === "INPUT") { val = el.value; if (!val && el.placeholder) { val = el.placeholder; ph = true; } }
    else return "";
    if (!val) return "";
    const c2 = ph ? { ...Object.fromEntries(["fontSize", "fontWeight", "fontStyle", "letterSpacing", "textDecorationLine"].map(k => [k, cs[k]])), color: "#98a2b3" } : cs;
    let out = drawText(xform(val, cs), inner, c2, cs.textAlign === "center" ? "middle" : "start");
    if (tag === "SELECT") out += `<path d="M${r.right - 18} ${r.top + r.height / 2 - 2} l4 4 l4 -4" stroke="#5f6b7e" stroke-width="1.5" fill="none"/>`;
    return out;
  }
  function pseudo(el, cs, r, which) {
    const ps = getComputedStyle(el, which);
    if (!ps.content || ps.content === "none" || ps.content === "normal" || ps.display === "none") return "";
    const txt = ps.content.replace(/^"|"$/g, "");
    if (/counter\(/.test(ps.content)) return "";
    const pl = parseFloat(cs.paddingLeft) + parseFloat(cs.borderLeftWidth), pt = parseFloat(cs.paddingTop) + parseFloat(cs.borderTopWidth);
    let w = parseFloat(ps.width), h = parseFloat(ps.height);
    const fs = parseFloat(ps.fontSize);
    if (isNaN(w)) w = txt.length * fs * 0.6;
    if (isNaN(h)) h = fs * 1.4;
    let x, y;
    if (ps.position === "absolute") {
      x = ps.left !== "auto" ? r.left + parseFloat(ps.left) : r.right - parseFloat(ps.right) - w;
      y = ps.top !== "auto" ? r.top + parseFloat(ps.top) : r.bottom - parseFloat(ps.bottom) - h;
    } else {
      x = which === "::before" ? r.left + pl : r.right - parseFloat(cs.paddingRight) - w;
      y = cs.alignItems === "center" || cs.display.includes("flex") ? r.top + (r.height - h) / 2 : r.top + pt;
    }
    const rect = { left: x, top: y, width: w, height: h };
    let out = box(el, ps, { left: x, top: y, right: x + w, bottom: y + h, width: w, height: h });
    if (txt) out += drawText(txt, rect, ps, ps.display === "grid" || ps.textAlign === "center" ? "middle" : "start");
    return out;
  }
  function node(el) {
    const cs = getComputedStyle(el);
    if (!visible(el, cs)) return "";
    const r = el.getBoundingClientRect();
    if (el.tagName === "svg" || el instanceof SVGElement) {
      if (el.ownerSVGElement) return "";
      const clone = el.cloneNode(true);
      const color = cs.color;
      clone.querySelectorAll("*").forEach(n => { for (const a of ["stroke", "fill"]) if (n.getAttribute(a) === "currentColor") n.setAttribute(a, color); });
      for (const a of ["stroke", "fill"]) if (clone.getAttribute(a) === "currentColor") clone.setAttribute(a, color);
      clone.setAttribute("x", num(r.left)); clone.setAttribute("y", num(r.top)); clone.setAttribute("width", num(r.width)); clone.setAttribute("height", num(r.height));
      clone.removeAttribute("class"); clone.removeAttribute("style");
      return new XMLSerializer().serializeToString(clone);
    }
    if (r.width < 0.5 && r.height < 0.5 && !el.children.length) return "";
    let out = box(el, cs, r);
    if (el.tagName === "IMG") {
      if (el.complete && el.naturalWidth) {
        const cv = document.createElement("canvas"); cv.width = el.naturalWidth; cv.height = el.naturalHeight;
        cv.getContext("2d").drawImage(el, 0, 0);
        out += `<image x="${num(r.left)}" y="${num(r.top)}" width="${num(r.width)}" height="${num(r.height)}" preserveAspectRatio="none" href="${cv.toDataURL("image/png")}"/>`;
      }
      return out;
    }
    if (el.tagName === "CANVAS") return out + `<image x="${num(r.left)}" y="${num(r.top)}" width="${num(r.width)}" height="${num(r.height)}" href="${el.toDataURL("image/png")}"/>`;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName)) return out + control(el, cs, r);
    let inner = pseudo(el, cs, r, "::before");
    for (const ch of el.childNodes) {
      if (ch.nodeType === 3) inner += textNode(ch, cs);
      else if (ch.nodeType === 1) inner += node(ch);
    }
    inner += pseudo(el, cs, r, "::after");
    const clipped = cs.overflowX !== "visible" || cs.overflowY !== "visible";
    if (clipped && inner) {
      const cid = "c" + (++id);
      defs.push(`<clipPath id="${cid}"><rect x="${num(r.left)}" y="${num(r.top)}" width="${num(r.width)}" height="${num(r.height)}"/></clipPath>`);
      inner = `<g clip-path="url(#${cid})">${inner}</g>`;
    }
    return out + inner;
  }
  const body = node(document.body);
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${innerWidth}" height="${innerHeight}" viewBox="0 0 ${innerWidth} ${innerHeight}">` +
    `<defs>${defs.join("")}</defs><rect width="100%" height="100%" fill="${getComputedStyle(document.body).backgroundColor}"/>${body}</svg>`;
}
"""

port, token = desktop.start_backend()
base = f"http://127.0.0.1:{port}"
with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": W, "height": H})
    page.goto(f"{base}/desk/enter?t={token}")
    page.wait_for_url(base + "/")
    page.wait_for_load_state("networkidle")
    page.evaluate("v => fetch('/api/desktop/terms', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Requested-With': 'vdp'}, body: JSON.stringify({version: v, specific: true, risk: true})})", terms.TERMS_VERSION)
    page.goto(base + "/")
    page.wait_for_selector("#step1:not([hidden])")
    page.set_input_files("#wz-pdf", str(pdf))
    page.wait_for_selector("#step2:not([hidden])")
    page.wait_for_function("document.querySelector('#wz-thumb').naturalWidth > 0")
    page.set_input_files("#wz-data", str(Path(home) / "clienti.csv"))
    page.wait_for_selector("#step3:not([hidden])")
    page.click("#map-ok")
    page.wait_for_selector("#wizard", state="hidden")
    page.wait_for_function("document.querySelector('#bg').naturalWidth > 0")
    page.evaluate("document.querySelectorAll('#columns details').forEach(d => d.open = true)")
    box = page.locator("#stage").bounding_box()
    at = lambda fx, fy: {"x": box["width"] * fx, "y": box["height"] * fy}
    for src, x, y in [("#columns .field >> nth=0", 0.06, 0.22), ("#columns .field >> nth=1", 0.06, 0.45), ("#columns .field >> nth=2", 0.5, 0.45), ("[data-counter]", 0.55, 0.15)]:
        page.drag_and_drop(src, "#stage", target_position=at(x, y))
    page.locator(".el").first.click(position={"x": 5, "y": 5})
    page.wait_for_timeout(600)
    page.screenshot(path=str(Path(home) / "editor.png"))
    svg = page.evaluate(EXTRACT)
out = Path(__file__).resolve().parent / "editor.svg"
out.write_text(svg, encoding="utf-8")
print(out, len(svg) // 1024, "KB", "png:", Path(home) / "editor.png")
os._exit(0)
