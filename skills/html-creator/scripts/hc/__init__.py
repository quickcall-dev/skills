"""Directive registry for html-creator.

Each entry maps a tag name (without the ``hc-`` prefix) to ``module:function``.
Modules are imported lazily so one broken module never blocks a build.
"""

from __future__ import annotations

import importlib
from typing import Callable, Dict, Optional

DIRECTIVES: Dict[str, str] = {
    # diagrams
    "flow": "flow:render",          # <hc-flow> mermaid-like flowchart, auto layout
    "seq": "diagrams:render_seq",   # <hc-seq> sequence diagram
    "cycle": "diagrams:render_cycle",  # <hc-cycle> closed loop of steps
    "tree": "diagrams:render_tree",    # <hc-tree> hierarchy from indented list
    "quadrant": "diagrams:render_quadrant",  # <hc-quadrant> 2x2 matrix with points
    "venn": "diagrams:render_venn",    # <hc-venn> 2-3 set overlap
    # data
    # <hc-chart type=bar|hbar|stacked|stacked100|line|scatter|dot|slope|target|waterfall|histogram|heatmap|progress|donut>
    "chart": "charts:render",
    "spark": "charts:render_spark", # <hc-spark> inline sparkline
    # math and code
    "eq": "mathml:render_eq",       # <hc-eq> numbered display equation + symbol legend
    "algo": "algo:render",          # <hc-algo> pseudocode with line numbers
    # text
    "note": "text:render_note",     # <hc-note> sidenote
    "cite": "text:render_cite",     # <hc-cite ref="2,3"> citation link
}


def resolve(name: str) -> Optional[Callable]:
    spec = DIRECTIVES.get(name)
    if not spec:
        return None
    module_name, func_name = spec.split(":")
    module = importlib.import_module(f"hc.{module_name}")
    return getattr(module, func_name)
