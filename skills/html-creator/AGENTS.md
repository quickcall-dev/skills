# Agent guide for html-creator

Use this folder to turn research, papers, proposals, findings, plans, and manuals into one standalone HTML file that opens from disk. Read `SKILL.md` first; it has the workflow and the visual picker.

## Human taste to preserve

The reader wants dense material made easier, not a slide deck. Calm editorial layout, serif prose, sans apparatus, real diagrams where a picture explains faster than text, every important number and equation visible.

The reviewer rejects:

- collapsible sections or hidden tabs;
- diagrams used as decoration, or diagrams on disk but absent from the HTML;
- invented numbers, or interpretation not marked as such;
- text that shrinks to fit, page-level horizontal scroll, overlapping labels;
- dark cards with low-contrast text, thick one-sided accent stripes, decorative gradients;
- generic headings that do not state the section purpose;
- a file that depends on another document to make sense.

## Build and check

```bash
uv run --no-project python scripts/create_document.py \
  --meta meta.json --content content.html --out out/doc.html --strict
uv run --no-project python scripts/check_document.py out/doc.html
uv run --no-project --with playwright python scripts/qa_browser.py out/doc.html --dark
```

Open the screenshots `qa_browser.py` writes and look at them. Rebuild the gallery after changing CSS or a directive:

```bash
cat examples/gallery/parts/*.html > /tmp/gallery-content.html
uv run --no-project python scripts/create_document.py --meta examples/gallery/meta.json \
  --content /tmp/gallery-content.html --out examples/gallery/gallery.html --strict
```

## Extending

- New directive: add `scripts/hc/<module>.py` with `render(attrs, body, ctx) -> str`, register it in `scripts/hc/__init__.py`, style it in `assets/css/5x-<module>.css` using tokens and the SVG vocabulary in `40-viz-common.css`, document it in `references/directives/`, demo it in `examples/gallery/parts/`.
- New CSS component: `assets/css/30-components.css` + `references/components.md`.
- Never hard-code colors; never rename tokens in `00-tokens.css` or classes in `40-viz-common.css`.

## Completion gate

Do not call a document complete until `--strict` builds clean, `check_document.py` passes, `qa_browser.py --dark` is `[ok]` at all widths, you have looked at the 1440 and 390 screenshots, and every equation, number, and reference matches the source.
