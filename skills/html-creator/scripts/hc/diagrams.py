"""Specialised diagram directives: sequence, cycle, tree, quadrant, venn.

Every directive renders static SVG (or plain HTML for the phone tree) using the
shared class vocabulary from ``40-viz-common.css`` plus ``53-diagrams.css``.
No colors are hard-coded. Bad body lines produce ``ctx.warn`` and are skipped.

Desktop and phone layouts are rendered separately where one SVG cannot keep
text >= 11 px at both widths, and wrapped with :meth:`Context.responsive`.

Directives (see references/directives/diagrams.md):

- ``<hc-seq>``      sequence diagram, mermaid-like body
- ``<hc-cycle>``    closed loop of steps around a track
- ``<hc-tree>``     hierarchy from an indented list
- ``<hc-quadrant>`` 2x2 matrix with labelled points
- ``<hc-venn>``     2 or 3 overlapping sets
"""

from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

from .common import (
    SEMANTIC,
    Context,
    arrow_marker,
    dedent_body,
    esc,
    fmt,
    measure,
    svg_open,
    to_number,
)

Box = Tuple[float, float, float, float]  # x0, y0, x1, y1


# ---------------------------------------------------------------------------
# Small shared helpers
# ---------------------------------------------------------------------------

def wrap_text(text: str, max_width: float, size: float = 14.0, weight: int = 400) -> List[str]:
    """Word wrap that never breaks right after a short token (<= 3 chars),
    so "Eq. 3-4", "of the" or "→ φ(t+1)" stay together when they fit."""
    out: List[str] = []
    for para in (text or "").split("\n"):
        words = para.split()
        groups: List[str] = []
        i = 0
        while i < len(words):
            g = words[i]
            last = words[i]
            while len(last) <= 3 and i + 1 < len(words):
                trial = f"{g} {words[i + 1]}"
                if measure(trial, size, weight) > max_width:
                    break
                i += 1
                g, last = trial, words[i]
            groups.append(g)
            i += 1
        lines: List[str] = []
        for g in groups:
            if lines and measure(f"{lines[-1]} {g}", size, weight) <= max_width:
                lines[-1] = f"{lines[-1]} {g}"
            else:
                lines.append(g)
        out.extend(lines or [""])
    return out


def _node_cls(cls: str) -> str:
    cls = (cls or "").strip().lower()
    return f"hc-node hc-node--{cls}" if cls in SEMANTIC else "hc-node"


def _lines_width(lines: List[str], size: float, weight: int = 400) -> float:
    return max([measure(ln, size, weight) for ln in lines] or [0.0])


def _tspans(x: float, top: float, lines: List[str], size: float, lh: float, cls: str,
            anchor: str = "middle", weight: Optional[int] = None) -> str:
    """Text block whose first line's center sits at ``top + lh/2``."""
    if not lines:
        return ""
    style = f"font-size:{fmt(size)}px" + (f";font-weight:{weight}" if weight else "")
    spans = "".join(
        f'<tspan x="{fmt(x)}" y="{fmt(top + lh * (i + 0.5))}">{esc(ln)}</tspan>'
        for i, ln in enumerate(lines))
    return (f'<text text-anchor="{anchor}" dominant-baseline="central" class="{cls}" '
            f'style="{style}">{spans}</text>')


def _overlap(a: Box, b: Box) -> float:
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    return ix * iy if ix > 0 and iy > 0 else 0.0


def _inflate(b: Box, d: float) -> Box:
    return (b[0] - d, b[1] - d, b[2] + d, b[3] + d)


def _inside(x: float, y: float, b: Box) -> bool:
    return b[0] <= x <= b[2] and b[1] <= y <= b[3]


def _wrap_svg(width: float, height: float, label: str, cls: str, inner: str,
              defs: str = "", dx: float = 0.0, dy: float = 0.0) -> str:
    g = (f'<g transform="translate({fmt(dx)} {fmt(dy)})">{inner}</g>' if (dx or dy) else inner)
    d = f"<defs>{defs}</defs>" if defs else ""
    return svg_open(width, height, label, cls) + d + g + "</svg>"


def _dual(ctx: Context, lg: str, sm: str) -> str:
    """Desktop/phone pair that also swaps to the phone layout when the figure
    itself is too narrow for the desktop SVG to keep text >= 11 px (container
    query buckets in 53-diagrams.css: hc-sw400 ... hc-sw1200, step 40)."""
    m = re.search(r'viewBox="0 0 ([\d.]+)', lg)
    width = float(m.group(1)) if m else 640.0
    bucket = int(math.ceil(width * 0.86 / 40.0) * 40)
    bucket = min(max(bucket, 400), 1200)
    return f'<div class="hc-dg hc-sw{bucket}">{ctx.responsive(lg, sm)}</div>'


def _split_label(text: str) -> Tuple[str, str, str]:
    """``label | sub {cls}`` -> (label, sub, cls)."""
    cls = ""
    m = re.search(r"\{\s*([\w-]+)\s*\}\s*$", text)
    if m:
        cls = m.group(1).lower()
        text = text[:m.start()].rstrip()
    label, _, sub = text.partition("|")
    return label.strip(), sub.strip(), cls


# ---------------------------------------------------------------------------
# <hc-seq> sequence diagram
# ---------------------------------------------------------------------------

_SEQ_PART = re.compile(r"^(participant|actor)\s+([\w.]+)(?:\s+as\s+(.+))?$", re.I)
_SEQ_MSG = re.compile(r"^([\w.]+)\s*(-->>|->>|--x|-x|-->|->|--\)|-\))\s*([+-]?)\s*([\w.]+)\s*:\s*(.*)$")
_SEQ_NOTE = re.compile(r"^note\s+(over|left of|right of)\s+([\w.,\s]+?)\s*:\s*(.+)$", re.I)
_SEQ_BLOCK = re.compile(r"^(loop|alt|opt|par|critical|break)\b\s*(.*)$", re.I)
_SEQ_ELSE = re.compile(r"^(else|and|option)\b\s*(.*)$", re.I)
_SEQ_ACT = re.compile(r"^(activate|deactivate)\s+([\w.]+)$", re.I)


class _SeqStyle:
    def __init__(self, small: bool):
        self.small = small
        self.ps = 13.0 if small else 14.0          # participant label
        self.ms = 12.0 if small else 13.0          # message label
        self.ns = 12.0 if small else 12.5          # note text
        self.lh = self.ms * 1.3
        self.nlh = self.ns * 1.3
        self.wrap = 140.0 if small else 190.0
        self.note_wrap = 150.0 if small else 200.0
        self.gap = 14.0 if small else 24.0
        self.min_space = 78.0 if small else 106.0
        self.box_h = 34.0 if small else 38.0
        self.box_pad = 18.0 if small else 26.0
        self.min_box = 64.0 if small else 84.0


def _seq_parse(body: str, ctx: Context):
    parts: List[Dict] = []
    index: Dict[str, int] = {}
    events: List[Tuple] = []
    autonumber = False
    depth = 0

    def ensure(pid: str) -> int:
        if pid not in index:
            index[pid] = len(parts)
            parts.append({"id": pid, "label": pid, "actor": False})
        return index[pid]

    for raw in dedent_body(body).splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("%%"):
            continue
        low = line.lower()
        if low in ("sequencediagram", "sequence"):
            continue
        if low == "autonumber":
            autonumber = True
            continue
        m = _SEQ_PART.match(line)
        if m:
            i = ensure(m.group(2))
            parts[i]["label"] = (m.group(3) or m.group(2)).strip()
            parts[i]["actor"] = m.group(1).lower() == "actor"
            continue
        m = _SEQ_MSG.match(line)
        if m:
            a, arrow, act, b, text = m.groups()
            ensure(a)
            ensure(b)
            kind = {"->>": "solid", "-->>": "dashed", "-x": "fail", "--x": "fail-dashed",
                    "->": "open", "-->": "open-dashed", "-)": "async", "--)": "async-dashed"}[arrow]
            events.append(("msg", a, b, kind, text.strip(), act))
            continue
        m = _SEQ_NOTE.match(line)
        if m:
            pos = m.group(1).lower()
            ids = [p.strip() for p in m.group(2).split(",") if p.strip()]
            for p in ids:
                ensure(p)
            events.append(("note", pos, ids, m.group(3).strip()))
            continue
        m = _SEQ_ACT.match(line)
        if m:
            ensure(m.group(2))
            events.append(("act", m.group(1).lower(), m.group(2)))
            continue
        m = _SEQ_BLOCK.match(line)
        if m:
            depth += 1
            events.append(("start", m.group(1).lower(), m.group(2).strip()))
            continue
        m = _SEQ_ELSE.match(line)
        if m:
            if depth == 0:
                ctx.warn(f"<hc-seq>: '{line}' outside a block, ignored")
                continue
            events.append(("else", m.group(2).strip()))
            continue
        if low == "end":
            if depth == 0:
                ctx.warn("<hc-seq>: unmatched 'end', ignored")
                continue
            depth -= 1
            events.append(("end",))
            continue
        ctx.warn(f"<hc-seq>: cannot parse line '{line}'")
    while depth > 0:
        ctx.warn("<hc-seq>: block not closed with 'end', closed automatically")
        events.append(("end",))
        depth -= 1
    return parts, index, events, autonumber


