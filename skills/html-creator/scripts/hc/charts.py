"""<hc-chart> and <hc-spark>: static, themed, accessible SVG charts.

    <hc-chart type="hbar" title="..." caption="..." unit="%" highlight="B">
    label | value
    A     | 12
    B     | 31
    </hc-chart>

    <hc-spark values="1,3,2,5" type="line" />

Every chart is rendered at build time into SVG (or plain HTML for meters).
Colors come only from CSS classes (``hc-s1..8``, ``hc-hl``, ``hc-mute``,
``hc-pass`` ...) so light/dark themes work without re-rendering. Each chart
renders a desktop SVG (720 px design width) and, when the layout must change,
a phone SVG (360 px). ``51-charts.css`` swaps them with a container query on
the figure body, so the switch follows the space the chart actually gets.

Accessibility: every SVG has role=img and an aria-label summary, marks carry
<title> tooltips, and the data is always present as a table (screen-reader
only, or visible with ``table="show"``).

Reference: references/directives/charts.md
"""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .common import Context, dedent_body, esc, fmt, measure, parse_rows, wrap_text

W_LG = 720.0
W_SM = 360.0
FS = 13.0          # every chart text is 13px at design size (>= 11px after scaling)
LH = 16.0          # line height for wrapped labels
MISSING = {"", "-", "—", "–", "na", "n/a", "nan", "null", "none", "?"}

# ---------------------------------------------------------------------------
# Numbers and formatting
# ---------------------------------------------------------------------------

_SUFFIX = {"k": 1e3, "K": 1e3, "M": 1e6, "B": 1e9, "G": 1e9}


def _clean(s: str) -> str:
    t = s.strip().replace("−", "-").replace(",", "").replace("_", "").replace(" ", "")
    t = t.lstrip("$€£").rstrip("%").strip()
    return t


def num(s: Optional[str]) -> Optional[float]:
    """Parse ``12``, ``1,234.5``, ``-3%``, ``2.9M``, ``$40k``. None when not a number."""
    if s is None:
        return None
    t = _clean(s)
    if not t:
        return None
    mult = 1.0
    if len(t) > 1 and t[-1] in _SUFFIX:
        mult, t = _SUFFIX[t[-1]], t[:-1]
    try:
        v = float(t)
    except ValueError:
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v * mult


def _decimals(cells: Sequence[str]) -> int:
    best = 0
    for c in cells:
        t = _clean(c)
        if t and t[-1] in _SUFFIX:
            continue
        if "." in t and "e" not in t.lower():
            best = max(best, len(t.split(".", 1)[1]))
    return min(best, 3)


def _step_decimals(step: float) -> int:
    if step <= 0:
        return 0
    for d in range(0, 7):
        if abs(round(step, d) - step) < step * 1e-6:
            return d
    return 6


def _compact(a: float, dec: Optional[int] = None) -> str:
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= div:
            v = a / div
            if dec is None:
                s = f"{v:.1f}" if v < 100 else f"{v:.0f}"
                s = s[:-2] if s.endswith(".0") else s
            else:
                s = f"{v:,.{dec}f}"
            return s + suf
    return f"{a:,.{dec or 0}f}"


class Fmt:
    """Value formatting: thousands separators, unit suffix, compact millions."""

    def __init__(self, unit: str = "", prefix: str = "", dec: int = 0):
        self.unit, self.prefix, self.dec = unit, prefix, dec

    def _wrap(self, v: float, body: str, signed: bool) -> str:
        zero = not any(ch in body for ch in "123456789")
        sign = "−" if v < 0 and not zero else ("+" if signed and v > 0 and not zero else "")
        return f"{sign}{self.prefix}{body}{self.unit}"

    def val(self, v: float, signed: bool = False) -> str:
        a = abs(v)
        body = _compact(a) if a >= 1e6 else f"{a:,.{self.dec}f}"
        return self._wrap(v, body, signed)

    def tick(self, v: float, step: float, maxabs: float, unit: bool = True) -> str:
        a = abs(v)
        if maxabs >= 1e4:
            div = 1e9 if maxabs >= 1e9 else 1e6 if maxabs >= 1e6 else 1e3
            body = _compact(a, _step_decimals(step / div)) if a >= div else (
                f"{a / div:.{_step_decimals(step / div)}f}".rstrip("0").rstrip(".") +
                ("B" if div == 1e9 else "M" if div == 1e6 else "K") if a else "0")
        else:
            body = f"{a:,.{_step_decimals(step)}f}"
        out = self._wrap(v, body, False)
        if not unit and self.unit:
            out = out[: len(out) - len(self.unit)]
        return out


def nice_ticks(lo: float, hi: float, target: int = 5) -> Tuple[List[float], float]:
    """Ticks on a 1-2-5 step that cover [lo, hi]."""
    if hi < lo:
        lo, hi = hi, lo
    if hi - lo < 1e-12:
        hi = lo + (abs(lo) or 1.0)
    raw = (hi - lo) / max(target, 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = 10 * mag
    for m in (1, 2, 5, 10):
        if raw <= m * mag * (1 + 1e-9):
            step = m * mag
            break
    start = math.floor(lo / step + 1e-9) * step
    end = math.ceil(hi / step - 1e-9) * step
    count = int(round((end - start) / step))
    ticks = [round(start + i * step, 10) for i in range(count + 1)]
    return ticks, step


class Axis:
    """A value axis: domain, ticks, and a position function. Linear or log10."""

    def __init__(self, vals: Sequence[float], zero: bool = False, vmin: Optional[float] = None,
                 vmax: Optional[float] = None, log: bool = False, target: int = 5,
                 tight: bool = False):
        vals = [v for v in vals if v is not None] or [0.0, 1.0]
        lo, hi = min(vals), max(vals)
        self.log = log
        if log:
            pos = [v for v in vals if v > 0] or [1.0]
            lo, hi = min(pos), max(pos)
            if vmin is not None and vmin > 0:
                lo = vmin
            if vmax is not None and vmax > 0:
                hi = vmax
            e0, e1 = math.floor(math.log10(lo) + 1e-9), math.ceil(math.log10(hi) - 1e-9)
            if e1 <= e0:
                e1 = e0 + 1
            self.lo, self.hi = 10.0 ** e0, 10.0 ** e1
            self.ticks = [10.0 ** e for e in range(e0, e1 + 1)]
            self.step = 1.0
            return
        if zero:
            lo, hi = min(lo, 0.0), max(hi, 0.0)
        if vmin is not None:
            lo = vmin
        if vmax is not None:
            hi = vmax
        ticks, step = nice_ticks(lo, hi, target)
        if tight:
            self.lo, self.hi = lo, hi
            ticks = [t for t in ticks if lo - 1e-9 <= t <= hi + 1e-9]
        else:
            self.lo = vmin if vmin is not None else ticks[0]
            self.hi = vmax if vmax is not None else ticks[-1]
            ticks = [t for t in ticks if self.lo - 1e-9 <= t <= self.hi + 1e-9]
        if self.hi - self.lo < 1e-12:
            self.hi = self.lo + 1
        self.ticks, self.step = ticks, step

    def frac(self, v: float) -> float:
        if self.log:
            v = max(v, self.lo)
            return (math.log10(v) - math.log10(self.lo)) / (math.log10(self.hi) - math.log10(self.lo))
        return (v - self.lo) / (self.hi - self.lo)

    def pos(self, v: float, r0: float, r1: float) -> float:
        return r0 + self.frac(v) * (r1 - r0)

    def base(self) -> float:
        """Where bars grow from: zero if inside the domain, else the nearest end."""
        if self.log:
            return self.lo
        return min(max(0.0, self.lo), self.hi)

    def label(self, f: Fmt, t: float, last: bool) -> str:
        if self.log:
            return f.prefix + _compact(t) if t >= 1000 else f.prefix + (f"{t:g}")
        short_unit = len(f.unit) <= 2
        return f.tick(t, self.step, max(abs(self.lo), abs(self.hi)), unit=short_unit or last)


# ---------------------------------------------------------------------------
# SVG helpers
# ---------------------------------------------------------------------------


def _svg(w: float, h: float, label: str, extra: str = "") -> str:
    return (f'<svg class="hc-svg hc-chart-svg {extra}" viewBox="0 0 {fmt(w)} {fmt(h)}" '
            f'width="{fmt(w)}" height="{fmt(h)}" role="img" aria-label="{esc(label)}" '
            f'style="--svg-w:{fmt(w)}px" xmlns="http://www.w3.org/2000/svg">')


def T(x: float, y: float, s: str, cls: str = "hc-clabel", anchor: str = "start") -> str:
    return (f'<text x="{fmt(x)}" y="{fmt(y)}" text-anchor="{anchor}" dominant-baseline="central" '
            f'class="{cls}">{esc(s)}</text>')


def TL(x: float, yc: float, lines: List[str], cls: str = "hc-clabel", anchor: str = "start") -> str:
    if len(lines) == 1:
        return T(x, yc, lines[0], cls, anchor)
    top = yc - LH * (len(lines) - 1) / 2
    spans = "".join(f'<tspan x="{fmt(x)}" y="{fmt(top + i * LH)}">{esc(ln)}</tspan>'
                    for i, ln in enumerate(lines))
    return f'<text text-anchor="{anchor}" dominant-baseline="central" class="{cls}">{spans}</text>'


def line(x1: float, y1: float, x2: float, y2: float, cls: str) -> str:
    return f'<line x1="{fmt(x1)}" y1="{fmt(y1)}" x2="{fmt(x2)}" y2="{fmt(y2)}" class="{cls}"/>'


def tip(s: str) -> str:
    return f"<title>{esc(s)}</title>"


def hbar_path(xb: float, xe: float, y: float, h: float, r: float = 4.0) -> str:
    """Horizontal bar from baseline xb to data end xe, rounded only at the data end."""
    if abs(xe - xb) < 0.5:
        return ""
    s = 1 if xe > xb else -1
    r = min(r, abs(xe - xb), h / 2)
    return (f"M{fmt(xb)},{fmt(y)}H{fmt(xe - s * r)}Q{fmt(xe)},{fmt(y)} {fmt(xe)},{fmt(y + r)}"
            f"V{fmt(y + h - r)}Q{fmt(xe)},{fmt(y + h)} {fmt(xe - s * r)},{fmt(y + h)}H{fmt(xb)}Z")


def vbar_path(yb: float, ye: float, x: float, w: float, r: float = 4.0) -> str:
    """Vertical column from baseline yb to data end ye, rounded only at the data end."""
    if abs(ye - yb) < 0.5:
        return ""
    s = 1 if ye > yb else -1
    r = min(r, abs(ye - yb), w / 2)
    return (f"M{fmt(x)},{fmt(yb)}V{fmt(ye - s * r)}Q{fmt(x)},{fmt(ye)} {fmt(x + r)},{fmt(ye)}"
            f"H{fmt(x + w - r)}Q{fmt(x + w)},{fmt(ye)} {fmt(x + w)},{fmt(ye - s * r)}V{fmt(yb)}Z")


def mark(d: str, cls: str, title: str) -> str:
    if not d:
        return ""
    return f'<path d="{d}" class="hc-mark {cls}">{tip(title)}</path>'


def wrap(text: str, maxw: float, max_lines: int = 2, cls_weight: int = 400) -> List[str]:
    """Word-wrap to ``maxw`` at chart text size; ellipsize what does not fit."""
    lines = wrap_text(text, max(maxw, 20), FS, cls_weight) or [""]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1] + "…"
    out = []
    for ln in lines:
        if measure(ln, FS, cls_weight) > maxw:
            while len(ln) > 1 and measure(ln + "…", FS, cls_weight) > maxw:
                ln = ln[:-1]
            ln = ln.rstrip().rstrip("…") + "…"
        out.append(ln)
    return out


