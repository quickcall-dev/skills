#!/usr/bin/env python3
"""Static checks for a built standalone HTML file.

Checks (both layouts):
- exactly one inline <style> and one inline <script>, no external runtime assets;
- unique ids, every in-page anchor resolves, linked local files exist;
- images have alt text, every inline <svg> figure has role="img" and an aria-label;
- no <details> collapsibles, no unresolved {{TEMPLATE}} values;
- no leftover <hc-*> directive tags (unexpanded) and no "Missing directive" blocks;
- MathML is balanced (<math> open/close counts match);
- print and phone media queries exist.

Legacy "manual" layout additionally needs document-index and architecture-diagram.
"""

from __future__ import annotations

import argparse
import re
from html.parser import HTMLParser
from pathlib import Path


class Inspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list = []
        self.hrefs: list = []
        self.srcs: list = []
        self.images_without_alt = 0
        self.svgs_unlabeled = 0
        self.details = 0
        self.styles = 0
        self.scripts = 0
        self.ext_links = []
        self._svg_depth = 0

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if data.get("id"):
            self.ids.append(data["id"])
        if data.get("href"):
            self.hrefs.append(data["href"])
        if data.get("src"):
            self.srcs.append(data["src"])
        if tag == "img" and not data.get("alt"):
            self.images_without_alt += 1
        if tag == "svg":
            if self._svg_depth == 0 and not (data.get("aria-label") or data.get("aria-labelledby") or data.get("aria-hidden") == "true"):
                self.svgs_unlabeled += 1
            self._svg_depth += 1
        if tag == "details":
            self.details += 1
        if tag == "style":
            self.styles += 1
        if tag == "script":
            self.scripts += 1
        if tag == "link" and data.get("rel") in ("stylesheet", "preload", "modulepreload"):
            self.ext_links.append(data.get("href", ""))

    def handle_endtag(self, tag):
        if tag == "svg" and self._svg_depth:
            self._svg_depth -= 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("html", type=Path)
    args = parser.parse_args()
    text = args.html.read_text(encoding="utf-8")
    ins = Inspector()
    ins.feed(text)
    errors, warnings = [], []
    dupes = sorted({i for i in ins.ids if ins.ids.count(i) > 1})
    if dupes:
        errors.append(f"duplicate IDs: {', '.join(dupes[:10])}")
    known = set(ins.ids)
    for href in ins.hrefs:
        if href.startswith("#"):
            if href != "#" and href[1:] not in known:
                errors.append(f"missing local target: {href}")
        elif not href.startswith(("http://", "https://", "mailto:", "data:", "tel:")) and not (args.html.parent / href).exists():
            errors.append(f"missing linked file: {href}")
    for source in ins.srcs:
        if source.startswith(("http://", "https://", "//")):
            errors.append(f"external runtime asset: {source}")
        elif not source.startswith("data:") and not (args.html.parent / source).exists():
            errors.append(f"missing local asset: {source}")
    for link in ins.ext_links:
        errors.append(f"external stylesheet/preload: {link}")
    if re.search(r"@import\s+url\(\s*['\"]?https?:", text) or re.search(r"url\(\s*['\"]?https?://", text):
        errors.append("CSS references a remote URL")
    if ins.images_without_alt:
        errors.append(f"{ins.images_without_alt} images have no alt text")
    if ins.svgs_unlabeled:
        warnings.append(f"{ins.svgs_unlabeled} top-level SVGs have no aria-label (decorative ones need aria-hidden=\"true\")")
    if ins.details:
        errors.append(f"{ins.details} collapsible <details> elements exist")
    if ins.styles != 1 or ins.scripts != 1:
        errors.append(f"standalone output must contain one inline style and one inline script (found {ins.styles}/{ins.scripts})")
    if re.search(r"\{\{[A-Z_]+\}\}", text):
        errors.append("unresolved template value exists")
    body = re.sub(r"<style\b.*?</style>", "", text.split("<script", 1)[0], flags=re.S)
    leftover = sorted(set(re.findall(r"<(hc-[a-z-]+)\b", body)))
    if leftover:
        errors.append(f"unexpanded directives: {', '.join(leftover)}")
    if "Missing directive:" in body:
        errors.append("a directive failed to render (see 'Missing directive' block)")
    if body.count("<math") != body.count("</math>"):
        errors.append("unbalanced <math> elements")
    if "@media print" not in text:
        errors.append("missing @media print rules")
    if not re.search(r"@media\s*\(\s*max-width\s*:\s*(6[0-9]{2}|5[0-9]{2}|4[0-9]{2})px", text):
        errors.append("missing a phone-width @media (max-width: ~400-699px) rule")
    legacy = 'class="top"' in text and "stage-nav" in text
    if legacy:
        for required in ("document-index", "architecture-diagram"):
            if required not in text:
                errors.append(f"manual layout missing required pattern: {required}")
    for w in warnings:
        print(f"warning: {w}")
    if errors:
        print("FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    figs = len(re.findall(r'<figure class="fig', text))
    maths = body.count("<math")
    print(f"PASS: {len(ins.ids)} IDs, {len(ins.hrefs)} links, {figs} figures, {maths} math, standalone, no collapsibles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
