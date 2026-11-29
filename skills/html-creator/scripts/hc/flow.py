"""<hc-flow> -- Mermaid-like flowcharts with a layered (Sugiyama) auto-layout.

Body DSL (one statement per line, ``%%`` starts a comment)::

    flowchart LR                      optional header, sets direction
    A[Rect]  B(Rounded)  C([Stadium])  D{Decision}  E((Circle))
    F[(Database)]  G{{Hexagon}}  H[[Subroutine]]  I>Flag]  J[/Lean/]
    K["Quoted label, may hold (brackets)"]
    L[Title | muted sub text]          second line via \\n or <br>
    A --> B          arrow             A --- B      no arrow
    A -.-> B         dashed            A ==> B      thick
    A --o B / A --x B  circle / cross head        A <--> B   both ends
    A ~~~ B          invisible (layout only)
    A -->|label| B   A -- label --> B  labels
    A --> B --> C    chains            A --> B & C  fan out / in
    class A,B accent|muted|good|warn|bad|ghost      or  A:::accent
    group G "Label": A B C             group box (also mermaid subgraph ... end)

Layout: cycle breaking (DFS back edges), longest-path layering with tightening,
dummy nodes for long edges, barycenter sweeps + transpose with group
contiguity, isotonic (PAVA) coordinate assignment that centers parents and
straightens chains, group boxes resolved against intruders, smooth bezier edge
routing through dummy lanes, collision-checked label pills, back edges routed
as outside loops. Pure standard library, deterministic.
"""

from __future__ import annotations

import heapq
import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .common import SEMANTIC, Context, dedent_body, esc, fmt, measure

T_SIZE = 14.0   # node title px (50-flow.css must match)
S_SIZE = 12.0   # node sub text px
E_SIZE = 12.0   # edge label px
G_SIZE = 12.0   # group label px
LINE_H = 1.3
FUDGE = 1.07    # measurement safety factor


# ---------------------------------------------------------------------------
# Inline sub/superscript in labels: x_i  x_{abc}  x^2  x^{t+1}; \_ is a literal _
# ---------------------------------------------------------------------------

_MARK = re.compile(r"\\([_^])|([_^])\{([^{}]*)\}|(?<=[^\s_^])([_^])([^\s{}\\_^])(?!\w)")
_WORDS = re.compile(r"(?:[^\s{]|\{[^}]*\})+")
SCRIPT_SCALE = 0.88  # SVGs may render at 88% of design width; keeps scripts >= 11px
SCRIPT_MIN = 12.5  # design px; survives the 0.88 min-width scale-down above 11px


def runs(text: str) -> List[Tuple[str, str]]:
    """Split a label line into (text, kind) runs; kind is '', 'sub' or 'sup'."""
    out: List[Tuple[str, str]] = []

    def add(t: str, kind: str) -> None:
        if not t:
            return
        if out and out[-1][1] == kind:
            out[-1] = (out[-1][0] + t, kind)
        else:
            out.append((t, kind))

    pos = 0
    for m in _MARK.finditer(text):
        add(text[pos:m.start()], "")
        if m.group(1):
            add(m.group(1), "")
        elif m.group(2):
            add(m.group(3), "sub" if m.group(2) == "_" else "sup")
        else:
            add(m.group(5), "sub" if m.group(4) == "_" else "sup")
        pos = m.end()
    add(text[pos:], "")
    return out


def plain(text: str) -> str:
    return "".join(t for t, _ in runs(text))


def _script_size(size: float) -> float:
    return max(size * SCRIPT_SCALE, SCRIPT_MIN)


def mmeasure(text: str, size: float, weight: int = 400) -> float:
    """measure() that understands sub/superscript markup."""
    return sum(measure(t, size if k == "" else _script_size(size), weight) for t, k in runs(text))


def mwrap(text: str, max_width: float, size: float, weight: int = 400) -> List[str]:
    """Greedy wrap on raw markup; brace groups never split."""
    lines: List[str] = []
    for para in text.split("\n"):
        words = _WORDS.findall(para)
        if not words:
            lines.append("")
            continue
        line = words[0]
        for word in words[1:]:
            trial = f"{line} {word}"
            if mmeasure(trial, size, weight) <= max_width:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def tspans(text: str, size: float) -> str:
    """SVG content for one label line, scripts as shifted, smaller tspans."""
    out = []
    shift = 0.0
    for t, k in runs(text):
        target = 0.3 * size if k == "sub" else -0.4 * size if k == "sup" else 0.0
        dy = target - shift
        shift = target
        attr = f' dy="{fmt(round(dy, 2))}"' if abs(dy) > 0.01 else ""
        if k:
            out.append(f'<tspan class="hc-flow-{k}"{attr} style="font-size:{fmt(round(_script_size(size), 2))}px">{esc(t)}</tspan>')
        elif attr:
            out.append(f"<tspan{attr}>{esc(t)}</tspan>")
        else:
            out.append(esc(t))
    return "".join(out)


# ---------------------------------------------------------------------------
# Model + parser
# ---------------------------------------------------------------------------


@dataclass
class FNode:
    id: str
    label: str
    shape: str = "rect"
    cls: str = ""
    seq: int = 0


@dataclass
class FEdge:
    src: str
    dst: str
    label: str = ""
    style: str = "solid"   # solid | dashed | thick | invisible
    head: str = "arrow"    # arrow | none | circle | cross
    tail: str = "none"     # none | arrow
    seq: int = 0


@dataclass
class FGroup:
    id: str
    label: str
    members: List[str] = field(default_factory=list)


class Graph:
    def __init__(self) -> None:
        self.nodes: Dict[str, FNode] = {}
        self.edges: List[FEdge] = []
        self.groups: List[FGroup] = []
        self.group_of: Dict[str, str] = {}
        self.direction: Optional[str] = None

    def node(self, nid: str, label: Optional[str] = None, shape: Optional[str] = None,
             cls: Optional[str] = None) -> None:
        n = self.nodes.get(nid)
        if n is None:
            n = FNode(nid, nid, seq=len(self.nodes))
            self.nodes[nid] = n
        if label is not None:
            n.label = label
        if shape is not None:
            n.shape = shape
        if cls:
            n.cls = cls

    def group(self, gid: str, label: str) -> FGroup:
        for g in self.groups:
            if g.id == gid:
                if label and label != gid:
                    g.label = label
                return g
        g = FGroup(gid, label or gid)
        self.groups.append(g)
        return g

    def assign(self, nid: str, gid: str) -> None:
        if nid in self.group_of:
            return
        self.group_of[nid] = gid
        for g in self.groups:
            if g.id == gid:
                g.members.append(nid)


_SHAPES = [("([", "])", "stadium"), ("((", "))", "circle"), ("[(", ")]", "db"),
           ("[[", "]]", "sub"), ("[/", "/]", "para"), ("{{", "}}", "hex"),
           ("[", "]", "rect"), ("(", ")", "round"), ("{", "}", "diamond"), (">", "]", "flag")]
_ID = re.compile(r"\s*(\w+)", re.UNICODE)
_CLS_SUFFIX = re.compile(r":::(\w+)")
_HEAD = r"(>|o(?=[\s&]|$)|x(?=[\s&]|$))?"
_OP_LABEL = re.compile(r"\s*(<?)(--|==|-\.)\s+(\S.*?)\s+(-{2,}|={2,}|\.+-)" + _HEAD)
_OP = re.compile(r"\s*(<?)(~{3,}|-{2,}|={2,}|-\.+-|-\.+(?=>))" + _HEAD)
_PIPE = re.compile(r"\s*\|([^|]*)\|")
_HEADER = re.compile(r"^(?:flowchart|graph)\b\s*(\w+)?\s*$", re.I)
_CLASS = re.compile(r"^class\s+([\w,\s]+?)\s+(\w+)\s*$", re.I)
_GROUP = re.compile(r"""^group\s+(\w+)\s*(?:"([^"]*)"|'([^']*)'|\[([^\]]*)\])?\s*:\s*(.*)$""", re.I)
_SUBGRAPH = re.compile(r"^subgraph\b\s*(.*)$", re.I)
_IGNORE = re.compile(r"^(classDef|style|linkStyle|click|direction|accTitle|accDescr)\b", re.I)


def _slug(text: str) -> str:
    return re.sub(r"\W+", "_", text.strip()).strip("_") or "group"


def _find_close(s: str, start: int, op: str, cl: str) -> int:
    """Index of the closing token. Single-char brackets honor nesting."""
    if len(op) == 1 and len(cl) == 1 and op != ">":
        depth = 1
        for i in range(start, len(s)):
            if s[i] == op:
                depth += 1
            elif s[i] == cl:
                depth -= 1
                if depth == 0:
                    return i
        return -1
    return s.find(cl, start)