def truncated(lines: List[str]) -> bool:
    return any(ln.endswith("…") for ln in lines)


def sclass(i: int) -> str:
    return f"hc-s{(i % 8) + 1}"


def relax(ys: List[float], gap: float, lo: float, hi: float) -> List[float]:
    """Push label centers apart so neighbours are >= gap apart, inside [lo, hi]."""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    pos = [ys[i] for i in order]
    for _ in range(3):
        for i in range(1, len(pos)):
            pos[i] = max(pos[i], pos[i - 1] + gap)
        if pos and pos[-1] > hi:
            pos[-1] = hi
            for i in range(len(pos) - 2, -1, -1):
                pos[i] = min(pos[i], pos[i + 1] - gap)
        if pos and pos[0] < lo:
            pos[0] = lo
    out = [0.0] * len(ys)
    for k, i in enumerate(order):
        out[i] = pos[k]
    return out


# ---------------------------------------------------------------------------
# Data model and options
# ---------------------------------------------------------------------------


class Data:
    """Category table: labels in column 0, numeric series in the other columns."""

    def __init__(self, header: List[str], labels: List[str], series: List[str],
                 values: List[List[Optional[float]]], raw: List[List[str]]):
        self.header, self.labels, self.series, self.values, self.raw = header, labels, series, values, raw

    def flat(self) -> List[float]:
        return [v for row in self.values for v in row if v is not None]


class Opts:
    def __init__(self, attrs: Dict[str, str], ctx: Context):
        a = {k.lower(): v for k, v in attrs.items()}
        self.a = a
        self.ctx = ctx
        self.type = a.get("type", "bar").strip().lower()
        self.title = a.get("title", "")
        self.unit = a.get("unit", "")
        self.prefix = a.get("prefix", "")
        self.x = a.get("x", "")
        self.y = a.get("y", "")
        self.highlight = [h.strip() for h in a.get("highlight", "").split(",") if h.strip()]
        self.legend = a.get("legend", "").strip().lower()
        self.sort = a.get("sort", "").strip().lower()
        self.orient = a.get("orient", "").strip().lower()
        self.labels = a.get("labels", "auto").strip().lower()
        self.log = a.get("scale", "").strip().lower() == "log"
        self.table = a.get("table", "").strip().lower() in ("show", "yes", "visible")
        self.vmin = self.number("min")
        self.vmax = self.number("max")
        dec = a.get("decimals")
        self.decimals: Optional[int] = int(dec) if dec and dec.strip().isdigit() else None

    def number(self, key: str) -> Optional[float]:
        if key not in self.a or not self.a[key].strip():
            return None
        v = num(self.a[key])
        if v is None:
            self.ctx.warn(f"<hc-chart> {key}=\"{self.a[key]}\" is not a number; ignored")
        return v

    def flag(self, key: str, default: bool = False) -> bool:
        v = self.a.get(key)
        if v is None:
            return default
        return v.strip().lower() in ("", "1", "yes", "true", "on")

    def show_values(self, count: int) -> bool:
        if self.labels in ("yes", "true", "show", "1"):
            return True
        if self.labels in ("no", "false", "hide", "0"):
            return False
        return count <= 12

    def cls_for(self, name: str, default: str) -> str:
        if not self.highlight:
            return default
        return "hc-hl" if name in self.highlight else "hc-mute"

    def fmt(self, cells: Sequence[str]) -> Fmt:
        dec = self.decimals if self.decimals is not None else _decimals(cells)
        return Fmt(self.unit, self.prefix, dec)


def read_table(body: str, ctx: Context, what: str, min_cols: int = 2) -> Optional[Tuple[List[str], List[List[str]]]]:
    rows = parse_rows(dedent_body(body))
    if len(rows) < 2:
        ctx.warn(f"<hc-chart {what}> needs a header row and at least one data row")
        return None
    header = rows[0]
    if len(header) < min_cols:
        ctx.warn(f"<hc-chart {what}> needs at least {min_cols} columns, got header {header}")
        return None
    data = []
    for r in rows[1:]:
        if len(r) < len(header):
            r = r + [""] * (len(header) - len(r))
        data.append(r[: len(header)])
    return header, data


def cell(ctx: Context, what: str, s: str, where: str) -> Optional[float]:
    v = num(s)
    if v is None and s.strip().lower() not in MISSING:
        ctx.warn(f"<hc-chart {what}> {where}: \"{s}\" is not a number; skipped")
    return v


def category_data(body: str, o: Opts, min_cols: int = 2) -> Optional[Data]:
    t = read_table(body, o.ctx, o.type, min_cols)
    if not t:
        return None
    header, rows = t
    labels, values, raw = [], [], []
    for r in rows:
        vals = [cell(o.ctx, o.type, c, f"row \"{r[0]}\" column \"{header[j + 1]}\"")
                for j, c in enumerate(r[1:])]
        if all(v is None for v in vals):
            continue
        labels.append(r[0])
        values.append(vals)
        raw.append(r)
    if not labels:
        o.ctx.warn(f"<hc-chart {o.type}> has no numeric rows")
        return None
    d = Data(header, labels, header[1:], values, raw)
    if len(d.series) > 8:
        o.ctx.warn(f"<hc-chart {o.type}> has {len(d.series)} series; colors repeat after 8. "
                   "Fold minor series into 'Other' or use small multiples")
    return d


def sort_data(d: Data, o: Opts, key: Optional[Callable[[List[Optional[float]]], float]] = None) -> Data:
    if o.sort not in ("asc", "desc"):
        return d
    key = key or (lambda vals: vals[0] if vals and vals[0] is not None else -math.inf)
    idx = sorted(range(len(d.labels)), key=lambda i: key(d.values[i]), reverse=(o.sort == "desc"))
    return Data(d.header, [d.labels[i] for i in idx], d.series, [d.values[i] for i in idx],
                [d.raw[i] for i in idx])


# ---------------------------------------------------------------------------
# Chrome: legend, data table, summary
# ---------------------------------------------------------------------------


def legend(items: List[Tuple[str, str]], kind: str = "box") -> str:
    lis = "".join(f'<li class="{cls}"><i class="hc-key-{kind}"></i>{esc(name)}</li>' for name, cls in items)
    return f'<ul class="hc-legend hc-chart-legend" aria-hidden="true">{lis}</ul>'


def data_table(header: List[str], rows: List[List[str]], visible: bool, caption: str) -> str:
    head = "".join(f'<th scope="col">{esc(h)}</th>' for h in header)
    body = "".join("<tr>" + "".join((f'<th scope="row">{esc(c)}</th>' if j == 0 else f"<td>{esc(c)}</td>")
                                    for j, c in enumerate(r)) + "</tr>" for r in rows)
    cls = "hc-chart-table" if visible else "hc-sr-only"
    cap = f"<caption>{esc(caption)}</caption>" if caption and not visible else ""
    tbl = f'<table class="{cls}">{cap}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'
    return f'<div class="hc-chart-table-wrap">{tbl}</div>' if visible else tbl


def extremes(labels: List[str], vals: List[Optional[float]], f: Fmt) -> str:
    pairs = [(v, l) for v, l in zip(vals, labels) if v is not None]
    if not pairs:
        return ""
    hi = max(pairs)
    lo = min(pairs)
    if len(pairs) == 1:
        return f"{hi[1]}: {f.val(hi[0])}."
    return f"Highest {hi[1]} ({f.val(hi[0])}); lowest {lo[1]} ({f.val(lo[0])})."


# ---------------------------------------------------------------------------
# Row layouts shared by horizontal charts
# ---------------------------------------------------------------------------


class Row:
    def __init__(self, label_yc: float, lines: List[str], mark_y: float, sub: List[str]):
        self.label_yc, self.lines, self.mark_y, self.sub = label_yc, lines, mark_y, sub


def row_layout(labels: List[str], lg: bool, width: float, block: float, top: float,
               gap: float = 12.0, cap: float = 0.36, subs: Optional[List[str]] = None,
               min_lw: float = 0.0) -> Tuple[float, List[Row], float]:
    """Desktop: label column on the left. Phone: label line above each mark.

    Returns (label column width, rows, bottom y)."""
    subs = subs or [""] * len(labels)
    rows: List[Row] = []
    y = top
    if lg:
        need = max([measure(l, FS) for l in labels] + [measure(s, FS) for s in subs if s] + [min_lw])
        lw = min(need + 16, width * cap)
        for lab, sub in zip(labels, subs):
            lines = wrap(lab, lw - 15)
            sl = wrap(sub, lw - 15, 1) if sub else []
            h = max(block, (len(lines) + len(sl)) * LH)
            rows.append(Row(y + h / 2, lines, y + (h - block) / 2, sl))
            y += h + gap
        return lw, rows, y - gap
    for lab, sub in zip(labels, subs):
        text = f"{lab} · {sub}" if sub else lab
        lines = wrap(text, width - 4)
        lh = len(lines) * LH
        rows.append(Row(y + lh / 2, lines, y + lh + 5, []))
        y += lh + 5 + block + gap + 2
    return 0.0, rows, y - gap - 2


def bottom_axis(ax: Axis, f: Fmt, x0: float, x1: float, y_top: float, y_axis: float,
                grid: bool = True, max_ticks: int = 8, width: Optional[float] = None) -> str:
    """Vertical gridlines from y_top to y_axis plus tick labels under y_axis."""
    out = []
    ticks = ax.ticks
    labels = [ax.label(f, t, i == len(ticks) - 1) for i, t in enumerate(ticks)]
    # thin ticks until labels have room
    widest = max(measure(s, FS) for s in labels) + 14
    stride = 1
    while len(ticks) > 2 and (x1 - x0) / max(1, (len(ticks) - 1)) * stride < widest:
        stride += 1
    for i, t in enumerate(ticks):
        x = ax.pos(t, x0, x1)
        if grid:
            out.append(line(x, y_top, x, y_axis, "hc-grid"))
        if i % stride == 0 or i == len(ticks) - 1 and stride == 1:
            half = measure(labels[i], FS) / 2 + 1
            lim = width if width is not None else x1 + 40
            cx = min(max(x, half), lim - half)
            out.append(T(cx, y_axis + 15, labels[i], "hc-tick", "middle"))
    return "".join(out)


def left_axis(ax: Axis, f: Fmt, x0: float, x1: float, y0: float, y1: float) -> Tuple[str, float]:
    """Horizontal gridlines with tick labels right-aligned left of x0. Returns (svg, label width)."""
    labels = [ax.label(f, t, i == len(ax.ticks) - 1) for i, t in enumerate(ax.ticks)]
    out = []
    for t, s in zip(ax.ticks, labels):
        y = ax.pos(t, y0, y1)
        out.append(line(x0, y, x1, y, "hc-grid"))
        out.append(T(x0 - 8, y, s, "hc-tick", "end"))
    return "".join(out), max(measure(s, FS) for s in labels)


def tick_width(ax: Axis, f: Fmt) -> float:
    return max(measure(ax.label(f, t, i == len(ax.ticks) - 1), FS) for i, t in enumerate(ax.ticks))


# ---------------------------------------------------------------------------
# hbar / bar
# ---------------------------------------------------------------------------