def _seq_svg(parts, index, events, autonumber, st: _SeqStyle, label: str, mid: str,
             mid_bad: str) -> Tuple[str, float]:
    n = len(parts)
    widths = [max(measure(p["label"], st.ps, 600) + st.box_pad, st.min_box) for p in parts]
    space = [max(widths[i] / 2 + widths[i + 1] / 2 + st.gap, st.min_space) for i in range(n - 1)]
    right_extra = 0.0
    left_extra = 0.0

    def text_w(text: str, wrap: float, size: float) -> Tuple[List[str], float]:
        lines = wrap_text(text, wrap, size) if text else []
        return lines, _lines_width(lines, size)

    # Pass 1: make room between columns for labels.
    needs = []
    for ev in events:
        if ev[0] == "msg":
            i, j = index[ev[1]], index[ev[2]]
            _, w = text_w(ev[4], st.wrap, st.ms)
            if autonumber:
                w += 22
            if i == j:
                need = 34 + w + 14
                if i < n - 1:
                    needs.append((i, i + 1, need))
                else:
                    right_extra = max(right_extra, need)
            else:
                lo, hi = min(i, j), max(i, j)
                needs.append((lo, hi, w + 28))
        elif ev[0] == "note" and ev[1] != "over":
            i = index[ev[2][0]]
            _, w = text_w(ev[3], st.note_wrap, st.ns)
            need = w + 20 + 26
            if ev[1] == "right of":
                if i < n - 1:
                    needs.append((i, i + 1, need))
                else:
                    right_extra = max(right_extra, need)
            else:
                if i > 0:
                    needs.append((i - 1, i, need))
                else:
                    left_extra = max(left_extra, need)
    needs.sort(key=lambda t: t[1] - t[0])
    for lo, hi, need in needs:
        have = sum(space[lo:hi])
        if have < need:
            add = (need - have) / (hi - lo)
            for k in range(lo, hi):
                space[k] += add
    xs = [0.0]
    for s in space:
        xs.append(xs[-1] + s)

    has_actor = any(p["actor"] for p in parts)
    head = st.box_h + (24 if has_actor else 0)
    body: List[str] = []
    frames_svg: List[str] = []
    acts_svg: List[str] = []
    bounds = [xs[0] - widths[0] / 2 - left_extra, xs[-1] + widths[-1] / 2 + right_extra]
    stack: List[Dict] = []
    active: Dict[str, List[float]] = {}
    number = 0
    y = head + 26

    def touch(x0: float, x1: float) -> None:
        for fr in stack:
            fr["x0"] = min(fr["x0"], x0)
            fr["x1"] = max(fr["x1"], x1)
        bounds[0] = min(bounds[0], x0)
        bounds[1] = max(bounds[1], x1)

    def act_off(pid: str) -> float:
        return 5.0 * min(len(active.get(pid, [])), 3)

    for ev in events:
        kind = ev[0]
        if kind == "msg":
            _, a, b, mk, text, act = ev
            i, j = index[a], index[b]
            lines, tw = text_w(text, st.wrap, st.ms)
            dashed = "dashed" in mk
            fail = mk.startswith("fail")
            edge_cls = "hc-edge hc-seq-msg" + (" hc-edge--dashed" if dashed else "")
            number += 1
            badge = ""
            if i == j:
                xa = xs[i] + act_off(a)
                top = y
                h = max(24.0, len(lines) * st.lh + 6)
                tx = xa + 34
                if autonumber:
                    badge = (f'<circle class="hc-seq-num" cx="{fmt(tx + 9)}" cy="{fmt(top + st.lh / 2)}" r="10"/>'
                             + f'<text class="hc-seq-num-text" x="{fmt(tx + 9)}" y="{fmt(top + st.lh / 2)}" '
                               f'text-anchor="middle" dominant-baseline="central">{number}</text>')
                    tx += 24
                body.append(f'<path class="{edge_cls}" d="M{fmt(xa)},{fmt(top)} H{fmt(xa + 26)} '
                            f'Q{fmt(xa + 30)},{fmt(top)} {fmt(xa + 30)},{fmt(top + 4)} V{fmt(top + h - 4)} '
                            f'Q{fmt(xa + 30)},{fmt(top + h)} {fmt(xa + 26)},{fmt(top + h)} H{fmt(xa + 2)}" '
                            f'marker-end="url(#{mid})"/>')
                body.append(badge + _tspans(tx, top, lines, st.ms, st.lh, "hc-edge-label hc-seq-label",
                                            anchor="start"))
                touch(xa - 4, tx + tw + 6)
                y = top + h + 18
            else:
                direction = 1 if j > i else -1
                ly = y + len(lines) * st.lh + 6
                x0 = xs[i] + direction * act_off(a)
                if act == "+":
                    active.setdefault(b, []).append(ly)
                x1 = xs[j] - direction * (act_off(b) + 1)
                if autonumber:
                    badge = (f'<circle class="hc-seq-num" cx="{fmt(x0 + direction * 10)}" cy="{fmt(ly)}" r="10"/>'
                             f'<text class="hc-seq-num-text" x="{fmt(x0 + direction * 10)}" y="{fmt(ly)}" '
                             f'text-anchor="middle" dominant-baseline="central">{number}</text>')
                    x0 += direction * 19
                marker = mid_bad if fail else mid
                if fail:
                    edge_cls += " hc-edge--bad"
                xm = (xs[i] + xs[j]) / 2
                body.append(f'<path class="{edge_cls}" d="M{fmt(x0)},{fmt(ly)} H{fmt(x1)}"'
                            + ("" if fail else f' marker-end="url(#{marker})"') + "/>")
                if fail:
                    cx = x1 - direction * 6
                    body.append(f'<path class="hc-seq-x" d="M{fmt(cx - 5)},{fmt(ly - 5)} L{fmt(cx + 5)},{fmt(ly + 5)} '
                                f'M{fmt(cx - 5)},{fmt(ly + 5)} L{fmt(cx + 5)},{fmt(ly - 5)}"/>')
                body.append(badge)
                body.append(_tspans(xm, y, lines, st.ms, st.lh, "hc-edge-label hc-seq-label"))
                touch(min(xs[i], xs[j]) - 6, max(xs[i], xs[j]) + 6)
                y = ly + 20
            if act == "-" and active.get(a):
                y0 = active[a].pop()
                acts_svg.append((xs[i], y0, y - 14, len(active[a])))
        elif kind == "act":
            _, verb, pid = ev
            if verb == "activate":
                active.setdefault(pid, []).append(y - 8)
            elif active.get(pid):
                y0 = active[pid].pop()
                acts_svg.append((xs[index[pid]], y0, y - 8, len(active[pid])))
        elif kind == "note":
            _, pos, ids, text = ev
            lines, tw = text_w(text, st.note_wrap, st.ns)
            h = len(lines) * st.nlh + 14
            cols = [xs[index[p]] for p in ids]
            if pos == "over":
                if len(cols) > 1:
                    x0, x1 = min(cols) - 34, max(cols) + 34
                    if x1 - x0 < tw + 20:
                        grow = (tw + 20 - (x1 - x0)) / 2
                        x0, x1 = x0 - grow, x1 + grow
                else:
                    w = max(tw + 22, 96.0)
                    x0, x1 = cols[0] - w / 2, cols[0] + w / 2
            elif pos == "right of":
                x0 = cols[0] + 12
                x1 = x0 + tw + 20
            else:
                x1 = cols[0] - 12
                x0 = x1 - tw - 20
            body.append(f'<rect class="hc-seq-note" x="{fmt(x0)}" y="{fmt(y)}" width="{fmt(x1 - x0)}" '
                        f'height="{fmt(h)}" rx="4"/>')
            body.append(_tspans((x0 + x1) / 2, y + 7, lines, st.ns, st.nlh, "hc-seq-note-text"))
            touch(x0, x1)
            y += h + 16
        elif kind == "start":
            _, bk, blabel = ev
            stack.append({"kind": bk, "label": blabel, "y0": y, "x0": 1e9, "x1": -1e9,
                          "elses": []})
            y += 34
        elif kind == "else":
            if stack:
                stack[-1]["elses"].append((y, ev[1]))
                y += 30
        elif kind == "end":
            if not stack:
                continue
            fr = stack.pop()
            if fr["x0"] > fr["x1"]:  # empty block
                fr["x0"], fr["x1"] = xs[0], xs[-1]
            pad = 16.0
            fx0, fx1 = fr["x0"] - pad, fr["x1"] + pad
            tag = fr["kind"]
            tag_w = measure(tag.upper(), 12, 700) * 1.12 + 16
            cond = f"[{fr['label']}]" if fr["label"] else ""
            cond_w = measure(cond, 12.5) if cond else 0
            min_w = tag_w + cond_w + 26
            for _, el in fr["elses"]:
                min_w = max(min_w, measure(f"[{el}]", 12) + 30)
            if fx1 - fx0 < min_w:
                fx1 = fx0 + min_w
            fy0, fy1 = fr["y0"], y + 2
            parts_svg = [f'<rect class="hc-seq-frame" x="{fmt(fx0)}" y="{fmt(fy0)}" '
                         f'width="{fmt(fx1 - fx0)}" height="{fmt(fy1 - fy0)}" rx="5"/>',
                         f'<path class="hc-seq-frame-tab" d="M{fmt(fx0 + 5)},{fmt(fy0)} H{fmt(fx0 + tag_w)} '
                         f'V{fmt(fy0 + 14)} L{fmt(fx0 + tag_w - 7)},{fmt(fy0 + 21)} H{fmt(fx0)} V{fmt(fy0 + 5)} '
                         f'Q{fmt(fx0)},{fmt(fy0)} {fmt(fx0 + 5)},{fmt(fy0)} Z"/>',
                         f'<text class="hc-seq-frame-kind" x="{fmt(fx0 + 8)}" y="{fmt(fy0 + 10.5)}" '
                         f'dominant-baseline="central">{esc(tag.upper())}</text>']
            if cond:
                parts_svg.append(f'<text class="hc-seq-frame-cond" x="{fmt(fx0 + tag_w + 8)}" '
                                 f'y="{fmt(fy0 + 10.5)}" dominant-baseline="central">{esc(cond)}</text>')
            for ey, el in fr["elses"]:
                parts_svg.append(f'<path class="hc-seq-frame-div" d="M{fmt(fx0)},{fmt(ey + 4)} H{fmt(fx1)}"/>')
                if el:
                    parts_svg.append(f'<text class="hc-seq-frame-cond" x="{fmt(fx0 + 10)}" y="{fmt(ey + 16)}" '
                                     f'dominant-baseline="central">{esc("[" + el + "]")}</text>')
            frames_svg.insert(0, "".join(parts_svg))
            y += 18
            touch(fx0, fx1)
    for pid, starts in active.items():
        for y0 in starts:
            acts_svg.append((xs[index[pid]], y0, y - 8, 0))

    end_y = y + 4
    heads: List[str] = []
    lifelines: List[str] = []
    for i, p in enumerate(parts):
        x = xs[i]
        lifelines.append(f'<path class="hc-seq-life" d="M{fmt(x)},{fmt(head)} V{fmt(end_y)}"/>')
        if p["actor"]:
            hy = 4.0
            heads.append(f'<g class="hc-seq-actor"><circle cx="{fmt(x)}" cy="{fmt(hy + 6)}" r="6"/>'
                         f'<path d="M{fmt(x)},{fmt(hy + 12)} V{fmt(hy + 24)} M{fmt(x - 8)},{fmt(hy + 16)} '
                         f'H{fmt(x + 8)} M{fmt(x)},{fmt(hy + 24)} l-7,9 M{fmt(x)},{fmt(hy + 24)} l7,9"/></g>')
            heads.append(f'<text class="hc-seq-head-text" x="{fmt(x)}" y="{fmt(head - 9)}" text-anchor="middle" '
                         f'dominant-baseline="central" style="font-size:{fmt(st.ps)}px">{esc(p["label"])}</text>')
        else:
            w = widths[i]
            heads.append(f'<rect class="hc-node hc-seq-head" x="{fmt(x - w / 2)}" y="{fmt(head - st.box_h)}" '
                         f'width="{fmt(w)}" height="{fmt(st.box_h)}" rx="7"/>')
            heads.append(f'<text class="hc-node-text hc-seq-head-text" x="{fmt(x)}" y="{fmt(head - st.box_h / 2)}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'style="font-size:{fmt(st.ps)}px;font-weight:600">{esc(p["label"])}</text>')
        lifelines.append(f'<path class="hc-seq-life-end" d="M{fmt(x - 6)},{fmt(end_y)} H{fmt(x + 6)}"/>')
    act_rects = "".join(
        f'<rect class="hc-seq-act" x="{fmt(x - 5 + 5 * lvl)}" y="{fmt(y0)}" width="10" '
        f'height="{fmt(max(y1 - y0, 10))}" rx="2"/>' for x, y0, y1, lvl in acts_svg)

    margin = 8.0
    width = bounds[1] - bounds[0] + 2 * margin
    height = end_y + 8
    defs = arrow_marker(mid) + arrow_marker(mid_bad, "hc-arrow hc-arrow--bad")
    inner = "".join(frames_svg) + "".join(lifelines) + act_rects + "".join(heads) + "".join(body)
    cls = "hc-seq " + ("hc-seq--sm" if st.small else "hc-seq--lg")
    return _wrap_svg(width, height, label, cls, inner, defs, dx=margin - bounds[0]), width


def render_seq(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-seq title caption> sequence diagram (mermaid-like body)."""
    parts, index, events, autonumber = _seq_parse(body, ctx)
    if len(parts) < 1:
        ctx.warn("<hc-seq>: no participants or messages")
        return ctx.figure('<p class="hc-empty">Empty sequence diagram.</p>', attrs, kind="seq")
    if attrs.get("autonumber") is not None:
        autonumber = True
    label = attrs.get("alt") or attrs.get("title") or "Sequence diagram"
    lg, _ = _seq_svg(parts, index, events, autonumber, _SeqStyle(False), label,
                     ctx.uid("seq-arrow"), ctx.uid("seq-arrow"))
    sm, _ = _seq_svg(parts, index, events, autonumber, _SeqStyle(True), label,
                     ctx.uid("seq-arrow"), ctx.uid("seq-arrow"))
    return ctx.figure(ctx.responsive(lg, sm), attrs, kind="seq", default_alt="Sequence diagram")


# ---------------------------------------------------------------------------
# <hc-cycle> closed loop
# ---------------------------------------------------------------------------

def _cycle_parse(body: str, ctx: Context) -> List[Dict]:
    steps: List[Dict] = []
    classes: Dict[int, str] = {}
    for raw in dedent_body(body).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^class\s+([\d,\s]+)\s+([\w-]+)$", line, re.I)
        if m:
            for tok in m.group(1).split(","):
                if tok.strip().isdigit():
                    classes[int(tok.strip())] = m.group(2).lower()
            continue
        line = re.sub(r"^(\d+[.)]|[-*+])\s+", "", line)
        label, sub, cls = _split_label(line)
        if not label:
            ctx.warn(f"<hc-cycle>: empty step '{raw.strip()}'")
            continue
        steps.append({"label": label, "sub": sub, "cls": cls})
    for k, cls in classes.items():
        if 1 <= k <= len(steps):
            steps[k - 1]["cls"] = cls
        else:
            ctx.warn(f"<hc-cycle>: class index {k} out of range")
    return steps


def _curve(kind: str, a: float, b: float, n: int = 720) -> List[Tuple[float, float]]:
    pts = []
    for k in range(n):
        t = -math.pi / 2 + 2 * math.pi * k / n
        c, s = math.cos(t), math.sin(t)
        if kind == "track":
            x = a * math.copysign(abs(c) ** 0.5, c)
            y = b * math.copysign(abs(s) ** 0.5, s)
        else:
            x, y = a * c, b * s
        pts.append((x, y))
    return pts


def _cycle_lg(steps: List[Dict], center: str, layout: str, mid: str, label: str) -> str:
    n = len(steps)
    ls, ss = 14.0, 12.5
    llh, slh = ls * 1.28, ss * 1.32
    box_w = 176.0 if n <= 6 else 156.0
    for s in steps:
        s["lines"] = wrap_text(s["label"], box_w - 28, ls, 600)
        s["subs"] = wrap_text(s["sub"], box_w - 24, ss) if s["sub"] else []
        s["w"] = box_w
        s["h"] = 26 + len(s["lines"]) * llh + (len(s["subs"]) * slh + 4 if s["subs"] else 0)
    kind = layout if layout in ("circle", "track") else ("circle" if n <= 4 else "track")
    hmax = max(s["h"] for s in steps)
    cs, clh = 13.0, 13.0 * 1.3
    ratio = 0.78 if n <= 3 else 0.6
    a = box_w * 0.75
    pts: List[Tuple[float, float]] = []
    idx: List[int] = []
    boxes: List[Box] = []
    clines: List[str] = []
    for _ in range(80):
        b = a * ratio
        pts = _curve(kind, a, b)
        seg = [math.dist(pts[k], pts[(k + 1) % len(pts)]) for k in range(len(pts))]
        total = sum(seg)
        idx, acc, k = [], 0.0, 0
        for i in range(n):
            target = total * i / n
            while acc + seg[k] < target and k < len(pts) - 1:
                acc += seg[k]
                k += 1
            idx.append(k)
        boxes = [(pts[k][0] - s["w"] / 2, pts[k][1] - s["h"] / 2,
                  pts[k][0] + s["w"] / 2, pts[k][1] + s["h"] / 2) for k, s in zip(idx, steps)]
        ok = all(_overlap(_inflate(boxes[i], 14), boxes[j]) == 0
                 for i in range(n) for j in range(i + 1, n))
        if ok:
            for i in range(n):
                e = _cyc_edge(boxes[i], boxes[(i + 1) % n])
                if e is None or math.dist(e[0], e[2]) < 44:
                    ok = False
                    break
        if ok and center:
            cw = 2 * (a - box_w / 2) - 40
            clines = wrap_text(center, max(cw, 90), cs, 600)
            ch = len(clines) * clh + 26
            cbox = (-_lines_width(clines, cs, 600) / 2 - 10, -ch / 2, _lines_width(clines, cs, 600) / 2 + 10, ch / 2)
            ok = cw >= 90 and all(_overlap(_inflate(cbox, 14), bx) == 0 for bx in boxes)
        if ok:
            break
        a *= 1.06
    out: List[str] = []
    for i in range(n):
        e = _cyc_edge(boxes[i], boxes[(i + 1) % n])
        if e is None:
            continue
        (x0, y0), (qx, qy), (x1, y1) = e
        d = f"M{fmt(round(x0, 1))},{fmt(round(y0, 1))} Q{fmt(round(qx, 1))},{fmt(round(qy, 1))} {fmt(round(x1, 1))},{fmt(round(y1, 1))}"
        out.append(f'<path class="hc-edge hc-cycle-edge" d="{d}" marker-end="url(#{mid})"/>')
    for i, (s, bx) in enumerate(zip(steps, boxes)):
        x0, y0, x1, y1 = bx
        cx = (x0 + x1) / 2
        out.append(f'<rect class="{_node_cls(s["cls"])} hc-cycle-node" x="{fmt(x0)}" y="{fmt(y0)}" '
                   f'width="{fmt(x1 - x0)}" height="{fmt(y1 - y0)}" rx="10"/>')
        top = y0 + 13
        out.append(_tspans(cx, top, s["lines"], ls, llh, "hc-node-text", weight=600))
        if s["subs"]:
            out.append(_tspans(cx, top + len(s["lines"]) * llh + 4, s["subs"], ss, slh, "hc-node-sub"))
        out.append(_badge(x0 + 4, y0 + 4, i + 1, s["cls"]))
    if center and clines:
        ch = len(clines) * clh
        out.append(f'<path class="hc-cycle-center-icon" d="{_loop_icon(0, -ch / 2 - 6, 8)}"/>')
        out.append(_tspans(0, -ch / 2 + 6, clines, cs, clh, "hc-cycle-center", weight=600))
    minx = min(bx[0] for bx in boxes) - 14
    miny = min(bx[1] for bx in boxes) - 14
    maxx = max(bx[2] for bx in boxes) + 14
    maxy = max(bx[3] for bx in boxes) + 14
    return _wrap_svg(maxx - minx, maxy - miny, label, "hc-cycle hc-cycle--lg", "".join(out),
                     arrow_marker(mid, "hc-arrow hc-cycle-arrow"), dx=-minx, dy=-miny)


def _ray_exit(b: Box, ux: float, uy: float, gap: float) -> Tuple[float, float]:
    """Point where a ray from the box center along unit (ux, uy) leaves the
    box, pushed ``gap`` px further out."""
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    hw, hh = (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
    t = min(hw / abs(ux) if abs(ux) > 1e-9 else 1e9, hh / abs(uy) if abs(uy) > 1e-9 else 1e9)
    return cx + ux * (t + gap), cy + uy * (t + gap)


def _cyc_edge(b0: Box, b1: Box, bow: float = 0.22):
    """Curved arrow from b0's border to b1's border, bowed away from the loop
    center (origin). Returns (start, control, end) or None if boxes touch."""
    c0 = ((b0[0] + b0[2]) / 2, (b0[1] + b0[3]) / 2)
    c1 = ((b1[0] + b1[2]) / 2, (b1[1] + b1[3]) / 2)
    dx, dy = c1[0] - c0[0], c1[1] - c0[1]
    dist = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / dist, dx / dist
    mx, my = (c0[0] + c1[0]) / 2, (c0[1] + c1[1]) / 2
    if nx * mx + ny * my < 0 or (abs(mx) + abs(my) < 1 and nx < 0):
        nx, ny = -nx, -ny
    ctrl = (mx + nx * dist * bow, my + ny * dist * bow)

    def unit(ax: float, ay: float, bx: float, by: float) -> Tuple[float, float]:
        L = math.hypot(bx - ax, by - ay) or 1.0
        return (bx - ax) / L, (by - ay) / L

    u0 = unit(c0[0], c0[1], ctrl[0], ctrl[1])
    u1 = unit(c1[0], c1[1], ctrl[0], ctrl[1])
    p0 = _ray_exit(b0, u0[0], u0[1], 4)
    p1 = _ray_exit(b1, u1[0], u1[1], 4)
    # the control point must stay outside both boxes for a clean curve
    if _inside(ctrl[0], ctrl[1], _inflate(b0, 2)) or _inside(ctrl[0], ctrl[1], _inflate(b1, 2)):
        return None
    return p0, ctrl, p1


def _badge(x: float, y: float, num: int, cls: str) -> str:
    # Badge sits on the node's top-left corner, half outside it.
    cx, cy = x + 8, y + 2
    c = "hc-badge" + (f" hc-badge--{cls}" if cls in SEMANTIC else "")
    return (f'<g class="{c}"><circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="11"/>'
            f'<text x="{fmt(cx)}" y="{fmt(cy)}" text-anchor="middle" dominant-baseline="central">{num}</text></g>')


def _loop_icon(cx: float, cy: float, r: float) -> str:
    # Circular arrow: 300 degree arc plus a small head.
    a0, a1 = math.radians(-60), math.radians(240)
    x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
    x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
    return (f"M{fmt(x1)},{fmt(y1)} A{fmt(r)},{fmt(r)} 0 1 1 {fmt(x0)},{fmt(y0)} "
            f"M{fmt(x0 - 4.5)},{fmt(y0 - 1.5)} L{fmt(x0)},{fmt(y0)} L{fmt(x0 + 0.8)},{fmt(y0 - 4.8)}")


def _cycle_sm(steps: List[Dict], center: str, mid: str, label: str) -> str:
    ls, ss = 13.0, 12.0
    llh, slh = ls * 1.3, ss * 1.32
    x0, x1 = 12.0, 288.0
    ret_x = 318.0
    gap = 30.0
    out: List[str] = []
    y = 14.0
    mids: List[Tuple[float, float, float]] = []
    for i, s in enumerate(steps):
        lines = wrap_text(s["label"], x1 - x0 - 30, ls, 600)
        subs = wrap_text(s["sub"], x1 - x0 - 30, ss) if s["sub"] else []
        h = 22 + len(lines) * llh + (len(subs) * slh + 3 if subs else 0)
        out.append(f'<rect class="{_node_cls(s["cls"])} hc-cycle-node" x="{fmt(x0)}" y="{fmt(y)}" '
                   f'width="{fmt(x1 - x0)}" height="{fmt(h)}" rx="9"/>')
        out.append(_tspans(x0 + 22, y + 11, lines, ls, llh, "hc-node-text", anchor="start", weight=600))
        if subs:
            out.append(_tspans(x0 + 22, y + 11 + len(lines) * llh + 3, subs, ss, slh, "hc-node-sub",
                               anchor="start"))
        out.append(_badge(x0 - 8, y + h / 2 - 2, i + 1, s["cls"]))
        mids.append((y, y + h, y + h / 2))
        if i < len(steps) - 1:
            ax = (x0 + x1) / 2
            out.append(f'<path class="hc-edge hc-cycle-edge" d="M{fmt(ax)},{fmt(y + h + 4)} V{fmt(y + h + gap - 4)}" '
                       f'marker-end="url(#{mid})"/>')
        y += h + gap
    total_h = y - gap + 14
    ya, yb = mids[0][2], mids[-1][2]
    r = 10.0
    out.insert(0, f'<path class="hc-edge hc-cycle-edge hc-cycle-return" d="M{fmt(x1 + 4)},{fmt(yb)} H{fmt(ret_x - r)} '
               f'Q{fmt(ret_x)},{fmt(yb)} {fmt(ret_x)},{fmt(yb - r)} V{fmt(ya + r)} '
               f'Q{fmt(ret_x)},{fmt(ya)} {fmt(ret_x - r)},{fmt(ya)} H{fmt(x1 + 5)}" marker-end="url(#{mid})"/>')
    if center and yb - ya > 60:
        txt = center
        avail = yb - ya - 2 * r - 16
        while measure(txt, 12, 600) > avail and len(txt) > 4:
            txt = txt[:-2].rstrip() + "…" if not txt.endswith("…") else txt[:-2].rstrip() + "…"
        tw = measure(txt, 12, 600)
        cy = (ya + yb) / 2
        out.append(f'<rect class="hc-edge-label-bg" x="{fmt(ret_x - 9)}" y="{fmt(cy - tw / 2 - 6)}" width="18" '
                   f'height="{fmt(tw + 12)}"/>')
        out.append(f'<text class="hc-cycle-center" x="{fmt(ret_x)}" y="{fmt(cy)}" text-anchor="middle" '
                   f'dominant-baseline="central" transform="rotate(-90 {fmt(ret_x)} {fmt(cy)})" '
                   f'style="font-size:12px;font-weight:600">{esc(txt)}</text>')
    return _wrap_svg(336, total_h, label, "hc-cycle hc-cycle--sm", "".join(out),
                     arrow_marker(mid, "hc-arrow hc-cycle-arrow"), dx=4)


def render_cycle(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-cycle title caption center="Closed loop" layout="auto|circle|track">"""
    steps = _cycle_parse(body, ctx)
    if len(steps) < 2:
        ctx.warn("<hc-cycle>: needs at least 2 steps")
        return ctx.figure('<p class="hc-empty">Cycle needs at least two steps.</p>', attrs, kind="cycle")
    if len(steps) > 10:
        ctx.warn("<hc-cycle>: more than 10 steps reads poorly; consider .pipeline")
    center = attrs.get("center", "")
    label = attrs.get("alt") or attrs.get("title") or "Cycle: " + " then ".join(s["label"] for s in steps)
    lg = _cycle_lg(steps, center, attrs.get("layout", "auto"), ctx.uid("cyc-arrow"), label)
    sm = _cycle_sm(steps, center, ctx.uid("cyc-arrow"), label)
    return ctx.figure(_dual(ctx, lg, sm), attrs, kind="cycle", default_alt=label)


# ---------------------------------------------------------------------------
# <hc-tree> hierarchy
# ---------------------------------------------------------------------------

class _TNode:
    def __init__(self, label: str, sub: str, cls: str):
        self.label, self.sub, self.cls = label, sub, cls
        self.kids: List["_TNode"] = []
        self.lines: List[str] = []
        self.subs: List[str] = []
        self.w = self.h = self.x = self.y = self.span = 0.0
        self.depth = 0


def _tree_parse(body: str, ctx: Context) -> List[_TNode]:
    roots: List[_TNode] = []
    stack: List[Tuple[int, _TNode]] = []
    for raw in body.expandtabs(2).splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        text = re.sub(r"^[-*+]\s+", "", raw.strip())
        label, sub, cls = _split_label(text)
        if not label:
            ctx.warn(f"<hc-tree>: empty node '{raw.strip()}'")
            continue
        node = _TNode(label, sub, cls)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if stack:
            stack[-1][1].kids.append(node)
        else:
            roots.append(node)
        stack.append((indent, node))
    return roots


def _tree_measure(node: _TNode, depth: int, ls: float, ss: float, wrap: float) -> None:
    node.depth = depth
    node.lines = wrap_text(node.label, wrap, ls, 600)
    node.subs = wrap_text(node.sub, wrap, ss) if node.sub else []
    tw = max(_lines_width(node.lines, ls, 600), _lines_width(node.subs, ss))
    node.w = max(tw + 26, 64.0)
    node.h = 20 + len(node.lines) * ls * 1.28 + (len(node.subs) * ss * 1.3 + 2 if node.subs else 0)
    for k in node.kids:
        _tree_measure(k, depth + 1, ls, ss, wrap)


def _all(node: _TNode) -> List[_TNode]:
    out = [node]
    for k in node.kids:
        out.extend(_all(k))
    return out


def _tree_layout(root: _TNode, horizontal: bool, gap_sib: float, gap_lvl: float) -> Tuple[float, float]:
    """Subtree packing. Returns (width, height). TB: x = center, y = top.
    LR: x = left, y = center."""
    nodes = _all(root)
    depth_n = max(n.depth for n in nodes) + 1

    def size(n: _TNode) -> float:  # extent along the sibling axis
        return n.h if horizontal else n.w

    def span(n: _TNode) -> float:
        if not n.kids:
            n.span = size(n)
        else:
            total = sum(span(k) for k in n.kids) + gap_sib * (len(n.kids) - 1)
            n.span = max(size(n), total)
        return n.span

    span(root)

    def place(n: _TNode, start: float) -> None:
        if not n.kids:
            pos = start + n.span / 2
        else:
            total = sum(k.span for k in n.kids) + gap_sib * (len(n.kids) - 1)
            cur = start + (n.span - total) / 2
            for k in n.kids:
                place(k, cur)
                cur += k.span + gap_sib
            first, last = n.kids[0], n.kids[-1]
            fpos = first.y if horizontal else first.x
            lpos = last.y if horizontal else last.x
            pos = (fpos + lpos) / 2
            half = size(n) / 2
            pos = min(max(pos, start + half), start + n.span - half)
        if horizontal:
            n.y = pos
        else:
            n.x = pos

    place(root, 0.0)
    level = [0.0] * depth_n
    for n in nodes:
        level[n.depth] = max(level[n.depth], n.w if horizontal else n.h)
    offs = [0.0]
    for d in range(1, depth_n):
        offs.append(offs[-1] + level[d - 1] + gap_lvl)
    for n in nodes:
        if horizontal:
            n.x = offs[n.depth]
        else:
            n.y = offs[n.depth]
    along = offs[-1] + level[-1]
    return (along, root.span) if horizontal else (root.span, along)


def _tree_svg(roots: List[_TNode], dir_: str, label: str) -> Tuple[str, float]:
    ls, ss = 13.5, 12.0
    virtual = len(roots) > 1
    root = _TNode("", "", "") if virtual else roots[0]
    if virtual:
        root.kids = roots
    _tree_measure(root, 0, ls, ss, 150)
    if virtual:
        root.w = root.h = 0.0

    def build(horizontal: bool) -> Tuple[float, float]:
        return _tree_layout(root, horizontal, 14 if horizontal else 18, 54 if horizontal else 42)

    if dir_ == "auto":
        w_tb, h_tb = build(False)
        dir_ = "TB" if w_tb <= 760 else "LR"
        if dir_ == "LR":
            w_lr, _ = build(True)
            if w_lr > w_tb:
                dir_ = "TB"
    horizontal = dir_ == "LR"
    width, height = build(horizontal)
    nodes = [n for n in _all(root) if not (virtual and n is root)]
    out: List[str] = []
    r = 6.0
    for n in nodes:
        if virtual and n.depth == 1:
            continue
        for k in n.kids:
            if horizontal:
                px, py = n.x + n.w, n.y
                cx, cy = k.x, k.y
                mx = cx - 27
                if abs(cy - py) < 1:
                    d = f"M{fmt(px)},{fmt(py)} H{fmt(cx)}"
                else:
                    sgn = 1 if cy > py else -1
                    d = (f"M{fmt(px)},{fmt(py)} H{fmt(mx - r)} Q{fmt(mx)},{fmt(py)} {fmt(mx)},{fmt(py + sgn * r)} "
                         f"V{fmt(cy - sgn * r)} Q{fmt(mx)},{fmt(cy)} {fmt(mx + r)},{fmt(cy)} H{fmt(cx)}")
            else:
                px, py = n.x, n.y + n.h
                cx, cy = k.x, k.y
                my = cy - 21
                if abs(cx - px) < 1:
                    d = f"M{fmt(px)},{fmt(py)} V{fmt(cy)}"
                else:
                    sgn = 1 if cx > px else -1
                    d = (f"M{fmt(px)},{fmt(py)} V{fmt(my - r)} Q{fmt(px)},{fmt(my)} {fmt(px + sgn * r)},{fmt(my)} "
                         f"H{fmt(cx - sgn * r)} Q{fmt(cx)},{fmt(my)} {fmt(cx)},{fmt(my + r)} V{fmt(cy)}")
            out.append(f'<path class="hc-edge hc-tree-edge" d="{d}"/>')
    for n in nodes:
        if horizontal:
            x0, y0 = n.x, n.y - n.h / 2
        else:
            x0, y0 = n.x - n.w / 2, n.y
        cls = _node_cls(n.cls) + (" hc-tree-root" if n.depth == 0 else "")
        out.append(f'<rect class="{cls}" x="{fmt(x0)}" y="{fmt(y0)}" width="{fmt(n.w)}" height="{fmt(n.h)}" rx="8"/>')
        cx = x0 + n.w / 2
        out.append(_tspans(cx, y0 + 10, n.lines, ls, ls * 1.28, "hc-node-text", weight=600))
        if n.subs:
            out.append(_tspans(cx, y0 + 12 + len(n.lines) * ls * 1.28, n.subs, ss, ss * 1.3, "hc-node-sub"))
    if virtual:
        # drop the empty virtual level from the canvas
        shift_x = -min(n.x for n in nodes) if horizontal else 0.0
        shift_y = 0.0 if horizontal else -min(n.y for n in nodes)
        width += shift_x
        height += shift_y
    else:
        shift_x = shift_y = 0.0
    m = 6.0
    svg = _wrap_svg(width + 2 * m, height + 2 * m, label, f"hc-tree hc-tree--{dir_.lower()}", "".join(out),
                    dx=m + shift_x, dy=m + shift_y)
    return svg, width


def _tree_list(roots: List[_TNode]) -> str:
    def item(n: _TNode) -> str:
        cls = f" hc-tree-item--{n.cls}" if n.cls in SEMANTIC else ""
        sub = f'<span class="hc-tree-sub">{esc(n.sub)}</span>' if n.sub else ""
        kids = f'<ul>{"".join(item(k) for k in n.kids)}</ul>' if n.kids else ""
        return f'<li><span class="hc-tree-item{cls}"><span class="hc-tree-label">{esc(n.label)}</span>{sub}</span>{kids}</li>'
    return f'<ul class="hc-tree-list">{"".join(item(r) for r in roots)}</ul>'


def render_tree(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-tree title caption dir="auto|TB|LR"> indented list body."""
    roots = _tree_parse(body, ctx)
    if not roots:
        ctx.warn("<hc-tree>: empty body")
        return ctx.figure('<p class="hc-empty">Empty tree.</p>', attrs, kind="tree")
    dir_ = attrs.get("dir", "auto").upper()
    if dir_ not in ("TB", "LR", "AUTO"):
        ctx.warn(f"<hc-tree>: dir='{dir_}' unknown, using auto")
        dir_ = "AUTO"
    label = attrs.get("alt") or attrs.get("title") or "Tree: " + roots[0].label
    lg, _ = _tree_svg(roots, dir_.lower() if dir_ == "AUTO" else dir_, label)
    return ctx.figure(_dual(ctx, lg, _tree_list(roots)), attrs, kind="tree", default_alt=label)


# ---------------------------------------------------------------------------
# <hc-quadrant> 2x2 matrix
# ---------------------------------------------------------------------------

def _axis(text: str) -> Tuple[str, str, str]:
    """Return (low, title, high)."""
    s = (text or "").replace("<->", "↔").replace("<-", "←").replace("->", "→")
    if "↔" in s:
        lo, _, hi = s.partition("↔")
        return lo.strip(), "", hi.strip()
    if "←" in s and "→" in s:
        lo, _, rest = s.partition("←")
        title, _, hi = rest.partition("→")
        return lo.strip(), title.strip(), hi.strip()
    if "→" in s:
        lo, _, hi = s.partition("→")
        return lo.strip(), "", hi.strip()
    return "", s.strip(), ""


def _point_cls(cls: str) -> str:
    cls = (cls or "").strip().lower()
    if cls in SEMANTIC:
        return f"hc-quad-pt hc-quad-pt--{cls}"
    if re.match(r"^s[1-8]$", cls):
        return f"hc-quad-pt hc-{cls}"
    return "hc-quad-pt"


def _quadrant_svg(points: List[Dict], attrs: Dict[str, str], small: bool, label: str) -> str:
    fs = 12.0 if small else 13.0
    qs = 11.0 if small else 11.5
    pw = 288.0 if small else 520.0
    ph = 288.0 if small else 380.0
    wrap = 104.0 if small else 150.0
    top = 8.0
    x_lo, x_title, x_hi = _axis(attrs.get("x", ""))
    y_lo, y_title, y_hi = _axis(attrs.get("y", ""))

    def crowded(lo: str, title: str, hi: str, length: float) -> bool:
        # title centered between poles: needs room on both sides of center
        if not title:
            return False
        half = measure(title, 12, 600) / 2 + 14
        return max(measure(lo, 12), measure(hi, 12)) + half > length / 2
    y_stack = crowded(y_lo, y_title, y_hi, ph)
    if y_stack and small:
        pw -= 18
    x_stack = crowded(x_lo, x_title, x_hi, pw)
    left = 48.0 if y_stack else 30.0
    out: List[str] = []
    X0, Y0, X1, Y1 = left, top, left + pw, top + ph
    mx, my = (X0 + X1) / 2, (Y0 + Y1) / 2
    quads = {"q1": (mx, Y0, X1, my), "q2": (X0, Y0, mx, my), "q3": (X0, my, mx, Y1), "q4": (mx, my, X1, Y1)}
    for q, (a, b, c, d) in quads.items():
        out.append(f'<rect class="hc-quad-bg hc-quad-{q}" x="{fmt(a)}" y="{fmt(b)}" width="{fmt(c - a)}" '
                   f'height="{fmt(d - b)}"/>')
    out.append(f'<rect class="hc-quad-frame" x="{fmt(X0)}" y="{fmt(Y0)}" width="{fmt(pw)}" height="{fmt(ph)}" rx="4"/>')
    out.append(f'<path class="hc-quad-mid" d="M{fmt(mx)},{fmt(Y0)} V{fmt(Y1)} M{fmt(X0)},{fmt(my)} H{fmt(X1)}"/>')
    obstacles: List[Box] = []
    # quadrant titles in the outer corners
    qlh = qs * 1.3
    for q, (a, b, c, d) in quads.items():
        text = attrs.get(q, "")
        if not text:
            continue
        lines = wrap_text(text.upper(), pw / 2 - 30, qs * 1.1, 700)
        tw = _lines_width(lines, qs * 1.12, 700)
        right = q in ("q1", "q4")
        bottom = q in ("q3", "q4")
        tx = c - 10 if right else a + 10
        ty = (d - 10 - len(lines) * qlh) if bottom else b + 9
        out.append(_tspans(tx, ty, lines, qs, qlh, "hc-quad-title", anchor="end" if right else "start"))
        bx = (tx - tw, ty, tx, ty + len(lines) * qlh) if right else (tx, ty, tx + tw, ty + len(lines) * qlh)
        obstacles.append(_inflate(bx, 3))
    # points
    placed: List[Box] = []
    pts = []
    for p in points:
        px = X0 + p["x"] * pw
        py = Y1 - p["y"] * ph
        r = 7.0 if p["cls"] == "accent" else 5.5
        pts.append((px, py, r, p))
        obstacles.append((px - r - 2, py - r - 2, px + r + 2, py + r + 2))
    plot = (X0 + 2, Y0 + 2, X1 - 2, Y1 - 2)
    labels: List[str] = []
    leaders: List[str] = []
    dirs = [(1, 0), (-1, 0), (0.75, -0.75), (-0.75, -0.75), (0.75, 0.75), (-0.75, 0.75), (0, -1), (0, 1)]
    order = sorted(range(len(pts)), key=lambda k: (pts[k][1], pts[k][0]))
    for k in order:
        px, py, r, p = pts[k]
        weight = 700 if p["cls"] == "accent" else 500
        lines = wrap_text(p["label"], wrap, fs, weight)
        tw = _lines_width(lines, fs, weight) + 2
        th = len(lines) * fs * 1.25
        best = None
        for level, dist in enumerate((r + 5, r + 20, r + 38)):
            for oi, (ux, uy) in enumerate(dirs):
                ax, ay = px + ux * dist, py + uy * dist
                if ux > 0.1:
                    x0 = ax
                elif ux < -0.1:
                    x0 = ax - tw
                else:
                    x0 = ax - tw / 2
                if uy > 0.1:
                    y0 = ay
                elif uy < -0.1:
                    y0 = ay - th
                else:
                    y0 = ay - th / 2
                box = (x0, y0, x0 + tw, y0 + th)
                own = (px - r - 2, py - r - 2, px + r + 2, py + r + 2)
                score = sum(_overlap(_inflate(box, 2), o) for o in placed)
                score += sum(_overlap(box, o) for o in obstacles if o != own)
                if not (plot[0] <= box[0] and box[2] <= plot[2] and plot[1] <= box[1] and box[3] <= plot[3]):
                    score += 5000
                score += level * 40 + oi * 0.5
                if best is None or score < best[0]:
                    best = (score, box, level, (ax, ay))
            if best and best[0] < 40 * (level + 1):
                break
        _, box, level, (ax, ay) = best
        placed.append(box)
        cx = (box[0] + box[2]) / 2
        anchor = "middle"
        tx = cx
        if level > 0:
            nx = min(max(px, box[0]), box[2])
            ny = min(max(py, box[1]), box[3])
            vx, vy = nx - px, ny - py
            dl = math.hypot(vx, vy) or 1
            leaders.append(f'<path class="hc-quad-leader" d="M{fmt(px + vx / dl * (r + 1))},{fmt(py + vy / dl * (r + 1))} '
                           f'L{fmt(nx)},{fmt(ny)}"/>')
        labels.append(_tspans(tx, box[1], lines, fs, fs * 1.25,
                              "hc-quad-label" + (" hc-quad-label--accent" if p["cls"] == "accent" else ""),
                              anchor=anchor, weight=weight))
    out.extend(leaders)
    for px, py, r, p in pts:
        out.append(f'<circle class="{_point_cls(p["cls"])}" cx="{fmt(px)}" cy="{fmt(py)}" r="{fmt(r)}"/>')
    out.extend(labels)
    # axes
    ax_s = 12.0
    ty = Y1 + 16
    if x_lo:
        out.append(f'<text class="hc-quad-pole" x="{fmt(X0)}" y="{fmt(ty)}" dominant-baseline="central" '
                   f'text-anchor="start">{esc(x_lo)}</text>')
    if x_hi:
        out.append(f'<text class="hc-quad-pole" x="{fmt(X1)}" y="{fmt(ty)}" dominant-baseline="central" '
                   f'text-anchor="end">{esc(x_hi)}</text>')
    if x_title:
        out.append(f'<text class="hc-axis-title" x="{fmt(mx)}" y="{fmt(ty + (18 if x_stack else 0))}" dominant-baseline="central" '
                   f'text-anchor="middle">{esc(x_title)}</text>')
    elif x_lo and x_hi:
        a = X0 + measure(x_lo, ax_s) + 10
        b = X1 - measure(x_hi, ax_s) - 10
        if b - a > 30:
            out.append(f'<path class="hc-quad-axis-arrow" d="M{fmt(a)},{fmt(ty)} H{fmt(b)} '
                       f'M{fmt(a + 5)},{fmt(ty - 4)} L{fmt(a)},{fmt(ty)} L{fmt(a + 5)},{fmt(ty + 4)} '
                       f'M{fmt(b - 5)},{fmt(ty - 4)} L{fmt(b)},{fmt(ty)} L{fmt(b - 5)},{fmt(ty + 4)}"/>')
    yx = X0 - 16
    rot = lambda x, y: f'transform="rotate(-90 {fmt(x)} {fmt(y)})"'  # noqa: E731
    if y_lo:
        out.append(f'<text class="hc-quad-pole" x="{fmt(yx)}" y="{fmt(Y1)}" dominant-baseline="central" '
                   f'text-anchor="start" {rot(yx, Y1)}>{esc(y_lo)}</text>')
    if y_hi:
        out.append(f'<text class="hc-quad-pole" x="{fmt(yx)}" y="{fmt(Y0)}" dominant-baseline="central" '
                   f'text-anchor="end" {rot(yx, Y0)}>{esc(y_hi)}</text>')
    if y_title:
        tx = yx - (18 if y_stack else 0)
        out.append(f'<text class="hc-axis-title" x="{fmt(tx)}" y="{fmt(my)}" dominant-baseline="central" '
                   f'text-anchor="middle" {rot(tx, my)}>{esc(y_title)}</text>')
    elif y_lo and y_hi:
        a = Y1 - measure(y_lo, ax_s) - 10
        b = Y0 + measure(y_hi, ax_s) + 10
        if a - b > 30:
            out.append(f'<path class="hc-quad-axis-arrow" d="M{fmt(yx)},{fmt(a)} V{fmt(b)} '
                       f'M{fmt(yx - 4)},{fmt(a - 5)} L{fmt(yx)},{fmt(a)} L{fmt(yx + 4)},{fmt(a - 5)} '
                       f'M{fmt(yx - 4)},{fmt(b + 5)} L{fmt(yx)},{fmt(b)} L{fmt(yx + 4)},{fmt(b + 5)}"/>')
    width = X1 + 8
    height = Y1 + (48 if x_stack else 30)
    return _wrap_svg(width, height, label, "hc-quadrant " + ("hc-quadrant--sm" if small else "hc-quadrant--lg"),
                     "".join(out))


def render_quadrant(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-quadrant title caption x="Low ← Effort → High" y=".." q1..q4> rows: label, x, y, class"""
    points: List[Dict] = []
    for raw in dedent_body(body).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        sep = "|" if "|" in line else ","
        cells = [c.strip() for c in line.split(sep)]
        if len(cells) < 3:
            ctx.warn(f"<hc-quadrant>: need 'label, x, y' in '{line}'")
            continue
        x, y = to_number(cells[1]), to_number(cells[2])
        if x is None or y is None:
            ctx.warn(f"<hc-quadrant>: x/y not numbers in '{line}'")
            continue
        if not (0 <= x <= 1 and 0 <= y <= 1):
            ctx.warn(f"<hc-quadrant>: x/y outside 0..1 in '{line}', clamped")
            x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
        x = min(max(x, 0.02), 0.98)
        y = min(max(y, 0.02), 0.98)
        points.append({"label": cells[0], "x": x, "y": y, "cls": cells[3].lower() if len(cells) > 3 else ""})
    label = attrs.get("alt") or attrs.get("title") or "Quadrant chart"
    lg = _quadrant_svg(points, attrs, False, label)
    sm = _quadrant_svg(points, attrs, True, label)
    return ctx.figure(_dual(ctx, lg, sm), attrs, kind="quadrant", default_alt=label)


# ---------------------------------------------------------------------------
# <hc-venn> 2-3 sets
# ---------------------------------------------------------------------------

def _venn_svg(sets: Dict[str, Dict], regions: Dict[str, str], small: bool, label: str) -> str:
    keys = sorted(sets)
    three = len(keys) == 3
    r = 104.0 if small else 128.0
    fs = 12.0 if small else 13.0
    lfs = 12.5 if small else 14.5
    lh = fs * 1.28
    out: List[str] = []
    centers: Dict[str, Tuple[float, float]] = {}
    if three:
        s = r * 1.1
        h = s * math.sqrt(3) / 2
        centers = {keys[0]: (-s / 2, -h / 3), keys[1]: (s / 2, -h / 3), keys[2]: (0.0, 2 * h / 3)}
    else:
        d = r * 1.15
        centers = {keys[0]: (-d / 2, 0.0), keys[1]: (d / 2, 0.0)}
    for i, k in enumerate(keys):
        cx, cy = centers[k]
        out.append(f'<circle class="hc-venn-set hc-venn-{i + 1}" cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}"/>')
    texts: List[str] = []
    ext = [1e9, 1e9, -1e9, -1e9]

    def grow(b: Box) -> None:
        ext[0], ext[1] = min(ext[0], b[0]), min(ext[1], b[1])
        ext[2], ext[3] = max(ext[2], b[2]), max(ext[3], b[3])

    for k in keys:
        cx, cy = centers[k]
        grow((cx - r, cy - r, cx + r, cy + r))

    def region_text(x: float, y: float, text: str, width: float, cls: str = "hc-venn-region") -> None:
        lines = wrap_text(text, max(width, 40), fs)
        texts.append(_tspans(x, y - len(lines) * lh / 2, lines, fs, lh, cls))

    gx = sum(c[0] for c in centers.values()) / len(centers)
    gy = sum(c[1] for c in centers.values()) / len(centers)
    for i, k in enumerate(keys):
        cx, cy = centers[k]
        info = sets[k]
        if three:
            ux, uy = cx - gx, cy - gy
            dl = math.hypot(ux, uy) or 1
            ux, uy = ux / dl, uy / dl
            push = 0.46 if small else 0.38
            ex, ey = cx + ux * r * push, cy + uy * r * push
            width = r * 0.95
        else:
            sgn = -1 if i == 0 else 1
            other = centers[keys[1 - i]][0]
            ex = ((cx + sgn * r) + (other + sgn * r)) / 2
            ey = cy
            width = abs(other - cx) - 24
        if small:
            # Phone: set label sits inside its own region, so the SVG stays narrow.
            llh = lfs * 1.25
            lab = wrap_text(info["label"], max(width, 40), lfs, 650)
            sub = wrap_text(info["text"], max(width, 40), fs) if info["text"] else []
            total = len(lab) * llh + (len(sub) * lh + 2 if sub else 0)
            top = ey - total / 2
            texts.append(_tspans(ex, top, lab, lfs, llh, f"hc-venn-label hc-venn-label-{i + 1}", weight=650))
            if sub:
                texts.append(_tspans(ex, top + len(lab) * llh + 2, sub, fs, lh, "hc-venn-region"))
            continue
        if info["text"]:
            region_text(ex, ey, info["text"], width)
        # set label outside the circle with a short leader
        if three:
            ang = {0: -135.0, 1: -45.0, 2: 90.0}[i]
        else:
            ang = -135.0 if i == 0 else -45.0
        a = math.radians(ang)
        px, py = cx + r * math.cos(a), cy + r * math.sin(a)
        qx, qy = cx + (r + 14) * math.cos(a), cy + (r + 14) * math.sin(a)
        lines = wrap_text(info["label"], 150 if small else 200, lfs, 650)
        tw = _lines_width(lines, lfs, 650)
        llh = lfs * 1.25
        if abs(math.cos(a)) < 0.2:
            anchor, tx, ty = "middle", qx, qy + 4
            box = (tx - tw / 2, ty, tx + tw / 2, ty + len(lines) * llh)
        else:
            anchor = "end" if math.cos(a) < 0 else "start"
            tx = qx - 4 if anchor == "end" else qx + 4
            ty = qy - len(lines) * llh + 4
            box = (tx - tw, ty, tx, ty + len(lines) * llh) if anchor == "end" else (tx, ty, tx + tw, ty + len(lines) * llh)
        out.append(f'<path class="hc-venn-leader hc-venn-{i + 1}" d="M{fmt(px)},{fmt(py)} L{fmt(qx)},{fmt(qy)}"/>')
        texts.append(_tspans(tx, ty, lines, lfs, llh, f"hc-venn-label hc-venn-label-{i + 1}", anchor=anchor,
                             weight=650))
        grow(box)
    # overlaps
    for key, text in regions.items():
        members = [k for k in keys if k in key]
        if len(members) == 2 and not three:
            x = (centers[keys[0]][0] + centers[keys[1]][0]) / 2
            region_text(x, 0.0, text, 2 * r - abs(centers[keys[1]][0] - centers[keys[0]][0]) - 16,
                        "hc-venn-region hc-venn-overlap")
        elif len(members) == 2:
            ax, ay = centers[members[0]]
            bx, by = centers[members[1]]
            mxp, myp = (ax + bx) / 2, (ay + by) / 2
            ux, uy = mxp - gx, myp - gy
            dl = math.hypot(ux, uy) or 1
            half = math.dist((ax, ay), (bx, by)) / 2
            outer = math.sqrt(max(r * r - half * half, 0))
            other = [k for k in keys if k not in members][0]
            inner = r - math.dist(centers[other], (mxp, myp))
            t = (outer + inner) / 2
            region_text(mxp + ux / dl * t, myp + uy / dl * t, text, r * 0.55, "hc-venn-region hc-venn-overlap")
        elif len(members) == 3:
            region_text(gx, gy, text, r * 0.5, "hc-venn-region hc-venn-overlap hc-venn-core")
    m = 10.0
    width = ext[2] - ext[0] + 2 * m
    height = ext[3] - ext[1] + 2 * m
    return _wrap_svg(width, height, label, "hc-venn " + ("hc-venn--sm" if small else "hc-venn--lg"),
                     "".join(out) + "".join(texts), dx=m - ext[0], dy=m - ext[1])


def render_venn(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-venn title caption> body: ``A: Label | only-A text``, ``A&B: overlap``, ``A&B&C: core``."""
    sets: Dict[str, Dict] = {}
    regions: Dict[str, str] = {}
    for raw in dedent_body(body).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Ca-c](?:\s*[&∩]\s*[A-Ca-c]){0,2})\s*:\s*(.+)$", line)
        if not m:
            ctx.warn(f"<hc-venn>: cannot parse line '{line}'")
            continue
        key = "".join(sorted(set(re.sub(r"[^A-Ca-c]", "", m.group(1)).upper())))
        if len(key) == 1:
            lab, _, txt = m.group(2).partition("|")
            sets[key] = {"label": lab.strip(), "text": txt.strip()}
        else:
            regions[key] = m.group(2).strip()
    if len(sets) not in (2, 3):
        ctx.warn(f"<hc-venn>: needs 2 or 3 sets (A:, B:, C:), got {len(sets)}")
        return ctx.figure('<p class="hc-empty">Venn needs two or three sets.</p>', attrs, kind="venn")
    for key in list(regions):
        if any(ch not in sets for ch in key):
            ctx.warn(f"<hc-venn>: region '{key}' names an undefined set, ignored")
            del regions[key]
    label = attrs.get("alt") or attrs.get("title") or "Venn diagram: " + ", ".join(s["label"] for s in sets.values())
    lg = _venn_svg(sets, regions, False, label)
    sm = _venn_svg(sets, regions, True, label)
    return ctx.figure(_dual(ctx, lg, sm), attrs, kind="venn", default_alt=label)
