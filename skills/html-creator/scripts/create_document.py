#!/usr/bin/env python3
"""Build one standalone HTML file from metadata and an HTML content fragment.

Pipeline:
  1. Read meta JSON and the content fragment.
  2. Optionally inline <img src="*.svg"> files (--inline-svg).
  3. Expand <hc-*> directives (flowcharts, charts, equations, ...) to static HTML/SVG.
  4. Convert inline math \\( ... \\) and display math \\[ ... \\] to MathML.
  5. Give every h2/h3 an id and build the table of contents.
  6. Inline all CSS and JS into the chosen template.

Layouts (meta "layout"):
  article  default. Reading layout: contents rail, prose column, wide figures, sidenotes.
  manual   legacy full-width section layout (templates/standalone-document.html).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from html import escape, unescape
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hc import resolve  # noqa: E402
from hc.common import Context  # noqa: E402

# ---------------------------------------------------------------------------
# SVG inlining (legacy feature, kept)
# ---------------------------------------------------------------------------


def uniquify_svg_ids(svg: str, suffix: str) -> str:
    for identifier in set(re.findall(r'id="([^"]+)"', svg)):
        svg = svg.replace(f'id="{identifier}"', f'id="{identifier}-{suffix}"')
        svg = svg.replace(f"url(#{identifier})", f"url(#{identifier}-{suffix})")

    def retarget(match: re.Match) -> str:
        return 'aria-labelledby="' + " ".join(f"{n}-{suffix}" for n in match.group(1).split()) + '"'

    return re.sub(r'aria-labelledby="([^"]*)"', retarget, svg, count=1)


def inline_svgs(content: str, base: Path) -> str:
    pattern = re.compile(r'<img\s+([^>]*?)src="([^"]+\.svg)"([^>]*)>', re.IGNORECASE)

    def replace(match: re.Match) -> str:
        source = (base / match.group(2)).resolve()
        if not source.is_file():
            raise SystemExit(f"SVG does not exist: {source}")
        svg = source.read_text(encoding="utf-8")
        svg = re.sub(r"<\?xml[^>]*>\s*", "", svg, count=1)
        svg = re.sub(r"<!DOCTYPE[^>]*>\s*", "", svg, count=1)
        svg = uniquify_svg_ids(svg, re.sub(r"[^a-z0-9]+", "-", source.stem.lower()))
        alt_match = re.search(r'alt="([^"]*)"', match.group(1) + match.group(3))
        alt = escape(alt_match.group(1) if alt_match else "Diagram")
        return re.sub(r"<svg\b", f'<svg role="img" aria-label="{alt}"', svg, count=1)

    return pattern.sub(replace, content)


def rewrite_local_links(content: str, source_base: Path, output_base: Path) -> str:
    pattern = re.compile(r'href="([^"#:]+\.(?:drawio|svg|png|pdf))"', re.IGNORECASE)

    def replace(match: re.Match) -> str:
        source = (source_base / match.group(1)).resolve()
        return 'href="' + os.path.relpath(source, output_base).replace(os.sep, "/") + '"'

    return pattern.sub(replace, content)


# ---------------------------------------------------------------------------
# Protected regions: never expand math or directives inside these
# ---------------------------------------------------------------------------

_PROTECT = re.compile(r"<(pre|code|script|style|textarea)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)


def protect(text: str, saved: List[str]) -> str:
    """Swap protected regions for placeholders. ``saved`` is one list per document,
    so nested expansion (directive bodies) never collides with outer placeholders."""

    def keep(match: re.Match) -> str:
        saved.append(match.group(0))
        return f"\x00P{len(saved) - 1}\x00"

    return _PROTECT.sub(keep, text)


def restore(text: str, saved: List[str]) -> str:
    for _ in range(12):  # placeholders can nest (math inside a directive inside a note)
        new = re.sub(r"\x00P(\d+)\x00", lambda m: saved[int(m.group(1))], text)
        if new == text:
            break
        text = new
    return text


# ---------------------------------------------------------------------------
# Directive expansion
# ---------------------------------------------------------------------------

_ATTR = re.compile(r'([:\w-]+)(?:\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+)))?')
_OPEN = re.compile(r"<hc-([a-z][a-z0-9-]*)\b([^>]*)>", re.IGNORECASE)


def parse_attrs(raw: str) -> Dict[str, str]:
    attrs: Dict[str, str] = {}
    for m in _ATTR.finditer(raw):
        value = m.group(2) if m.group(2) is not None else m.group(3) if m.group(3) is not None else m.group(4)
        attrs[m.group(1).lower()] = unescape(value) if value is not None else ""
    return attrs


def find_close(text: str, name: str, start: int) -> Tuple[int, int]:
    """Return (body_end, after_close) for the matching </hc-name>, honoring nesting."""
    depth = 1
    pat = re.compile(rf"<hc-{re.escape(name)}\b[^>]*>|</hc-{re.escape(name)}\s*>", re.IGNORECASE)
    for m in pat.finditer(text, start):
        if m.group(0).startswith("</"):
            depth -= 1
            if depth == 0:
                return m.start(), m.end()
        else:
            depth += 1
    raise SystemExit(f"unclosed <hc-{name}> starting near: {text[max(0, start - 60):start][:80]!r}")


def expand_directives(text: str, ctx: Context) -> str:
    out: List[str] = []
    pos = 0
    while True:
        m = _OPEN.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        out.append(text[pos:m.start()])
        name = m.group(1).lower()
        raw_attrs = m.group(2)
        self_closing = raw_attrs.rstrip().endswith("/")
        if self_closing:
            body, after = "", m.end()
            raw_attrs = raw_attrs.rstrip()[:-1]
        else:
            body_end, after = find_close(text, name, m.end())
            body = text[m.end():body_end]
        attrs = parse_attrs(raw_attrs)
        func = None
        try:
            func = resolve(name)
        except Exception as exc:  # module import failure
            ctx.warn(f"<hc-{name}> module failed to import: {exc}")
        if func is None:
            ctx.warn(f"unknown or unavailable directive <hc-{name}>")
            out.append(f'<div class="callout warn"><strong>Missing directive:</strong> hc-{escape(name)}</div>')
        else:
            out.append(func(attrs, unescape_body(body), ctx))
        pos = after
    return "".join(out)


def unescape_body(body: str) -> str:
    """Directive bodies are DSL text. Authors may escape < > & as entities; undo that.
    HTML tags inside bodies (for prose directives) are kept as-is."""
    return unescape(body) if "&" in body else body


# ---------------------------------------------------------------------------
# Inline math
# ---------------------------------------------------------------------------

_DISPLAY_MATH = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_INLINE_MATH = re.compile(r"\\\((.+?)\\\)", re.DOTALL)


def expand_math(text: str, ctx: Context) -> str:
    text = _DISPLAY_MATH.sub(lambda m: ctx.math(unescape(m.group(1)), True), text)
    return _INLINE_MATH.sub(lambda m: ctx.math(unescape(m.group(1)), False), text)


# ---------------------------------------------------------------------------
# Headings and table of contents
# ---------------------------------------------------------------------------

_HEADING = re.compile(r"<(h[23])\b([^>]*)>(.*?)</\1>", re.IGNORECASE | re.DOTALL)


def slugify(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", unescape(text)).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60] or "section"


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_FLOW_CONTAINERS = {"section", "header", "article", "div"}


def flow_heading_offsets(content: str) -> set:
    """Offsets of h2/h3 tags that belong to the document flow.

    A heading counts when every ancestor is a plain flow container: <section>,
    <header>, <article>, or a <div> without a class (or with class "section").
    Headings inside components (cards, compare columns, figures, callouts) are
    component titles, not sections, and stay out of the contents.
    """
    keep, stack = set(), []
    for m in re.finditer(r"<(/?)([a-zA-Z][\w:-]*)([^>]*?)(/?)>", content):
        closing, name, attrs, selfclose = m.group(1), m.group(2).lower(), m.group(3), m.group(4)
        if closing:
            while stack:
                if stack.pop()[0] == name:
                    break
            continue
        if name in ("h2", "h3") and all(ok for _, ok in stack):
            keep.add(m.start())
        if selfclose or name in _VOID:
            continue
        cls = re.search(r'class="([^"]*)"', attrs)
        ok = name in _FLOW_CONTAINERS and (name != "div" or not cls or "section" in cls.group(1).split())
        stack.append((name, ok))
    return keep


def build_toc(content: str) -> Tuple[str, str]:
    used = set(re.findall(r'\bid="([^"]+)"', content))
    entries: List[Tuple[str, str, str]] = []
    in_flow = flow_heading_offsets(content)

    def visit(m: re.Match) -> str:
        tag, attrs, inner = m.group(1).lower(), m.group(2), m.group(3)
        if "data-toc=\"no\"" in attrs or "fig-title" in attrs or m.start() not in in_flow:
            return m.group(0)
        idm = re.search(r'\bid="([^"]+)"', attrs)
        if idm:
            hid = idm.group(1)
        else:
            base = slugify(inner)
            hid, n = base, 2
            while hid in used:
                hid, n = f"{base}-{n}", n + 1
            used.add(hid)
            attrs = f' id="{hid}"' + attrs
        label = re.search(r'data-toc-label="([^"]+)"', attrs)
        text = label.group(1) if label else re.sub(r"<[^>]+>", "", inner).strip()
        entries.append((tag, hid, text))
        return f"<{tag}{attrs}>{inner}</{tag}>"

    content = _HEADING.sub(visit, content)
    items: List[str] = []
    open_sub = False
    for tag, hid, text in entries:
        if tag == "h2":
            if open_sub:
                items.append("</ol></li>")
                open_sub = False
            elif items:
                items.append("</li>")
            items.append(f'<li><a href="#{hid}">{escape(unescape(text))}</a>')
        else:
            if not items:
                items.append('<li><a href="#top">Start</a>')
            if not open_sub:
                items.append("<ol>")
                open_sub = True
            items.append(f'<li><a href="#{hid}">{escape(unescape(text))}</a></li>')
    if open_sub:
        items.append("</ol></li>")
    elif items:
        items.append("</li>")
    return content, f'<ol class="toc-list">{"".join(items)}</ol>'


def add_backlinks(content: str) -> str:
    """Append a return link to each cited reference (``id="ref-N"`` -> ``id="cite-ref-N"``)."""
    ids = set(re.findall(r'\bid="(cite-ref-[^"]+)"', content))

    def visit(m: re.Match) -> str:
        num, attrs, inner = m.group(1), m.group(2), m.group(3)
        target = f"cite-ref-{num}"
        if target not in ids or "backlink" in inner:
            return m.group(0)
        return (f'<li id="ref-{num}"{attrs}>{inner} <a class="backlink" href="#{target}" '
                f'aria-label="Back to first citation of reference {num}">&#8617;</a></li>')

    return re.sub(r'<li id="ref-([^"]+)"([^>]*)>(.*?)</li>', visit, content, flags=re.S)


def reading_minutes(content: str) -> int:
    words = len(re.sub(r"<[^>]+>", " ", content).split())
    return max(1, round(words / 230))


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------


def collect(folder: Path, suffix: str, only: List[str] = None) -> str:
    files = sorted(folder.glob(f"*{suffix}"))
    if only is not None:
        files = [f for f in files if any(f.name.startswith(p) for p in only)]
    return "\n".join(f"/* {f.name} */\n" + f.read_text(encoding="utf-8") for f in files)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--meta", type=Path, required=True)
    parser.add_argument("--content", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--inline-svg", action="store_true")
    parser.add_argument("--strict", action="store_true", help="fail on directive warnings")
    args = parser.parse_args()

    meta = json.loads(args.meta.read_text(encoding="utf-8"))
    layout = meta.get("layout", "article")
    content = args.content.read_text(encoding="utf-8")
    if args.inline_svg:
        content = inline_svgs(content, args.content.parent)
    content = rewrite_local_links(content, args.content.parent, args.out.parent.resolve())

    ctx = Context()
    try:
        from hc.mathml import tex_to_mathml
        ctx.math = lambda tex, display=False: tex_to_mathml(tex, display, warn=ctx.warn)
    except Exception as exc:  # pragma: no cover
        ctx.warn(f"math module unavailable: {exc}")

    saved: List[str] = []
    math_block = re.compile(r"<math\b.*?</math>", re.DOTALL)

    def expand(fragment: str) -> str:
        fragment = protect(fragment, saved)
        fragment = expand_directives(fragment, ctx)
        # Directive output may already hold MathML whose TeX annotation contains \[ or \(.
        fragment = math_block.sub(lambda m: (saved.append(m.group(0)), f"\x00P{len(saved) - 1}\x00")[1], fragment)
        return expand_math(fragment, ctx)

    ctx.expand = expand
    content = restore(expand(content), saved)
    content, toc = build_toc(content)
    content = add_backlinks(content)

    nav = "".join(f'<a href="{escape(i["href"])}">{escape(i["label"])}</a>' for i in meta.get("nav", []))
    css_dir, js_dir = ROOT / "assets/css", ROOT / "assets/js"
    if layout == "manual":
        css = collect(css_dir, ".css", ["00-"]) + "\n" + (ROOT / "assets/document.css").read_text(encoding="utf-8") \
            + "\n" + collect(css_dir, ".css", ["4", "5", "6", "7", "8"])
        js = (ROOT / "assets/document.js").read_text(encoding="utf-8") + "\n" + collect(js_dir, ".js", ["4", "5", "6"])
        template = ROOT / "templates/standalone-document.html"
    else:
        css = collect(css_dir, ".css")
        js = collect(js_dir, ".js")
        template = ROOT / "templates/article.html"

    values = {
        "LANG": meta.get("lang", "en"),
        "DESCRIPTION": escape(meta.get("description", "")),
        "TITLE": escape(meta["title"]),
        "MARK": escape(meta.get("mark", "DOC")),
        "BRAND": escape(meta.get("brand", meta["title"])),
        "DOCUMENT_KIND": escape(meta.get("documentKind", "Research brief")),
        "THEME": escape(meta.get("theme", "auto")),
        "ACCENT": escape(meta.get("accent", "")),
        "READING": str(reading_minutes(content)),
        "NAV": nav,
        "TOC": toc,
        "CONTENT": content,
        "CSS": css,
        "JS": js,
    }
    output = template.read_text(encoding="utf-8")
    for key, value in values.items():
        output = output.replace("{{" + key + "}}", value)
    leftovers = re.findall(r"\{\{[A-Z_]+\}\}", output)
    if leftovers:
        raise SystemExit(f"unresolved template values: {leftovers}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(output, encoding="utf-8")
    for w in ctx.warnings:
        print(f"warning: {w}", file=sys.stderr)
    print(args.out)
    if args.strict and ctx.warnings:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
