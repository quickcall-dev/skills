"""``<hc-algo>``: indentation-based pseudocode rendered as a numbered algorithm.

Body syntax (indentation defines blocks; any consistent indent unit works)::

    Require: Population personas $\\{P_1..P_N\\}$
    Ensure: Collective behavior array $B$
    for each agent $i$ in $\\{1..N\\}$ do
        X_i <- FormatChatML(P_i, Q)    # comment
        if not isValid then
            Y_i := GeneratePrior(P_i)
        end if
    end for
    return B

- ``Require:`` / ``Ensure:`` / ``Input:`` / ``Output:`` lines form an unnumbered header.
- Keywords are bold; ``#`` and ``//`` comments are muted; ``$..$`` is inline TeX.
- ``Name(args)`` call names get a small-caps style; ``<-``, ``:=``, ``←`` become ←.
- Short identifiers with an underscore (``X_i``, ``p_comp``, ``EB_i``) get a subscript.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

from hc.common import esc

KEYWORDS = {
    "for", "each", "do", "if", "then", "else", "elif", "while", "return", "end",
    "function", "procedure", "in", "not", "and", "or", "break", "continue",
    "repeat", "until", "to", "downto", "foreach", "loop", "yield", "parallel",
    "endfor", "endif", "endwhile", "all", "with", "let", "def", "true", "false",
    "null", "nil", "none", "step", "by", "from", "otherwise",
}
# Context words: bold only on loop-header lines ("for i = 1 to n", "for x in S").
# Elsewhere they are ordinary English ("Fallback to baseline", "constants from Y").
SOFT = {"to", "downto", "from", "by", "step", "in", "all", "with"}
LOOP_HEADS = {"for", "foreach", "while", "parallel", "loop", "repeat", "until"}
# words that are keywords only when lowercase (avoid bolding "In" in prose-y text)
HEADERS = ("Require", "Ensure", "Input", "Output", "Given", "Returns", "Parameters", "Initialize")

_COMMENT = re.compile(r"(?:^|(?<=\s))(#|//|▷)\s?(.*)$")
_TOKEN = re.compile(
    r"(?P<math>\$[^$]+\$)"
    r"|(?P<arrow><-|:=|←)"
    r"|(?P<str>\"[^\"]*\"|'[^'\s]*')"
    r"|(?P<ident>[^\W\d][\w]*)"
    r"|(?P<other>.)",
    re.DOTALL,
)
_SUBVAR = re.compile(r"^([^\W\d_]{1,3})_([A-Za-z0-9]{1,6}|\{[^}]*\})$")


def _ident(name: str, before_paren: bool, prev_word: str, keywords: bool = True, loop_line: bool = True) -> str:
    low = name.lower()
    if low in SOFT and not loop_line:
        keywords = False
    if keywords and (name in KEYWORDS) or keywords and (name[:1].isupper() and low in KEYWORDS and name == name.capitalize()
                            and low not in ("in", "to", "by", "all", "with", "from", "not", "and", "or")):
        return f'<b class="hc-algo-kw">{esc(name)}</b>'
    m = _SUBVAR.match(name)
    if m:
        sub = m.group(2).strip("{}")
        cls = ' class="hc-algo-word"' if len(sub) > 1 else ""
        return f'<var class="hc-algo-var">{esc(m.group(1))}<sub{cls}>{esc(sub)}</sub></var>'
    if before_paren and len(name) > 1:
        return f'<span class="hc-algo-call">{esc(name)}</span>'
    if len(name) == 1:
        return f'<var class="hc-algo-var">{esc(name)}</var>'
    if "_" in name and len(name) > 1:  # stance_index, field names
        return f'<span class="hc-algo-id">{esc(name)}</span>'
    return esc(name)


def render_code(text: str, math, keywords: bool = True) -> str:
    """Render one line of pseudocode (no comment) to HTML."""
    out: List[str] = []
    prev = ""
    first = (text.strip().split() or [""])[0].lower()
    loop_line = first in LOOP_HEADS
    for m in _TOKEN.finditer(text):
        kind = m.lastgroup
        tok = m.group(0)
        if kind == "math":
            out.append(math(tok[1:-1], False))
        elif kind == "arrow":
            out.append('<span class="hc-algo-op">←</span>')
        elif kind == "str":
            out.append(f'<span class="hc-algo-str">{esc(tok)}</span>')
        elif kind == "ident":
            rest = text[m.end():]
            out.append(_ident(tok, rest.startswith("("), prev, keywords, loop_line))
            prev = tok
        else:
            if tok == "~" and out and text[m.start() - 1:m.start()] == " ":
                out.append('<span class="hc-algo-op">∼</span>')
            else:
                out.append(esc(tok))
    return "".join(out)


def _split_comment(line: str) -> Tuple[str, str]:
    # ignore '#' inside $..$
    masked = re.sub(r"\$[^$]*\$", lambda m: "x" * len(m.group(0)), line)
    m = _COMMENT.search(masked)
    if not m:
        return line, ""
    return line[:m.start()].rstrip(), line[m.start(2):]


def parse_lines(body: str) -> Tuple[List[Tuple[str, str]], List[Tuple[int, str]]]:
    """Return (header [(label, text)], lines [(level, text)])."""
    raw = body.expandtabs(4).splitlines()
    raw = [ln.rstrip() for ln in raw]
    while raw and not raw[0].strip():
        raw.pop(0)
    header: List[Tuple[str, str]] = []
    rest: List[str] = []
    in_header = True
    for ln in raw:
        s = ln.strip()
        if not s:
            continue
        hm = re.match(r"^(%s)\s*:\s*(.*)$" % "|".join(HEADERS), s)
        if hm and in_header:
            header.append((hm.group(1), hm.group(2)))
            continue
        in_header = False
        rest.append(ln)
    indents = [len(ln) - len(ln.lstrip()) for ln in rest]
    base = min(indents) if indents else 0
    steps = sorted({i - base for i in indents if i > base})
    unit = steps[0] if steps else 4
    lines = [(max(0, round((ind - base) / unit)), ln.strip()) for ind, ln in zip(indents, rest)]
    # clamp jumps: a line can be at most one level deeper than the previous one
    fixed: List[Tuple[int, str]] = []
    prev = 0
    for lvl, text in lines:
        lvl = min(lvl, prev + 1)
        fixed.append((lvl, text))
        prev = lvl
    return header, fixed


def render(attrs: Dict[str, str], body: str, ctx) -> str:
    def math(t: str, display: bool = False) -> str:
        return ctx.math(t, display)

    header, lines = parse_lines(body)
    if not lines and not header:
        ctx.warn("<hc-algo> has an empty body")
    parts: List[str] = ['<div class="hc-algo">']
    if header:
        parts.append('<dl class="hc-algo-head">')
        for label, text in header:
            code, comment = _split_comment(text)
            c = f' <span class="hc-algo-cm">{esc(comment)}</span>' if comment else ""
            parts.append(f"<div><dt>{esc(label)}:</dt><dd>{render_code(code, math, keywords=False)}{c}</dd></div>")
        parts.append("</dl>")
    show_numbers = attrs.get("line-numbers", "yes").lower() not in ("no", "false", "off")
    parts.append(f'<ol class="hc-algo-body{"" if show_numbers else " hc-algo-nonum"}">')
    for i, (lvl, text) in enumerate(lines, 1):
        code, comment = _split_comment(text)
        html_code = render_code(code, math)
        if comment:
            sep = " " if code else ""
            html_code += f'{sep}<span class="hc-algo-cm">▷ {render_code_comment(comment, math)}</span>'
        cls = "hc-algo-line"
        if not code and comment:
            cls += " hc-algo-cline"
        parts.append(f'<li class="{cls}" style="--lvl:{lvl}">'
                     f'<span class="hc-algo-ln" aria-hidden="true">{i}</span>'
                     f'<span class="hc-algo-code">{html_code}</span></li>')
    parts.append("</ol></div>")
    fig_attrs = dict(attrs)
    title = attrs.get("title", "")
    if "number" not in attrs and re.match(r"^\s*(Algorithm|Procedure)\s+\S+", title):
        fig_attrs["number"] = "no"
    return ctx.figure("".join(parts), fig_attrs, kind="algorithm", default_alt=title or "Algorithm")


def render_code_comment(text: str, math) -> str:
    out, pos = [], 0
    for m in re.finditer(r"\$([^$]+)\$", text):
        out.append(esc(text[pos:m.start()]))
        out.append(math(m.group(1), False))
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)
