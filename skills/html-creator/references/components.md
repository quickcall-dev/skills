# Reading components

Static CSS components for the article layout. They read correctly without JavaScript, print cleanly, and show all content (no tabs, no collapsibles). Every example below is live in `examples/gallery/parts/00-intro.html` and `parts/30-components.html`.

Write components as **direct children of the fragment** (or of an optional `<section>`). The layout places every direct child in the prose column and spaces it. Do not wrap the fragment in your own containers or add margins: the layout owns vertical rhythm.

## Layout rules the author controls

| Want | Write | Result |
|---|---|---|
| New section | `<h2>` | Hairline above, generous space, entry in the contents rail |
| Subsection | `<h3>` | Nested entry in the rail |
| Hide a heading from the rail | `<h2 data-toc="no">` | |
| Shorter rail label | `<h2 data-toc-label="Method">` | |
| Break out of the column | add class `wide` (or a figure with `width="wide"`) | Prose column + margin (about 1000–1080 px) |
| Full reading width | add class `full` (or `width="full"`) | Whole reading area minus gutters |
| Stay in the column | figure `width="prose"` | |
| Optional sections | `<section><h2>…</h2>…</section>` | Same layout as the flat flow |

Breakpoints: ≥1200 px three tracks (rail, prose, margin); 768–1199 one column, contents in a slide-over sheet; ≤640 phone, 16 px gutters, 17 px text. Without JavaScript the contents list is printed at the end of the page and the top-bar "Contents" link jumps to it.

## Document header

Put it first. One per document.

```html
<header class="doc-header">
  <p class="eyebrow"><span>Research proposal</span><span>May 2026</span></p>
  <h1>Grounded Social Environment Design</h1>
  <p class="dek">One or two sentences that say what the document is and why it matters.</p>
  <div class="byline">
    <div><span class="meta-k">Authors</span><span class="meta-v">A. Author, B. Author</span></div>
    <div><span class="meta-k">Date</span><span class="meta-v">29 Nov 2026</span></div>
    <div class="badges"><span class="badge warn dot">Draft</span><span class="badge info">Proposal</span></div>
  </div>
  <p class="source-line"><strong>Source:</strong> <span>Pop-Sim.pdf</span><span aria-hidden="true">&middot;</span><span>7 pages</span></p>
</header>
```

The eyebrow is metadata (kind, series, date), never a slogan.

## Summary blocks

```html
<div class="abstract">
  <span class="abstract-title">Abstract</span>
  <p>…</p>
  <p class="keywords"><strong>Keywords:</strong> …</p>
</div>

<div class="tldr"><span class="tldr-title">In short</span><p>…</p></div>

<span class="key-takeaways-title">Key takeaways</span>
<ol class="key-takeaways">
  <li><strong>Short claim.</strong> One or two sentences of support.</li>
</ol>

<h2>Method</h2>
<p class="section-lead">Intro paragraph under a heading: larger, muted.</p>
```

## Numbers

```html
<div class="stat-grid cols-3">          <!-- cols-3 / cols-4 optional; auto-fit otherwise -->
  <div class="stat">
    <span class="stat-value">0.72<span class="unit">TRA</span></span>
    <span class="stat-label">Top-rank agreement target</span>
    <span class="delta up">+0.09 vs. base</span>   <!-- up | down | flat | good | bad -->
    <span class="stat-note">One line of context.</span>
  </div>
</div>
```

Use 3–4 stats. Every number needs a label and a baseline or context. Add `.stat.accent` to one stat at most.

## Callouts

```html
<div class="callout note"><span class="callout-label">Note</span><p>…</p></div>
```

Variants: `note`/`info`, `tip`/`insight`, `warn`/`caution`, `danger`/`stop`, `question`, `quote`/`source`. A leading `<strong>` works as an inline label instead of `.callout-label`.

Source quote with page reference:

```html
<blockquote class="callout quote" data-page="5">
  <p>Exact words from the source.</p>
  <cite>Pop-Sim.pdf, Section IV-C</cite>
</blockquote>
```

Pull quote (use once or twice per document; `.in-margin` puts it in the margin on wide screens):

```html
<blockquote class="pullquote"><p>The line worth remembering.</p><footer>Who said it</footer></blockquote>
```

## Claim → evidence → confidence

```html
<div class="claim">
  <div class="claim-head">
    <p class="claim-text">The claim, as one sentence.</p>
    <span class="confidence medium">Medium confidence</span>   <!-- high | medium | low -->
  </div>
  <dl class="claim-body">
    <div class="claim-part"><dt>Evidence</dt><dd>…</dd></div>
    <div class="claim-part"><dt>Method</dt><dd>…</dd></div>
    <div class="claim-part"><dt>What would change it</dt><dd>…</dd></div>
  </dl>
</div>
```

## Comparison

Column comparison (2–4 columns; stacks under 768 px). Item marks: `yes`, `no`, `part`.