def _hbar(d: Data, o: Opts, f: Fmt, lg: bool, summary: str) -> str:
    W = W_LG if lg else W_SM
    k = len(d.series)
    bt = 20.0 if k == 1 else max(10.0, min(14.0, 40.0 / k))
    block = k * bt + (k - 1) * 2
    vals = d.flat()
    show = o.show_values(len(vals))
    ax = Axis(vals, zero=True, vmin=o.vmin, vmax=o.vmax, log=o.log, target=5 if lg else 3)
    valw = (max(measure(f.val(v), FS) for v in vals) + 10) if show else 12
    has_neg = ax.lo < 0
    negw = valw if (show and has_neg) else 0
    lw, rows, bottom = row_layout(d.labels, lg, W, block, 6, gap=12 if k == 1 else 16)
    x0 = (lw if lg else 0) + negw
    x1 = W - valw
    h = bottom + (34 if not show else 8)
    if o.x and not show:
        h += 18
    out = [_svg(W, h, summary)]
    if not show:
        out.append(bottom_axis(ax, f, x0, x1, 0, bottom + 6, width=W))
        if o.x:
            out.append(T((x0 + x1) / 2, bottom + 40, o.x, "hc-axis-title", "middle"))
    xb = ax.pos(ax.base(), x0, x1)
    for i, r in enumerate(rows):
        if lg:
            out.append(TL(lw - 10, r.label_yc, r.lines, "hc-clabel", "end"))
        else:
            out.append(TL(0, r.label_yc, r.lines, "hc-clabel", "start"))
        for j, v in enumerate(d.values[i]):
            if v is None:
                continue
            y = r.mark_y + j * (bt + 2)
            xe = ax.pos(v, x0, x1)
            cls = o.cls_for(d.labels[i], sclass(0)) if k == 1 else o.cls_for(d.series[j], sclass(j))
            name = d.labels[i] + (f" · {d.series[j]}" if k > 1 else "")
            out.append(mark(hbar_path(xb, xe, y, bt), f"hc-fill {cls}", f"{name}: {f.val(v)}"))
            if show:
                strong = " hc-val--strong" if d.labels[i] in o.highlight or (k > 1 and d.series[j] in o.highlight) else ""
                if v >= 0:
                    out.append(T(max(xe, xb) + 6, y + bt / 2, f.val(v), "hc-val" + strong, "start"))
                else:
                    out.append(T(xe - 6, y + bt / 2, f.val(v), "hc-val" + strong, "end"))
    out.append(line(xb, 0, xb, bottom + 6, "hc-axis"))
    out.append("</svg>")
    return "".join(out)


def _vbar(d: Data, o: Opts, f: Fmt, lg: bool, summary: str) -> Optional[str]:
    """Vertical columns. Returns None when category labels would not fit."""
    W = W_LG if lg else W_SM
    n, k = len(d.labels), len(d.series)
    vals = d.flat()
    show = o.show_values(len(vals))
    ax = Axis(vals, zero=True, vmin=o.vmin, vmax=o.vmax, log=o.log, target=5 if lg else 4)
    left = 4.0 if show else tick_width(ax, f) + 12
    plot_w = W - left - 4
    band = plot_w / n
    cap = (48.0 if lg else 36.0) if k == 1 else (26.0 if lg else 18.0)
    bw = min(cap, (band * 0.72 - (k - 1) * 2) / k)
    if bw < 8:
        return None
    if show:
        vw = max(measure(f.val(v), FS) for v in vals)
        if k > 1 and vw > bw + 6 or vw > band - 4:
            return None
    label_lines = [wrap(l, band - 6, 2) for l in d.labels]
    if any(truncated(ls) for ls in label_lines):
        return None
    nl = max(len(ls) for ls in label_lines)
    top = 22 + (20 if o.y else 0)
    ph = 250.0 if lg else 200.0
    yb_axis = top + ph
    h = yb_axis + 10 + nl * LH + (22 if o.x else 4)
    out = [_svg(W, h, summary)]
    if o.y:
        out.append(T(0 if show else 0, 10, o.y, "hc-axis-title", "start"))
    if not show:
        grid, _ = left_axis(ax, f, left, W, yb_axis, top)
        out.append(grid)
    yb = ax.pos(ax.base(), yb_axis, top)
    group = k * bw + (k - 1) * 2
    for i, lab in enumerate(d.labels):
        cx = left + band * (i + 0.5)
        gx = cx - group / 2
        for j, v in enumerate(d.values[i]):
            if v is None:
                continue
            x = gx + j * (bw + 2)
            ye = ax.pos(v, yb_axis, top)
            cls = o.cls_for(lab, sclass(0)) if k == 1 else o.cls_for(d.series[j], sclass(j))
            name = lab + (f" · {d.series[j]}" if k > 1 else "")
            out.append(mark(vbar_path(yb, ye, x, bw), f"hc-fill {cls}", f"{name}: {f.val(v)}"))
            if show:
                strong = " hc-val--strong" if lab in o.highlight else ""
                ty = (min(ye, yb) - 10) if v >= 0 else (max(ye, yb) + 10)
                out.append(T(x + bw / 2, ty, f.val(v), "hc-val" + strong, "middle"))
        out.append(TL(cx, yb_axis + 10 + LH * len(label_lines[i]) / 2, label_lines[i], "hc-clabel", "middle"))
    out.append(line(left, yb, W, yb, "hc-axis"))
    if o.x:
        out.append(T(left + plot_w / 2, h - 9, o.x, "hc-axis-title", "middle"))
    out.append("</svg>")
    return "".join(out)


def chart_bar(body: str, o: Opts, horizontal: bool) -> Optional[Tuple[str, str, str, str, List[str], List[List[str]]]]:
    d = category_data(body, o)
    if not d:
        return None
    d = sort_data(d, o)
    f = o.fmt([c for r in d.raw for c in r[1:]])
    k = len(d.series)
    kind = "Horizontal bar chart" if horizontal else "Bar chart"
    if k == 1:
        summary = f"{kind} of {d.series[0]} for {len(d.labels)} categories. " + extremes(d.labels, [r[0] for r in d.values], f)
    else:
        summary = f"{kind}: {len(d.labels)} categories × {k} series ({', '.join(d.series)})."
    lg = sm = None
    if not horizontal:
        lg = _vbar(d, o, f, True, summary)
        sm = _vbar(d, o, f, False, summary)
    if lg is None:
        lg = _hbar(d, o, f, True, summary)
    if sm is None:
        sm = _hbar(d, o, f, False, summary)
    leg = legend([(s, o.cls_for(s, sclass(j))) for j, s in enumerate(d.series)]) if k > 1 else ""
    return lg, sm, leg, summary, d.header, d.raw


# ---------------------------------------------------------------------------
# stacked / stacked100
# ---------------------------------------------------------------------------


def chart_stacked(body: str, o: Opts, pct: bool) -> Optional[tuple]:
    d = category_data(body, o)
    if not d:
        return None
    d = sort_data(d, o, key=lambda vals: sum(v for v in vals if v is not None))
    cells = [c for r in d.raw for c in r[1:]]
    f = o.fmt(cells)
    for row in d.values:
        if any(v is not None and v < 0 for v in row):
            o.ctx.warn("<hc-chart stacked> negative values cannot stack; treated as 0")
            break
    rows = [[max(v or 0.0, 0.0) for v in r] for r in d.values]
    totals = [sum(r) or 1.0 for r in rows]
    if pct:
        rows = [[v / t * 100 for v in r] for r, t in zip(rows, totals)]
        fv = Fmt("%", "", 0 if o.decimals is None else o.decimals)
    else:
        fv = f
    k = len(d.series)
    kind = "100% stacked bar chart" if pct else "Stacked bar chart"
    summary = f"{kind}: {len(d.labels)} categories split into {', '.join(d.series)}."
    vertical = o.orient in ("v", "vertical", "col", "columns")
    lg = _stack_v(d, rows, o, fv, f, pct, summary) if vertical else None
    if lg is None:
        lg = _stack_h(d, rows, o, fv, f, pct, True, summary)
    sm = _stack_h(d, rows, o, fv, f, pct, False, summary)
    leg = legend([(s, o.cls_for(s, sclass(j))) for j, s in enumerate(d.series)])
    return lg, sm, leg, summary, d.header, d.raw


def _seg_label(out: List[str], fv: Fmt, v: float, cx: float, cy: float, room: float, thick: float) -> None:
    s = fv.val(v)
    if thick >= 16 and measure(s, FS, 600) + 10 <= room:
        out.append(T(cx, cy, s, "hc-inlabel", "middle"))


def _stack_h(d: Data, rows: List[List[float]], o: Opts, fv: Fmt, f: Fmt, pct: bool, lg: bool, summary: str) -> str:
    W = W_LG if lg else W_SM
    bt = 24.0
    show = o.labels not in ("no", "false", "hide", "0")
    totals = [sum(r) for r in rows]
    ax = Axis([0.0] + totals, zero=True, vmin=0 if pct else o.vmin, vmax=100 if pct else o.vmax, target=4)
    valw = 12.0 if pct else max(measure(f.val(t), FS, 600) for t in totals) + 12
    lw, rr, bottom = row_layout(d.labels, lg, W, bt, 6)
    x0 = lw if lg else 0
    x1 = W - valw
    h = bottom + (34 if pct else 8)
    out = [_svg(W, h, summary)]
    if pct:
        out.append(bottom_axis(ax, fv, x0, x1, 0, bottom + 6, width=W))
    for i, r in enumerate(rr):
        out.append(TL(lw - 10, r.label_yc, r.lines, "hc-clabel", "end") if lg else TL(0, r.label_yc, r.lines))
        acc = 0.0
        nz = [j for j, v in enumerate(rows[i]) if v > 0]
        for j, v in enumerate(rows[i]):
            if v <= 0:
                continue
            xa = ax.pos(acc, x0, x1)
            acc += v
            xe = ax.pos(acc, x0, x1)
            gap = 2.0 if j != nz[-1] else 0.0
            w = max(xe - xa - gap, 0.5)
            cls = o.cls_for(d.series[j], sclass(j))
            raw = d.values[i][j]
            label = f"{d.labels[i]} · {d.series[j]}: {fv.val(v)}" + (f" ({f.val(raw)})" if pct and raw is not None else "")
            out.append(f'<rect x="{fmt(xa)}" y="{fmt(r.mark_y)}" width="{fmt(w)}" height="{fmt(bt)}" rx="3" '
                       f'class="hc-mark hc-fill {cls}">{tip(label)}</rect>')
            if show:
                _seg_label(out, fv, v, xa + w / 2, r.mark_y + bt / 2, w, bt)
        if not pct:
            out.append(T(ax.pos(acc, x0, x1) + 6, r.mark_y + bt / 2, f.val(totals[i]), "hc-val hc-val--strong", "start"))
    out.append(line(x0, 0, x0, bottom + 6, "hc-axis"))
    out.append("</svg>")
    return "".join(out)


