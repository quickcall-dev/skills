---
name: html-creator
description: Turn research, papers, proposals, specs, and long Markdown notes into one standalone, responsive, offline HTML reading document with built-in visual tools — auto-layout flowcharts, sequence/cycle/tree/quadrant/Venn diagrams, data charts, typeset math (TeX → MathML), pseudocode, comparisons, citations, sidenotes, and a contents rail. Use when someone wants a dense document made easier to read, a research brief, a findings or architecture write-up, or a technical manual as a single HTML file. Do not use for marketing sites or app UIs.
metadata:
  author: make-skill-templates
  version: "2.0"
license: Apache-2.0
compatibility: Compatible with Claude Code, Pi, and Codex. Requires Python 3.9+ and uv. Browser QA uses Playwright (fetched by uv) with a cached or installed Chromium. Output is a single HTML file that opens from disk in any modern browser.
allowed-tools: Read Bash(uv:*) Bash(python3:*)
---

# HTML Creator

Make dense material easy to read. The output is ONE `.html` file: all CSS, JS, SVG, and math inline, no network, works with JavaScript off, prints cleanly, light and dark themes, responsive from 390 px phones to 1440 px desktops.

You write an HTML **content fragment**. It uses two kinds of building blocks:

- **CSS components** — plain HTML with classes (`.tldr`, `.stat-grid`, `.callout`, `.compare`, `.layer-stack`, …). Catalog: [references/components.md](references/components.md).
- **Directives** — `<hc-*>` tags with a small text DSL. The builder turns them into static SVG/HTML at build time. Inline TeX `\( … \)` and display `\[ … \]` become MathML anywhere in prose.

## Workflow

1. **Read the source fully.** Note every number, equation, figure, table, claim, and reference. Fidelity beats decoration.
2. **Plan the reading path.** Outline h2 sections (one idea each). For every section ask: *what would a picture explain faster than a paragraph?* Use the picker below. Put a TL;DR and key numbers first.
3. Read [references/human-taste.md](references/human-taste.md), then the reference file for each tool you use.
4. Copy `examples/gallery/meta.json` and write `content.html`. Start from the closest gallery part in `examples/gallery/parts/`.
5. Build:

   ```bash
   uv run --no-project python scripts/create_document.py \
     --meta meta.json --content content.html --out out/brief.html --strict
   ```

6. Check structure, then check in a real browser:

   ```bash
   uv run --no-project python scripts/check_document.py out/brief.html
   uv run --no-project --with playwright python scripts/qa_browser.py out/brief.html --dark
   ```

   `qa_browser.py` tests 1440/1024/768/390 px in light and dark: page overflow, elements past the edge, text under 10.5 px (SVG included), overlapping SVG labels, console errors, network requests, broken anchors. It saves full-page screenshots — **open and look at them** (at least 1440 and 390). Fix and rebuild until clean.
7. **Fidelity pass.** Compare the HTML against the source: every equation, number, name, and reference must match. Prefer a second agent that reads the source and the built page independently and writes a findings table. Common misses found in testing:
   - A redrawn source figure gains edges, decisions, or exits the source does not draw. Title it "redrawn" and say in the caption what you added.
   - A TL;DR invents scale ("thousands") or drops conditions (stop rules, caveats, exceptions).
   - Abstract-level commitments (validation plans, open-source plans) and intro claims with citations vanish; uncited references are a signal.
   - Diagram positions (quadrant, spectrum) are interpretation. Say so in the caption.
   - Symbol legends define symbols the source leaves undefined. Mark "our reading".
   - Mixed units plotted on one axis. Use a table instead.

## Visual picker

| The source says… | Use |
|---|---|
| A process, pipeline, decision, architecture | `<hc-flow>` — [flow.md](references/directives/flow.md) |
| Messages between actors over time | `<hc-seq>` — [diagrams.md](references/directives/diagrams.md) |
| An iterative / closed loop | `<hc-cycle>` |
| A hierarchy, taxonomy, decomposition | `<hc-tree>` |
| Positioning on two axes, related work map | `<hc-quadrant>` |
| Overlap between concepts | `<hc-venn>` |
| Stacked architecture layers with inputs/outputs | `.layer-stack` |
| A continuum between two poles | `.spectrum` |
| Ordered stages (short) | `.pipeline` / `.steps` |
| Dates, phases, history | `.timeline` |
| Compare quantities | `<hc-chart type="hbar|bar">` — [charts.md](references/directives/charts.md) |
| Trend over time | `<hc-chart type="line">`, inline `<hc-spark>` |
| Before → after, two conditions | `<hc-chart type="dot|slope">` |
| Result vs threshold / target | `<hc-chart type="target">` |
| Composition, shares | `<hc-chart type="stacked100">` |
| Matrix of values | `<hc-chart type="heatmap">` |
| An equation | `<hc-eq>` with symbol legend — [math.md](references/directives/math.md) |
| An algorithm | `<hc-algo>` — [algo.md](references/directives/algo.md) |
| Options or approaches side by side | `.compare`, `.pros-cons`, table |
| The 3–5 numbers that matter | `.stat-grid` |
| Summary first | `.tldr`, `.key-takeaways`, `.abstract` |
| Caveats, gaps, open questions | `.callout.warn`, `.callout.question`, `.question-list` |
| An aside that would break the flow | `<hc-note>` sidenote |
| A citation | `<hc-cite ref="3">` + `<ol class="refs">` with `id="ref-3"` |
| Terms the reader must know | `.glossary` |

## Rules

- One idea per h2. h2/h3 get ids automatically and form the contents rail.
- Picture first, then the paragraph that explains it. Never use a diagram as decoration.
- Keep every figure captioned. Captions say what to notice, not what the figure is.
- Directives never hard-code colors; semantic classes only (`accent`, `good`, `warn`, `bad`, `muted`).
- Keep flowcharts ≤ 15 nodes. Split bigger systems into an overview plus detail figures.
- Mark illustrative or inferred content. Never invent numbers.
- No `<details>`/collapsibles: everything is visible and printable.
- No external fonts, images, scripts, or styles.
- Tables go inside `.table-wrap` so only the table scrolls on phones.

## Layouts

`meta.layout`: `article` (default — contents rail, prose column, wide figures, sidenote margin) or `manual` (legacy full-width section layout; see `examples/showcase/`).

## Files

- `scripts/create_document.py` — builder. `scripts/hc/` — directive modules (`common.py` is the contract for adding new ones).
- `scripts/check_document.py`, `scripts/qa_browser.py` — validation.
- `assets/css/NN-*.css`, `assets/js/NN-*.js` — inlined in order. `00-tokens.css` holds the theme.
- `examples/gallery/` — every component and directive, built with `parts/*.html`.

## Install

Clone or symlink this folder into `~/.claude/skills/` (Claude Code) or `~/.agents/skills/` (Pi, Codex). Keep the folder name `html-creator`.
