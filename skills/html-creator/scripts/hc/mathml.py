"""TeX subset -> MathML Core, plus the ``<hc-eq>`` display-equation directive.

No external libraries. ``tex_to_mathml(tex, display)`` runs a small tokenizer and
recursive-descent parser over a well-defined TeX subset (see
``references/directives/math.md``) and emits MathML Core that Chromium, Firefox
and Safari render natively. Unknown commands render as ``<merror>`` and never
raise.

Run ``python scripts/hc/mathml.py --selftest`` to parse the built-in corpus and
check every result is well-formed XML.
"""

from __future__ import annotations

import html
import re
import sys
from typing import Callable, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Symbol tables
# ---------------------------------------------------------------------------

GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ϵ",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ",
    "iota": "ι", "kappa": "κ", "varkappa": "ϰ", "lambda": "λ", "mu": "μ", "nu": "ν",
    "xi": "ξ", "omicron": "ο", "pi": "π", "varpi": "ϖ", "rho": "ρ", "varrho": "ϱ",
    "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "ϕ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω", "digamma": "ϝ",
}
GREEK_UPPER = {
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
    "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
for _k, _v in list(GREEK_UPPER.items()):
    GREEK_UPPER["var" + _k] = _v  # rendered italic, see _cmd

ORD_SYMBOLS = {
    "infty": "∞", "partial": "∂", "nabla": "∇", "forall": "∀", "exists": "∃",
    "nexists": "∄", "emptyset": "∅", "varnothing": "∅", "ell": "ℓ", "hbar": "ℏ",
    "Re": "ℜ", "Im": "ℑ", "aleph": "ℵ", "wp": "℘", "prime": "′", "top": "⊤",
    "bot": "⊥", "angle": "∠", "triangle": "△", "checkmark": "✓", "dagger": "†",
    "ddagger": "‡", "S": "§", "P": "¶", "%": "%", "$": "$", "#": "#", "_": "_",
    "&": "&", "flat": "♭", "sharp": "♯", "natural": "♮", "clubsuit": "♣",
    "diamondsuit": "♢", "heartsuit": "♡", "spadesuit": "♠", "Box": "□",
    "square": "□", "blacksquare": "■", "degree": "°", "imath": "ı", "jmath": "ȷ",
    "backslash": "\\", "dag": "†", "mho": "℧", "eth": "ð",
}
# Ordinary operators rendered as <mo> without spacing (dots, neg)
DOTS = {"ldots": "…", "dots": "…", "dotsc": "…", "dotsb": "⋯", "cdots": "⋯",
        "vdots": "⋮", "ddots": "⋱", "dotso": "…"}

BIN = {
    "pm": "±", "mp": "∓", "times": "×", "div": "÷", "cdot": "⋅", "ast": "∗",
    "star": "⋆", "circ": "∘", "bullet": "∙", "cup": "∪", "cap": "∩", "wedge": "∧",
    "land": "∧", "vee": "∨", "lor": "∨", "oplus": "⊕", "ominus": "⊖", "otimes": "⊗",
    "odot": "⊙", "oslash": "⊘", "setminus": "∖", "smallsetminus": "∖", "sqcup": "⊔",
    "sqcap": "⊓", "uplus": "⊎", "diamond": "⋄", "amalg": "⨿", "bigtriangleup": "△",
    "bigtriangledown": "▽", "triangleleft": "◁", "triangleright": "▷", "wr": "≀",
    "cdotp": "⋅", "centerdot": "⋅", "dotplus": "∔", "ltimes": "⋉", "rtimes": "⋊",
    "boxplus": "⊞", "boxtimes": "⊠",
}
REL = {
    "ne": "≠", "neq": "≠", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ll": "≪",
    "gg": "≫", "lll": "⋘", "ggg": "⋙", "leqslant": "⩽", "geqslant": "⩾",
    "approx": "≈", "approxeq": "≊", "sim": "∼", "nsim": "≁", "simeq": "≃",
    "cong": "≅", "equiv": "≡", "propto": "∝", "in": "∈", "notin": "∉", "ni": "∋",
    "owns": "∋", "subset": "⊂", "supset": "⊃", "subseteq": "⊆", "supseteq": "⊇",
    "subsetneq": "⊊", "supsetneq": "⊋", "nsubseteq": "⊈", "sqsubseteq": "⊑",
    "sqsupseteq": "⊒", "to": "→", "rightarrow": "→", "leftarrow": "←", "gets": "←",
    "leftrightarrow": "↔", "Rightarrow": "⇒", "Leftarrow": "⇐",
    "Leftrightarrow": "⇔", "iff": "⟺", "implies": "⟹", "impliedby": "⟸",
    "longrightarrow": "⟶", "longleftarrow": "⟵", "longleftrightarrow": "⟷",
    "Longrightarrow": "⟹", "Longleftarrow": "⟸", "Longleftrightarrow": "⟺",
    "mapsto": "↦", "longmapsto": "⟼", "uparrow": "↑", "downarrow": "↓",
    "Uparrow": "⇑", "Downarrow": "⇓", "updownarrow": "↕", "nearrow": "↗",
    "searrow": "↘", "swarrow": "↙", "nwarrow": "↖", "hookrightarrow": "↪",
    "hookleftarrow": "↩", "rightleftharpoons": "⇌", "leftrightharpoons": "⇋",
    "rightharpoonup": "⇀", "leftharpoonup": "↼", "mid": "∣", "nmid": "∤",
    "parallel": "∥", "nparallel": "∦", "perp": "⊥", "vdash": "⊢", "dashv": "⊣",
    "models": "⊨", "vDash": "⊨", "prec": "≺", "succ": "≻", "preceq": "⪯",
    "succeq": "⪰", "lesssim": "≲", "gtrsim": "≳", "asymp": "≍", "doteq": "≐",
    "triangleq": "≜", "coloneqq": "≔", "eqqcolon": "≕", "bowtie": "⋈",
    "smile": "⌣", "frown": "⌢", "nless": "≮", "ngtr": "≯", "nleq": "≰",
    "ngeq": "≱", "lt": "<", "gt": ">", "leadsto": "⇝", "colon": ":",
}
PUNCT_CMD = {"colon": ":"}
BIG_OPS = {
    "sum": "∑", "prod": "∏", "coprod": "∐", "bigcup": "⋃", "bigcap": "⋂",
    "bigoplus": "⨁", "bigotimes": "⨂", "bigodot": "⨀", "bigvee": "⋁",
    "bigwedge": "⋀", "bigsqcup": "⨆", "biguplus": "⨄",
}
INTEGRALS = {"int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮", "oiint": "∯",
             "intop": "∫", "smallint": "∫"}
# word operators: limits under/over in display style
LIMIT_WORDS = {
    "max": "max", "min": "min", "lim": "lim", "sup": "sup", "inf": "inf",
    "limsup": "lim sup", "liminf": "lim inf", "det": "det", "Pr": "Pr",
    "gcd": "gcd", "argmax": "arg max", "argmin": "arg min", "esssup": "ess sup",
    "plim": "plim",
}
# word operators: scripts beside (function names)
FUNC_WORDS = [
    "log", "ln", "lg", "exp", "sin", "cos", "tan", "cot", "sec", "csc", "sinh",
    "cosh", "tanh", "coth", "arcsin", "arccos", "arctan", "arg", "deg", "dim",
    "hom", "ker", "mod", "Tr", "tr", "rank", "sgn", "diag", "softmax", "logit",
    "Var", "Cov", "KL",
]

DELIMS = {
    "(": "(", ")": ")", "[": "[", "]": "]", "|": "|", "/": "/", "<": "⟨", ">": "⟩",
    "\\{": "{", "\\}": "}", "\\lbrace": "{", "\\rbrace": "}", "\\|": "‖",
    "\\vert": "|", "\\Vert": "‖", "\\lvert": "|", "\\rvert": "|", "\\lVert": "‖",
    "\\rVert": "‖", "\\langle": "⟨", "\\rangle": "⟩", "\\lfloor": "⌊",
    "\\rfloor": "⌋", "\\lceil": "⌈", "\\rceil": "⌉", "\\lbrack": "[",
    "\\rbrack": "]", "\\backslash": "\\", "\\uparrow": "↑", "\\downarrow": "↓",
    "\\updownarrow": "↕", "\\Uparrow": "⇑", "\\Downarrow": "⇓", "\\lgroup": "⟮",
    "\\rgroup": "⟯", "\\ulcorner": "⌜", "\\urcorner": "⌝",
}
OPEN_CHARS = set("([{⟨⌊⌈⟮")
CLOSE_CHARS = set(")]}⟩⌋⌉⟯")

BIG_SIZES = {"big": "1.2em", "Big": "1.623em", "bigg": "2.047em", "Bigg": "2.470em"}

SPACES = {",": "0.1667em", "thinspace": "0.1667em", ":": "0.2222em", ">": "0.2222em",
          "medspace": "0.2222em", ";": "0.2778em", "thickspace": "0.2778em",
          "quad": "1em", "qquad": "2em", "!": "-0.1667em", "negthinspace": "-0.1667em",
          " ": "0.25em", "enspace": "0.5em", "negmedspace": "-0.2222em",
          "negthickspace": "-0.2778em"}

ACCENTS = {  # name: (char, stretchy)
    "hat": ("^", False), "widehat": ("^", True), "bar": ("¯", False),
    "tilde": ("~", False), "widetilde": ("~", True), "vec": ("→", False),
    "dot": ("˙", False), "ddot": ("¨", False), "dddot": ("⃛", False),
    "check": ("ˇ", False), "widecheck": ("ˇ", True), "breve": ("˘", False),
    "acute": ("´", False), "grave": ("`", False), "mathring": ("˚", False),
    "overline": ("‾", True), "overrightarrow": ("→", True),
    "overleftarrow": ("←", True), "overleftrightarrow": ("↔", True),
}
UNDER_ACCENTS = {"underline": ("_", True), "underrightarrow": ("→", True),
                 "underleftarrow": ("←", True)}

CHAR_OPS = {  # single ASCII chars that become <mo>; value = (text, kind)
    "+": ("+", "bin"), "-": ("−", "bin"), "*": ("∗", "bin"), "=": ("=", "rel"),
    "<": ("<", "rel"), ">": (">", "rel"), ",": (",", "punct"), ";": (";", "punct"),
    ":": (":", "rel"), "!": ("!", "close"), "?": ("?", "close"), "/": ("/", "ord"),
    "(": ("(", "open"), ")": (")", "close"), "[": ("[", "open"), "]": ("]", "close"),
    "|": ("|", "ord"), ".": (".", "ord"), "@": ("@", "ord"), "\"": ("\"", "ord"),
}

# Unicode math alphanumerics: (upper A, lower a, digit 0) code points per variant.
_ALPHA = {
    "bf": (0x1D400, 0x1D41A, 0x1D7CE), "it": (0x1D434, 0x1D44E, None),
    "bfit": (0x1D468, 0x1D482, 0x1D7CE), "cal": (0x1D49C, 0x1D4B6, None),
    "bfcal": (0x1D4D0, 0x1D4EA, 0x1D7CE), "frak": (0x1D504, 0x1D51E, None),
    "bb": (0x1D538, 0x1D552, 0x1D7D8), "sf": (0x1D5A0, 0x1D5BA, 0x1D7E2),
    "bfsf": (0x1D5D4, 0x1D5EE, 0x1D7EC), "tt": (0x1D670, 0x1D68A, 0x1D7F6),
}
_ALPHA_HOLES = {
    ("it", "h"): "ℎ", ("cal", "B"): "ℬ", ("cal", "E"): "ℰ", ("cal", "F"): "ℱ",
    ("cal", "H"): "ℋ", ("cal", "I"): "ℐ", ("cal", "L"): "ℒ", ("cal", "M"): "ℳ",
    ("cal", "R"): "ℛ", ("cal", "e"): "ℯ", ("cal", "g"): "ℊ", ("cal", "o"): "ℴ",
    ("frak", "C"): "ℭ", ("frak", "H"): "ℌ", ("frak", "I"): "ℑ", ("frak", "R"): "ℜ",
    ("frak", "Z"): "ℨ", ("bb", "C"): "ℂ", ("bb", "H"): "ℍ", ("bb", "N"): "ℕ",
    ("bb", "P"): "ℙ", ("bb", "Q"): "ℚ", ("bb", "R"): "ℝ", ("bb", "Z"): "ℤ",
}
_GREEK_BOLD_UPPER = 0x1D6A8  # Α
_GREEK_BOLD_LOWER = 0x1D6C2  # α
_GREEK_BFIT_UPPER = 0x1D71C
_GREEK_BFIT_LOWER = 0x1D736
FONT_CMDS = {
    "mathbb": "bb", "Bbb": "bb", "mathcal": "cal", "mathscr": "cal", "mathfrak": "frak",
    "mathbf": "bf", "bf": "bf", "mathrm": "rm", "rm": "rm", "mathit": "it",
    "mathsf": "sf", "mathtt": "tt", "boldsymbol": "bfit", "bm": "bfit",
    "pmb": "bfit", "mathnormal": None,
}
TEXT_CMDS = {"text": "", "textrm": "", "mbox": "", "textnormal": "", "textup": "",
             "textbf": "bold", "textit": "italic", "emph": "italic", "textsf": "sans",
             "texttt": "mono", "hbox": ""}


def _styled_char(ch: str, variant: Optional[str]) -> str:
    """Map one character to its Unicode mathematical alphanumeric form."""
    if not variant or variant == "rm":
        return ch
    hole = _ALPHA_HOLES.get((variant, ch))
    if hole:
        return hole
    base = _ALPHA.get(variant)
    if base is None:
        return ch
    if "A" <= ch <= "Z":
        return chr(base[0] + ord(ch) - 65)
    if "a" <= ch <= "z":
        return chr(base[1] + ord(ch) - 97)
    if "0" <= ch <= "9" and base[2]:
        return chr(base[2] + ord(ch) - 48)
    if variant in ("bf", "bfit") and ("Α" <= ch <= "Ω" or "α" <= ch <= "ω"):
        up, low = ((_GREEK_BOLD_UPPER, _GREEK_BOLD_LOWER) if variant == "bf"
                   else (_GREEK_BFIT_UPPER, _GREEK_BFIT_LOWER))
        if "Α" <= ch <= "Ω":
            return chr(up + ord(ch) - ord("Α"))
        return chr(low + ord(ch) - ord("α"))
    return ch


def esc(s: str) -> str:
    return html.escape(s, quote=True)


# Reverse lookup so Unicode typed directly (φ ∈ ≤ ...) gets the right kind.
_UNI_KIND: Dict[str, str] = {}
for _v in BIN.values():
    _UNI_KIND[_v] = "bin"
for _v in REL.values():
    _UNI_KIND.setdefault(_v, "rel")
for _v in "±∓×÷⋅−":
    _UNI_KIND[_v] = "bin"
for _v in BIG_OPS.values():
    _UNI_KIND[_v] = "bigop"
for _v in INTEGRALS.values():
    _UNI_KIND[_v] = "int"
for _v in "←→":
    _UNI_KIND[_v] = "rel"


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

class Node:
    """A rendered MathML fragment with the TeX atom class used for spacing.

    kind: ord | op | bin | rel | open | close | punct | inner | space
    limits: True when sub/sup go under/over (display style op).
    word: True when the op is a word (mi), so spacing must be explicit.
    """

    __slots__ = ("xml", "kind", "limits", "word", "mo")

    def __init__(self, xml: str, kind: str = "ord", limits: bool = False,
                 word: bool = False, mo: Optional[Tuple[str, Dict[str, str]]] = None):
        self.xml = xml
        self.kind = kind
        self.limits = limits
        self.word = word
        self.mo = mo  # (text, attrs) when the node is a lone <mo>, to re-emit as ord


def mo(text: str, kind: str, **attrs: str) -> Node:
    attrs = {k.replace("_", "-") if k != "form" else k: v for k, v in attrs.items()}
    return Node(_mo_xml(text, attrs), kind, mo=(text, attrs))


def _mo_xml(text: str, attrs: Dict[str, str]) -> str:
    a = "".join(f' {k}="{esc(v)}"' for k, v in attrs.items())
    return f"<mo{a}>{esc(text)}</mo>"


def mi(text: str, normal: bool = False) -> Node:
    attr = ' mathvariant="normal"' if normal and len(text) == 1 else ""
    return Node(f"<mi{attr}>{esc(text)}</mi>", "ord")


THIN = '<mspace width="0.1667em"/>'


def row_xml(nodes: List[Node]) -> str:
    """Finalize a list of atoms: TeX bin->ord rule and op spacing. Returns XML."""
    nodes = [n for n in nodes if n is not None]
    # TeX rule 5/6: a binary op with no left operand (or before a relation/close) is ordinary.
    prev_kind = None
    real = [n for n in nodes if n.kind != "space"]
    for i, n in enumerate(real):
        if n.kind == "bin":
            nxt = real[i + 1].kind if i + 1 < len(real) else None
            if prev_kind in (None, "bin", "rel", "open", "punct", "op") or nxt in (None, "rel", "close", "punct"):
                n.kind = "ord"
                if n.mo:
                    text, attrs = n.mo
                    attrs = dict(attrs)
                    # a leading sign hugs its operand: prefix form, no space
                    if nxt is not None:
                        attrs.setdefault("form", "prefix")
                    attrs["lspace"] = "0em"
                    attrs["rspace"] = "0em"
                    n.xml = _mo_xml(text, attrs)
        prev_kind = n.kind
    out: List[str] = []
    prev: Optional[Node] = None
    for n in nodes:
        if n.kind == "space":
            out.append(n.xml)
            continue
        if prev is not None:
            if n.kind == "op" and n.word and prev.kind in ("ord", "close", "op", "inner"):
                out.append(THIN)
            elif prev.kind == "op" and prev.word and (n.kind in ("ord", "op") or n.xml.startswith(("<mfrac", "<mstyle"))) and not (n.kind == "op" and n.word):
                out.append(THIN)
            elif prev.kind == "op" and prev.word and n.kind == "op" and n.word:
                out.append(THIN)
        out.append(n.xml)
        prev = n
    if len(out) == 1:
        return out[0]
    return "<mrow>" + "".join(out) + "</mrow>"


def wrap(nodes: List[Node]) -> str:
    """Row XML guaranteed to be a single element (for script/fraction slots)."""
    x = row_xml(nodes)
    return x if x else "<mrow></mrow>"


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class TexError(Exception):
    pass


_STOP_CMDS = {"right", "middle", "end", "\\", "cr"}


class Parser:
    def __init__(self, src: str, display: bool, warn: Callable[[str], None]):
        self.src = src
        self.n = len(src)
        self.pos = 0
        self.display = display  # current style: True = display style
        self.warn = warn
        self.font: Optional[str] = None
        self.level = 0  # script depth: bin/rel spacing collapses inside scripts

    # -- lexer --------------------------------------------------------------
    def skip_ws(self) -> None:
        while self.pos < self.n:
            c = self.src[self.pos]
            if c.isspace():
                self.pos += 1
            elif c == "%":
                nl = self.src.find("\n", self.pos)
                self.pos = self.n if nl < 0 else nl + 1
            else:
                break

    def peek(self) -> Tuple[str, str]:
        save = self.pos
        tok = self.next()
        self.pos = save
        return tok

    def next(self, single_digit: bool = False) -> Tuple[str, str]:
        self.skip_ws()
        if self.pos >= self.n:
            return ("eof", "")
        c = self.src[self.pos]
        if c == "\\":
            self.pos += 1
            if self.pos >= self.n:
                return ("char", "\\")
            d = self.src[self.pos]
            if d.isalpha():
                start = self.pos
                while self.pos < self.n and self.src[self.pos].isalpha():
                    self.pos += 1
                name = self.src[start:self.pos]
                if self.pos < self.n and self.src[self.pos] == "*" and name in ("operatorname", "tag"):
                    self.pos += 1
                    name += "*"
                return ("cmd", name)
            self.pos += 1
            return ("cmd", d)
        self.pos += 1
        if c in "{}^_&'~":
            return (c, c)
        if c.isdigit() or (c == "." and self.pos < self.n and self.src[self.pos].isdigit() and not single_digit):
            if single_digit:
                return ("num", c)
            start = self.pos - 1
            while self.pos < self.n and (self.src[self.pos].isdigit() or
                                         (self.src[self.pos] == "." and self.pos + 1 < self.n
                                          and self.src[self.pos + 1].isdigit())):
                self.pos += 1
            return ("num", self.src[start:self.pos])
        if c.isalpha():
            return ("letter", c)
        return ("char", c)

    def expect_group_raw(self) -> str:
        """Read a raw ``{...}`` argument (balanced), returning its inner text."""
        self.skip_ws()
        if self.pos < self.n and self.src[self.pos] == "{":
            depth = 0
            start = self.pos + 1
            i = self.pos
            while i < self.n:
                ch = self.src[i]
                if ch == "\\":
                    i += 2
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        self.pos = i + 1
                        return self.src[start:i]
                i += 1
            raise TexError("unbalanced braces")
        tok = self.next(single_digit=True)
        if tok[0] == "cmd":
            return "\\" + tok[1]
        return tok[1]

    def optional_raw(self) -> Optional[str]:
        self.skip_ws()
        if self.pos < self.n and self.src[self.pos] == "[":
            depth = 0
            for i in range(self.pos, self.n):
                ch = self.src[i]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                elif ch == "]" and depth == 0:
                    inner = self.src[self.pos + 1:i]
                    self.pos = i + 1
                    return inner
            raise TexError("unclosed [")
        return None

    # -- sub-parsers ---------------------------------------------------------
    def sub(self, src: str, display: Optional[bool] = None, font: Optional[str] = "inherit") -> List[Node]:
        p = Parser(src, self.display if display is None else display, self.warn)
        p.font = self.font if font == "inherit" else font
        p.level = self.level
        nodes, stop = p.parse_expr()
        if stop[0] != "eof":
            p.warn(f"TeX: unexpected {stop[1]!r} in {src!r}")
        return nodes

    def arg(self, display: Optional[bool] = None) -> str:
        return wrap(self.sub(self.expect_group_raw(), display))

    # -- grammar -------------------------------------------------------------
    def parse_expr(self) -> Tuple[List[Node], Tuple[str, str]]:
        """Parse atoms until a stop token. Returns (nodes, stop_token)."""
        nodes: List[Node] = []
        while True:
            tok = self.peek()
            t, v = tok
            if t == "eof" or t == "}" or t == "&":
                return nodes, tok
            if t == "cmd" and v in _STOP_CMDS:
                return nodes, tok
            if t == "cmd" and v in ("over", "choose", "atop"):
                self.next()
                den, stop = self.parse_expr()
                num_x, den_x = wrap(nodes), wrap(den)
                if v == "over":
                    frac = f"<mfrac>{num_x}{den_x}</mfrac>"
                elif v == "atop":
                    frac = f'<mfrac linethickness="0">{num_x}{den_x}</mfrac>'
                else:
                    frac = (f'<mrow><mo stretchy="true">(</mo><mfrac linethickness="0">{num_x}{den_x}'
                            f'</mfrac><mo stretchy="true">)</mo></mrow>')
                return [Node(frac)], stop
            atom = self.parse_atom()
            if atom is None:
                continue
            if self.level and atom.kind in ("bin", "rel") and atom.mo:
                text, attrs = atom.mo
                attrs = dict(attrs, lspace="0.05em", rspace="0.05em")
                atom = Node(_mo_xml(text, attrs), atom.kind, mo=(text, attrs))
            atom = self.parse_scripts(atom)
            nodes.append(atom)

    def parse_scripts(self, base: Node) -> Node:
        sub_x: Optional[str] = None
        sup_parts: List[str] = []
        sup_given = False
        limits = base.limits
        while True:
            t, v = self.peek()
            if t == "cmd" and v in ("limits", "nolimits", "displaylimits"):
                self.next()
                if base.kind == "op":
                    limits = v == "limits" or (v == "displaylimits" and self.display)
                continue
            if t == "'":
                self.next()
                sup_parts.append("<mo>′</mo>")
                continue
            if t in ("^", "_"):
                self.next()
                save = self.display
                self.display = False
                self.level += 1
                script = self.script_arg()
                self.level -= 1
                self.display = save
                if t == "_":
                    if sub_x is not None:
                        self.warn("TeX: double subscript")
                    sub_x = script
                else:
                    if sup_given:
                        self.warn("TeX: double superscript")
                    sup_given = True
                    sup_parts.append(script)
                continue
            break
        if sub_x is None and not sup_parts:
            return base
        sup_x = None
        if sup_parts:
            sup_x = sup_parts[0] if len(sup_parts) == 1 else "<mrow>" + "".join(sup_parts) + "</mrow>"
        if limits:
            if sub_x is not None and sup_x is not None:
                xml = f"<munderover>{base.xml}{sub_x}{sup_x}</munderover>"
            elif sub_x is not None:
                xml = f"<munder>{base.xml}{sub_x}</munder>"
            else:
                xml = f"<mover>{base.xml}{sup_x}</mover>"
        else:
            if sub_x is not None and sup_x is not None:
                xml = f"<msubsup>{base.xml}{sub_x}{sup_x}</msubsup>"
            elif sub_x is not None:
                xml = f"<msub>{base.xml}{sub_x}</msub>"
            else:
                xml = f"<msup>{base.xml}{sup_x}</msup>"
        kind = base.kind if base.kind in ("op", "ord", "inner", "close", "open") else "ord"
        return Node(xml, kind, word=base.word)

    def script_arg(self) -> str:
        t, v = self.peek()
        if t == "{":
            return self.arg(display=False)
        if t in ("eof", "}", "&", "^", "_"):
            self.warn("TeX: missing script argument")
            return "<mrow></mrow>"
        atom = self.parse_atom(single_digit=True)
        if atom is None:
            return "<mrow></mrow>"
        if atom.kind == "bin" and atom.mo:  # lone + or - in a script: ordinary
            text, attrs = atom.mo
            return _mo_xml(text, dict(attrs, lspace="0em", rspace="0em"))
        return atom.xml

    def parse_atom(self, single_digit: bool = False) -> Optional[Node]:
        t, v = self.next(single_digit=single_digit)
        if t == "{":
            p_nodes, stop = self.parse_expr()
            if self.next()[0] != "}":
                raise TexError("missing }")
            return Node(wrap(p_nodes), "ord")
        if t == "}":
            self.warn("TeX: unbalanced }")
            return None
        if t == "num":
            if self.font and self.font not in ("rm", "it"):
                return Node(f"<mn>{esc(''.join(_styled_char(c, self.font) for c in v))}</mn>")
            return Node(f"<mn>{esc(v)}</mn>")
        if t == "letter":
            return self.letter_run(v)
        if t in ("^", "_", "'"):
            # script with an empty base, e.g. {}^{14}C or ^2 at start
            self.pos -= 1
            return Node("<mrow></mrow>")
        if t == "~":
            return Node('<mspace width="0.25em"/>', "space")
        if t == "char":
            return self.char_atom(v)
        if t == "cmd":
            return self.command(v)
        return None

    def letter_run(self, first: str) -> Node:
        font = self.font
        if font in ("rm", "bf", "sf", "tt", "bfsf", "frak", "bb", "cal") and font != "cal":
            # upright text-like fonts: merge consecutive letters into one <mi>
            letters = [first]
            while self.pos < self.n and self.src[self.pos].isalpha():
                letters.append(self.src[self.pos])
                self.pos += 1
            text = "".join(_styled_char(c, font) for c in letters)
            return mi(text, normal=(font == "rm"))
        if font == "cal":
            return mi(_styled_char(first, "cal"))
        if font in ("it", "bfit"):
            return mi(_styled_char(first, font))
        if not first.isascii():
            kind = _UNI_KIND.get(first)
            if kind:
                return self.char_atom(first)
            normal = "Α" <= first <= "Ω"
            return mi(first, normal=normal)
        return mi(first)

    def char_atom(self, c: str) -> Optional[Node]:
        if c in CHAR_OPS:
            text, kind = CHAR_OPS[c]
            if c in "|/":
                return mo(text, "ord", stretchy="false", lspace="0em", rspace="0em")
            if kind in ("open", "close"):
                return mo(text, kind, stretchy="false")
            if c == ".":
                return mo(text, "ord", lspace="0em", rspace="0em")
            return mo(text, kind)
        kind = _UNI_KIND.get(c)
        if kind == "bigop":
            return self.big_op(c)
        if kind == "int":
            return self.integral(c)
        if kind in ("bin", "rel"):
            return mo(c, kind)
        if c in OPEN_CHARS:
            return mo(c, "open", stretchy="false")
        if c in CLOSE_CHARS:
            return mo(c, "close", stretchy="false")
        if c == "\\":
            return mo("\\", "ord")
        if c in "#$%&":
            return mo(c, "ord")
        if c.isspace():
            return None
        if c in "∞∂∇∀∃∅ℓℏ′":
            return mi(c)
        return mo(c, "ord")

    def big_op(self, ch: str) -> Node:
        if self.display:
            return Node(f'<mo largeop="true" movablelimits="false">{ch}</mo>', "op", limits=True)
        return Node(f'<mo largeop="false" movablelimits="false">{ch}</mo>', "op", limits=False)

    def integral(self, ch: str) -> Node:
        attr = 'largeop="true"' if self.display else 'largeop="false"'
        return Node(f"<mo {attr}>{ch}</mo>", "op", limits=False)

    def word_op(self, text: str, limits: bool) -> Node:
        return Node(f"<mi>{esc(text)}</mi>", "op", limits=limits and self.display, word=True)

    # -- commands --------------------------------------------------------------
    def command(self, name: str) -> Optional[Node]:
        if name in GREEK:
            ch = GREEK[name]
            if self.font in ("bf", "bfit"):
                ch = _styled_char(ch, "bfit" if self.font == "bfit" else "bf")
            return mi(ch)
        if name in GREEK_UPPER:
            ch = GREEK_UPPER[name]
            if self.font in ("bf", "bfit"):
                return mi(_styled_char(ch, self.font))
            italic = name.startswith("var") or self.font == "it"
            return mi(ch, normal=not italic)
        if name in SPACES:
            w = SPACES[name]
            return Node(f'<mspace width="{w}"/>', "space")
        if name in ("hspace", "hskip", "kern", "mkern", "mskip", "hphantom"):
            raw = self.expect_group_raw() if name in ("hspace", "hphantom") else self._dimen()
            if name == "hphantom":
                inner = wrap(self.sub(raw))
                return Node(f"<mphantom>{inner}</mphantom>", "ord")
            w = self._css_len(raw)
            return Node(f'<mspace width="{esc(w)}"/>', "space")
        if name in ("phantom", "vphantom"):
            inner = self.arg()
            return Node(f"<mphantom>{inner}</mphantom>", "ord")
        if name in ORD_SYMBOLS:
            return mi(ORD_SYMBOLS[name])
        if name in DOTS:
            return mo(DOTS[name], "ord", lspace="0.0556em", rspace="0.0556em")
        if name in ("{", "}"):
            return mo(name, "open" if name == "{" else "close", stretchy="false")
        if name in ("lbrace", "rbrace"):
            return mo("{" if name == "lbrace" else "}", "open" if name == "lbrace" else "close", stretchy="false")
        if name in ("langle", "lfloor", "lceil", "lvert", "lVert", "lbrack", "lgroup"):
            return mo(DELIMS["\\" + name], "open", stretchy="false")
        if name in ("rangle", "rfloor", "rceil", "rvert", "rVert", "rbrack", "rgroup"):
            return mo(DELIMS["\\" + name], "close", stretchy="false")
        if name in ("|", "Vert"):
            return mo("‖", "ord", stretchy="false", lspace="0em", rspace="0em")
        if name == "vert":
            return mo("|", "ord", stretchy="false", lspace="0em", rspace="0em")
        if name in ("neg", "lnot"):
            return mo("¬", "ord", form="prefix", lspace="0em", rspace="0em")
        if name in BIN:
            return mo(BIN[name], "bin")
        if name in REL:
            if name == "colon":
                return mo(":", "punct", lspace="0em", rspace="0.1667em")
            return mo(REL[name], "rel")
        if name == "not":
            nxt = self.parse_atom()
            if nxt is not None and nxt.mo:
                return mo(nxt.mo[0] + "\u0338", "rel")
            return nxt
        if name in BIG_OPS:
            return self.big_op(BIG_OPS[name])
        if name in INTEGRALS:
            return self.integral(INTEGRALS[name])
        if name in LIMIT_WORDS:
            return self.word_op(LIMIT_WORDS[name], True)
        if name == "arg":
            save = self.pos
            t, v = self.next()
            if t == "cmd" and v in ("max", "min"):
                return self.word_op("arg\u00a0" + v, True)
            self.pos = save
            return self.word_op("arg", False)
        if name in FUNC_WORDS:
            return self.word_op(name, False)
        if name in ("operatorname", "operatorname*", "DeclareMathOperator"):
            raw = self.expect_group_raw()
            text = re.sub(r"\\[,;: !]", " ", raw).replace("\\", "").replace("{", "").replace("}", "")
            return self.word_op(text.strip(), name.endswith("*"))
        if name == "mathop":
            inner_nodes = self.sub(self.expect_group_raw())
            inner = wrap(inner_nodes)
            # a lone letter in \mathop is upright (operator style)
            single = re.fullmatch(r"<mi>(.)</mi>", inner)
            if single:
                inner = f'<mi mathvariant="normal">{single.group(1)}</mi>'
            return Node(inner, "op", limits=self.display, word=True)
        if name in ("mathbin", "mathrel", "mathord", "mathopen", "mathclose", "mathpunct", "mathinner"):
            inner = self.arg()
            kind = {"mathbin": "bin", "mathrel": "rel", "mathord": "ord", "mathopen": "open",
                    "mathclose": "close", "mathpunct": "punct", "mathinner": "inner"}[name]
            return Node(inner, kind)
        if name in FONT_CMDS:
            return self.font_cmd(name)
        if name in TEXT_CMDS:
            return self.text_cmd(TEXT_CMDS[name])
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            return self.frac(name)
        if name in ("binom", "dbinom", "tbinom"):
            num, den = self.arg(False if name != "dbinom" else True), self.arg(False if name != "dbinom" else True)
            return Node(f'<mrow><mo stretchy="true" lspace="0em" rspace="0em">(</mo><mfrac linethickness="0">{num}{den}</mfrac>'
                        f'<mo stretchy="true" lspace="0em" rspace="0em">)</mo></mrow>', "inner")
        if name == "sqrt":
            idx = self.optional_raw()
            body = self.arg()
            if idx is not None:
                return Node(f"<mroot>{body}{wrap(self.sub(idx, False))}</mroot>")
            return Node(f"<msqrt>{body}</msqrt>")
        if name in ACCENTS:
            ch, stretchy = ACCENTS[name]
            body = self.arg()
            s = "true" if stretchy else "false"
            cls = ' class="hc-m-overline"' if name == "overline" else ""
            return Node(f'<mover accent="true"{cls}>{body}<mo stretchy="{s}">{esc(ch)}</mo></mover>')
        if name in UNDER_ACCENTS:
            ch, stretchy = UNDER_ACCENTS[name]
            body = self.arg()
            cls = ' class="hc-m-underline"' if name == "underline" else ""
            return Node(f'<munder accentunder="true"{cls}>{body}<mo stretchy="true">{esc(ch)}</mo></munder>')
        if name in ("underbrace", "overbrace", "underbracket", "overbracket"):
            body = self.arg()
            ch = {"underbrace": "⏟", "overbrace": "⏞", "underbracket": "⎵", "overbracket": "⎴"}[name]
            if name.startswith("under"):
                xml = f'<munder accentunder="true">{body}<mo stretchy="true">{ch}</mo></munder>'
            else:
                xml = f'<mover accent="true">{body}<mo stretchy="true">{ch}</mo></mover>'
            return Node(xml, "op", limits=True)
        if name in ("overset", "stackrel", "underset"):
            top = self.arg(False)
            base = self.parse_atom() or Node("<mrow></mrow>")
            tag = "munder" if name == "underset" else "mover"
            kind = base.kind if base.kind in ("rel", "bin") else "ord"
            return Node(f"<{tag}>{base.xml}{top}</{tag}>", kind)
        if name == "left":
            return self.left_right()
        if name in ("bigl", "Bigl", "biggl", "Biggl", "bigr", "Bigr", "biggr", "Biggr",
                    "bigm", "Bigm", "biggm", "Biggm", "big", "Big", "bigg", "Bigg"):
            base = name.rstrip("lrm") if name[-1] in "lrm" else name
            size = BIG_SIZES.get(base, "1.2em")
            ch = self.delimiter()
            kind = {"l": "open", "r": "close", "m": "rel"}.get(name[-1], "ord")
            if ch in OPEN_CHARS and kind == "ord":
                kind = "open"
            if ch in CLOSE_CHARS and kind == "ord":
                kind = "close"
            return mo(ch, kind, stretchy="true", symmetric="true", minsize=size, maxsize=size,
                      lspace="0em", rspace="0em")
        if name == "begin":
            return self.environment()
        if name in ("tag", "tag*"):
            self.expect_group_raw()
            self.warn("TeX: \\tag ignored inside math; use <hc-eq number=\"...\">")
            return None
        if name in ("label", "nonumber", "notag"):
            if name == "label":
                self.expect_group_raw()
            return None
        if name in ("displaystyle", "textstyle", "scriptstyle", "scriptscriptstyle"):
            rest, stop = self.parse_expr()
            self._unread_stop()
            ds = "true" if name == "displaystyle" else "false"
            lvl = {"displaystyle": "0", "textstyle": "0", "scriptstyle": "1", "scriptscriptstyle": "2"}[name]
            return Node(f'<mstyle displaystyle="{ds}" scriptlevel="{lvl}">{wrap(rest)}</mstyle>')
        if name in ("color", "textcolor"):
            color = self.expect_group_raw()
            body = self.arg() if name == "textcolor" else wrap(self.parse_expr()[0])
            if name == "color":
                self._unread_stop()
            safe = re.sub(r"[^#A-Za-z0-9(),.% -]", "", color)
            return Node(f'<mstyle style="color:{esc(safe)}">{body}</mstyle>')
        if name == "boxed":
            body = self.arg()
            return Node(f'<mrow class="hc-m-boxed">{body}</mrow>')
        if name == "cancel":
            body = self.arg()
            return Node(f'<mrow class="hc-m-cancel">{body}</mrow>')
        if name in ("mod", "bmod"):
            return mo("mod", "bin", lspace="0.2222em", rspace="0.2222em")
        if name == "pmod":
            body = self.arg()
            return Node(f'<mrow><mspace width="0.4em"/><mo stretchy="false">(</mo><mi>mod</mi>{THIN}{body}<mo stretchy="false">)</mo></mrow>')
        if name == "\\":
            return None
        if name in ("relax", "nolimits", "limits", "allowbreak", "nobreak"):
            return None
        if len(name) == 1 and not name.isalpha():
            return mo(name, "ord")
        self.warn(f"TeX: unknown command \\{name}")
        return Node(f'<merror><mtext>\\{esc(name)}</mtext></merror>')

    def _unread_stop(self) -> None:
        pass  # parse_expr only peeks the stop token; nothing to undo

    def _dimen(self) -> str:
        self.skip_ws()
        m = re.match(r"-?[\d.]+\s*[a-z]{2}", self.src[self.pos:])
        if not m:
            return "0em"
        self.pos += m.end()
        return m.group(0)

    @staticmethod
    def _css_len(raw: str) -> str:
        m = re.fullmatch(r"\s*(-?[\d.]+)\s*(em|ex|pt|px|mu|cm|mm|in)\s*", raw)
        if not m:
            return "0.25em"
        val, unit = m.groups()
        if unit == "mu":
            return f"{float(val) / 18:.4f}em"
        return f"{val}{unit}"

    def font_cmd(self, name: str) -> Node:
        variant = FONT_CMDS[name]
        raw = self.expect_group_raw()
        if name == "mathbf" and self.font == "it":
            variant = "bfit"
        nodes = self.sub(raw, font=variant)
        return Node(wrap(nodes), "ord")

    def text_cmd(self, style: str) -> Node:
        raw = self.expect_group_raw()
        parts: List[str] = []
        # inline $...$ inside \text{}
        for i, seg in enumerate(re.split(r"(?<!\\)\$", raw)):
            if i % 2 == 1:
                parts.append(wrap(self.sub(seg, font=None)))
                continue
            if not seg:
                continue
            seg = re.sub(r"\\([%&_#${}])", r"\1", seg)
            seg = seg.replace("~", "\u00a0").replace("\\ ", "\u00a0").replace("\\,", "\u2009")
            seg = seg.replace("--", "–").replace("``", "“").replace("''", "”")
            # leading/trailing spaces are trimmed in <mtext>; keep them as no-break spaces
            seg = re.sub(r"^ +", lambda m: "\u00a0" * len(m.group(0)), seg)
            seg = re.sub(r" +$", lambda m: "\u00a0" * len(m.group(0)), seg)
            attr = ""
            if style == "bold":
                attr = ' style="font-weight:bold"'
            elif style == "italic":
                attr = ' style="font-style:italic"'
            elif style == "sans":
                attr = ' style="font-family:var(--font-sans,sans-serif)"'
            elif style == "mono":
                attr = ' style="font-family:var(--font-mono,monospace)"'
            parts.append(f"<mtext{attr}>{esc(seg)}</mtext>")
        if not parts:
            return Node("<mtext></mtext>")
        if len(parts) == 1:
            return Node(parts[0])
        return Node("<mrow>" + "".join(parts) + "</mrow>")

    def frac(self, name: str) -> Node:
        style = {"frac": None, "dfrac": True, "tfrac": False, "cfrac": True}[name]
        # inside \frac the parts are in text style unless \dfrac
        inner_display = bool(style) if style is not None else False
        num = self.arg(inner_display)
        den = self.arg(inner_display)
        xml = f"<mfrac>{num}{den}</mfrac>"
        if style is True:
            xml = f'<mstyle displaystyle="true" scriptlevel="0">{xml}</mstyle>'
        elif style is False:
            xml = f'<mstyle displaystyle="false">{xml}</mstyle>'
        return Node(xml, "inner")

    def delimiter(self) -> str:
        t, v = self.next()
        if t == "char" or t == "letter":
            if v == ".":
                return ""
            return DELIMS.get(v, v)
        if t == "cmd":
            key = "\\" + v
            if key in DELIMS:
                return DELIMS[key]
            if v in REL:
                return REL[v]
            self.warn(f"TeX: unknown delimiter \\{v}")
            return ""
        if t in ("{", "}"):
            self.warn("TeX: use \\{ \\} for brace delimiters")
            return ""
        return ""

    def left_right(self) -> Node:
        open_ch = self.delimiter()
        parts: List[str] = []
        if open_ch:
            parts.append(_mo_xml(open_ch, {"fence": "true", "form": "prefix", "stretchy": "true",
                                           "symmetric": "true", "lspace": "0em", "rspace": "0em"}))
        while True:
            nodes, stop = self.parse_expr()
            parts.append(row_xml(nodes))
            t, v = self.next()
            if t == "cmd" and v == "middle":
                ch = self.delimiter()
                if ch:
                    parts.append(_mo_xml(ch, {"fence": "true", "stretchy": "true", "symmetric": "true",
                                              "lspace": "0.1667em", "rspace": "0.1667em"}))
                continue
            if t == "cmd" and v == "right":
                close_ch = self.delimiter()
                if close_ch:
                    parts.append(_mo_xml(close_ch, {"fence": "true", "form": "postfix", "stretchy": "true",
                                                    "symmetric": "true", "lspace": "0em", "rspace": "0em"}))
                break
            self.warn("TeX: \\left without matching \\right")
            if t != "eof":
                self.pos -= len(v) + (1 if t == "cmd" else 0)
            break
        return Node("<mrow>" + "".join(p for p in parts if p) + "</mrow>", "inner")

    # -- environments ------------------------------------------------------------
    def environment(self) -> Node:
        env = self.expect_group_raw().strip()
        colspec = None
        if env in ("array", "subarray"):
            colspec = re.sub(r"[^lcr]", "", self.expect_group_raw())
        rows = self.table_rows(env)
        base_env = env.rstrip("*")
        if base_env in ("matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "smallmatrix"):
            table = self.mtable(rows, ["center"], display=False, spacing="1em")
            fences = {"pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "Bmatrix": ("{", "}"),
                      "vmatrix": ("|", "|"), "Vmatrix": ("‖", "‖")}.get(base_env)
            if fences:
                return Node(self.fenced(fences[0], table, fences[1]), "inner")
            return Node(table, "inner")
        if base_env in ("cases", "dcases", "rcases"):
            table = self.mtable(rows, ["left", "left"], display=base_env == "dcases", spacing="1em")
            if base_env == "rcases":
                return Node(self.fenced("", table, "}"), "inner")
            return Node(self.fenced("{", table, ""), "inner")
        if base_env in ("aligned", "align", "alignat", "split", "eqnarray", "flalign"):
            return Node(self.mtable(rows, ["right", "left"], display=True, spacing="0em 2em", align_rel=True), "inner")
        if base_env in ("gathered", "gather", "multline", "equation"):
            return Node(self.mtable(rows, ["center"], display=True, spacing="0"), "inner")
        if base_env in ("array", "subarray"):
            aligns = [{"l": "left", "c": "center", "r": "right"}[c] for c in (colspec or "c")]
            return Node(self.mtable(rows, aligns, display=False, spacing="1em", cycle=False), "inner")
        self.warn(f"TeX: unknown environment {env!r}, rendered as matrix")
        return Node(self.mtable(rows, ["center"], display=False, spacing="1em"), "inner")

    def table_rows(self, env: str) -> List[List[List[Node]]]:
        rows: List[List[List[Node]]] = []
        cells: List[List[Node]] = []
        while True:
            nodes, stop = self.parse_expr()
            cells.append(nodes)
            t, v = self.next()
            if t == "&":
                continue
            if t == "cmd" and v in ("\\", "cr"):
                self.optional_raw()  # \\[2pt]
                rows.append(cells)
                cells = []
                continue
            if t == "cmd" and v == "end":
                end_name = self.expect_group_raw().strip()
                if end_name != env:
                    self.warn(f"TeX: \\begin{{{env}}} closed by \\end{{{end_name}}}")
                break
            if t == "eof":
                self.warn(f"TeX: missing \\end{{{env}}}")
                break
            if t == "}":
                self.warn("TeX: unbalanced } in environment")
                continue
            self.warn(f"TeX: unexpected {v!r} in environment")
        if any(c for c in cells):
            rows.append(cells)
        return rows

    def mtable(self, rows: List[List[List[Node]]], aligns: List[str], display: bool,
               spacing: str, align_rel: bool = False, cycle: bool = True) -> str:
        out = []
        ds = "true" if display else "false"
        for r in rows:
            tds = []
            for j, cell in enumerate(r):
                if cycle:
                    al = aligns[j % len(aligns)]
                else:
                    al = aligns[j] if j < len(aligns) else aligns[-1]
                if align_rel and j % 2 == 1:
                    cell = [Node("<mi></mi>")] + cell  # relation keeps infix spacing
                pad_l = "0" if (align_rel and j % 2 == 1) or j == 0 else (
                    "2em" if align_rel else "0.5em")
                pad_r = "0" if (align_rel and j % 2 == 0) or j == len(r) - 1 else "0.5em"
                style = f"text-align:{al};padding:0.2em {pad_r} 0.2em {pad_l}"
                tds.append(f'<mtd columnalign="{al}" style="{style}">{wrap(cell)}</mtd>')
            out.append("<mtr>" + "".join(tds) + "</mtr>")
        cols = " ".join(aligns)
        return (f'<mtable displaystyle="{ds}" columnalign="{cols}" columnspacing="{spacing}" '
                f'rowspacing="0.3em">{"".join(out)}</mtable>')

    @staticmethod
    def fenced(left: str, inner: str, right: str) -> str:
        parts = []
        if left:
            parts.append(_mo_xml(left, {"fence": "true", "form": "prefix", "stretchy": "true",
                                        "symmetric": "true", "lspace": "0em", "rspace": "0.1667em"}))
        parts.append(inner)
        if right:
            parts.append(_mo_xml(right, {"fence": "true", "form": "postfix", "stretchy": "true",
                                         "symmetric": "true", "lspace": "0.1667em", "rspace": "0em"}))
        return "<mrow>" + "".join(parts) + "</mrow>"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def split_top_rows(tex: str) -> List[str]:
    """Split on top-level ``\\\\`` (outside braces and environments)."""
    rows, depth, env, start, i = [], 0, 0, 0, 0
    while i < len(tex):
        c = tex[i]
        if c == "\\":
            if tex.startswith("\\begin", i):
                env += 1
            elif tex.startswith("\\end", i):
                env -= 1
            elif tex.startswith("\\\\", i) and depth == 0 and env == 0:
                rows.append(tex[start:i])
                i += 2
                m = re.match(r"\s*\[[^\]]*\]", tex[i:])
                if m:
                    i += m.end()
                start = i
                continue
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        i += 1
    rows.append(tex[start:])
    return [r for r in rows if r.strip()]


def _has_top_amp(tex: str) -> bool:
    depth = env = 0
    i = 0
    while i < len(tex):
        if tex[i] == "\\":
            if tex.startswith("\\begin", i):
                env += 1
            elif tex.startswith("\\end", i):
                env -= 1
            i += 2
            continue
        if tex[i] == "{":
            depth += 1
        elif tex[i] == "}":
            depth -= 1
        elif tex[i] == "&" and depth == 0 and env == 0:
            return True
        i += 1
    return False


def tex_to_mathml(tex: str, display: bool = False,
                  warn: Optional[Callable[[str], None]] = None) -> str:
    """Convert a TeX math string to a ``<math>`` element (MathML Core).

    Never raises: parse errors render as ``<merror>`` and are reported via ``warn``.
    Top-level ``\\\\`` splits the formula into rows (``&`` aligns them).
    """
    warnings: List[str] = []
    report = warn or warnings.append
    src = tex.strip()
    try:
        rows = split_top_rows(src)
        if len(rows) > 1:
            if _has_top_amp(src):
                body_src = "\\begin{aligned}" + src + "\\end{aligned}"
                p = Parser(body_src, True, report)
                nodes, _ = p.parse_expr()
                body = row_xml(nodes)
            else:
                body = multline(rows, display, report)
        else:
            p = Parser(src, display, report)
            nodes, stop = p.parse_expr()
            while stop[0] != "eof":  # stray } or & at top level: skip and continue
                report(f"TeX: unexpected {stop[1]!r} at top level in {src[:40]!r}")
                p.next()
                more, stop = p.parse_expr()
                nodes.extend(more)
            body = row_xml(nodes) or "<mrow></mrow>"
    except (TexError, RecursionError, IndexError, KeyError) as exc:
        report(f"TeX parse error ({exc}) in {src[:60]!r}")
        body = f"<merror><mtext>{esc(src)}</mtext></merror>"
    mode = "block" if display else "inline"
    disp = ' displaystyle="true"' if display else ""
    return (f'<math display="{mode}"{disp} class="hc-math">'
            f"<semantics>{body if body.startswith('<mrow') else '<mrow>' + body + '</mrow>'}"
            f'<annotation encoding="application/x-tex">{esc(src)}</annotation></semantics></math>')


def multline(rows: List[str], display: bool, report: Callable[[str], None]) -> str:
    """Rows without ``&``: first row flush left, continuation rows indented."""
    trs = []
    for i, r in enumerate(rows):
        p = Parser(r, display, report)
        nodes, _ = p.parse_expr()
        pad = "0" if i == 0 else "2em"
        trs.append(f'<mtr><mtd columnalign="left" style="text-align:left;padding:0.25em 0 0.25em {pad}">'
                   f"{wrap(nodes)}</mtd></mtr>")
    ds = "true" if display else "false"
    return f'<mtable displaystyle="{ds}" columnalign="left" class="hc-m-multline">{"".join(trs)}</mtable>'


# ---------------------------------------------------------------------------
# <hc-eq> directive
# ---------------------------------------------------------------------------

def _find_colon(line: str) -> int:
    """Index of the first ``:`` at brace depth 0 that is not ``\\:``."""
    depth = 0
    for i, c in enumerate(line):
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == ":" and depth == 0 and (i == 0 or line[i - 1] != "\\"):
            return i
    return -1


def inline_rich(text: str, math: Callable[..., str]) -> str:
    """Escape text; ``$..$`` and ``\\(..\\)`` spans become inline MathML."""
    out = []
    pattern = re.compile(r"\$(.+?)\$|\\\((.+?)\\\)")
    pos = 0
    for m in pattern.finditer(text):
        out.append(esc(text[pos:m.start()]))
        out.append(math(m.group(1) or m.group(2), False))
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


def render_eq(attrs: Dict[str, str], body: str, ctx) -> str:
    """``<hc-eq id label number ref-label>TeX [--- legend lines]</hc-eq>``"""
    from hc.common import dedent_body  # local import keeps the module standalone

    text = dedent_body(body)
    lines = text.splitlines()
    eq_lines, legend_lines, in_legend = [], [], False
    for ln in lines:
        if not in_legend and ln.strip() == "---":
            in_legend = True
            continue
        (legend_lines if in_legend else eq_lines).append(ln)
    tex = "\n".join(eq_lines).strip()

    tag_m = re.search(r"\\tag\*?\{([^}]*)\}", tex)
    tag = None
    if tag_m:
        tag = tag_m.group(1).strip()
        tex = (tex[:tag_m.start()] + tex[tag_m.end():]).strip()
    tex = re.sub(r"\\label\{[^}]*\}", "", tex)

    number_attr = attrs.get("number", "auto").strip()
    num_text = None
    if number_attr.lower() in ("no", "none", "false", "off"):
        num_text = None
    elif number_attr.lower() in ("auto", "", "yes"):
        if tag is not None:
            num_text = tag
        else:
            num_text = str(ctx.next_equation())
    else:
        num_text = number_attr.strip("()")

    def math(t: str, display: bool = False) -> str:
        return tex_to_mathml(t, display, warn=ctx.warn)

    eid = attrs.get("id") or (f"eq-{num_text}" if num_text and re.fullmatch(r"[\w.-]+", num_text)
                             else ctx.uid("eq"))
    label = attrs.get("label") or attrs.get("title") or ""
    ref_label = attrs.get("ref-label") or (f"Eq. {num_text}" if num_text else (label or "Equation"))
    aria = f"Equation {num_text}" if num_text else "Equation"
    if label:
        aria += f": {label}"

    parts = [f'<div class="hc-eq" id="{esc(eid)}" data-ref-label="{esc(ref_label)}"'
             + (f' data-eq-number="{esc(num_text)}"' if num_text else "") + ">"]
    if label:
        parts.append(f'<div class="hc-eq-label">{esc(label)}</div>')
    parts.append('<div class="hc-eq-row">')
    parts.append(f'<div class="hc-eq-scroll" tabindex="0" role="group" aria-label="{esc(aria)}">'
                 f"{math(tex, True)}</div>")
    if num_text:
        parts.append(f'<span class="hc-eq-num" aria-hidden="true">({esc(num_text)})</span>')
    parts.append("</div>")

    items = []
    for ln in legend_lines:
        if not ln.strip():
            continue
        k = _find_colon(ln)
        if k < 0:
            ctx.warn(f"hc-eq legend line has no ':' separator: {ln.strip()!r}")
            continue
        sym, desc = ln[:k].strip(), ln[k + 1:].strip()
        items.append(f"<div><dt>{math(sym, False)}</dt><dd>{inline_rich(desc, math)}</dd></div>")
    if items:
        parts.append('<dl class="hc-eq-legend">' + "".join(items) + "</dl>")
    parts.append("</div>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

CORPUS = [
    r"\max_{\phi\in\Phi} u_0(\phi,\pi^*(\phi)) \quad \text{s.t.} \quad \sum_{d\in D} \mathrm{cost}(d)\cdot \mathrm{intensity}(d) \le B",
    r"\pi_i^*(\phi) \in \arg\max_{\pi_i\in\Pi_i} \mathbb{E}_{M_\phi,\pi}\left[\sum_{t=0}^{\infty}\gamma^t r_{i,t}\right]",
    r"EB_i(t+1) = (1-\lambda_i)\cdot \operatorname{clip}\left(EB_i(t)\cdot\frac{\phi_{\text{enf}}(t+1)}{\phi_{\text{enf}}(t)} + \alpha\cdot\Delta\phi_{\text{enf}}\cdot(1-d_i),\,0,\,1\right) + \lambda_i\cdot EB_i(0)",
    r"\mathcal{L}_{\mathrm{DPO}}(\theta;\theta_{\mathrm{ref}}) = -\mathbb{E}_{(x,y^+,y^-)\sim D}\left[\log\sigma\left(\beta\log\frac{\pi_\theta(y^+\mid x)}{\pi_{\mathrm{ref}}(y^+\mid x)} - \beta\log\frac{\pi_\theta(y^-\mid x)}{\pi_{\mathrm{ref}}(y^-\mid x)}\right)\right]",
    r"|H_t - H_{t-1}| < \epsilon",
    r"\mathcal{L}_{\mathrm{SFT}}(\theta) = -\sum_{t=1}^{T}\log P_\theta(y_t\mid y_{<t}, x_{\text{persona}}, x_{\text{question}})",
    r"x^2 + y^2 = z^2",
    r"f'(x) = \lim_{h\to 0}\frac{f(x+h)-f(x)}{h}",
    r"f''(x)^2",
    r"\sqrt{2}\approx 1.414",
    r"\sqrt[3]{x^3+y^3}",
    r"\dfrac{1}{2} + \tfrac{a}{b}",
    r"\binom{n}{k} = \frac{n!}{k!(n-k)!}",
    r"\int_0^1 x\,dx = \tfrac12",
    r"\oint_C \vec{F}\cdot d\vec{r}",
    r"\prod_{i=1}^n p_i \ne 0",
    r"\bigcup_{k} A_k \subseteq \bigcap_j B_j",
    r"\hat{y} = \bar{x} + \tilde{z} + \dot{q} + \ddot{q} + \widehat{xyz}",
    r"\overline{AB} \perp \underline{CD}",
    r"\underbrace{a+b+c}_{\text{three terms}} = \overbrace{x+y}^{2}",
    r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}\begin{bmatrix}1\\0\end{bmatrix}",
    r"\begin{matrix} 1 & 2 \\ 3 & 4\end{matrix}",
    r"|x| = \begin{cases} x & \text{if } x \ge 0 \\ -x & \text{otherwise}\end{cases}",
    r"\begin{aligned} a &= b + c \\ &= d \end{aligned}",
    r"\left\langle u, v \right\rangle \le \left\| u \right\| \, \left\| v \right\|",
    r"\left\lfloor \frac{n}{2} \right\rceil",
    r"\left. \frac{df}{dx} \right|_{x=0}",
    r"P\left(A \middle| B\right) = \frac{P(B\mid A)P(A)}{P(B)}",
    r"\alpha\beta\gamma\delta\varepsilon\zeta\eta\theta\vartheta\iota\kappa\lambda\mu\nu\xi\pi\varpi\rho\varrho\sigma\varsigma\tau\upsilon\phi\varphi\chi\psi\omega",
    r"\Gamma\Delta\Theta\Lambda\Xi\Pi\Sigma\Upsilon\Phi\Psi\Omega\varGamma",
    r"\mathbb{R}^n \times \mathbf{x} \cdot \boldsymbol{\theta} + \mathsf{A} + \mathit{eff}",
    r"\forall x \exists y: \neg (x \land y) \lor \top",
    r"a \ll b \gg c \simeq d \equiv e \propto f \notin g \cup h \cap i",
    r"x \to y \rightarrow z \leftarrow w \Rightarrow v \iff u \mapsto t",
    r"a \pm b \mp c \div d \ast e \star f \circ g",
    r"\nabla f \cdot \partial_x g = \infty",
    r"1, 2, \ldots, n \quad a_1 + \cdots + a_n \quad \dots",
    r"a\,b\;c\:d\quad e\qquad f\!g",
    r"\mathop{\mathrm{softmax}}_{j} z_j",
    r"\operatorname*{argmax}_{k} s_k + \argmin_x f(x)",
    r"\sup_{n} a_n - \inf_n b_n + \min_{i} c_i",
    r"\exp(x) + \ln y + \log_2 z + \sin\theta\cos\theta + \det A + \Pr[X]",
    r"\mathbb{E}[X] = \sum_x x\, p(x)",
    r"y = mx + b \tag{5}",
    r"\label{eq:x} e^{i\pi} + 1 = 0",
    r"\unknowncommand{x} + 1",
    r"a^{b^{c}} + x_{i_{j}}",
    r"\text{if $x>0$ then } y",
    r"\{1, 2\} \parallel \|v\| \mid \sim",
    r"\bigl( x \bigr) + \Big[ y \Big]",
    r"a < b > c & d",
    r"\frac{\partial L}{\partial w_{ij}}",
    r"x = 1 \\ y = 2",
]


def _selftest() -> int:
    import xml.dom.minidom

    bad = 0
    for i, tex in enumerate(CORPUS):
        for display in (False, True):
            warns: List[str] = []
            out = tex_to_mathml(tex, display, warn=warns.append)
            try:
                xml.dom.minidom.parseString(out.replace("&nbsp;", "&#160;"))
            except Exception as exc:  # pragma: no cover
                bad += 1
                print(f"FAIL [{i}] {tex!r}: {exc}\n{out}\n")
                continue
            if "<merror>" in out and "unknown" not in tex:
                print(f"ERR  [{i}] {tex!r}: merror in output; {warns}")
                bad += 1
        if warns:
            print(f"warn [{i}] {warns}")
    print(f"{len(CORPUS)} expressions x 2 modes, {bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    src = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or CORPUS[0]
    print(tex_to_mathml(src, "--inline" not in sys.argv))