def _stack_v(d: Data, rows: List[List[float]], o: Opts, fv: Fmt, f: Fmt, pct: bool, summary: str) -> Optional[str]:
    W = W_LG
    n = len(d.labels)
    totals = [sum(r) for r in rows]
    ax = Axis([0.0] + totals, zero=True, vmin=0 if pct else o.vmin, vmax=100 if pct else o.vmax, target=5)
    left = tick_width(ax, fv if pct else f) + 12
    band = (W - left - 4) / n
    bw = min(56.0, band * 0.66)
    labels = [wrap(l, band - 6, 2) for l in d.labels]
    if bw < 18 or any(truncated(ls) for ls in labels):
        return None
    top = 24 + (20 if o.y else 0)
    ph = 250.0
    yb = top + ph
    nl = max(len(ls) for ls in labels)
    h = yb + 10 + nl * LH + 6
    out = [_svg(W, h, summary)]
    if o.y:
        out.append(T(0, 10, o.y, "hc-axis-title"))
    grid, _ = left_axis(ax, fv if pct else f, left, W, yb, top)
    out.append(grid)
    show = o.labels not in ("no", "false", "hide", "0")
    for i, lab in enumerate(d.labels):
        cx = left + band * (i + 0.5)
        x = cx - bw / 2
        acc = 0.0
        nz = [j for j, v in enumerate(rows[i]) if v > 0]
        for j, v in enumerate(rows[i]):
            if v <= 0:
                continue
            ya = ax.pos(acc, yb, top)
            acc += v
            ye = ax.pos(acc, yb, top)
            gap = 2.0 if j != nz[-1] else 0.0
            hh = max(ya - ye - gap, 0.5)
            cls = o.cls_for(d.series[j], sclass(j))
            out.append(f'<rect x="{fmt(x)}" y="{fmt(ye + gap)}" width="{fmt(bw)}" height="{fmt(hh)}" rx="3" '
                       f'class="hc-mark hc-fill {cls}">{tip(f"{lab} · {d.series[j]}: {fv.val(v)}")}</rect>')
            if show and hh >= 18 and measure(fv.val(v), FS, 600) + 8 <= bw:
                out.append(T(cx, ye + gap + hh / 2, fv.val(v), "hc-inlabel", "middle"))
        if not pct:
            out.append(T(cx, ax.pos(acc, yb, top) - 10, f.val(totals[i]), "hc-val hc-val--strong", "middle"))
        out.append(TL(cx, yb + 10 + LH * len(labels[i]) / 2, labels[i], "hc-clabel", "middle"))
    out.append(line(left, yb, W, yb, "hc-axis"))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# line
# ---------------------------------------------------------------------------


def chart_line(body: str, o: Opts) -> Optional[tuple]:
    t = read_table(body, o.ctx, "line")
    if not t:
        return None
    header, rows = t
    xs_raw = [r[0] for r in rows]
    xnums = [num(x) for x in xs_raw]
    numeric_x = all(v is not None for v in xnums) and len(rows) > 1
    series = header[1:]
    vals: List[List[Optional[float]]] = []
    for r in rows:
        vals.append([cell(o.ctx, "line", c, f"x \"{r[0]}\" series \"{series[j]}\"") for j, c in enumerate(r[1:])])
    flat = [v for r in vals for v in r if v is not None]
    if not flat:
        o.ctx.warn("<hc-chart line> has no numeric values")
        return None
    f = o.fmt([c for r in rows for c in r[1:]])
    k = len(series)
    parts = []
    for j, s in enumerate(series):
        pts = [(xs_raw[i], vals[i][j]) for i in range(len(rows)) if vals[i][j] is not None]
        if pts:
            parts.append(f"{s} goes from {f.val(pts[0][1])} ({pts[0][0]}) to {f.val(pts[-1][1])} ({pts[-1][0]})")
    summary = f"Line chart{(' of ' + o.y) if o.y else ''}: " + "; ".join(parts) + "."
    area = o.flag("area")
    zero = area or (min(flat) >= 0 and min(flat) <= 0.5 * max(flat))
    args = (header, xs_raw, xnums if numeric_x else None, series, vals, o, f, zero, area, summary)
    lg, direct_lg = _line(*args, lg=True)
    sm, direct_sm = _line(*args, lg=False)
    items = [(s, o.cls_for(s, sclass(j))) for j, s in enumerate(series)]
    leg = ""
    want = o.legend
    if k > 1 and want != "none":
        leg_html = legend(items, "line")
        if want in ("top", "bottom") or (not direct_lg and not direct_sm):
            leg = leg_html
        elif not direct_sm:
            sm = leg_html + sm
        elif not direct_lg:
            lg = leg_html + lg
    return lg, sm, leg, summary, header, rows


def _line(header, xs_raw, xnums, series, vals, o: Opts, f: Fmt, zero: bool, area: bool, summary: str,
          lg: bool) -> Tuple[str, bool]:
    W = W_LG if lg else W_SM
    n, k = len(xs_raw), len(series)
    flat = [v for r in vals for v in r if v is not None]
    ax = Axis(flat, zero=zero, vmin=o.vmin, vmax=o.vmax, target=5 if lg else 4)
    # end labels
    last = []
    for j in range(k):
        idx = [i for i in range(n) if vals[i][j] is not None]
        last.append(idx[-1] if idx else None)
    names_w = max(measure(s, FS, 600) for s in series)
    val_w = max(measure(f.val(vals[last[j]][j]), FS) for j in range(k) if last[j] is not None)
    direct = k <= 6 and o.legend not in ("top", "bottom")
    if not lg and names_w > 96:
        direct = False
    if k == 1:
        direct = False  # title names the single series; show the end value only
    right = 14 + val_w + ((names_w + 6) if direct else 0)
    if not lg:
        right = min(right, W * 0.42)
    left = tick_width(ax, f) + 12
    top = 12 + (22 if o.y else 0)
    ph = 280.0 if lg else 210.0
    yb = top + ph
    x0, x1 = left, W - right
    h = yb + 30 + (20 if o.x else 0)
    out = [_svg(W, h, summary)]
    if o.y:
        out.append(T(0, 10, o.y, "hc-axis-title"))
    grid, _ = left_axis(ax, f, x0, x1, yb, top)
    out.append(grid)
    # x scale
    if xnums:
        xa = Axis(xnums, target=6 if lg else 3, tight=True)
        xa.lo, xa.hi = min(xnums), max(xnums)
        if xa.hi == xa.lo:
            xa.hi = xa.lo + 1
        xpos = [xa.pos(v, x0, x1) for v in xnums]
        xf = Fmt("", "", _step_decimals(xa.step))
        integer_years = all(abs(v - round(v)) < 1e-9 and 1000 <= v <= 3000 for v in xnums)
        tks = xa.ticks if xa.ticks else [xa.lo, xa.hi]
        for tv in tks:
            s = str(int(tv)) if integer_years else xf.tick(tv, xa.step, max(abs(xa.lo), abs(xa.hi)))
            out.append(T(xa.pos(tv, x0, x1), yb + 14, s, "hc-tick", "middle"))
    else:
        xpos = [x0 + (x1 - x0) * (i / (n - 1) if n > 1 else 0.5) for i in range(n)]
        widest = max(measure(s, FS) for s in xs_raw) + 14
        stride = 1
        while n > 1 and (x1 - x0) / (n - 1) * stride < widest:
            stride += 1
        shown = list(range(0, n, stride))
        if shown[-1] != n - 1:
            if n > 1 and (xpos[n - 1] - xpos[shown[-1]]) < widest:
                shown.pop()
            shown.append(n - 1)
        for i in shown:
            anchor = "middle"
            if i == 0 and measure(xs_raw[i], FS) / 2 > x0:
                anchor = "start"
            out.append(T(xpos[i], yb + 14, xs_raw[i], "hc-tick", anchor))
    out.append(line(x0, ax.pos(ax.base(), yb, top), x1, ax.pos(ax.base(), yb, top), "hc-axis"))
    if o.x:
        out.append(T((x0 + x1) / 2, h - 9, o.x, "hc-axis-title", "middle"))
    order = list(range(k))
    if o.highlight:  # draw highlighted series last, on top
        order.sort(key=lambda j: series[j] in o.highlight)
    for j in order:
        cls = o.cls_for(series[j], sclass(j))
        segs: List[List[Tuple[float, float]]] = [[]]
        for i in range(n):
            v = vals[i][j]
            if v is None:
                if segs[-1]:
                    segs.append([])
                continue
            segs[-1].append((xpos[i], ax.pos(v, yb, top)))
        for seg in segs:
            if not seg:
                continue
            d = "M" + "L".join(f"{fmt(x)},{fmt(y)}" for x, y in seg)
            if area:
                base = ax.pos(ax.base(), yb, top)
                ad = d + f"L{fmt(seg[-1][0])},{fmt(base)}L{fmt(seg[0][0])},{fmt(base)}Z"
                out.append(f'<path d="{ad}" class="hc-area {cls}"/>')
            out.append(f'<path d="{d}" class="hc-line {cls}">{tip(series[j])}</path>')
            if o.flag("markers") or len(seg) == 1:
                for x, y in seg:
                    out.append(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="3.5" class="hc-pt {cls}"/>')
    # end dots + labels
    ends = [(j, xpos[last[j]], ax.pos(vals[last[j]][j], yb, top)) for j in range(k) if last[j] is not None]
    ly = relax([e[2] for e in ends], LH + 1, top, yb)
    for (j, x, y), yl in zip(ends, ly):
        cls = o.cls_for(series[j], sclass(j))
        v = vals[last[j]][j]
        out.append(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="4.5" class="hc-pt {cls}">'
                   f'{tip(f"{series[j]}: {f.val(v)} ({xs_raw[last[j]]})")}</circle>')
        lx = x1 + 10
        if abs(yl - y) > 3 or x < x1 - 1:
            out.append(line(x + 6, y, lx - 3, yl, "hc-leader"))
        strong = "hc-val hc-val--strong"
        if direct:
            name_txt = esc(series[j])
            out.append(f'<text x="{fmt(lx)}" y="{fmt(yl)}" dominant-baseline="central" class="hc-dlabel">'
                       f'{name_txt} <tspan class="hc-val">{esc(f.val(v))}</tspan></text>')
        else:
            out.append(T(lx, yl, f.val(v), strong, "start"))
    out.append("</svg>")
    return "".join(out), direct


# ---------------------------------------------------------------------------
# scatter
# ---------------------------------------------------------------------------


def chart_scatter(body: str, o: Opts) -> Optional[tuple]:
    t = read_table(body, o.ctx, "scatter")
    if not t:
        return None
    header, rows = t
    low = [h.lower() for h in header]
    li = next((i for i, h in enumerate(low) if h in ("label", "name", "id")), 2 if len(header) > 2 else None)
    gi = next((i for i, h in enumerate(low) if h in ("group", "series", "class", "category")),
              3 if len(header) > 3 else None)
    num_cols = [i for i in range(len(header)) if i not in (li, gi)][:2]
    if len(num_cols) < 2:
        o.ctx.warn("<hc-chart scatter> needs x and y columns")
        return None
    xi, yi = num_cols
    pts = []
    for r in rows:
        x = cell(o.ctx, "scatter", r[xi], f"x \"{r[xi]}\"")
        y = cell(o.ctx, "scatter", r[yi], f"y \"{r[yi]}\"")
        if x is None or y is None:
            continue
        pts.append((x, y, r[li] if li is not None else "", r[gi] if gi is not None else ""))
    if not pts:
        o.ctx.warn("<hc-chart scatter> has no numeric points")
        return None
    groups: List[str] = []
    for p in pts:
        if p[3] not in groups:
            groups.append(p[3])
    fx = Fmt(o.a.get("xunit", ""), "", o.decimals if o.decimals is not None else _decimals([r[xi] for r in rows]))
    fy = Fmt(o.unit, o.prefix, o.decimals if o.decimals is not None else _decimals([r[yi] for r in rows]))
    xref, yref = o.number("xref"), o.number("yref")
    xt, yt = o.x or header[xi], o.y or header[yi]
    summary = f"Scatter plot of {yt} against {xt}, {len(pts)} points."
    if len(groups) > 1:
        summary += f" Groups: {', '.join(groups)}."
    args = (pts, groups, o, fx, fy, xref, yref, xt, yt, summary)
    lg, sm = _scatter(*args, lg=True), _scatter(*args, lg=False)
    leg = legend([(g, o.cls_for(g, sclass(i))) for i, g in enumerate(groups)], "dot") if len(groups) > 1 else ""
    return lg, sm, leg, summary, header, rows


def _scatter(pts, groups, o: Opts, fx: Fmt, fy: Fmt, xref, yref, xt, yt, summary, lg: bool) -> str:
    W = W_LG if lg else W_SM
    xs = [p[0] for p in pts] + ([xref] if xref is not None else [])
    ys = [p[1] for p in pts] + ([yref] if yref is not None else [])
    for arr in (xs, ys):  # keep points off the frame
        sp = (max(arr) - min(arr)) or 1.0
        arr.extend([min(arr) - sp * 0.04, max(arr) + sp * 0.04])
    xmin, xmax = o.number("xmin"), o.number("xmax")
    ax_x = Axis(xs, vmin=xmin, vmax=xmax, target=6 if lg else 4)
    ax_y = Axis(ys, vmin=o.vmin, vmax=o.vmax, target=5 if lg else 4)
    left = tick_width(ax_y, fy) + 12
    top = 34.0
    ph = 380.0 if lg else 300.0
    x0, x1 = left, W - 8
    yb = top + ph
    h = yb + 50
    out = [_svg(W, h, summary)]
    out.append(T(0, 12, yt, "hc-axis-title"))
    grid, _ = left_axis(ax_y, fy, x0, x1, yb, top)
    out.append(grid)
    out.append(bottom_axis(ax_x, fx, x0, x1, top, yb, grid=True, width=W))
    out.append(T((x0 + x1) / 2, h - 10, xt, "hc-axis-title", "middle"))
    out.append(line(x0, yb, x1, yb, "hc-axis"))
    boxes: List[Tuple[float, float, float, float]] = []
    if xref is not None:
        x = ax_x.pos(xref, x0, x1)
        out.append(line(x, top, x, yb, "hc-ref"))
        boxes.append((x - 2, top, x + 2, yb))
        s = o.a.get("xref-label") or f"{xt} = {fx.val(xref)}"
        w = measure(s, FS)
        anchor = "start" if x + 4 + w < x1 else "end"
        tx = x + 5 if anchor == "start" else x - 5
        out.append(T(tx, top - 10, s, "hc-ref-label", anchor))
    if yref is not None:
        y = ax_y.pos(yref, yb, top)
        out.append(line(x0, y, x1, y, "hc-ref"))
        boxes.append((x0, y - 2, x1, y + 2))
        s = o.a.get("yref-label") or f"{yt} = {fy.val(yref)}"
        w = measure(s, FS)
        out.append(T(x1, y - 10, s, "hc-ref-label", "end"))
        boxes.append((x1 - w, y - 18, x1, y - 2))
    r = 5.5
    placed = [(ax_x.pos(p[0], x0, x1), ax_y.pos(p[1], yb, top)) for p in pts]
    for (px, py) in placed:
        boxes.append((px - r, py - r, px + r, py + r))
    show = o.labels not in ("no", "false", "hide", "0")
    order = sorted(range(len(pts)), key=lambda i: pts[i][2] in o.highlight)
    labels_svg = []
    for i in order:
        x, y, lab, g = pts[i]
        px, py = placed[i]
        gidx = groups.index(g)
        cls = o.cls_for(lab, sclass(gidx)) if o.highlight else sclass(gidx)
        name = (lab + ": " if lab else "") + f"{xt} {fx.val(x)}, {yt} {fy.val(y)}" + (f" ({g})" if g else "")
        out.append(f'<circle cx="{fmt(px)}" cy="{fmt(py)}" r="{fmt(r)}" class="hc-mark hc-pt {cls}">{tip(name)}</circle>')
        if show and lab:
            w = measure(lab, FS)
            for dx, dy, anchor in ((r + 5, 0, "start"), (-r - 5, 0, "end"), (0, -r - 10, "middle"), (0, r + 10, "middle")):
                bx0 = px + dx if anchor == "start" else px + dx - w if anchor == "end" else px - w / 2
                box = (bx0, py + dy - 8, bx0 + w, py + dy + 8)
                if box[0] < 0 or box[2] > W or box[1] < top - 6 or box[3] > yb:
                    continue
                if any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in boxes):
                    continue
                boxes.append(box)
                strong = "hc-clabel hc-clabel--strong" if lab in o.highlight else "hc-clabel hc-clabel--soft"
                labels_svg.append(T(px + dx, py + dy, lab, strong, anchor))
                break
    out.extend(labels_svg)
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# dot / dumbbell
# ---------------------------------------------------------------------------


