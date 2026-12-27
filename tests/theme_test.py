#!/usr/bin/env python3
"""Both themes: toggle works, preference persists, and text stays readable (contrast 3:1 or better)."""
import functools, http.server, sys, threading
import web_security_test as W
from playwright.sync_api import sync_playwright

JS = """() => {
  const rgb = s => (s.match(/[\\d.]+/g) || []).map(Number);
  const lum = c => c.slice(0,3).map(v => (v/=255) <= .03928 ? v/12.92 : ((v+.055)/1.055)**2.4).reduce((a,v,i) => a+v*[.2126,.7152,.0722][i], 0);
  const bad = [];
  for (const e of document.querySelectorAll('body *')) {
    if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) || !e.checkVisibility() || e.closest('option,.sr-only')) continue;
    let n = e, bg = null;
    while (n && !bg) { const s = getComputedStyle(n), c = rgb(s.backgroundColor);
      if (s.backgroundImage !== 'none') break; if (c.length === 3 || c[3] > .9) bg = c; n = n.parentElement; }
    if (!bg) continue;
    const a = lum(rgb(getComputedStyle(e).color)), b = lum(bg), r = (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    if (r < 3) bad.push(e.tagName + '.' + e.className + ' ' + r.toFixed(1));
  }
  return [...new Set(bad)];
}"""

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(W.Quiet, directory=str(W.SITE)))
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}/"
with sync_playwright() as p:
    br = p.chromium.launch()
    for name in sorted(f.name for f in W.SITE.glob("*.html")):
        ctx, page, errors, _ = W.visit(br, base + name)
        for theme in ("light", "dark"):
            page.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
            page.wait_for_timeout(350)
            bad = page.evaluate(JS)
            W.check(f"{name} {theme}: readable", not bad and not errors, "; ".join(bad[:5] + errors[:2]))
        ctx.close()
    ctx, page, _, _ = W.visit(br, base + "index.html")
    page.click(".theme-toggle")
    page.reload()
    W.check("chosen theme persists", page.get_attribute("html", "data-theme") == "dark")
    page.set_viewport_size({"width": 390, "height": 800})
    page.screenshot(path="/tmp/dark.png")
    br.close()
print(f"{sum(W.results)}/{len(W.results)} checks passed")
sys.exit(0 if all(W.results) else 1)