def _parse_ref(s: str, pos: int, out: list) -> Optional[int]:
    m = _ID.match(s, pos)
    if not m:
        return None
    nid, pos = m.group(1), m.end()
    label = shape = None
    for op, cl, sh in _SHAPES:
        if s.startswith(op, pos):
            start = pos + len(op)
            j = start
            while j < len(s) and s[j] == " ":
                j += 1
            if j < len(s) and s[j] == '"':
                q = s.find('"', j + 1)
                if q < 0:
                    return None
                k = q + 1
                while k < len(s) and s[k] == " ":
                    k += 1
                if not s.startswith(cl, k):
                    return None
                label, pos = s[j + 1:q], k + len(cl)
            else:
                end = _find_close(s, start, op, cl)
                if end < 0:
                    return None
                label, pos = s[start:end].strip(), end + len(cl)
            shape = sh
            break
    cls = None
    m2 = _CLS_SUFFIX.match(s, pos)
    if m2:
        cls, pos = m2.group(1), m2.end()
    out.append((nid, label, shape, cls))
    return pos


def _parse_refs(s: str, pos: int, out: list) -> Optional[Tuple[List[str], int]]:
    ids: List[str] = []
    while True:
        p = _parse_ref(s, pos, out)
        if p is None:
            return None
        ids.append(out[-1][0])
        pos = p
        m = re.compile(r"\s*&").match(s, pos)
        if not m:
            return ids, pos
        pos = m.end()


def _parse_op(s: str, pos: int) -> Optional[Tuple[dict, int]]:
    m = _OP_LABEL.match(s, pos)
    label = ""
    if m:
        tail, body, label, head = m.group(1), m.group(2), m.group(3), m.group(5)
        pos = m.end()
    else:
        m = _OP.match(s, pos)
        if not m:
            return None
        tail, body, head = m.group(1), m.group(2), m.group(3)
        pos = m.end()
        p = _PIPE.match(s, pos)
        if p:
            label, pos = p.group(1).strip(), p.end()
    if "~" in body:
        style = "invisible"
    elif "=" in body:
        style = "thick"
    elif "." in body:
        style = "dashed"
    else:
        style = "solid"
    hd = {">": "arrow", "o": "circle", "x": "cross"}.get(head or "", "none")
    tl = "arrow" if tail == "<" else "none"
    return {"label": label.strip().strip('"'), "style": style, "head": hd, "tail": tl}, pos


def parse(body: str, ctx: Context) -> Graph:
    g = Graph()
    stack: List[str] = []
    for lineno, raw in enumerate(body.splitlines(), 1):
        line = raw.split("%%", 1)[0].strip().rstrip(";").strip()
        if not line:
            continue
        m = _HEADER.match(line)
        if m:
            if m.group(1):
                g.direction = m.group(1).upper()
            continue
        if _IGNORE.match(line):
            continue
        if line.lower() == "end":
            if stack:
                stack.pop()
            else:
                ctx.warn(f"hc-flow line {lineno}: 'end' without subgraph")
            continue
        m = _SUBGRAPH.match(line)
        if m:
            rest = m.group(1).strip()
            mm = re.match(r'^(\w+)\s*\[\s*"?(.*?)"?\s*\]$', rest)
            if mm:
                gid, lab = mm.group(1), mm.group(2)
            elif re.match(r"^\w+$", rest):
                gid, lab = rest, rest
            else:
                lab = rest.strip('"')
                gid = _slug(lab)
            if stack:
                ctx.warn(f"hc-flow line {lineno}: nested subgraph '{gid}' flattened")
            g.group(gid, lab)
            stack.append(gid)
            continue
        m = _CLASS.match(line)
        if m:
            cls = m.group(2).lower()
            if cls not in SEMANTIC:
                ctx.warn(f"hc-flow line {lineno}: unknown class '{cls}' (use {', '.join(SEMANTIC)})")
                continue
            for nid in re.split(r"[,\s]+", m.group(1).strip()):
                if nid:
                    g.node(nid, cls=cls)
            continue
        m = _GROUP.match(line)
        if m:
            gid = m.group(1)
            lab = next((x for x in m.group(2, 3, 4) if x is not None), gid)
            grp = g.group(gid, lab)
            for nid in re.split(r"[,\s]+", m.group(5).strip()):
                if not nid:
                    continue
                if not re.match(r"^\w+$", nid):
                    ctx.warn(f"hc-flow line {lineno}: bad group member '{nid}'")
                    continue
                g.node(nid)
                if nid in g.group_of and g.group_of[nid] != gid:
                    ctx.warn(f"hc-flow line {lineno}: '{nid}' already in group '{g.group_of[nid]}'")
                    continue
                g.assign(nid, grp.id)
            continue
        # statement: chain of node groups joined by edge operators
        specs: list = []
        edges: list = []
        res = _parse_refs(line, 0, specs)
        ok = res is not None
        if ok:
            left, pos = res
            while True:
                if not line[pos:].strip():
                    break
                op = _parse_op(line, pos)
                if op is None:
                    ok = False
                    break
                info, pos = op
                res = _parse_refs(line, pos, specs)
                if res is None:
                    ok = False
                    break
                right, pos = res
                for a in left:
                    for b in right:
                        edges.append((a, b, info))
                left = right
        if not ok:
            ctx.warn(f"hc-flow line {lineno}: cannot parse {raw.strip()!r}; skipped")
            continue
        for nid, label, shape, cls in specs:
            if cls and cls.lower() not in SEMANTIC:
                ctx.warn(f"hc-flow line {lineno}: unknown class '{cls}'")
                cls = None
            g.node(nid, label, shape, cls.lower() if cls else None)
            if stack:
                g.assign(nid, stack[-1])
        for a, b, info in edges:
            g.edges.append(FEdge(a, b, seq=len(g.edges), **info))
    if stack:
        ctx.warn("hc-flow: subgraph without 'end'")
    g.groups = [grp for grp in g.groups if grp.members]
    return g


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------


@dataclass
class Box:
    w: float
    h: float
    tlines: List[str]
    slines: List[str]
    strong: bool
    dx: float = 0.0
    dy: float = 0.0


def split_label(raw: str) -> Tuple[str, str]:
    t = raw.replace("\\n", "\n")
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</?[a-zA-Z][^>]*>", "", t)
    if "|" in t:
        a, b = t.split("|", 1)
        return a.strip(), b.strip()
    return t.strip(), ""


def _measure_node(n: FNode, wrap: float, compact: bool = False) -> Box:
    title, sub = split_label(n.label)
    sh = n.shape
    ww = wrap * {"diamond": 0.7, "circle": 0.6, "hex": 0.9}.get(sh, 1.0)
    strong = bool(sub)
    weight = 600 if strong else 500
    tl = mwrap(title, ww, T_SIZE, weight) if title else []
    sl = mwrap(sub, ww, S_SIZE) if sub else []
    widths = [mmeasure(x, T_SIZE, weight) * FUDGE for x in tl] + [mmeasure(x, S_SIZE) * FUDGE for x in sl]
    tw = max(widths + [0.0])
    th = len(tl) * T_SIZE * LINE_H + ((len(sl) * S_SIZE * LINE_H + (3 if tl else 0)) if sl else 0)
    px, py = (11.0, 9.0) if compact else (16.0, 11.0)
    dx = dy = 0.0
    h = th + 2 * py
    w = tw + 2 * px
    if sh == "diamond":
        if compact:  # near-square diamond: least width for the text it holds
            h = 2 * (th + 5)
            w = max(2 * tw + 12, h * 1.2)
        else:
            h = th + 2 * py + min(tw * 0.28, 30) + 6
            w = tw / max(0.32, 1 - (th + 6) / h) + 18
            w = max(w, h * 1.35)
    elif sh == "circle":
        w = h = max(math.hypot(tw, th) + 14, 52)
    elif sh == "stadium":
        w = tw + h + 4
    elif sh == "hex":
        w = tw + 2 * px + h * 0.5
    elif sh == "para":
        w = tw + 2 * px + h * 0.5
    elif sh == "db":
        h = th + 2 * py + 14
        dy = 4
    elif sh == "sub":
        w = tw + 2 * px + 16
    elif sh == "flag":
        w = tw + 2 * px + 12
        dx = 5
    if sh != "circle":
        w = max(w, 60.0 if compact else 76.0)
        h = max(h, 40.0)
    w = math.ceil(w / 2) * 2
    h = math.ceil(h / 2) * 2
    return Box(w, h, tl, sl, strong, dx, dy)


def _label_size(text: str, max_w: float = 132.0) -> Tuple[List[str], float, float]:
    lines = mwrap(text, max_w, E_SIZE)
    w = max(mmeasure(x, E_SIZE) * FUDGE for x in lines) + 14
    h = len(lines) * E_SIZE * LINE_H + 7
    return lines, math.ceil(w), math.ceil(h)


def _group_label_w(label: str) -> float:
    up = plain(label).upper()
    return measure(up, G_SIZE, 700) * FUDGE + 0.72 * len(up) + 24


def _group_lines(label: str, max_w: Optional[float]) -> List[str]:
    """Group header lines; wraps only when ``max_w`` is given (phone layout)."""
    text = " ".join(plain(label).split())
    if max_w is None:
        return [text]
    lines: List[str] = []
    for word in text.split(" "):
        if lines and _group_label_w(lines[-1] + " " + word) - 24 <= max_w:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines or [text]


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


class _N:
    __slots__ = ("id", "real", "cw", "rs", "group", "rank", "u", "v", "box", "node")

    def __init__(self, nid: str, real: bool, cw: float = 0.0, rs: float = 0.0,
                 group: Optional[str] = None) -> None:
        self.id, self.real, self.cw, self.rs, self.group = nid, real, cw, rs, group
        self.rank = 0
        self.u = 0.0
        self.v = 0.0
        self.box: Optional[Box] = None
        self.node: Optional[FNode] = None