def chart_dot(body: str, o: Opts) -> Optional[tuple]:
    d = category_data(body, o)
    if not d:
        return None
    k = len(d.series)
    if k > 2:
        o.ctx.warn("<hc-chart dot> uses label,a[,b]; extra columns ignored")
        d.values = [r[:2] for r in d.values]
        d.series = d.series[:2]
        k = 2
    d = sort_data(d, o, key=lambda v: (v[-1] if v[-1] is not None else -math.inf))
    f = o.fmt([c for r in d.raw for c in r[1:3]])
    if k == 2:
        changes = [(r[1] - r[0], l) for r, l in zip(d.values, d.labels) if r[0] is not None and r[1] is not None]
        summary = f"Dot plot comparing {d.series[0]} and {d.series[1]} for {len(d.labels)} rows."
        if changes:
            big = max(changes, key=lambda c: abs(c[0]))
            summary += f" Largest change: {big[1]} ({f.val(big[0], signed=True)})."
    else:
        summary = f"Dot plot of {d.series[0]}{' (log scale)' if o.log else ''}. " + extremes(d.labels, [r[0] for r in d.values], f)
    lg, sm = _dot(d, o, f, True, summary), _dot(d, o, f, False, summary)
    leg = ""
    if k == 2:
        leg = legend([(d.series[0], "hc-mute"), (d.series[1], sclass(0))], "dot").replace(
            '<li class="hc-mute"><i class="hc-key-dot">', '<li class="hc-mute"><i class="hc-key-hollow">')
    return lg, sm, leg, summary, d.header, d.raw


def _dot(d: Data, o: Opts, f: Fmt, lg: bool, summary: str) -> str:
    W = W_LG if lg else W_SM
    k = len(d.series)
    vals = d.flat()
    ax = Axis(vals, zero=o.flag("zero"), vmin=o.vmin, vmax=o.vmax, log=o.log, target=5 if lg else 3)
    block = 18.0
    valw = max(measure(f.val(v), FS) for v in vals) + 12
    lw, rows, bottom = row_layout(d.labels, lg, W, block, 4, gap=10 if lg else 8)
    x0 = (lw if lg else 0) + (valw if k == 2 else 8)
    x1 = W - valw
    h = bottom + 34 + (18 if o.x else 0)
    out = [_svg(W, h, summary)]
    out.append(bottom_axis(ax, f, x0, x1, 0, bottom + 6, width=W))
    if o.x:
        out.append(T((x0 + x1) / 2, bottom + 40, o.x, "hc-axis-title", "middle"))
    for i, r in enumerate(rows):
        yc = r.mark_y + block / 2
        out.append(TL(lw - 10, r.label_yc, r.lines, "hc-clabel", "end") if lg else TL(0, r.label_yc, r.lines))
        out.append(line(x0, yc, x1, yc, "hc-rowline"))
        a = d.values[i][0]
        b = d.values[i][1] if k == 2 else None
        hl = o.cls_for(d.labels[i], sclass(0))
        if k == 2 and a is not None and b is not None:
            xa, xb = ax.pos(a, x0, x1), ax.pos(b, x0, x1)
            out.append(line(xa, yc, xb, yc, "hc-dumb"))
            out.append(f'<circle cx="{fmt(xa)}" cy="{fmt(yc)}" r="5" class="hc-mark hc-dot-a">'
                       f'{tip(f"{d.labels[i]} · {d.series[0]}: {f.val(a)}")}</circle>')
            out.append(f'<circle cx="{fmt(xb)}" cy="{fmt(yc)}" r="6" class="hc-mark hc-pt {hl}">'
                       f'{tip(f"{d.labels[i]} · {d.series[1]}: {f.val(b)} ({f.val(b - a, signed=True)})")}</circle>')
            right_is_b = xb >= xa
            sb, sa = f.val(b), f.val(a)
            if right_is_b:
                out.append(T(xb + 10, yc, sb, "hc-val hc-val--strong", "start"))
                out.append(T(xa - 9, yc, sa, "hc-val", "end"))
            else:
                out.append(T(xb - 10, yc, sb, "hc-val hc-val--strong", "end"))
                out.append(T(xa + 9, yc, sa, "hc-val", "start"))
        else:
            v = a if a is not None else b
            if v is None:
                continue
            x = ax.pos(v, x0, x1)
            out.append(f'<circle cx="{fmt(x)}" cy="{fmt(yc)}" r="6" class="hc-mark hc-pt {hl}">'
                       f'{tip(f"{d.labels[i]}: {f.val(v)}")}</circle>')
            out.append(T(x + 11, yc, f.val(v), "hc-val hc-val--strong", "start"))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# slope
# ---------------------------------------------------------------------------


def chart_slope(body: str, o: Opts) -> Optional[tuple]:
    d = category_data(body, o, 3)
    if not d:
        return None
    rows = [(l, r[0], r[1]) for l, r in zip(d.labels, d.values) if r[0] is not None and r[1] is not None]
    if not rows:
        o.ctx.warn("<hc-chart slope> needs rows with both values")
        return None
    f = o.fmt([c for r in d.raw for c in r[1:3]])
    up = sum(1 for _, a, b in rows if b > a)
    summary = (f"Slope chart from {d.series[0]} to {d.series[1]} for {len(rows)} items; "
               f"{up} rise, {len(rows) - up} fall or hold.")
    lg, sm = _slope(rows, d.series, o, f, True, summary), _slope(rows, d.series, o, f, False, summary)
    return lg, sm, "", summary, d.header, d.raw


