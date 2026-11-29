# Human taste for research documents

## Desired character

The document must read like a well-set technical book or a Distill article: calm, dense, exact, with visual explanation where it helps. It must not feel like a landing page, dashboard, or slide deck. No hero sections, decorative gradients, glass effects, or marketing words.

## Typography

- **Prose is serif, UI is sans.** Body text uses the system serif stack (Charter, Iowan Old Style, Sitka, Cambria, Palatino, Georgia). Serifs with a large x-height stay readable for long sessions and separate "the argument" from "the apparatus". Headings, figure chrome, tables, captions, labels, and navigation use the system sans, so data and controls read as one system with the SVG figures.
- Body text is 18 px (17 px on phones) with line height about 1.65. The column is 68ch: about 70–80 characters per line.
- Headings are short, sentence case, and contain a noun. Use h2 for sections, h3 for subsections, h4 rarely.
- Numbers in tables and stats use tabular figures. Numeric columns align right (`.num`).
- Do not shrink text to make something fit. Text under 15 px is only for captions, labels, and notes, never under 12 px in HTML or 10.5 px in SVG.
- Use small caps (`.caps`) for runs of acronyms in prose if they dominate a line.

## Layout

- Keep one content edge: everything starts at the left edge of the prose column. Only wide figures, tables, and comparisons break out, and they break out symmetrically or into the margin.
- On wide screens use three tracks: contents rail, prose, margin. Sidenotes and short margin notes live in the margin.
- Separate sections with a hairline and space above the h2, not with alternating backgrounds or boxes.
- Put more space above a heading than below it. Put more space around a figure than between paragraphs.
- Use borders and tinted grounds to group, not shadows. One radius family (10 px blocks, 6 px controls, pills for badges).
- Use a light paper ground by default and respect the reader's dark-mode setting. Reserve dark surfaces for code.
- The page must never scroll horizontally. Wide tables and diagrams scroll inside their own frame.

## Navigation

- One slim, opaque top bar: document mark, title, kind and reading time, a theme toggle, and on small screens a Contents button.
- The contents rail is generated from h2/h3 and highlights the current section. On tablets and phones it opens as a sheet. Without JavaScript it is printed at the end of the page and the top-bar link jumps to it.
- Put the document's own summary (tl;dr, abstract, or key takeaways) right after the header.

## Components

- Use the plainest component that carries the idea. A paragraph with one bold phrase often beats a card grid.
- Use a component when it removes reading effort: a comparison the reader would otherwise build in their head, a number they must remember, a term they must look up.
- Never hide content: no tabs, accordions, `<details>`, or "read more". Everything prints.
- Callouts: one idea each, at most two in a row. Pick the variant that names the kind of attention (note, insight, caution, risk, question, source quote).
- Stats: 3–4 numbers, each with a label and a baseline or context line.
- Color is semantic: green good, amber caution, red risk, blue accent and links. Do not color for decoration.

## Diagrams and figures

- Place a figure directly after the paragraph that introduces it. Refer to it by number.
- Each figure has a title bar, a numbered caption that says what to notice, and a text alternative.
- Do not use a diagram as decoration. If the figure repeats the paragraph, cut one of them.
- On phones, prefer a re-laid-out diagram (top-to-bottom) over a scaled-down one. The Expand button gives the reader the full-size view.

## Content depth

For technical or research content, keep the full substance of the source: every equation, number, definition, reference, algorithm step, and stated limitation. Summaries go on top; they never replace the detail below. For engineering specs, each stage still states inputs, action, output, object definitions, failure behavior, test method, good and bad outputs, and concrete test cases. Use complete code and YAML objects, without ellipses.

## Wording

- Sentence-case headings with a noun.
- One term for one concept, defined before use (use `.glossary`).
- Active voice. Instructions at 20 words or fewer when practical; descriptions at 25 words or fewer.
- Attribute claims: cite the source (`<hc-cite>`) or label them as your judgment (claim card).
- No marketing words such as "seamless", "robust", "powerful", "cutting-edge".

## QA before sharing

Check 1440, 1280, 1024, 768, and 390 px in light and dark: no page overflow, no clipped or tiny labels, contrast at WCAG AA, aligned edges, working anchors, zero network requests, and a clean print preview.
