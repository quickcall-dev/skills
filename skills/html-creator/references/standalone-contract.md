# Standalone document contract

## Content authority

The document states, near the top:

- what the source is (title, kind, date, pages) and what the document covers;
- what it leaves out or simplifies;
- which parts are interpretation, illustration, or inference rather than the source (mark them in place with a `.callout.warn` or a caption note);
- which external contracts or papers remain authoritative (reference list with `id="ref-N"`).

## Reading path

Use the sections that apply, in this order:

1. Header: eyebrow, title, dek, source line.
2. Summary: `.tldr`, `.abstract`, or `.key-takeaways`, then `.stat-grid` with the 3–5 numbers that matter.
3. Problem and context.
4. Method, model, or architecture — with figures next to the text they explain.
5. Results, evaluation, or targets.
6. Limits, gaps, open questions.
7. Glossary.
8. References.

## File behavior

The generated file must:

- contain one inline `<style>` and one inline `<script>`;
- make zero network requests (no fonts, images, CSS, or scripts from elsewhere);
- work from `file://` and through a local HTTP server;
- read completely with JavaScript disabled (contents list, sidenotes, figures, math all present);
- give every SVG figure `role="img"` and an `aria-label`, plus a caption;
- print without the top bar, rail, or buttons.

## Responsive behavior

- Breakpoints: ≥1200 px three tracks (rail, prose, margin); 641–1199 px single column with a contents sheet; ≤640 px phone.
- The page never scrolls horizontally at any width.
- Tables keep their natural width inside `.table-wrap`, which scrolls.
- Directives render a separate phone layout where one layout cannot serve both. Sequence diagrams, very wide flows, and long equations may scroll inside their own frame on phones; every figure has an Expand view.
- Rendered text is never under 10.5 px, including SVG text after scaling.