def _slope(rows, series, o: Opts, f: Fmt, lg: bool, summary: str) -> str:
    W = W_LG if lg else W_SM
    allv = [v for _, a, b in rows for v in (a, b)]
    ax = Axis(allv, zero=o.flag("zero"), vmin=o.vmin, vmax=o.vmax, target=5, tight=o.vmin is None and o.vmax is None)
    color_change = o.a.get("color", "").lower() in ("change", "direction")
    val_w = max(measure(f.val(v), FS) for v in allv)
    if lg:
        name_w = min(max(measure(l, FS) for l, _, _ in rows), 200)
        xl = 16 + name_w + 10 + val_w + 14
        xr = W - xl
    else:
        xl = val_w + 18
        xr = W - min(max(measure(l, FS) for l, _, _ in rows) + val_w + 26, W * 0.52)
    top, ph = 44.0, (300.0 if lg else 260.0)
    yb = top + ph
    h = yb + 14
    out = [_svg(W, h, summary)]
    out.append(T(xl, 14, series[0], "hc-axis-title", "middle"))
    out.append(T(xr, 14, series[1], "hc-axis-title", "middle"))
    out.append(line(xl, top - 14, xl, yb, "hc-axis"))
    out.append(line(xr, top - 14, xr, yb, "hc-axis"))
    ya = [ax.pos(a, yb, top) for _, a, _ in rows]
    yb_ = [ax.pos(b, yb, top) for _, _, b in rows]
    la = relax(ya, LH + 1, top - 4, yb + 4)
    lb = relax(yb_, LH + 1, top - 4, yb + 4)
    order = sorted(range(len(rows)), key=lambda i: rows[i][0] in o.highlight)
    right_w = W - xr - 14 - val_w - 6
    for i in order:
        lab, a, b = rows[i]
        if color_change:
            cls = "hc-up" if b > a else "hc-down" if b < a else "hc-mute"
            if o.highlight and lab not in o.highlight:
                cls = "hc-mute"
        else:
            cls = o.cls_for(lab, sclass(0))
        out.append(f'<path d="M{fmt(xl)},{fmt(ya[i])}L{fmt(xr)},{fmt(yb_[i])}" class="hc-mark hc-line {cls}">'
                   f'{tip(f"{lab}: {f.val(a)} → {f.val(b)} ({f.val(b - a, signed=True)})")}</path>')
        out.append(f'<circle cx="{fmt(xl)}" cy="{fmt(ya[i])}" r="4" class="hc-pt {cls}"/>')
        out.append(f'<circle cx="{fmt(xr)}" cy="{fmt(yb_[i])}" r="4" class="hc-pt {cls}"/>')
        strong = " hc-val--strong" if lab in o.highlight else ""
        if lg:
            name = wrap(lab, xl - val_w - 34, 1)[0]
            out.append(f'<text x="{fmt(xl - 10)}" y="{fmt(la[i])}" text-anchor="end" dominant-baseline="central" '
                       f'class="hc-clabel{strong}">{esc(name)}  <tspan class="hc-val{strong}">{esc(f.val(a))}</tspan></text>')
        else:
            out.append(T(xl - 10, la[i], f.val(a), "hc-val" + strong, "end"))
        name = wrap(lab, right_w, 1)[0]
        out.append(f'<text x="{fmt(xr + 10)}" y="{fmt(lb[i])}" dominant-baseline="central" class="hc-clabel{strong}">'
                   f'<tspan class="hc-val{strong}">{esc(f.val(b))}</tspan>  {esc(name)}</text>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# target (bullet)
# ---------------------------------------------------------------------------

_GE = (">=", "≥", "ge", "min", "higher", "up", ">", "at least")
_LE = ("<=", "≤", "le", "max", "lower", "down", "<", "at most")


def _direction(s: str) -> Optional[str]:
    s = (s or "").strip().lower()
    if not s:
        return None
    if s in _GE:
        return "ge"
    if s in _LE:
        return "le"
    return None


def chart_target(body: str, o: Opts) -> Optional[tuple]:
    t = read_table(body, o.ctx, "target", 3)
    if not t:
        return None
    header, rows = t
    low = [h.strip().lower() for h in header]

    def col(names: Tuple[str, ...], default: Optional[int]) -> Optional[int]:
        for i, h in enumerate(low):
            if h in names:
                return i
        return default if default is not None and default < len(header) else None

    vi = col(("value", "measured", "actual", "score"), 1)
    ti = col(("target", "goal", "threshold"), 2)
    mi = col(("min", "from"), None)
    xi = col(("max", "to"), None)
    di = col(("direction", "dir", "pass"), None)
    if di is None and len(header) == 4 and mi is None and xi is None:
        di = 3
    default_dir = _direction(o.a.get("direction", "")) or "ge"
    items = []
    for r in rows:
        v = cell(o.ctx, "target", r[vi], f"row \"{r[0]}\" value")
        tg = cell(o.ctx, "target", r[ti], f"row \"{r[0]}\" target")
        if v is None or tg is None:
            continue
        mn = cell(o.ctx, "target", r[mi], f"row \"{r[0]}\" min") if mi is not None else None
        mx = cell(o.ctx, "target", r[xi], f"row \"{r[0]}\" max") if xi is not None else None
        dr = default_dir
        if di is not None and r[di].strip():
            dd = _direction(r[di])
            if dd is None:
                o.ctx.warn(f"<hc-chart target> row \"{r[0]}\": direction \"{r[di]}\" not understood (use ≥ or ≤)")
            else:
                dr = dd
        ok = v >= tg if dr == "ge" else v <= tg
        items.append(dict(label=r[0], v=v, t=tg, mn=mn, mx=mx, dir=dr, ok=ok,
                          dec=max(_decimals([r[vi], r[ti]]), 0)))
    if not items:
        o.ctx.warn("<hc-chart target> has no rows with numeric value and target")
        return None
    f = o.fmt([r[vi] for r in rows] + [r[ti] for r in rows])
    met = sum(1 for it in items if it["ok"])
    summary = f"Bullet chart: {met} of {len(items)} measures meet their target. " + "; ".join(
        f"{it['label']} {f.val(it['v'])} vs target {'≥' if it['dir'] == 'ge' else '≤'} {f.val(it['t'])}"
        f" ({'meets' if it['ok'] else 'misses'})" for it in items) + "."
    lg, sm = _target(items, o, f, True, summary), _target(items, o, f, False, summary)
    out_rows = [r + [] for r in rows]
    hdr = header + ["status"]
    status = {it["label"]: ("meets" if it["ok"] else "misses") for it in items}
    out_rows = [r + [status.get(r[0], "")] for r in rows]
    return lg, sm, "", summary, hdr, out_rows


def _target(items, o: Opts, f: Fmt, lg: bool, summary: str) -> str:
    W = W_LG if lg else W_SM
    shared = all(it["mn"] is None and it["mx"] is None for it in items)
    shared_ax = None
    if shared:
        hi = max(max(it["v"], it["t"]) for it in items) * 1.08
        shared_ax = Axis([0.0, hi], zero=True, vmin=o.vmin, vmax=o.vmax, target=5 if lg else 4)
    subs = [f"target {'≥' if it['dir'] == 'ge' else '≤'} {f.val(it['t'])}" for it in items]
    block = 30.0
    status_w = max(measure(f"{f.val(it['v'])}  ✓ meets", FS, 600) for it in items) + 14
    lw, rows, bottom = row_layout([it["label"] for it in items], lg, W, block, 6, gap=18 if lg else 14,
                                  subs=subs, cap=0.34)
    x0 = (lw if lg else 0) + 6
    x1 = W - status_w
    h = bottom + (34 if shared else 26)
    out = [_svg(W, h, summary)]
    if shared and shared_ax is not None:
        out.append(bottom_axis(shared_ax, f, x0, x1, bottom + 2, bottom + 6, grid=False, width=W))
    for it, r in zip(items, rows):
        ax = shared_ax or Axis([it["mn"] if it["mn"] is not None else 0.0, it["v"], it["t"]] +
                               ([it["mx"]] if it["mx"] is not None else [max(it["v"], it["t"]) * 1.08]),
                               vmin=it["mn"], vmax=it["mx"], zero=it["mn"] is None, target=4)
        yc = r.mark_y + block / 2
        if lg:
            top_lines = r.lines + r.sub
            tl_top = r.label_yc - LH * (len(top_lines) - 1) / 2
            out.append(TL(lw - 10, tl_top + LH * (len(r.lines) - 1) / 2, r.lines, "hc-clabel hc-clabel--strong", "end"))
            if r.sub:
                out.append(T(lw - 10, tl_top + LH * len(r.lines), r.sub[0], "hc-sub", "end"))
        else:
            out.append(TL(0, r.label_yc, r.lines, "hc-clabel"))
        tx0, tx1 = ax.pos(ax.lo, x0, x1), ax.pos(ax.hi, x0, x1)
        tt = ax.pos(it["t"], x0, x1)
        th = 18.0
        out.append(f'<rect x="{fmt(tx0)}" y="{fmt(yc - th / 2)}" width="{fmt(tx1 - tx0)}" height="{fmt(th)}" rx="3" class="hc-track"/>')
        zx0, zx1 = (tt, tx1) if it["dir"] == "ge" else (tx0, tt)
        if zx1 - zx0 > 0.5:
            out.append(f'<rect x="{fmt(zx0)}" y="{fmt(yc - th / 2)}" width="{fmt(zx1 - zx0)}" height="{fmt(th)}" class="hc-zone"/>')
        vb = ax.pos(ax.base(), x0, x1)
        ve = ax.pos(it["v"], x0, x1)
        cls = "hc-pass" if it["ok"] else "hc-fail"
        word = "meets" if it["ok"] else ("below" if it["dir"] == "ge" else "above")
        out.append(mark(hbar_path(vb, ve, yc - 4.5, 9, 3), cls,
                        f"{it['label']}: {f.val(it['v'])}, target {'≥' if it['dir'] == 'ge' else '≤'} {f.val(it['t'])} ({word})"))
        out.append(line(tt, yc - 13, tt, yc + 13, "hc-target"))
        glyph = "✓" if it["ok"] else "✗"
        gcls = "hc-good-t" if it["ok"] else "hc-bad-t"
        out.append(f'<text x="{fmt(x1 + 12)}" y="{fmt(yc)}" dominant-baseline="central" class="hc-val hc-val--strong">'
                   f'{esc(f.val(it["v"]))}  <tspan class="{gcls}">{glyph} {word}</tspan></text>')
        if not shared:
            out.append(T(tx0, yc + th / 2 + 9, ax.label(f, ax.lo, False), "hc-tick", "start"))
            out.append(T(tx1, yc + th / 2 + 9, ax.label(f, ax.hi, True), "hc-tick", "end"))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# waterfall
# ---------------------------------------------------------------------------


def chart_waterfall(body: str, o: Opts) -> Optional[tuple]:
    t = read_table(body, o.ctx, "waterfall")
    if not t:
        return None
    header, rows = t
    steps = []
    acc = 0.0
    for i, r in enumerate(rows):
        lab, raw = r[0], r[1].strip()
        if raw.lower() in ("=", "total", "subtotal", "sum") or (lab.startswith("=") and not raw):
            steps.append(dict(label=lab.lstrip("= ").strip() or "Total", a=0.0, b=acc, kind="total", v=acc))
            continue
        v = cell(o.ctx, "waterfall", raw, f"row \"{lab}\"")
        if v is None:
            continue
        if not steps:
            steps.append(dict(label=lab, a=0.0, b=v, kind="total", v=v))
            acc = v
            continue
        steps.append(dict(label=lab, a=acc, b=acc + v, kind="up" if v >= 0 else "down", v=v))
        acc += v
    if not steps:
        o.ctx.warn("<hc-chart waterfall> has no numeric rows")
        return None
    f = o.fmt([r[1] for r in rows])
    summary = (f"Waterfall from {steps[0]['label']} ({f.val(steps[0]['v'])}) through {len(steps) - 1} steps "
               f"to {f.val(acc)}.")
    lg = _waterfall_v(steps, o, f, summary)
    sm = _waterfall_h(steps, o, f, summary)
    if lg is None:
        lg = _waterfall_h(steps, o, f, summary, lg=True)
    leg = legend([("Increase", "hc-up"), ("Decrease", "hc-down"), ("Total", "hc-total")])
    return lg, sm, leg, summary, header, rows


def _wf_text(s: Dict, f: Fmt) -> str:
    return f.val(s["v"]) if s["kind"] == "total" else f.val(s["v"], signed=True)


def _waterfall_v(steps, o: Opts, f: Fmt, summary: str) -> Optional[str]:
    W = W_LG
    n = len(steps)
    vals = [v for s in steps for v in (s["a"], s["b"])]
    ax = Axis(vals, zero=True, vmin=o.vmin, vmax=o.vmax, target=5)
    left = 4.0
    band = (W - left - 4) / n
    bw = min(52.0, band * 0.66)
    labels = [wrap(s["label"], band - 6, 2) for s in steps]
    if any(truncated(ls) for ls in labels) or any(measure(_wf_text(s, f), FS) > band - 4 for s in steps):
        return None
    top = 26.0
    ph = 240.0
    yb_axis = top + ph
    nl = max(len(ls) for ls in labels)
    h = yb_axis + 10 + nl * LH + 6
    out = [_svg(W, h, summary)]
    base_y = ax.pos(ax.base(), yb_axis, top)
    prev_end = None
    for i, s in enumerate(steps):
        cx = left + band * (i + 0.5)
        x = cx - bw / 2
        ya, yb = ax.pos(s["a"], yb_axis, top), ax.pos(s["b"], yb_axis, top)
        cls = {"total": "hc-total", "up": "hc-up", "down": "hc-down"}[s["kind"]]
        if prev_end is not None:
            out.append(line(prev_end[0], prev_end[1], x, prev_end[1], "hc-connector"))
        y_lo, y_hi = max(ya, yb), min(ya, yb)
        hh = max(y_lo - y_hi, 1.0)
        out.append(f'<rect x="{fmt(x)}" y="{fmt(y_hi)}" width="{fmt(bw)}" height="{fmt(hh)}" rx="3" '
                   f'class="hc-mark hc-fill {cls}">{tip(s["label"] + ": " + _wf_text(s, f))}</rect>')
        out.append(T(cx, y_hi - 10, _wf_text(s, f), "hc-val" + (" hc-val--strong" if s["kind"] == "total" else ""), "middle"))
        out.append(TL(cx, yb_axis + 10 + LH * len(labels[i]) / 2, labels[i], "hc-clabel", "middle"))
        prev_end = (x + bw, yb)
    out.append(line(left, base_y, W, base_y, "hc-axis"))
    out.append("</svg>")
    return "".join(out)


def _waterfall_h(steps, o: Opts, f: Fmt, summary: str, lg: bool = False) -> str:
    W = W_LG if lg else W_SM
    vals = [v for s in steps for v in (s["a"], s["b"])]
    ax = Axis(vals, zero=True, vmin=o.vmin, vmax=o.vmax, target=4)
    bt = 18.0
    valw = max(measure(_wf_text(s, f), FS) for s in steps) + 10
    lw, rows, bottom = row_layout([s["label"] for s in steps], lg, W, bt, 6, gap=10)
    x0 = lw if lg else 0
    x1 = W - valw
    h = bottom + 8
    out = [_svg(W, h, summary)]
    prev = None
    for s, r in zip(steps, rows):
        out.append(TL(lw - 10, r.label_yc, r.lines, "hc-clabel", "end") if lg else TL(0, r.label_yc, r.lines))
        xa, xb = ax.pos(s["a"], x0, x1), ax.pos(s["b"], x0, x1)
        cls = {"total": "hc-total", "up": "hc-up", "down": "hc-down"}[s["kind"]]
        if prev is not None:
            out.append(line(prev[0], prev[1], prev[0], r.mark_y, "hc-connector"))
        lo, hi = min(xa, xb), max(xa, xb)
        out.append(f'<rect x="{fmt(lo)}" y="{fmt(r.mark_y)}" width="{fmt(max(hi - lo, 1))}" height="{fmt(bt)}" rx="3" '
                   f'class="hc-mark hc-fill {cls}">{tip(s["label"] + ": " + _wf_text(s, f))}</rect>')
        out.append(T(hi + 6, r.mark_y + bt / 2, _wf_text(s, f), "hc-val" + (" hc-val--strong" if s["kind"] == "total" else "")))
        prev = (xb, r.mark_y + bt)
    zx = ax.pos(ax.base(), x0, x1)
    out.append(line(zx, 0, zx, bottom + 4, "hc-axis"))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# histogram
# ---------------------------------------------------------------------------


def chart_histogram(body: str, o: Opts) -> Optional[tuple]:
    lines = [ln.strip() for ln in dedent_body(body).splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        o.ctx.warn("<hc-chart histogram> is empty")
        return None
    name = o.x or "value"
    tokens: List[str] = []
    if num(lines[0].replace("|", ",").split(",")[0]) is None:
        name = o.x or lines[0].strip("| ")
        lines = lines[1:]
    for ln in lines:
        tokens.extend(t for t in ln.replace("|", ",").replace(" ", ",").split(",") if t.strip())
    vals = []
    for tkn in tokens:
        v = cell(o.ctx, "histogram", tkn, "value")
        if v is not None:
            vals.append(v)
    if len(vals) < 2:
        o.ctx.warn("<hc-chart histogram> needs at least 2 numeric values")
        return None
    nb = o.number("bins")
    target = int(nb) if nb else max(5, min(20, int(math.ceil(math.log2(len(vals)) + 1))))
    lo, hi = min(vals), max(vals)
    if o.vmin is not None:
        lo = o.vmin
    if o.vmax is not None:
        hi = o.vmax
    edges, step = nice_ticks(lo, hi, target + target // 2)
    if len(edges) < 2:
        edges = [lo, lo + step]
    counts = [0] * (len(edges) - 1)
    for v in vals:
        if v < edges[0] or v > edges[-1]:
            continue
        i = min(int((v - edges[0]) / step), len(counts) - 1)
        counts[i] += 1
    fx = Fmt(o.unit, o.prefix, _step_decimals(step))
    peak = max(range(len(counts)), key=lambda i: counts[i])
    summary = (f"Histogram of {name}: {len(vals)} values in {len(counts)} bins of width {fx.val(step)}; "
               f"most common range {fx.val(edges[peak])} to {fx.val(edges[peak + 1])} ({counts[peak]}).")
    lg, sm = _hist(edges, counts, step, o, fx, name, True, summary), _hist(edges, counts, step, o, fx, name, False, summary)
    rows = [[f"{fx.val(edges[i])} – {fx.val(edges[i + 1])}", str(c)] for i, c in enumerate(counts)]
    return lg, sm, "", summary, ["bin", "count"], rows


def _hist(edges, counts, step, o: Opts, fx: Fmt, name: str, lg: bool, summary: str) -> str:
    W = W_LG if lg else W_SM
    ay = Axis([0.0] + counts, zero=True, target=5 if lg else 4)
    cf = Fmt("", "", 0)
    left = tick_width(ay, cf) + 12
    top = 30.0
    ph = 240.0 if lg else 190.0
    yb = top + ph
    x0, x1 = left, W - 8
    h = yb + 50
    out = [_svg(W, h, summary)]
    out.append(T(0, 10, o.y or "Count", "hc-axis-title"))
    grid, _ = left_axis(ay, cf, x0, x1, yb, top)
    out.append(grid)
    xa = Axis(edges, vmin=edges[0], vmax=edges[-1], target=len(edges))
    xa.ticks, xa.step = list(edges), step
    for i, c in enumerate(counts):
        xa_, xb_ = xa.pos(edges[i], x0, x1), xa.pos(edges[i + 1], x0, x1)
        ye = ay.pos(c, yb, top)
        cls = sclass(0)
        out.append(mark(vbar_path(yb, ye, xa_ + 1, max(xb_ - xa_ - 2, 1), 2), f"hc-fill {cls}",
                        f"{fx.val(edges[i])} – {fx.val(edges[i + 1])}: {c}"))
    out.append(bottom_axis(xa, fx, x0, x1, yb, yb, grid=False, width=W))
    out.append(line(x0, yb, x1, yb, "hc-axis"))
    out.append(T((x0 + x1) / 2, h - 10, name, "hc-axis-title", "middle"))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# heatmap
# ---------------------------------------------------------------------------


def chart_heatmap(body: str, o: Opts) -> Optional[tuple]:
    d = category_data(body, o, 2)
    if not d:
        return None
    flat = d.flat()
    f = o.fmt([c for r in d.raw for c in r[1:]])
    div = o.a.get("scale", "").lower() in ("diverging", "div")
    center = o.number("center") or 0.0
    lo = o.vmin if o.vmin is not None else min(flat)
    hi = o.vmax if o.vmax is not None else max(flat)
    if hi == lo:
        hi = lo + 1
    span = max(abs(lo - center), abs(hi - center)) or 1.0

    def klass(v: Optional[float]) -> Tuple[str, bool]:
        if v is None:
            return "hc-hmiss", False
        if div:
            tval = (v - center) / span
            step = int(round(max(-1.0, min(1.0, tval)) * 3))
            if step == 0:
                return "hc-hd-0", False
            return (f"hc-hd-{'p' if step > 0 else 'n'}{abs(step)}", abs(step) >= 3)
        tval = (v - lo) / (hi - lo)
        step = 1 + int(min(5, max(0, math.floor(tval * 6 - 1e-9))))
        return f"hc-h{step}", step >= 5

    pairs = [(v, f"{d.labels[i]} × {d.series[j]}") for i, r in enumerate(d.values) for j, v in enumerate(r) if v is not None]
    summary = (f"Heatmap of {len(d.labels)} rows × {len(d.series)} columns. Highest {max(pairs)[1]} ({f.val(max(pairs)[0])}); "
               f"lowest {min(pairs)[1]} ({f.val(min(pairs)[0])}).")
    lg = _heat(d, o, f, klass, True, summary)
    sm_d = d
    if not _heat_fits(d, False):
        td = Data([d.header[0]] + d.series, d.series, d.labels,
                  [[d.values[i][j] for i in range(len(d.labels))] for j in range(len(d.series))], d.raw)
        if _heat_fits(td, False):
            sm_d = td
    sm = _heat(sm_d, o, f, klass, False, summary)
    if div:
        steps = ["hc-hd-n3", "hc-hd-n2", "hc-hd-n1", "hc-hd-0", "hc-hd-p1", "hc-hd-p2", "hc-hd-p3"]
        lo_s, hi_s = f.val(center - span), f.val(center + span)
    else:
        steps = [f"hc-h{i}" for i in range(1, 7)]
        lo_s, hi_s = f.val(lo), f.val(hi)
    ramp = ('<div class="hc-ramp" aria-hidden="true"><span class="hc-ramp-l">' + esc(lo_s) + "</span>" +
            "".join(f'<i class="{s}"></i>' for s in steps) + '<span class="hc-ramp-l">' + esc(hi_s) + "</span></div>")
    return lg, sm, ramp, summary, d.header, d.raw


def _heat_geom(d: Data, lg: bool) -> Tuple[float, float, float]:
    W = W_LG if lg else W_SM
    lw = min(max(measure(l, FS) for l in d.labels) + 14, W * 0.3)
    cw = min(96.0, (W - lw) / len(d.series))
    return W, lw, cw


def _heat_fits(d: Data, lg: bool) -> bool:
    _, _, cw = _heat_geom(d, lg)
    return cw >= (46.0 if lg else 40.0) and not any(truncated(wrap(s, cw - 6, 3)) for s in d.series)


def _heat(d: Data, o: Opts, f: Fmt, klass, lg: bool, summary: str) -> str:
    ncol = len(d.series)
    W, lw, cw = _heat_geom(d, lg)
    minc = 46.0 if lg else 40.0
    extra = ""
    if cw < minc:
        cw = minc
        W = lw + cw * ncol
        extra = "hc-noshrink"
    col_lines = [wrap(s, cw - 6, 3) for s in d.series]
    nl = max(len(c) for c in col_lines)
    top = nl * LH + 10
    ch = 32.0 if lg else 30.0
    show = o.labels not in ("no", "false", "hide", "0")
    h = top + ch * len(d.labels) + 2
    out = [_svg(W, h, summary, extra)]
    for j, cl in enumerate(col_lines):
        out.append(TL(lw + cw * (j + 0.5), top - 6 - LH * (len(cl) - 1) / 2 - LH / 2 + 4, cl, "hc-tick", "middle"))
    for i, lab in enumerate(d.labels):
        y = top + i * ch
        out.append(T(lw - 10, y + ch / 2, wrap(lab, lw - 14, 1)[0], "hc-clabel", "end"))
        for j, v in enumerate(d.values[i]):
            cls, dark = klass(v)
            x = lw + j * cw
            title = f"{lab} × {d.series[j]}: {f.val(v) if v is not None else 'no data'}"
            out.append(f'<rect x="{fmt(x + 1)}" y="{fmt(y + 1)}" width="{fmt(cw - 2)}" height="{fmt(ch - 2)}" rx="3" '
                       f'class="hc-mark hc-cell {cls}">{tip(title)}</rect>')
            if show and v is not None and measure(f.val(v), FS) + 6 <= cw:
                out.append(T(x + cw / 2, y + ch / 2, f.val(v), "hc-cellv" + (" hc-cellv--on" if dark else ""), "middle"))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# progress / meter (HTML, scales with text)
# ---------------------------------------------------------------------------


def chart_meter(body: str, o: Opts) -> Optional[tuple]:
    items = []
    header = ["label", "value", "max"]
    raw_rows: List[List[str]] = []
    if body.strip():
        t = read_table(body, o.ctx, "progress", 2)
        if not t:
            return None
        header, rows = t
        low = [h.lower() for h in header]
        ti = low.index("target") if "target" in low else None
        xi = low.index("max") if "max" in low else (2 if len(header) > 2 and ti != 2 else None)
        for r in rows:
            v = cell(o.ctx, "progress", r[1], f"row \"{r[0]}\"")
            if v is None:
                continue
            mx = cell(o.ctx, "progress", r[xi], f"row \"{r[0]}\" max") if xi is not None else None
            tg = cell(o.ctx, "progress", r[ti], f"row \"{r[0]}\" target") if ti is not None else None
            items.append((r[0], v, mx, tg, r[1]))
            raw_rows.append(r)
    else:
        v = o.number("value")
        if v is None:
            o.ctx.warn("<hc-chart progress> needs value=\"..\" or a body table")
            return None
        items.append((o.a.get("label", o.title or "Progress"), v, o.vmax, o.number("target"), o.a.get("value", "")))
        raw_rows.append([items[0][0], o.a.get("value", ""), o.a.get("max", "")])
    f = o.fmt([it[4] for it in items])
    direction = _direction(o.a.get("direction", "")) or "ge"
    out = ['<div class="hc-meters">']
    parts = []
    for lab, v, mx, tg, _ in items:
        mn = o.vmin or 0.0
        mx = mx if mx is not None else (o.vmax if o.vmax is not None else (100.0 if o.unit == "%" or v <= 100 else v))
        frac = max(0.0, min(1.0, (v - mn) / ((mx - mn) or 1)))
        shown = f.val(v) if o.unit == "%" else f"{f.val(v)} / {f.val(mx)}"
        state = ""
        if tg is not None:
            ok = v >= tg if direction == "ge" else v <= tg
            state = " hc-meter--good" if ok else " hc-meter--bad"
        tmark = ""
        if tg is not None:
            tf = max(0.0, min(1.0, (tg - mn) / ((mx - mn) or 1)))
            tmark = f'<span class="hc-meter-target" style="left:{tf * 100:.1f}%" title="target {esc(f.val(tg))}"></span>'
        parts.append(f"{lab} {shown}")
        out.append(
            f'<div class="hc-meter{state}"><div class="hc-meter-head"><span class="hc-meter-label">{esc(lab)}</span>'
            f'<span class="hc-meter-val">{esc(shown)}</span></div>'
            f'<div class="hc-meter-track" role="meter" aria-label="{esc(lab)}" aria-valuemin="{fmt(mn)}" '
            f'aria-valuemax="{fmt(mx)}" aria-valuenow="{fmt(v)}"><span class="hc-meter-fill" '
            f'style="width:{frac * 100:.1f}%"></span>{tmark}</div></div>')
    out.append("</div>")
    summary = "Progress: " + "; ".join(parts) + "."
    return "".join(out), None, "", summary, header, raw_rows


# ---------------------------------------------------------------------------
# donut (<= 4 slices; bars are usually better)
# ---------------------------------------------------------------------------


def chart_donut(body: str, o: Opts) -> Optional[tuple]:
    d = category_data(body, o)
    if not d:
        return None
    vals = [r[0] for r in d.values]
    if len(vals) > 4 or any(v is None or v < 0 for v in vals):
        o.ctx.warn("<hc-chart donut> supports at most 4 non-negative slices; rendered as hbar instead")
        o.type = "hbar"
        return chart_bar(body, o, True)
    total = sum(vals) or 1.0
    f = o.fmt([r[1] for r in d.raw])
    summary = f"Donut chart, total {f.val(total)}: " + "; ".join(
        f"{l} {f.val(v)} ({v / total * 100:.0f}%)" for l, v in zip(d.labels, vals)) + "."
    S, R, r_in = 220.0, 104.0, 70.0
    c = S / 2
    out = [_svg(S, S, summary, "hc-donut-svg")]
    ang = -math.pi / 2
    gap = 0.025 if len(vals) > 1 else 0.0
    for i, (lab, v) in enumerate(zip(d.labels, vals)):
        sweep = v / total * 2 * math.pi
        a0, a1 = ang + gap / 2, ang + sweep - gap / 2
        ang += sweep
        if a1 <= a0:
            continue
        large = 1 if a1 - a0 > math.pi else 0
        if sweep >= 2 * math.pi - 1e-6:
            a1 = a0 + 2 * math.pi - 1e-4
            large = 1
        p = (f"M{fmt(c + R * math.cos(a0))},{fmt(c + R * math.sin(a0))}"
             f"A{fmt(R)},{fmt(R)} 0 {large} 1 {fmt(c + R * math.cos(a1))},{fmt(c + R * math.sin(a1))}"
             f"L{fmt(c + r_in * math.cos(a1))},{fmt(c + r_in * math.sin(a1))}"
             f"A{fmt(r_in)},{fmt(r_in)} 0 {large} 0 {fmt(c + r_in * math.cos(a0))},{fmt(c + r_in * math.sin(a0))}Z")
        cls = o.cls_for(lab, sclass(i))
        out.append(mark(p, f"hc-fill {cls}", f"{lab}: {f.val(v)} ({v / total * 100:.0f}%)"))
    out.append(T(c, c - 9, f.val(total), "hc-big", "middle"))
    out.append(T(c, c + 15, o.a.get("center-label", "total"), "hc-sub", "middle"))
    out.append("</svg>")
    lis = "".join(
        f'<li class="{o.cls_for(l, sclass(i))}"><span class="hc-donut-name"><i></i>{esc(l)}</span>'
        f'<span class="hc-donut-val">{esc(f.val(v))}</span><span class="hc-donut-pct">{v / total * 100:.0f}%</span></li>'
        for i, (l, v) in enumerate(zip(d.labels, vals)))
    html = f'<div class="hc-donut">{"".join(out)}<ul class="hc-donut-legend" aria-hidden="true">{lis}</ul></div>'
    return html, None, "", summary, d.header, d.raw


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

_ALIASES = {"column": "bar", "columns": "bar", "barh": "hbar", "bars": "hbar", "dumbbell": "dot",
            "cleveland": "dot", "bullet": "target", "meter": "progress", "pie": "donut",
            "stacked-100": "stacked100", "area": "line", "hist": "histogram", "matrix": "heatmap"}


def render(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    o = Opts(attrs, ctx)
    typ = _ALIASES.get(o.type, o.type)
    if o.type == "area":
        o.a["area"] = "yes"
    stack = o.a.get("stack", "").strip().lower()
    if typ in ("bar", "hbar") and stack in ("yes", "true", "1", "100", "percent"):
        if typ == "bar" and not o.orient:
            o.orient = "v"
        typ = "stacked100" if stack in ("100", "percent") else "stacked"
    o.type = typ
    builders = {
        "bar": lambda: chart_bar(body, o, False),
        "hbar": lambda: chart_bar(body, o, True),
        "stacked": lambda: chart_stacked(body, o, False),
        "stacked100": lambda: chart_stacked(body, o, True),
        "line": lambda: chart_line(body, o),
        "scatter": lambda: chart_scatter(body, o),
        "dot": lambda: chart_dot(body, o),
        "slope": lambda: chart_slope(body, o),
        "target": lambda: chart_target(body, o),
        "waterfall": lambda: chart_waterfall(body, o),
        "histogram": lambda: chart_histogram(body, o),
        "heatmap": lambda: chart_heatmap(body, o),
        "progress": lambda: chart_meter(body, o),
        "donut": lambda: chart_donut(body, o),
    }
    if typ not in builders:
        ctx.warn(f"<hc-chart> unknown type \"{o.type}\"; use one of {', '.join(sorted(builders))}")
        typ, o.type = "bar", "bar"
    try:
        res = builders[typ]()
    except Exception as exc:  # never break a build on one chart
        ctx.warn(f"<hc-chart {typ}> failed: {exc!r}")
        res = None
    if not res:
        return f'<div class="callout warn"><strong>Chart error:</strong> {esc(o.title or typ)} could not be drawn.</div>'
    lg, sm, leg, summary, header, rows = res
    pos = o.legend if o.legend in ("top", "bottom", "none") else "top"
    if pos == "none" and not leg.startswith('<div class="hc-ramp"'):
        leg = ""
    viz = ctx.responsive(lg, sm) if sm and sm != lg else ctx.responsive(lg)
    inner = (leg + viz) if pos != "bottom" else (viz + leg)
    table = data_table(header, rows, o.table, o.title or summary)
    body_html = f'<div class="hc-chart hc-chart--{esc(typ)}">{inner}{table}</div>'
    fattrs = dict(attrs)
    fattrs.setdefault("alt", summary)
    return ctx.figure(body_html, fattrs, kind="chart", default_alt=summary)


def render_spark(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-spark values="1,3,2,5" type="line|bar" label="..." /> inline 1em sparkline."""
    raw = attrs.get("values", body).replace("|", ",")
    vals = []
    for tkn in [t for t in raw.replace(" ", ",").split(",") if t.strip()]:
        v = num(tkn)
        if v is None:
            ctx.warn(f"<hc-spark> \"{tkn}\" is not a number; skipped")
        else:
            vals.append(v)
    if len(vals) < 2:
        ctx.warn("<hc-spark> needs at least 2 values")
        return ""
    typ = attrs.get("type", "line").lower()
    n = len(vals)
    H = 16.0
    W = max(28.0, min(96.0, n * (6.0 if typ == "bar" else 5.0)))
    lo, hi = min(vals), max(vals)
    if typ == "bar":
        lo = min(lo, 0.0)
    span = (hi - lo) or 1.0
    pad = 2.5
    label = attrs.get("label", "Trend")
    f = Fmt(attrs.get("unit", ""), "", _decimals([t for t in raw.split(",")]))
    aria = f"{label}: from {f.val(vals[0])} to {f.val(vals[-1])}, low {f.val(min(vals))}, high {f.val(max(vals))}"
    out = [f'<svg class="hc-spark" viewBox="0 0 {fmt(W)} {fmt(H)}" style="width:{W / H:.2f}em" role="img" '
           f'aria-label="{esc(aria)}" xmlns="http://www.w3.org/2000/svg"><title>{esc(aria)}</title>']
    if typ == "bar":
        bw = W / n
        y0 = pad + (H - 2 * pad) * (1 - (0 - lo) / span)
        for i, v in enumerate(vals):
            y = pad + (H - 2 * pad) * (1 - (v - lo) / span)
            cls = "hc-spark-bar hc-spark-bar--last" if i == n - 1 else "hc-spark-bar"
            out.append(f'<rect x="{fmt(i * bw + 0.5)}" y="{fmt(min(y, y0))}" width="{fmt(max(bw - 1.2, 0.8))}" '
                       f'height="{fmt(max(abs(y0 - y), 0.8))}" class="{cls}"/>')
    else:
        xs = [pad + (W - 2 * pad) * i / (n - 1) for i in range(n)]
        ys = [pad + (H - 2 * pad) * (1 - (v - lo) / span) for v in vals]
        d = "M" + "L".join(f"{fmt(x)},{fmt(y)}" for x, y in zip(xs, ys))
        out.append(f'<path d="{d}" class="hc-spark-line"/>')
        out.append(f'<circle cx="{fmt(xs[-1])}" cy="{fmt(ys[-1])}" r="2.2" class="hc-spark-dot"/>')
    out.append("</svg>")
    return "".join(out)
