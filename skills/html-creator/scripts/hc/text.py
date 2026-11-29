"""Text-level directives: sidenotes and citations."""

from __future__ import annotations

from typing import Dict

from .common import Context, esc


def render_note(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-note>Aside text.</hc-note>

    Numbered sidenote. Wide screens: shown in the right margin next to the
    line. Narrow screens: the number is a button that reveals the note inline.
    Without JavaScript the note shows inline in small type.
    """
    nid = ctx.uid("sn")
    num = nid.split("-")[-1]
    inner = ctx.expand(body.strip())
    return (f'<span class="sidenote-ref" role="doc-noteref"><a href="#{nid}" '
            f'aria-describedby="{nid}">{num}</a></span>'
            f'<span class="sidenote" id="{nid}" role="doc-footnote">'
            f'<span class="sidenote-num">{num}</span> {inner}</span>')


def render_cite(attrs: Dict[str, str], body: str, ctx: Context) -> str:
    """<hc-cite ref="2,5-7"></hc-cite> -> [2, 5–7] linked to #ref-N.

    Reference list items must use ``id="ref-N"``. JavaScript adds a hover
    preview with the reference text.
    """
    raw = attrs.get("ref", body).strip()

    def link(num: str) -> str:
        # The first citation of each reference gets id="cite-ref-N"; the builder
        # adds a return link from the reference list entry to it.
        key = f"cite-ref-{num}"
        sid = ""
        if key not in ctx._ids:
            ctx._ids[key] = 1
            sid = f' id="{esc(key)}"'
        return f'<a href="#ref-{esc(num)}" class="cite-link"{sid}>{esc(num)}</a>'

    parts = []
    for token in [t.strip() for t in raw.split(",") if t.strip()]:
        if "-" in token:
            a, b = token.split("-", 1)
            parts.append(f"{link(a)}&ndash;{link(b)}")
        else:
            parts.append(link(token))
    return f'<span class="cite">[{", ".join(parts)}]</span>'
