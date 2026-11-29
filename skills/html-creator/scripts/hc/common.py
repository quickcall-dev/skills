"""Shared contract for every <hc-*> directive.

A directive is a function ``render(attrs, body, ctx) -> str``. It receives the
tag attributes, the raw (HTML-unescaped) body text, and a :class:`Context`. It
returns an HTML string that is pasted into the document in place of the tag.

Rules every directive follows:

- Pure standard library, Python 3.9+.
- Output is static HTML/SVG. It must read correctly with JavaScript disabled.
- SVG never hard-codes colors. It uses the shared class vocabulary
  (``hc-node``, ``hc-edge``, ``hc-s1`` ...) whose colors come from CSS tokens,
  so light and dark themes work without re-rendering.
- SVG text sizes are chosen for the width the SVG is shown at. When one layout
  cannot serve both desktop and phone, render two and wrap them with
  :meth:`Context.responsive`.
- Wrap visual output with :meth:`Context.figure` so every figure gets the same
  chrome: title bar, expand button, numbered caption, text alternative.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

# ---------------------------------------------------------------------------
# Text measurement
# ---------------------------------------------------------------------------
# Approximate advance widths for a system UI sans (SF Pro / Segoe UI / Inter
# class) in em units. Good to about +-6 % for English text, which is enough to
# size boxes when we also add padding. Characters not listed use the default.

_NARROW = {c: 0.28 for c in "il.,:;'|!ijlI`"}
_NARROW.update({c: 0.34 for c in "ftr()[]{}\"/\\- "})
_WIDE = {c: 0.86 for c in "mwMW@"}
_WIDE.update({c: 0.74 for c in "ABCDEGHKNOQRSUVXYZ%&"})
_MID = {c: 0.64 for c in "FJLPT0123456789#$+<=>?^_~*"}
_DEFAULT_EM = 0.56


def char_em(ch: str) -> float:
    if ch in _NARROW:
        return _NARROW[ch]
    if ch in _WIDE:
        return _WIDE[ch]
    if ch in _MID:
        return _MID[ch]
    if ord(ch) > 0x2E80:  # CJK and wide symbols
        return 1.0
    return _DEFAULT_EM


def measure(text: str, size: float = 14.0, weight: int = 400, mono: bool = False) -> float:
    """Estimated rendered width in px of ``text`` at ``size`` px."""
    if mono:
        return len(text) * 0.62 * size
    em = sum(char_em(c) for c in text)
    if weight >= 600:
        em *= 1.06
    return em * size


def wrap_text(text: str, max_width: float, size: float = 14.0, weight: int = 400) -> List[str]:
    """Greedy word wrap using :func:`measure`. Honors explicit ``\\n``."""
    lines: List[str] = []
    for para in text.split("\n"):
        words = para.split()
        if not words:
            lines.append("")
            continue
        line = words[0]
        for word in words[1:]:
            trial = f"{line} {word}"
            if measure(trial, size, weight) <= max_width:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


# ---------------------------------------------------------------------------
# Escaping and SVG helpers
# ---------------------------------------------------------------------------

def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def fmt(n: float) -> str:
    """Compact number for SVG coordinates."""
    if abs(n - round(n)) < 1e-6:
        return str(int(round(n)))
    return f"{n:.2f}".rstrip("0").rstrip(".")


def svg_open(width: float, height: float, label: str, cls: str = "") -> str:
    """Open a responsive inline SVG. The SVG scales to its container width.

    ``width``/``height`` define the viewBox (the design size). CSS caps the
    rendered width at the design width so text never grows past its size.
    """
    return (
        f'<svg class="hc-svg {esc(cls)}" viewBox="0 0 {fmt(width)} {fmt(height)}" '
        f'width="{fmt(width)}" height="{fmt(height)}" role="img" aria-label="{esc(label)}" '
        f'style="--svg-w:{fmt(width)}px" xmlns="http://www.w3.org/2000/svg">'
    )


def svg_text(x: float, y: float, text: str, cls: str = "", anchor: str = "middle",
             size: Optional[float] = None, weight: Optional[int] = None,
             baseline: str = "central") -> str:
    style = []
    if size:
        style.append(f"font-size:{fmt(size)}px")
    if weight:
        style.append(f"font-weight:{weight}")
    st = f' style="{";".join(style)}"' if style else ""
    return (
        f'<text x="{fmt(x)}" y="{fmt(y)}" text-anchor="{anchor}" '
        f'dominant-baseline="{baseline}" class="{esc(cls)}"{st}>{esc(text)}</text>'
    )


def svg_multiline(x: float, y_center: float, lines: List[str], size: float,
                  cls: str = "hc-node-text", anchor: str = "middle",
                  line_height: float = 1.25, weight: Optional[int] = None) -> str:
    """Vertically centered multi-line text block around ``y_center``."""
    lh = size * line_height
    top = y_center - lh * (len(lines) - 1) / 2
    style = f"font-size:{fmt(size)}px" + (f";font-weight:{weight}" if weight else "")
    spans = "".join(
        f'<tspan x="{fmt(x)}" y="{fmt(top + i * lh)}">{esc(line)}</tspan>'
        for i, line in enumerate(lines)
    )
    return (f'<text text-anchor="{anchor}" dominant-baseline="central" class="{esc(cls)}" '
            f'style="{style}">{spans}</text>')


def arrow_marker(mid: str, cls: str = "hc-arrow") -> str:
    """A <marker> whose fill follows the edge color via context-stroke fallback class."""
    return (
        f'<marker id="{esc(mid)}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        f'markerHeight="7" orient="auto-start-reverse" markerUnits="userSpaceOnUse" '
        f'class="{esc(cls)}"><path d="M0,0 L10,5 L0,10 z"/></marker>'
    )


SEMANTIC = ("accent", "muted", "good", "warn", "bad", "ghost")


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------

@dataclass
class Context:
    """Per-document state shared by all directives."""

    warnings: List[str] = field(default_factory=list)
    figure_count: int = 0
    table_count: int = 0
    equation_count: int = 0
    _ids: Dict[str, int] = field(default_factory=dict)
    # Set by the builder: expands nested directives and inline math in a fragment.
    expand: Callable[[str], str] = lambda s: s
    # Set by the builder: TeX -> MathML (display flag).
    math: Callable[[str, bool], str] = lambda tex, display=False: esc(tex)

    def uid(self, prefix: str = "hc") -> str:
        n = self._ids.get(prefix, 0) + 1
        self._ids[prefix] = n
        return f"{prefix}-{n}"

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def next_figure(self) -> int:
        self.figure_count += 1
        return self.figure_count

    def next_equation(self) -> int:
        self.equation_count += 1
        return self.equation_count

    # -- output helpers ----------------------------------------------------

    def responsive(self, large: str, small: Optional[str] = None) -> str:
        """Show ``large`` above 640 px and ``small`` at or below. One arg = always."""
        if not small:
            return f'<div class="viz">{large}</div>'
        return (f'<div class="viz viz-dual"><div class="viz-lg">{large}</div>'
                f'<div class="viz-sm">{small}</div></div>')

    def figure(self, body: str, attrs: Dict[str, str], kind: str = "figure",
               default_alt: str = "Figure") -> str:
        """Standard figure chrome.

        Recognized attrs: ``id``, ``title``, ``caption``, ``alt``, ``source``
        (editable-source href), ``width`` (``prose`` | ``wide`` | ``full``,
        default ``wide``), ``number`` (``no`` disables numbering).
        """
        fid = attrs.get("id") or self.uid("fig")
        title = attrs.get("title", "")
        caption = attrs.get("caption", "")
        width = attrs.get("width", "wide")
        numbered = attrs.get("number", "yes") != "no"
        num = self.next_figure() if numbered else None
        alt = attrs.get("alt") or title or caption or default_alt
        bar = ""
        if title or attrs.get("source"):
            src = (f'<a class="fig-source" href="{esc(attrs["source"])}">Edit source</a>'
                   if attrs.get("source") else "")
            bar = (f'<div class="fig-bar"><span class="fig-title">{self.expand(esc(title))}</span>'
                   f'<span class="fig-actions">{src}</span></div>')
        cap = ""
        if caption or num:
            label = f'<span class="fig-num">Figure {num}</span>' if num else ""
            cap = f'<figcaption>{label}{(" " + self.expand(caption)) if caption else ""}</figcaption>'
        return (f'<figure class="fig fig-{esc(width)} fig-kind-{esc(kind)}" id="{esc(fid)}" '
                f'data-alt="{esc(alt)}">{bar}<div class="fig-body">{body}</div>{cap}</figure>')


def parse_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on", "")


def parse_rows(body: str) -> List[List[str]]:
    """Parse a CSV-like body. Separator: ``|`` if present on the first line, else ``,``.
    Blank lines and lines starting with ``#`` are ignored."""
    lines = [ln.strip() for ln in body.strip().splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith("#")]
    if not lines:
        return []
    sep = "|" if "|" in lines[0] else ","
    rows = []
    for ln in lines:
        cells = [c.strip() for c in ln.strip(sep).split(sep)] if sep == "|" else [c.strip() for c in ln.split(sep)]
        rows.append(cells)
    return rows


def dedent_body(body: str) -> str:
    lines = body.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    indents = [len(ln) - len(ln.lstrip()) for ln in lines if ln.strip()]
    cut = min(indents) if indents else 0
    return "\n".join(ln[cut:] for ln in lines)


_NUM = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")


def to_number(value: str) -> Optional[float]:
    v = value.strip().replace(",", "").rstrip("%")
    return float(v) if _NUM.match(v) else None
