#!/usr/bin/env python3
"""Browser QA for a built standalone HTML file.

Opens the file in headless Chromium at several widths and both color schemes.
Reports, per width:

- page-level horizontal overflow (document wider than viewport);
- elements that stick out past the right edge (and are not inside a scroller);
- rendered text smaller than 10.5 px (SVG text included, after viewBox scaling);
- SVG figures whose labels overlap each other;
- console errors and failed network requests (a standalone file must make none);
- broken in-page anchors.

Writes full-page screenshots to --shots (default: <html dir>/qa-shots).

Run:
  uv run --no-project --with playwright python scripts/qa_browser.py out.html
Exit code 1 when any check fails.

Browser discovery: PLAYWRIGHT_CHROMIUM env var, then the newest cached
ms-playwright chromium / headless shell, then Playwright's default.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

WIDTHS = [1440, 1024, 768, 390]

PROBE = r"""
() => {
  const vw = document.documentElement.clientWidth;
  const out = {overflowX: document.documentElement.scrollWidth - vw, sticking: [], tiny: [], overlaps: [], anchors: []};
  const inScroller = el => {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (/(auto|scroll|hidden|clip)/.test(s.overflowX) && p.scrollWidth >= p.clientWidth) return true;
    }
    return false;
  };
  const visible = el => {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const describe = el => {
    let d = el.tagName.toLowerCase();
    if (el.id) d += '#' + el.id;
    if (el.classList && el.classList.length) d += '.' + [...el.classList].slice(0, 3).join('.');
    const fig = el.closest('figure[id], section[id], [id]');
    if (fig && fig !== el) d += ' in #' + fig.id;
    return d;
  };
  for (const el of document.querySelectorAll('body *')) {
    if (!visible(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.right > vw + 1 && !inScroller(el) && out.sticking.length < 15)
      out.sticking.push(describe(el) + ` right=${Math.round(r.right)}`);
  }
  // tiny text: HTML text nodes and SVG text after scaling
  const seen = new Set();
  for (const el of document.querySelectorAll('body *')) {
    if (!visible(el)) continue;
    const isSvgText = el instanceof SVGTextElement;
    const hasText = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!hasText) continue;
    let px = parseFloat(getComputedStyle(el).fontSize);
    if (isSvgText || el instanceof SVGTSpanElement) {
      const svg = el.ownerSVGElement;
      if (svg && svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width) {
        px = px * svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
      }
    }
    if (el.closest('.sr-only, .skip-link, math')) continue;
    if (px < 10.5) {
      const key = describe(el);
      if (!seen.has(key) && out.tiny.length < 15) { seen.add(key); out.tiny.push(`${key} ${px.toFixed(1)}px "${el.textContent.trim().slice(0, 30)}"`); }
    }
  }
  // overlapping SVG labels inside each svg
  for (const svg of document.querySelectorAll('svg.hc-svg')) {
    if (!visible(svg)) continue;
    const boxes = [...svg.querySelectorAll('text')].filter(visible).map(t => ({t, r: t.getBoundingClientRect()}));
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i].r, b = boxes[j].r;
      const ix = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const iy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ix > 2 && iy > 2 && out.overlaps.length < 15) {
        const fig = svg.closest('[id]');
        out.overlaps.push(`${fig ? '#' + fig.id : 'svg'}: "${boxes[i].t.textContent.slice(0, 24)}" x "${boxes[j].t.textContent.slice(0, 24)}"`);
      }
    }
  }
  const ids = new Set([...document.querySelectorAll('[id]')].map(e => e.id));
  for (const a of document.querySelectorAll('a[href^="#"]')) {
    const id = decodeURIComponent(a.getAttribute('href').slice(1));
    if (id && !ids.has(id)) out.anchors.push(a.getAttribute('href'));
  }
  return out;
}
"""


def find_browser() -> str | None:
    env = os.environ.get("PLAYWRIGHT_CHROMIUM")
    if env and Path(env).exists():
        return env
    home = Path.home()
    patterns = [
        str(home / "Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"),
        str(home / "Library/Caches/ms-playwright/chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium"),
        str(home / ".cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"),
        str(home / ".cache/ms-playwright/chromium-*/chrome-linux*/chrome"),
    ]
    for pat in patterns:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[-1]
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("html", type=Path)
    parser.add_argument("--widths", default=",".join(map(str, WIDTHS)))
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--dark", action="store_true", help="also check prefers-color-scheme: dark")
    parser.add_argument("--no-shots", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    html = args.html.resolve()
    shots = (args.shots or html.parent / "qa-shots").resolve()
    if not args.no_shots:
        shots.mkdir(parents=True, exist_ok=True)
    widths = [int(w) for w in args.widths.split(",")]
    schemes = ["light", "dark"] if args.dark else ["light"]
    report = {}
    failed = False
    with sync_playwright() as p:
        exe = find_browser()
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        for scheme in schemes:
            for width in widths:
                page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme=scheme,
                                        device_scale_factor=1)
                errors, requests = [], []
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: requests.append(r.url) if not r.url.startswith(("file:", "data:", "about:")) else None)
                page.goto(html.as_uri())
                page.wait_for_timeout(300)
                result = page.evaluate(PROBE)
                result["console"] = errors
                result["network"] = requests
                key = f"{scheme}@{width}"
                report[key] = result
                if not args.no_shots:
                    page.screenshot(path=str(shots / f"{html.stem}-{scheme}-{width}.png"), full_page=True)
                page.close()
                bad = (result["overflowX"] > 1 or result["sticking"] or result["tiny"] or result["overlaps"]
                       or result["console"] or result["network"] or result["anchors"])
                failed = failed or bool(bad)
        browser.close()

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for key, r in report.items():
            status = "ok" if not (r["overflowX"] > 1 or r["sticking"] or r["tiny"] or r["overlaps"]
                                  or r["console"] or r["network"] or r["anchors"]) else "FAIL"
            print(f"[{status}] {key}: overflowX={r['overflowX']}px")
            for label in ("sticking", "tiny", "overlaps", "console", "network", "anchors"):
                for item in r[label]:
                    print(f"    {label}: {item}")
        if not args.no_shots:
            print(f"screenshots: {shots}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