```html
<div class="compare wide">                 <!-- cols-2 / cols-4; default 3 -->
  <div class="compare-col">
    <h4>Physical simulators</h4>
    <p class="compare-sub">AI Economist, ADAGE</p>
    <ul><li class="yes">Closed loop</li><li class="no">Fixed utilities</li><li class="part">Partial</li></ul>
    <p class="compare-verdict"><strong>Verdict:</strong> one line.</p>
  </div>
  <div class="compare-col is-featured">…</div>
</div>
```

Marks inside tables: `<span class="mark yes">Yes</span>`, `.mark.no`, `.mark.part`. Keep the text; it is the accessible label.

Pros and cons:

```html
<div class="pros-cons">
  <div class="pros"><h4>Benefits</h4><ul><li>…</li></ul></div>
  <div class="cons"><h4>Costs</h4><ul><li>…</li></ul></div>
</div>
```

## Cards

For 2–6 parallel items. Not a page structure.

```html
<div class="cards cols-3">                 <!-- cols-2 / cols-3 set the minimum card width -->
  <article class="card">                   <!-- .card.accent for the one to notice -->
    <span class="card-kicker">Stage 1</span>
    <h4 class="card-title">Supervised fine-tuning</h4>
    <div class="card-body"><p>…</p></div>
    <div class="card-foot"><span>Loss: Eq. 6</span></div>
  </article>
</div>
```

## Terms and specs

```html
<dl class="glossary">                      <!-- .def-list is the same; .def-list.stacked = term | definition rows -->
  <div><dt>Memory decay <span class="sym">λ<sub>i</sub></span></dt><dd>…</dd></div>
</dl>

<dl class="kv">                            <!-- .kv.cols-2 for two pairs per row on wide screens -->
  <div><dt>Base model</dt><dd>Qwen-2.5-14B-Instruct</dd></div>
</dl>
```

## Badges and chips

```html
<span class="badge ok">Pass</span>         <!-- ok|good, warn, stop|bad, info, accent, neutral; add .dot or .outline -->
<ul class="chips"><li>Transport</li><li><span class="chip accent"><strong>4</strong> layers</span></li></ul>
```

## Procedures, lists, questions

```html
<ol class="steps"><li><strong>Step title</strong><p>What to do.</p></li></ol>

<ul class="checklist">
  <li class="done">Finished item</li><li>Open item</li><li class="blocked">Blocked item <span class="badge stop">License</span></li>
</ul>

<span class="question-list-title">Open questions</span>
<ol class="question-list">
  <li><strong>The question?</strong>Why it is open.<div class="q-meta"><span class="badge neutral">L1</span></div></li>
</ol>

<nav class="toc-inline" aria-label="Chapter contents">
  <span class="toc-inline-title">In this chapter</span>
  <ol><li><a href="#method">Method</a></li></ol>
</nav>
```

## Sidenotes, margin notes, citations

```html
<p>Text with an aside.<hc-note>The note text.</hc-note> More text.</p>
<aside class="marginal"><strong>Margin note.</strong> Placed right after the paragraph it annotates.</aside>
<p>As shown before <hc-cite ref="2,5-7"></hc-cite>.</p>
```

- Sidenotes sit in the margin beside their line on ≥1200 px, inside top-level paragraphs, list items and blockquotes. Elsewhere (and on narrow screens) the number toggles the note open. Without JavaScript the note shows inline in small type.
- A `.marginal` must follow a paragraph directly; keep it shorter than that paragraph or the row grows.
- Citations need a reference list with `id="ref-N"`. Hover or focus shows the reference text.

```html
<ol class="refs">
  <li id="ref-1">A. Author. <span class="ref-title">Title.</span> <span class="ref-venue">Venue</span>, 2024. <a class="backlink" href="#intro">Back</a></li>
  <li id="ref-12" value="12">…</li>          <!-- value keeps numbering when you skip items -->
</ol>
```

## Figures, media, tables, code

Directive figures (`<hc-flow>`, `<hc-chart>` …) come with chrome. To hand-write the same chrome:

```html
<figure class="fig fig-wide" id="fig-layers" data-alt="Text alternative">
  <div class="fig-bar"><span class="fig-title">Title</span><span class="fig-actions"></span></div>
  <div class="fig-body">…svg or img…</div>
  <figcaption><span class="fig-num">Figure 1</span> Caption.</figcaption>
</figure>
```

JavaScript adds an **Expand** button to every `.fig` (opens a full-screen view with actual-size and fit-width modes; Esc closes). Add `data-noexpand` to skip it.

Side-by-side media:

```html
<div class="figure-pair wide">
  <figure><div class="pair-media">…</div><figcaption><b>Left.</b> …</figcaption></figure>
  <figure>…</figure>
</div>
```

Tables: always wrap in `.table-wrap` (horizontal scroll inside the frame). Modifiers: `zebra`, `compact`, `sticky-first` (sticky first column), `wide`. Set `style="--table-min:640px"` to choose when scrolling starts (default 30rem on phones). Use `th.num`/`td.num` for numbers and `td.center` for marks. Add `<p class="table-note">` for footnotes.

Code: `<pre data-lang="python"><code>…</code></pre>`. Dark block, language label, copy button. `data-nocopy` removes the button.

Inline: `<kbd>`, `<abbr title>`, `<span class="caps">RADIUS</span>` (small caps), `<mark>`.