def _pava(t: List[float], w: List[float]) -> List[float]:
    """Weighted isotonic regression: non-decreasing y minimizing sum w (y - t)^2."""
    blocks: List[List[float]] = []
    for ti, wi in zip(t, w):
        blocks.append([ti, wi, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, w2, c2 = blocks.pop()
            v1, w1, c1 = blocks.pop()
            ww = w1 + w2
            blocks.append([(v1 * w1 + v2 * w2) / ww, ww, c1 + c2])
    out: List[float] = []
    for val, _, cnt in blocks:
        out.extend([val] * int(cnt))
    return out


def _reach(n: _N, lr: bool, side: str, off: float) -> float:
    """Distance from node center to its border in abstract direction ``side``
    ('+v', '-v', '+u', '-u') at perpendicular offset ``off``."""
    b = n.box
    assert b is not None
    w, h = b.w, b.h
    # map abstract side to screen axis: vertical (top/bottom) or horizontal
    vertical = (side[1] == "v") != lr
    half_along = h / 2 if vertical else w / 2
    half_across = w / 2 if vertical else h / 2
    o = min(abs(off), half_across * 0.98)
    sh = n.node.shape if n.node else "rect"
    if sh == "diamond":
        return half_along * (1 - o / half_across)
    if sh == "circle":
        r = w / 2
        return math.sqrt(max(r * r - o * o, 0))
    if sh == "stadium" and not vertical:
        r = h / 2
        return w / 2 - r + math.sqrt(max(r * r - o * o, 0))
    if sh == "hex" and not vertical:
        return w / 2 - (h / 4) * (o / (h / 2))
    if sh == "db" and vertical:
        ry = 7.0
        return h / 2 - ry + ry * math.sqrt(max(1 - (o / (w / 2)) ** 2, 0))
    if sh == "flag" and not vertical:
        screen_left = (side == "-v") if lr else (side == "-u")
        if screen_left:
            return w / 2 - 12 * (1 - o / (h / 2))
    if sh == "para" and not vertical:
        return w / 2 - h * 0.125
    return half_along


Pt = Tuple[float, float]


def _ortho(points: List[Pt], radius: float = 12.0) -> list:
    """Orthogonal polyline -> segments with rounded corners."""
    pts = [points[0]]
    for p in points[1:]:
        if abs(p[0] - pts[-1][0]) > 0.01 or abs(p[1] - pts[-1][1]) > 0.01:
            pts.append(p)
    segs: list = [("M", pts[0])]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        l1 = math.hypot(b[0] - a[0], b[1] - a[1])
        l2 = math.hypot(c[0] - b[0], c[1] - b[1])
        r = min(radius, l1 / 2 if i > 1 else l1, l2 / 2 if i < len(pts) - 2 else l2)
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        p1 = (b[0] + (a[0] - b[0]) * r / l1, b[1] + (a[1] - b[1]) * r / l1)
        p2 = (b[0] + (c[0] - b[0]) * r / l2, b[1] + (c[1] - b[1]) * r / l2)
        segs.append(("L", p1))
        segs.append(("Q", b, p2))
    segs.append(("L", pts[-1]))
    return segs


def _seg_point(start: Pt, seg: tuple, t: float) -> Pt:
    kind = seg[0]
    if kind == "L":
        p = seg[1]
        return (start[0] + (p[0] - start[0]) * t, start[1] + (p[1] - start[1]) * t)
    if kind == "Q":
        c, p = seg[1], seg[2]
        a = (1 - t) ** 2
        b = 2 * (1 - t) * t
        d = t * t
        return (a * start[0] + b * c[0] + d * p[0], a * start[1] + b * c[1] + d * p[1])
    c1, c2, p = seg[1], seg[2], seg[3]
    a = (1 - t) ** 3
    b = 3 * (1 - t) ** 2 * t
    c = 3 * (1 - t) * t * t
    d = t ** 3
    return (a * start[0] + b * c1[0] + c * c2[0] + d * p[0],
            a * start[1] + b * c1[1] + c * c2[1] + d * p[1])


def _overlap(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    return ix * iy if ix > 0 and iy > 0 else 0.0


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


@dataclass
class _Edge:
    edge: FEdge
    segs: list
    label: Optional[Tuple[float, float, List[str], float, float]] = None  # screen cx, cy, lines, w, h
    back: bool = False


@dataclass
class _Geo:
    lr: bool
    nodes: List[_N]
    edges: List[_Edge]
    groups: List[Tuple[FGroup, Tuple[float, float, float, float], Tuple[float, str], List[str]]]  # rect, label x/anchor, lines
    bounds: Tuple[float, float, float, float]


ARROW = {"arrow": 7.2, "circle": 6.5, "cross": 6.0, "none": 0.0}


def _al(e: FEdge, which: str) -> float:
    kind = e.head if which == "head" else e.tail
    a = ARROW.get(kind, 0.0)
    if e.style == "thick" and kind == "arrow":
        a = 9.6
    return a


def _layout(g: Graph, direction: str, wrap: float, compact: bool) -> _Geo:
    lr = direction == "LR"
    node_gap = 16.0 if compact else (26.0 if lr else 30.0)
    rank_gap = 40.0 if compact else (56.0 if lr else 50.0)
    PAD = 10.0 if compact else 14.0
    HEAD = 26.0

    L: Dict[str, _N] = {}
    for nid, fn in g.nodes.items():
        b = _measure_node(fn, wrap, compact)
        cw, rs = (b.h, b.w) if lr else (b.w, b.h)
        n = _N(nid, True, cw, rs, g.group_of.get(nid))
        n.box, n.node = b, fn
        L[nid] = n
    ids = list(g.nodes)
    seq = {nid: i for i, nid in enumerate(ids)}
    E = g.edges
    glines: Dict[str, List[str]] = {}
    for grp in g.groups:
        widest = max(L[m].box.w for m in grp.members if m in L)  # type: ignore[union-attr]
        glines[grp.id] = _group_lines(grp.label, max(widest, 132.0) if compact else None)
    ghead = {k: HEAD + 15.0 * (len(v) - 1) for k, v in glines.items()}
    glabel_w = {k: max(_group_label_w(x) for x in v) for k, v in glines.items()}

    # ---- 1. cycle breaking (DFS from sources, declaration order) ----------
    adj: Dict[str, List[int]] = {n: [] for n in ids}
    indeg0: Dict[str, int] = {n: 0 for n in ids}
    for i, e in enumerate(E):
        if e.src != e.dst:
            adj[e.src].append(i)
            indeg0[e.dst] += 1
    roots = [n for n in ids if indeg0[n] == 0] + [n for n in ids if indeg0[n] > 0]
    state: Dict[str, int] = {}
    back: set = set()
    for r in roots:
        if state.get(r):
            continue
        state[r] = 1
        stack = [(r, iter(adj[r]))]
        while stack:
            n, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[n] = 2
                stack.pop()
                continue
            t = E[nxt].dst
            st = state.get(t, 0)
            if st == 1:
                back.add(nxt)
            elif st == 0:
                state[t] = 1
                stack.append((t, iter(adj[t])))
    selfs = [i for i, e in enumerate(E) if e.src == e.dst]
    fwd = [i for i, e in enumerate(E) if e.src != e.dst and i not in back]
    backs = [i for i in range(len(E)) if i in back]
    backs_drawn = [i for i in backs if E[i].style != "invisible"]

    # ---- 2. layering: longest path + tightening ---------------------------
    succ: Dict[str, List[str]] = {n: [] for n in ids}
    pred: Dict[str, List[str]] = {n: [] for n in ids}
    for i in fwd:
        succ[E[i].src].append(E[i].dst)
        pred[E[i].dst].append(E[i].src)
    for i in backs:
        succ[E[i].dst].append(E[i].src)
        pred[E[i].src].append(E[i].dst)
    indeg = {n: len(pred[n]) for n in ids}
    heap = [(seq[n], n) for n in ids if indeg[n] == 0]
    heapq.heapify(heap)
    topo: List[str] = []
    while heap:
        _, n = heapq.heappop(heap)
        topo.append(n)
        for s in succ[n]:
            indeg[s] -= 1
            if indeg[s] == 0:
                heapq.heappush(heap, (seq[s], s))
    if len(topo) < len(ids):  # should not happen; be safe
        topo += [n for n in ids if n not in set(topo)]
    rank: Dict[str, int] = {}
    for n in topo:
        rank[n] = max((rank.get(p, 0) + 1 for p in pred[n]), default=0)
    for _ in range(3):
        for n in reversed(topo):
            if succ[n] and len(succ[n]) > len(pred[n]):
                want = min(rank[s] for s in succ[n]) - 1
                lb = max((rank[p] + 1 for p in pred[n]), default=0)
                if want > rank[n] and want >= lb:
                    rank[n] = want
    lo = min(rank.values())
    for n in ids:
        L[n].rank = rank[n] - lo
    R = max(L[n].rank for n in ids) + 1

    # ---- 3. dummy nodes -----------------------------------------------------
    chain: Dict[int, List[str]] = {}
    down: Dict[str, List[Tuple[str, float]]] = {n: [] for n in ids}
    up: Dict[str, List[Tuple[str, float]]] = {n: [] for n in ids}
    outdeg = {n: 0 for n in ids}
    indegf = {n: 0 for n in ids}
    for i in fwd:
        outdeg[E[i].src] += 1
        indegf[E[i].dst] += 1
    for i in fwd:
        a, b = E[i].src, E[i].dst
        ga, gb = L[a].group, L[b].group
        grp = ga if ga is not None and ga == gb else None
        ch = [a]
        for r in range(L[a].rank + 1, L[b].rank):
            did = f"\x00d{i}_{r}"
            d = _N(did, False, 0.0, 0.0, grp)
            d.rank = r
            L[did] = d
            down[did], up[did] = [], []
            ch.append(did)
        ch.append(b)
        chain[i] = ch
        for x, y in zip(ch, ch[1:]):
            X, Y = L[x], L[y]
            if not X.real and not Y.real:
                w = 8.0
            elif not X.real or not Y.real:
                w = 2.0
            elif outdeg[x] == 1 and indegf[y] == 1:
                w = 3.0
            else:
                w = 1.0
            down[x].append((y, w))
            up[y].append((x, w))

    layers: List[List[str]] = [[] for _ in range(R)]
    seen: set = set()

    def visit(n0: str) -> None:
        st = [n0]
        while st:
            n = st.pop()
            if n in seen:
                continue
            seen.add(n)
            layers[L[n].rank].append(n)
            for m, _ in reversed(down[n]):
                if m not in seen:
                    st.append(m)

    for n in sorted(ids, key=lambda x: (L[x].rank, seq[x])):
        if n not in seen and not up[n]:
            visit(n)
    for n in ids:
        if n not in seen:
            visit(n)
    for nid in L:
        if nid not in seen:
            layers[L[nid].rank].append(nid)
            seen.add(nid)

    # ---- 4. crossing reduction --------------------------------------------
    pos: Dict[str, int] = {}

    def reindex(r: int) -> None:
        for i, n in enumerate(layers[r]):
            pos[n] = i

    for r in range(R):
        reindex(r)
    gids = [grp.id for grp in g.groups]

    def group_order() -> Dict[str, float]:
        acc: Dict[str, List[float]] = {k: [] for k in gids}
        for lay in layers:
            span = max(len(lay) - 1, 1)
            for n in lay:
                if L[n].group is not None:
                    acc[L[n].group].append(pos[n] / span)
        return {k: (sum(v) / len(v) if v else 0.0) for k, v in acc.items()}

    gkey = group_order()

    def arrange(r: int, keys: Dict[str, float]) -> None:
        lay = layers[r]
        blocks: List[Tuple[float, int, List[str], Optional[str]]] = []
        gmem: Dict[str, List[str]] = {}
        for n in lay:
            gg = L[n].group
            if gg is None:
                blocks.append((keys[n], pos[n], [n], None))
            else:
                gmem.setdefault(gg, []).append(n)
        for gg, mem in gmem.items():
            mem.sort(key=lambda x: (keys[x], pos[x]))
            blocks.append((sum(keys[x] for x in mem) / len(mem), min(pos[x] for x in mem), mem, gg))
        blocks.sort(key=lambda b: (b[0], b[1]))
        slots = [i for i, b in enumerate(blocks) if b[3] is not None]
        gb = sorted((b for b in blocks if b[3] is not None), key=lambda b: (gkey.get(b[3], 0), b[0]))
        for i, b in zip(slots, gb):
            blocks[i] = b
        layers[r] = [n for b in blocks for n in b[2]]
        reindex(r)

    def crossings(r: int) -> int:
        if r < 0 or r >= R - 1:
            return 0
        es = [(pos[a], pos[b]) for a in layers[r] for b, _ in down[a]]
        c = 0
        for i in range(len(es)):
            a1, b1 = es[i]
            for j in range(i + 1, len(es)):
                a2, b2 = es[j]
                if (a1 - a2) * (b1 - b2) < 0:
                    c += 1
        return c

    def total() -> int:
        return sum(crossings(r) for r in range(R - 1))

    def sweep(downward: bool) -> None:
        rng = range(1, R) if downward else range(R - 2, -1, -1)
        for r in rng:
            keys = {}
            for n in layers[r]:
                nb = up[n] if downward else down[n]
                if nb:
                    keys[n] = sum(pos[m] * w for m, w in nb) / sum(w for _, w in nb)
                else:
                    keys[n] = float(pos[n])
            arrange(r, keys)

    def transpose() -> None:
        for _ in range(4):
            improved = False
            for r in range(R):
                lay = layers[r]
                for i in range(len(lay) - 1):
                    a, b = lay[i], lay[i + 1]
                    if L[a].group != L[b].group:
                        continue
                    before = crossings(r - 1) + crossings(r)
                    lay[i], lay[i + 1] = b, a
                    pos[a], pos[b] = i + 1, i
                    after = crossings(r - 1) + crossings(r)
                    if after < before:
                        improved = True
                    else:
                        lay[i], lay[i + 1] = a, b
                        pos[a], pos[b] = i, i + 1
            if not improved:
                break

    for r in range(R):
        arrange(r, {n: float(pos[n]) for n in layers[r]})
    best = [list(x) for x in layers]
    best_c = total()
    for it in range(20):
        if best_c == 0:
            break
        sweep(it % 2 == 0)
        transpose()
        gkey = group_order()
        c = total()
        if c < best_c:
            best_c, best = c, [list(x) for x in layers]
    layers = best
    for r in range(R):
        reindex(r)

    # ---- 5. cross-axis coordinates (isotonic regression sweeps) -----------
    def sep(a: str, b: str) -> float:
        A, B = L[a], L[b]
        if A.real and B.real:
            gap = node_gap
        elif A.real or B.real:
            gap = node_gap * 0.6
        else:
            gap = 12.0
        if A.group != B.group:
            if A.group:
                gap += PAD
            if B.group:
                gap += PAD + (ghead[B.group] if lr else 0)
            if A.group and B.group:
                gap += 10
        return (A.cw + B.cw) / 2 + gap

    for r in range(R):
        x = 0.0
        for i, n in enumerate(layers[r]):
            if i:
                x += sep(layers[r][i - 1], n)
            L[n].u = x

    def place(r: int, mode: str) -> None:
        lay = layers[r]
        if not lay:
            return
        d: List[float] = []
        w: List[float] = []
        for n in lay:
            nb = (up[n] if mode == "up" else down[n] if mode == "down" else up[n] + down[n])
            if not nb:
                nb = up[n] + down[n]
                if nb:
                    d.append(sum(L[m].u * wt for m, wt in nb) / sum(wt for _, wt in nb))
                    w.append(0.3)
                else:
                    d.append(L[n].u)
                    w.append(0.2)
            else:
                d.append(sum(L[m].u * wt for m, wt in nb) / sum(wt for _, wt in nb))
                w.append(sum(wt for _, wt in nb))
        off = [0.0]
        for i in range(1, len(lay)):
            off.append(off[-1] + sep(lay[i - 1], lay[i]))
        y = _pava([d[i] - off[i] for i in range(len(lay))], w)
        for i, n in enumerate(lay):
            L[n].u = y[i] + off[i]

    for _ in range(8):
        for r in range(1, R):
            place(r, "up")
        for r in range(R - 2, -1, -1):
            place(r, "down")
    for _ in range(3):
        for r in range(R):
            place(r, "both")
        for r in range(R - 1, -1, -1):
            place(r, "both")

    # ---- 6. group boxes vs intruders --------------------------------------
    gmembers: Dict[str, List[str]] = {k: [] for k in gids}
    for nid, n in L.items():
        if n.group is not None:
            gmembers[n.group].append(nid)
    gspan = {k: (min(L[m].rank for m in v), max(L[m].rank for m in v)) for k, v in gmembers.items()}

    def grect_u(k: str) -> Tuple[float, float]:
        mem = gmembers[k]
        u0 = min(L[m].u - L[m].cw / 2 for m in mem) - PAD - (ghead[k] if lr else 0)
        u1 = max(L[m].u + L[m].cw / 2 for m in mem) + PAD
        if not lr:
            u1 = max(u1, u0 + glabel_w[k])
        return u0, u1

    def interval(n: str) -> Tuple[float, float]:
        """Feasible u range for ``n`` given its current layer neighbours."""
        lay = layers[L[n].rank]
        i = pos[n]
        lo = L[lay[i - 1]].u + sep(lay[i - 1], n) if i > 0 else -1e18
        hi = L[lay[i + 1]].u - sep(n, lay[i + 1]) if i < len(lay) - 1 else 1e18
        return lo, hi

    def groups_ok(n: str, nu: float) -> bool:
        if not gids:
            return True
        N = L[n]
        for k in gids:
            r0, r1 = gspan[k]
            if not r0 <= N.rank <= r1:
                continue
            u0, u1 = grect_u(k)
            if N.group == k:
                if nu - N.cw / 2 < u0 + PAD + (ghead[k] if lr else 0) - 0.5 or nu + N.cw / 2 > u1 - PAD + 0.5:
                    return False
            elif nu + N.cw / 2 + 12 > u0 and nu - N.cw / 2 - 12 < u1:
                return False
        return True

    def try_move(n: str, nu: float, check_groups: bool) -> bool:
        lo, hi = interval(n)
        if lo - 0.01 <= nu <= hi + 0.01 and (not check_groups or groups_ok(n, nu)):
            L[n].u = nu
            return True
        return False

    def straighten(check_groups: bool) -> None:
        # long edges: put every dummy of a chain on one vertical line
        for i in fwd:
            ds = [d for d in chain[i] if not L[d].real]
            if len(ds) < 2:
                continue
            lo, hi = -1e18, 1e18
            for d in ds:
                a, b = interval(d)
                lo, hi = max(lo, a), min(hi, b)
            if lo > hi:
                continue
            target = min(max(sorted(L[d].u for d in ds)[len(ds) // 2], lo), hi)
            if check_groups and not all(groups_ok(d, target) for d in ds):
                continue
            for d in ds:
                L[d].u = target
        # chain links and middle children of odd fans: align child under parent
        locked = set()
        for r in range(1, R):
            for n in layers[r]:
                ups = sorted((m for m, _ in up[n]), key=lambda m: pos[m])
                if len(ups) % 2 == 0:
                    continue
                m = ups[len(ups) // 2]
                downs = sorted((x for x, _ in down[m]), key=lambda x: pos[x])
                if len(downs) % 2 == 0 or downs[len(downs) // 2] != n:
                    continue
                if abs(L[n].u - L[m].u) < 0.01 or try_move(n, L[m].u, check_groups):
                    locked.add(n)
        for r in range(R - 2, -1, -1):
            for n in layers[r]:
                if n in locked or up[n]:
                    continue
                downs = sorted((x for x, _ in down[n]), key=lambda x: pos[x])
                if len(downs) % 2 == 1:
                    try_move(n, L[downs[len(downs) // 2]].u, check_groups)

    straighten(False)

    def resolve_groups() -> bool:
        moved = False
        for k in gids:
            r0, r1 = gspan[k]
            for r in range(r0, r1 + 1):
                lay = layers[r]
                u0, u1 = grect_u(k)
                midx = [i for i, n in enumerate(lay) if L[n].group == k]
                for idx, n in enumerate(lay):
                    N = L[n]
                    if N.group == k:
                        continue
                    clear = 12.0 + (PAD + 4 if N.group else 0)
                    if N.group and lr:
                        clear += ghead[N.group]
                    a0, a1 = N.u - N.cw / 2 - clear, N.u + N.cw / 2 + clear
                    if a1 > u0 + 0.5 and a0 < u1 - 0.5:
                        after = (idx > midx[-1]) if midx else (N.u >= (u0 + u1) / 2)
                        if after:
                            delta = u1 - a0
                            for m in lay[idx:]:
                                L[m].u += delta
                        else:
                            delta = a1 - u0
                            for m in lay[:idx + 1]:
                                L[m].u -= delta
                        moved = True
                        u0, u1 = grect_u(k)
        # box against box: groups whose rank spans overlap must not overlap across
        for a_i, ka in enumerate(gids):
            for kb in gids[a_i + 1:]:
                (ra0, ra1), (rb0, rb1) = gspan[ka], gspan[kb]
                if ra1 < rb0 or rb1 < ra0:
                    continue
                ua, ub = grect_u(ka), grect_u(kb)
                if ua[1] + 12 <= ub[0] or ub[1] + 12 <= ua[0]:
                    continue
                first, second = (ka, kb) if (ua[0] + ua[1]) <= (ub[0] + ub[1]) else (kb, ka)
                f1 = grect_u(first)[1]
                s0 = grect_u(second)[0]
                delta = f1 + 12 - s0
                r0, r1 = gspan[second]
                for r in range(r0, r1 + 1):
                    lay = layers[r]
                    idx = next((i for i, n in enumerate(lay) if L[n].group == second), None)
                    if idx is None:
                        idx = next((i for i, n in enumerate(lay) if L[n].u >= s0 and L[n].group != first), len(lay))
                    for m in lay[idx:]:
                        L[m].u += delta
                moved = True
        return moved

    if gids:
        for _ in range(40):
            if not resolve_groups():
                break
        straighten(True)

    # ---- 7. rank-axis coordinates -----------------------------------------
    thick = [0.0] * R
    for nid, n in L.items():
        if n.real:
            thick[n.rank] = max(thick[n.rank], n.rs)
    labels: Dict[int, Tuple[List[str], float, float]] = {}
    for i, e in enumerate(E):
        if e.label and e.style != "invisible":
            labels[i] = _label_size(e.label, (80.0 if i in back else 92.0) if compact else 132.0)
    gap = [rank_gap] * max(R - 1, 0)
    for r in range(R - 1):
        ls = [labels[i] for i in fwd if i in labels and L[E[i].src].rank == r]
        if ls:
            if lr:
                need = 7.2 + 18 + max(x[1] for x in ls) + 18
            else:
                rows = min(len(ls), 2)
                need = 7.2 + 12 + rows * (max(x[2] for x in ls) + 4) + 12
            gap[r] = max(gap[r], need)
        end_pad = max([PAD for k in gids if gspan[k][1] == r] + [0])
        start_pad = max([PAD + (0 if lr else ghead[k]) for k in gids if gspan[k][0] == r + 1] + [0])
        gap[r] += end_pad + start_pad

    def assign_v() -> None:
        v = 0.0
        for r in range(R):
            if r:
                v += thick[r - 1] / 2 + gap[r - 1] + thick[r] / 2
            for n in layers[r]:
                L[n].v = v
    assign_v()

    def grect(k: str) -> Tuple[float, float, float, float]:
        mem = gmembers[k]
        u0, u1 = grect_u(k)
        v0 = min(L[m].v - L[m].rs / 2 for m in mem) - PAD - (0 if lr else ghead[k])
        v1 = max(L[m].v + L[m].rs / 2 for m in mem) + PAD
        if lr:
            v1 = max(v1, v0 + glabel_w[k])
        return u0, u1, v0, v1

    if lr:  # header text wider than the group: open the following gap
        changed = False
        for k in gids:
            u0, u1, v0, v1 = grect(k)
            mem = gmembers[k]
            natural = max(L[m].v + L[m].rs / 2 for m in mem) + PAD
            extra = v1 - natural
            r1 = gspan[k][1]
            if extra > 0 and r1 < R - 1:
                gap[r1] += extra
                changed = True
        if changed:
            assign_v()

    band_lo = [0.0] * R
    band_hi = [0.0] * R
    for r in range(R):
        vv = L[layers[r][0]].v if layers[r] else 0.0
        band_lo[r], band_hi[r] = vv - thick[r] / 2, vv + thick[r] / 2

    def S(p: Pt) -> Pt:
        return (p[1], p[0]) if lr else p

    def nrect(n: _N, grow: float = 0.0) -> Tuple[float, float, float, float]:
        x, y = S((n.u, n.v))
        b = n.box
        assert b is not None
        return (x - b.w / 2 - grow, y - b.h / 2 - grow, x + b.w / 2 + grow, y + b.h / 2 + grow)

    def arect(u0: float, u1: float, v0: float, v1: float) -> Tuple[float, float, float, float]:
        if lr:
            return (v0, u0, v1, u1)
        return (u0, v0, u1, v1)

    grects = {k: grect(k) for k in gids}
    obstacles: List[Tuple[float, float, float, float]] = [nrect(n, 4) for n in L.values() if n.real]
    for k in gids:
        u0, u1, v0, v1 = grects[k]
        # header strip (screen top-left of the box)
        x0, y0, x1, y1 = arect(u0, u1, v0, v1)
        obstacles.append((x0, y0, min(x1, x0 + glabel_w[k]), y0 + ghead[k]))

    # ---- 8. back-edge strategy (needed before ports) ----------------------
    back_plan: Dict[int, Tuple[int, str]] = {}  # i -> (side, 'side'|'gap')
    for i in backs_drawn:
        Sn, Tn = L[E[i].src], L[E[i].dst]

        def blockers(sd: int) -> int:
            c = 0
            for nn, lay in ((Sn, layers[Sn.rank]), (Tn, layers[Tn.rank])):
                for m in lay:
                    if m != nn.id and sd * (L[m].u - nn.u) > 0:
                        c += 1 if L[m].real else 0.5
            return c
        bp, bm = blockers(1), blockers(-1)
        sd = 1 if bp <= bm else -1
        back_plan[i] = (sd, "side" if min(bp, bm) == 0 else "gap")

    # ---- 9. ports -----------------------------------------------------------
    outs: Dict[str, List[Tuple[float, int]]] = {n: [] for n in ids}
    ins: Dict[str, List[Tuple[float, int]]] = {n: [] for n in ids}
    side_exit: Dict[int, int] = {}
    for i in fwd:
        ch = chain[i]
        outs[ch[0]].append((L[ch[1]].u, i))
        ins[ch[-1]].append((L[ch[-2]].u, i))
    for n in ids:
        N = L[n]
        if N.node is None or N.node.shape != "diamond" or len(outs[n]) < 2:
            continue
        cand = sorted(outs[n])
        busy = {sd_ for j, (sd_, kind_) in back_plan.items() if kind_ == "side" and n in (E[j].src, E[j].dst)}
        for sd, (nu, i) in ((-1, cand[0]), (1, cand[-1])):
            if sd * (nu - N.u) <= N.cw / 2 + 4 or E[i].style == "invisible" or sd in busy:
                continue
            lo_u, hi_u = min(N.u, nu), max(N.u, nu)
            blocked = any(m != n and L[m].u + L[m].cw / 2 + 8 > lo_u and L[m].u - L[m].cw / 2 - 8 < hi_u
                          for m in layers[N.rank])
            if not blocked:
                side_exit[i] = sd
    big = 1e9
    for i, (sd, kind) in back_plan.items():
        if kind == "gap":
            outs[E[i].src].append((sd * big, -1 - i))
            ins[E[i].dst].append((sd * big, -1 - i))
    out_off: Dict[int, float] = {}
    in_off: Dict[int, float] = {}

    def spread(n: _N, items: List[Tuple[float, int]], store: Dict[int, float]) -> None:
        items = sorted(items)
        k = len(items)
        if not k:
            return
        diamondish = n.node is not None and n.node.shape in ("diamond", "circle")
        lim = n.cw * (0.3 if diamondish else 0.62)
        step = min(10.0 if diamondish else 16.0, lim / (k - 1)) if k > 1 else 0.0
        for j, (_, i) in enumerate(items):
            store[i] = (j - (k - 1) / 2) * step

    for n in ids:
        spread(L[n], [x for x in outs[n] if x[1] not in side_exit], out_off)
        spread(L[n], ins[n], in_off)

    # ---- 10. forward routes -------------------------------------------------
    routes: List[_Edge] = []
    placed: List[Tuple[float, float, float, float]] = []

    def bez(segs: list, cur: Pt, nxt: Pt) -> None:
        if abs(cur[0] - nxt[0]) < 0.5:
            segs.append(("L", (cur[0], nxt[1])))
            return
        dv = nxt[1] - cur[1]
        segs.append(("C", (cur[0], cur[1] + dv * 0.5), (nxt[0], nxt[1] - dv * 0.5), nxt))

    def place_label(i: int, cands: List[Tuple[Pt, tuple, List[float]]]) -> Optional[tuple]:
        if i not in labels:
            return None
        lines, lw, lh = labels[i]
        best_r, best_s = None, None
        for start, seg, ts in cands:
            for t in ts:
                cx, cy = S(_seg_point(start, seg, t))
                rect = (cx - lw / 2, cy - lh / 2, cx + lw / 2, cy + lh / 2)
                score = sum(_overlap(rect, o) for o in obstacles) + \
                    sum(_overlap(rect, (p[0] - 3, p[1] - 3, p[2] + 3, p[3] + 3)) for p in placed)
                if best_s is None or score < best_s - 1e-6:
                    best_r, best_s = (cx, cy), score
                if score == 0:
                    break
            if best_s == 0:
                break
        if best_r is None:
            return None
        cx, cy = best_r
        placed.append((cx - lw / 2, cy - lh / 2, cx + lw / 2, cy + lh / 2))
        return (cx, cy, lines, lw, lh)

    for i in fwd:
        e = E[i]
        ch = chain[i]
        A, B = L[ch[0]], L[ch[-1]]
        ah, at = _al(e, "head"), _al(e, "tail")
        segs: list = []
        cands: List[Tuple[Pt, tuple, List[float]]] = []
        if i in side_exit:
            sd = side_exit[i]
            xdrop = B.u + in_off.get(i, 0.0) if len(ch) == 2 else L[ch[1]].u
            p0 = (A.u + sd * (_reach(A, lr, "+u" if sd > 0 else "-u", 0) + at), A.v)
            cur = (xdrop, band_hi[A.rank])
            segs = _ortho([p0, (xdrop, A.v), cur], 12)
            cands.append((p0, ("L", (xdrop - sd * 12, A.v)), [0.5, 0.4, 0.6]))
        else:
            off = out_off.get(i, 0.0)
            cur = (A.u + off, A.v + _reach(A, lr, "+v", off) + at)
            segs.append(("M", cur))
            if band_hi[A.rank] > cur[1] + 0.5:
                cur = (cur[0], band_hi[A.rank])
                segs.append(("L", cur))
        gap_cands = []
        for nid in ch[1:]:
            N = L[nid]
            if N.real:
                io = in_off.get(i, 0.0)
                tu = N.u + io
                end = N.v - _reach(N, lr, "-v", io) - ah
                top = min(band_lo[N.rank], end)
                start = cur
                bez(segs, cur, (tu, top))
                gap_cands.append((start, segs[-1]))
                cur = (tu, top)
                if end > top + 0.5:
                    segs.append(("L", (tu, end)))
                    cur = (tu, end)
            else:
                start = cur
                bez(segs, cur, (N.u, band_lo[N.rank]))
                gap_cands.append((start, segs[-1]))
                cur = (N.u, band_lo[N.rank])
                if band_hi[N.rank] > cur[1] + 0.5:
                    segs.append(("L", (N.u, band_hi[N.rank])))
                    cur = (N.u, band_hi[N.rank])
        for j, (st, sg) in enumerate(gap_cands):
            cands.append((st, sg, [0.5, 0.36, 0.64, 0.26, 0.74] if j == 0 else [0.5]))
        lab = place_label(i, cands) if e.style != "invisible" else None
        routes.append(_Edge(e, segs, lab))

    # ---- 11. back edges as outside loops -----------------------------------
    lane_obs: List[Tuple[float, float, float, float]] = []  # abstract u0,u1,v0,v1
    for n in L.values():
        if n.real:
            lane_obs.append((n.u - n.cw / 2, n.u + n.cw / 2, n.v - n.rs / 2, n.v + n.rs / 2))
        else:
            lane_obs.append((n.u - 3, n.u + 3, n.v - (gap[0] if gap else 20), n.v + (gap[0] if gap else 20)))
    for k in gids:
        u0, u1, v0, v1 = grects[k]
        lane_obs.append((u0, u1, v0, v1))
    for (x0, y0, x1, y1) in placed:
        if lr:
            lane_obs.append((y0, y1, x0, x1))
        else:
            lane_obs.append((x0, x1, y0, y1))
    order = sorted(backs_drawn, key=lambda i: (abs(L[E[i].src].rank - L[E[i].dst].rank), E[i].seq))
    for i in order:
        e = E[i]
        Sn, Tn = L[e.src], L[e.dst]
        sd, kind = back_plan[i]
        ah = _al(e, "head")
        lab = labels.get(i)
        lab_cross = (lab[2] if lr else lab[1]) if lab else 0.0
        if kind == "side":
            vmin, vmax = Tn.v - Tn.rs / 2, Sn.v + Sn.rs / 2
        else:
            vmin = band_lo[Tn.rank] - (gap[Tn.rank - 1] / 2 if Tn.rank > 0 else 22)
            vmax = band_hi[Sn.rank] + (gap[Sn.rank] / 2 if Sn.rank < R - 1 else 22)
        hits = [o for o in lane_obs if o[3] > vmin - 2 and o[2] < vmax + 2]
        if sd > 0:
            edge_u = max([o[1] for o in hits] + [Sn.u + Sn.cw / 2, Tn.u + Tn.cw / 2])
        else:
            edge_u = min([o[0] for o in hits] + [Sn.u - Sn.cw / 2, Tn.u - Tn.cw / 2])
        inner_mv = None
        if compact and lab:
            # phone: tuck the label inside the loop where the lane passes free space
            lane = edge_u + sd * 14.0
            lab_rs = lab[1] if lr else lab[2]
            lo_v = (Tn.v if kind == "side" else vmin) + lab_rs / 2 + 16
            hi_v = (Sn.v if kind == "side" else vmax) - lab_rs / 2 - 16
            mid = (lo_v + hi_v) / 2
            nstep = int(max(hi_v - lo_v, 0) / 12) + 1
            steps = [mid + d * 6 * k for k in range(0, nstep + 1) for d in ((1, -1) if k else (1,))]
            a0, a1 = sorted((lane - sd * 4, lane - sd * (4 + lab_cross)))
            for mv_ in steps:
                if not lo_v <= mv_ <= hi_v:
                    continue
                b0, b1 = mv_ - lab_rs / 2 - 4, mv_ + lab_rs / 2 + 4
                if not any(o[1] > a0 - 4 and o[0] < a1 + 4 and o[3] > b0 and o[2] < b1 for o in lane_obs):
                    inner_mv = mv_
                    break
        if inner_mv is None:
            lane = edge_u + sd * ((14.0 if compact else 22.0) + lab_cross / 2)
        sname = "+u" if sd > 0 else "-u"
        if kind == "side":
            p0 = (Sn.u + sd * _reach(Sn, lr, sname, 0), Sn.v)
            p1 = (Tn.u + sd * (_reach(Tn, lr, sname, 0) + ah), Tn.v)
            segs = _ortho([p0, (lane, Sn.v), (lane, Tn.v), p1], 14)
        else:
            oS, oT = out_off.get(-1 - i, 0.0), in_off.get(-1 - i, 0.0)
            p0 = (Sn.u + oS, Sn.v + _reach(Sn, lr, "+v", oS))
            p1 = (Tn.u + oT, Tn.v - _reach(Tn, lr, "-v", oT) - ah)
            segs = _ortho([p0, (p0[0], vmax), (lane, vmax), (lane, vmin), (p1[0], vmin), p1], 12)
        label = None
        if lab:
            lines, lw, lh = lab
            mv = (Sn.v + Tn.v) / 2 if kind == "side" else (vmin + vmax) / 2
            cx, cy = S((lane, mv))
            if inner_mv is not None:
                cx, cy = S((lane - sd * (4 + lab_cross / 2), inner_mv))
            label = (cx, cy, lines, lw, lh)
            placed.append((cx - lw / 2, cy - lh / 2, cx + lw / 2, cy + lh / 2))
            if lr:
                lane_obs.append((cy - lh / 2, cy + lh / 2, cx - lw / 2, cx + lw / 2))
            else:
                lane_obs.append((cx - lw / 2, cx + lw / 2, cy - lh / 2, cy + lh / 2))
        lane_obs.append((lane - 1, lane + 1, vmin, vmax))
        routes.append(_Edge(e, segs, label, back=True))

    # ---- 12. self loops ----------------------------------------------------
    for i in selfs:
        e = E[i]
        N = L[e.src]
        a = min(N.rs * 0.3, 12.0)
        side = N.u + N.cw / 2
        reach_out = 24.0
        pts = [(side, N.v - a), (side + reach_out, N.v - a), (side + reach_out, N.v + a),
               (side + _al(e, "head"), N.v + a)]
        segs = _ortho(pts, 6)
        label = None
        if i in labels:
            lines, lw, lh = labels[i]
            cx, cy = S((side + reach_out + (lh if lr else lw) / 2 + 4, N.v))
            label = (cx, cy, lines, lw, lh)
        routes.append(_Edge(e, segs, label, back=True))

    # ---- 13. screen-space output -------------------------------------------
    def to_screen(segs: list) -> list:
        out = []
        for sg in segs:
            out.append((sg[0],) + tuple(S(p) for p in sg[1:]))
        return out

    for rt in routes:
        rt.segs = to_screen(rt.segs)
    samples: List[Pt] = []
    for rt in routes:
        if rt.edge.style == "invisible":
            continue
        cur: Pt = (0.0, 0.0)
        for sg in rt.segs:
            if sg[0] == "M":
                cur = sg[1]
                continue
            for k in range(1, 25):
                samples.append(_seg_point(cur, sg, k / 24))
            cur = sg[-1]
    glist = []
    for grp in g.groups:
        u0, u1, v0, v1 = grects[grp.id]
        rect = arect(u0, u1, v0, v1)
        tw = glabel_w[grp.id] - 24
        x0, y0, x1, _ = rect
        best_pl, best_hits = None, None
        for x, anchor in ((x0 + 12, "start"), (x1 - 12, "end"), ((x0 + x1) / 2, "middle")):
            a = x if anchor == "start" else x - tw if anchor == "end" else x - tw / 2
            hits = sum(1 for (px, py) in samples if a - 6 <= px <= a + tw + 6 and y0 + 3 <= py <= y0 + ghead[grp.id] - 1)
            if best_hits is None or hits < best_hits:
                best_pl, best_hits = (x, anchor), hits
        glist.append((grp, rect, best_pl, glines[grp.id]))
    xs: List[float] = []
    ys: List[float] = []
    for n in L.values():
        if n.real:
            r_ = nrect(n)
            xs += [r_[0], r_[2]]
            ys += [r_[1], r_[3]]
    for _, r_, _pl, _gl in glist:
        xs += [r_[0], r_[2]]
        ys += [r_[1], r_[3]]
    for rt in routes:
        for sg in rt.segs:
            for p in sg[1:]:
                xs.append(p[0])
                ys.append(p[1])
        if rt.label:
            cx, cy, _, lw, lh = rt.label
            xs += [cx - lw / 2, cx + lw / 2]
            ys += [cy - lh / 2, cy + lh / 2]
    bounds = (min(xs), min(ys), max(xs), max(ys))
    return _Geo(lr, [n for n in L.values() if n.real], routes, glist, bounds)


# ---------------------------------------------------------------------------
# SVG rendering
# ---------------------------------------------------------------------------


def _markers(pid: str) -> str:
    common = 'markerUnits="userSpaceOnUse" orient="auto-start-reverse"'
    return (
        "<defs>"
        f'<marker id="{pid}-a" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="9" markerHeight="9" '
        f'{common} class="hc-arrow"><path d="M0,0.8 L10,5 L0,9.2 L2.4,5 z"/></marker>'
        f'<marker id="{pid}-t" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="12" markerHeight="12" '
        f'{common} class="hc-arrow hc-arrow--thick"><path d="M0,0.8 L10,5 L0,9.2 L2.4,5 z"/></marker>'
        f'<marker id="{pid}-b" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="9" markerHeight="9" '
        f'{common} class="hc-arrow hc-arrow--accent"><path d="M0,0.8 L10,5 L0,9.2 L2.4,5 z"/></marker>'
        f'<marker id="{pid}-o" viewBox="0 0 10 10" refX="1.4" refY="5" markerWidth="9" markerHeight="9" '
        f'{common} class="hc-flow-mk-o"><circle cx="5" cy="5" r="3.6"/></marker>'
        f'<marker id="{pid}-x" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="9" markerHeight="9" '
        f'{common} class="hc-flow-mk-x"><path d="M2,2 L8,8 M8,2 L2,8"/></marker>'
        "</defs>"
    )


def _d(segs: list) -> str:
    out = []
    for sg in segs:
        k = sg[0]
        pts = " ".join(f"{fmt(round(p[0], 1))},{fmt(round(p[1], 1))}" for p in sg[1:])
        out.append(f"{k}{pts}")
    return " ".join(out)


def _shape(n: _N, x: float, y: float) -> str:
    b = n.box
    assert b is not None and n.node is not None
    w, h = b.w, b.h
    x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
    sh = n.node.shape
    f = fmt

    def poly(pts: List[Pt]) -> str:
        return '<polygon class="hc-node {c}" points="' + " ".join(f"{f(p[0])},{f(p[1])}" for p in pts) + '"/>'

    if sh == "diamond":
        s = poly([(x, y0), (x1, y), (x, y1), (x0, y)])
    elif sh == "circle":
        s = f'<circle class="hc-node {{c}}" cx="{f(x)}" cy="{f(y)}" r="{f(w / 2)}"/>'
    elif sh == "hex":
        i = h / 4
        s = poly([(x0, y), (x0 + i, y0), (x1 - i, y0), (x1, y), (x1 - i, y1), (x0 + i, y1)])
    elif sh == "para":
        k = h * 0.25
        s = poly([(x0 + k, y0), (x1, y0), (x1 - k, y1), (x0, y1)])
    elif sh == "flag":
        s = poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0 + 12, y)])
    elif sh == "db":
        ry, rx = 7.0, w / 2
        s = (f'<path class="hc-node {{c}}" d="M{f(x0)},{f(y0 + ry)} A{f(rx)},{f(ry)} 0 0 1 {f(x1)},{f(y0 + ry)} '
             f'V{f(y1 - ry)} A{f(rx)},{f(ry)} 0 0 1 {f(x0)},{f(y1 - ry)} Z"/>'
             f'<path class="hc-flow-detail" d="M{f(x0)},{f(y0 + ry)} A{f(rx)},{f(ry)} 0 0 0 {f(x1)},{f(y0 + ry)}"/>')
    elif sh == "sub":
        s = (f'<rect class="hc-node {{c}}" x="{f(x0)}" y="{f(y0)}" width="{f(w)}" height="{f(h)}" rx="4"/>'
             f'<path class="hc-flow-detail" d="M{f(x0 + 8)},{f(y0)} V{f(y1)} M{f(x1 - 8)},{f(y0)} V{f(y1)}"/>')
    else:
        rx = {"round": min(14.0, h / 2), "stadium": h / 2}.get(sh, 6.0)
        s = f'<rect class="hc-node {{c}}" x="{f(x0)}" y="{f(y0)}" width="{f(w)}" height="{f(h)}" rx="{f(rx)}"/>'
    c = f"hc-node--{n.node.cls}" if n.node.cls else ""
    return s.replace("{c}", c).replace(' class="hc-node "', ' class="hc-node"')


def _text(cx: float, cy: float, b: Box) -> str:
    lt, ls = T_SIZE * LINE_H, S_SIZE * LINE_H
    total = len(b.tlines) * lt + ((len(b.slines) * ls + (3 if b.tlines else 0)) if b.slines else 0)
    y = cy - total / 2
    out = []
    if b.tlines:
        spans = []
        for line in b.tlines:
            spans.append(f'<tspan x="{fmt(cx)}" y="{fmt(round(y + lt / 2, 1))}">{tspans(line, T_SIZE)}</tspan>')
            y += lt
        cls = "hc-node-text is-strong" if b.strong else "hc-node-text"
        out.append(f'<text class="{cls}" text-anchor="middle" dominant-baseline="central">{"".join(spans)}</text>')
    if b.slines:
        y += 3 if b.tlines else 0
        spans = []
        for line in b.slines:
            spans.append(f'<tspan x="{fmt(cx)}" y="{fmt(round(y + ls / 2, 1))}">{tspans(line, S_SIZE)}</tspan>')
            y += ls
        out.append(f'<text class="hc-node-sub" text-anchor="middle" dominant-baseline="central">{"".join(spans)}</text>')
    return "".join(out)


def _svg(geo: _Geo, pid: str, label: str) -> Tuple[str, float, float]:
    M = 6.0
    bx0, by0, bx1, by1 = geo.bounds
    W = math.ceil(bx1 - bx0 + 2 * M)
    H = math.ceil(by1 - by0 + 2 * M)
    tx, ty = M - bx0, M - by0
    parts: List[str] = []
    for grp, (x0, y0, x1, y1), _pl, _gl in geo.groups:
        parts.append(f'<rect class="hc-group" x="{fmt(round(x0, 1))}" y="{fmt(round(y0, 1))}" '
                     f'width="{fmt(round(x1 - x0, 1))}" height="{fmt(round(y1 - y0, 1))}" rx="10"/>')
    for rt in geo.edges:
        e = rt.edge
        if e.style == "invisible":
            continue
        cls = ["hc-edge"]
        if e.style == "dashed":
            cls.append("hc-edge--dashed")
        if e.style == "thick":
            cls.append("hc-edge--thick")
        if rt.back:
            cls.append("hc-flow-back")
        mk = {"arrow": "t" if e.style == "thick" else ("b" if rt.back else "a"), "circle": "o", "cross": "x"}
        attrs = ""
        if e.head in mk:
            attrs += f' marker-end="url(#{pid}-{mk[e.head]})"'
        if e.tail == "arrow":
            attrs += f' marker-start="url(#{pid}-{mk["arrow"]})"'
        parts.append(f'<path class="{" ".join(cls)}" d="{_d(rt.segs)}"{attrs}/>')
    for grp, (x0, y0, x1, y1), (gx, anchor), glines in geo.groups:  # after edges: halo keeps it legible
        spans = "".join(f'<tspan x="{fmt(round(gx, 1))}" y="{fmt(round(y0 + 14 + 15 * j, 1))}">{esc(t)}</tspan>'
                        for j, t in enumerate(glines))
        parts.append(f'<text class="hc-group-label" text-anchor="{anchor}" dominant-baseline="central">{spans}</text>')
    for n in geo.nodes:
        x, y = (n.v, n.u) if geo.lr else (n.u, n.v)
        b = n.box
        assert b is not None and n.node is not None
        cls = f"hc-flow-node hc-flow-node--{n.node.shape}"
        if n.node.cls:
            cls += f" hc-flow-node--{n.node.cls}"
        parts.append(f'<g class="{cls}">{_shape(n, x, y)}{_text(x + b.dx, y + b.dy, b)}</g>')
    for rt in geo.edges:
        if not rt.label:
            continue
        cx, cy, lines, lw, lh = rt.label
        lhh = E_SIZE * LINE_H
        top = cy - lhh * (len(lines) - 1) / 2
        spans = "".join(f'<tspan x="{fmt(round(cx, 1))}" y="{fmt(round(top + j * lhh, 1))}">{tspans(t, E_SIZE)}</tspan>'
                        for j, t in enumerate(lines))
        parts.append(f'<g class="hc-flow-elabel"><rect class="hc-edge-label-bg" x="{fmt(round(cx - lw / 2, 1))}" '
                     f'y="{fmt(round(cy - lh / 2, 1))}" width="{fmt(lw)}" height="{fmt(lh)}" rx="{fmt(min(lh / 2, 9))}"/>'
                     f'<text class="hc-edge-label" text-anchor="middle" dominant-baseline="central">{spans}</text></g>')
    minw = math.floor(W * 0.88)
    svg = (f'<svg class="hc-svg hc-flow-svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
           f'aria-label="{esc(label)}" style="--svg-w:{W}px;min-width:{minw}px" '
           f'xmlns="http://www.w3.org/2000/svg">{_markers(pid)}'
           f'<g transform="translate({fmt(round(tx, 1))} {fmt(round(ty, 1))})">{"".join(parts)}</g></svg>')
    return svg, W, H


def _stacked(g: Graph, groups_too: bool = False) -> Graph:
    """Copy of ``g`` where each group's members are chained with invisible edges,
    so siblings stack in consecutive layers (phone fallback for wide groups).
    ``groups_too`` also chains whole groups one below the other."""
    h = Graph()
    h.nodes, h.groups, h.group_of, h.direction = g.nodes, g.groups, g.group_of, g.direction
    h.edges = list(g.edges)
    linked = {(e.src, e.dst) for e in g.edges} | {(e.dst, e.src) for e in g.edges}
    for grp in g.groups:
        for a, b in zip(grp.members, grp.members[1:]):
            if (a, b) not in linked:
                h.edges.append(FEdge(a, b, style="invisible", head="none", seq=len(h.edges)))
    if groups_too:
        for ga, gb in zip(g.groups, g.groups[1:]):
            a, b = ga.members[-1], gb.members[0]
            if (a, b) not in linked:
                h.edges.append(FEdge(a, b, style="invisible", head="none", seq=len(h.edges)))
    return h


def _fit(g: Graph, direction: str, compact: bool, wrap: Optional[float], pid: str,
         label: str) -> Tuple[str, float]:
    if compact:
        tries = [wrap or 132.0, 118.0, 104.0]
        target = 358.0
    else:
        tries = [wrap or (172.0 if direction == "TB" else 152.0), 140.0, 120.0]
        target = 1000.0
    graphs = [g]
    if compact and direction == "TB" and any(len(grp.members) > 1 for grp in g.groups):
        graphs.append(_stacked(g))
        if len(g.groups) > 1:
            graphs.append(_stacked(g, True))
    best: Optional[Tuple[str, float]] = None
    for gg in graphs:  # narrower wrapping first, then stacked group siblings
        for wv in (tries[:1] if wrap else tries):
            svg, W, _ = _svg(_layout(gg, direction, wv, compact), pid, label)
            if best is None or W < best[1] - 0.5:
                best = (svg, W)
            if W <= target:
                return svg, W
    assert best is not None
    return best


def _describe(g: Graph) -> str:
    def name(nid: str) -> str:
        t, s = split_label(g.nodes[nid].label)
        t = " ".join(plain(t).split())
        s = plain(s)
        return f"{t} ({s})" if s else t

    items = []
    for e in g.edges:
        if e.style == "invisible":
            continue
        verb = "connects to" if e.head == "none" else "leads to"
        lab = f", labelled “{esc(plain(e.label))}”" if e.label else ""
        items.append(f"<li>{esc(name(e.src))} {verb} {esc(name(e.dst))}{lab}</li>")
    linked = {e.src for e in g.edges} | {e.dst for e in g.edges}
    for nid in g.nodes:
        if nid not in linked:
            items.append(f"<li>{esc(name(nid))}</li>")
    groups = "".join(f"<li>Group {esc(plain(grp.label))}: {esc(', '.join(name(m) for m in grp.members))}</li>"
                     for grp in g.groups)
    return (f'<div class="sr-only hc-flow-sr"><p>Flowchart with {len(g.nodes)} steps and '
            f'{len(items)} connections.</p><ul>{"".join(items)}{groups}</ul></div>')


def render(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-flow dir="LR|TB" title=".." caption=".." mobile="auto|TB|LR|same" wrap="160">"""
    g = parse(dedent_body(body), ctx)
    if not g.nodes:
        ctx.warn("hc-flow: no nodes found")
        return ""
    raw_dir = (attrs.get("dir") or g.direction or "TB").upper()
    direction = {"TD": "TB", "BT": "TB", "RL": "LR"}.get(raw_dir, raw_dir)
    if direction not in ("TB", "LR"):
        ctx.warn(f"hc-flow: unknown dir '{raw_dir}', using TB")
        direction = "TB"
    wrap = None
    if attrs.get("wrap"):
        try:
            wrap = max(60.0, float(attrs["wrap"]))
        except ValueError:
            ctx.warn(f"hc-flow: bad wrap '{attrs['wrap']}'")
    label = attrs.get("alt") or attrs.get("title") or attrs.get("caption") or \
        f"Flowchart with {len(g.nodes)} steps"
    uid = ctx.uid("flow")
    try:
        large, lw = _fit(g, direction, False, wrap, uid + "l", label)
        mobile = (attrs.get("mobile") or "auto").strip().upper()
        mobile = {"TD": "TB", "RL": "LR", "BT": "TB"}.get(mobile, mobile)
        small = None
        if mobile in ("TB", "LR"):
            if mobile != direction or lw > 400:
                small, _ = _fit(g, mobile, True, None, uid + "s", label)
        elif mobile != "SAME":
            if lw > (640 if direction == "LR" else 420):
                small, sw = _fit(g, "TB", True, None, uid + "s", label)
                if direction == "TB" and sw >= lw * 0.92:
                    small = None
    except Exception as exc:  # never break the build on a layout bug
        ctx.warn(f"hc-flow: layout failed ({type(exc).__name__}: {exc})")
        return f'<pre class="hc-flow-fallback">{esc(body)}</pre>'
    inner = ctx.responsive(large, small) + _describe(g)
    attrs = dict(attrs)
    attrs.setdefault("alt", label)
    return ctx.figure(f'<div class="hc-flow">{inner}</div>', attrs, kind="flow", default_alt=label)
