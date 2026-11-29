# Diagram directives and components

Build-time directives `<hc-seq>`, `<hc-cycle>`, `<hc-tree>`, `<hc-quadrant>` and `<hc-venn>`
(module `scripts/hc/diagrams.py`), plus CSS-only components `.layer-stack`, `.spectrum`,
`.pipeline` and `.timeline` (`assets/css/53-diagrams.css`). Every directive outputs static SVG
themed by CSS tokens. It needs no JavaScript and prints cleanly. Phones get their own layout. A bad
body line produces a build warning (`--strict` fails on it) and is skipped.

For general boxes and arrows, use `<hc-flow>`.

## When to use which

| Content | Use |
|---|---|
| Messages between actors over time (protocol, agent loop, API calls) | `<hc-seq>` |
| Steps where the last one feeds the first (feedback loop, iteration) | `<hc-cycle>` |
| Taxonomy, decomposition, org chart, file tree | `<hc-tree>` |
| Items positioned on two axes (prior work, effort vs impact) | `<hc-quadrant>` |
| Overlap between 2 or 3 concepts or communities | `<hc-venn>` |
| Stacked system layers, each with inputs and outputs | `.layer-stack` |
| Items placed along one continuum between two poles | `.spectrum` |
| A short linear sequence of 3 to 6 stages | `.pipeline` |
| Dated events, milestones, roadmap | `.timeline` |

Every directive accepts the standard figure attributes: `title`, `caption`, `id`, `alt`,
`width` (`prose|wide|full`), `number="no"`.

## `<hc-seq>` sequence diagram

```html
<hc-seq title="One policy round" caption="...">
autonumber
actor R as Researcher
participant P as LLM planner
participant S as Simulator
R->>P: Goal and constraints
loop each round t
  P->>+S: Policy φ(t)
  S->>S: Agents re-infer beliefs
  S-->>-P: Harm H(t)
  alt harm improved
    P->>R: Report
  else harm worse
    P-xS: Rollback
  end
end
note over P,S: Stops when H(t) is flat
opt report requested
  P-->>R: Briefing
end
</hc-seq>
```

| Line | Meaning |
|---|---|
| `participant ID as Label` / `actor ID as Label` | Declare a column in order (actor draws a person icon). Undeclared IDs are added on first use. IDs are letters, digits, `_` and `.`, never `-`. |
| `A->>B: text` | Solid call |
| `A-->>B: text` | Dashed reply |
| `A-xB: text` / `A--xB: text` | Failed message (red, with a cross) |
| `A->B`, `A-->B`, `A-)B` | Also accepted (drawn like `->>` / `-->>`) |
| `A->>A: text` | Self message (loop on the lifeline) |
| `A->>+B` / `B-->>-A` | Activate B / deactivate the sender. Also `activate X` and `deactivate X` lines |
| `note over A,B: text`, `note left of A: text`, `note right of A: text` | Note box |
| `loop label` ... `end` | Frame. Also `alt cond` ... `else other` ... `end`, `opt`, `par` ... `and` ... `end`, `critical`, `break` |
| `autonumber` | Number the messages (or use the `autonumber` attribute) |

Phones: a tighter layout at 12 px. When there are too many participants the figure body scrolls
sideways, so text stays at least 11 px. Only this directive scrolls.

## `<hc-cycle>` closed loop

```html
<hc-cycle title="L3 adaptive loop" center="Closed loop, per round t">
Aggregate behavior by stratum | counts, rates and drift per group
Natural-language briefing
LLM planner updates policy φ(t+1)
Agents re-infer under new policy | belief update
Measure harm H(t)
class 3 accent
</hc-cycle>
```

- One step per line: `Label | optional sub text`. Leading `1.` or `-` is ignored.
- `class N accent` (or `good|warn|bad|muted|ghost`) colours step N (1-based). `Label {accent}` also works.
- `center` holds the label in the middle of the loop. `layout="circle|track"` overrides the default:
  a circle for 2 to 4 steps, a rounded track for 5 or more.
- Phones: a numbered vertical list with a return arrow down the right side, labelled with `center`.
- Keep to 8 steps or fewer. For a straight sequence with no return, use `.pipeline`.

## `<hc-tree>` hierarchy

```html
<hc-tree title="Simulator families" dir="auto">
Population simulators
  Mechanistic | physical or economic rules
    Agent-based economics | AI Economist
  Socio-cognitive
    Closed-loop policy | G-SED {accent}
</hc-tree>
```

- Indent with spaces (any consistent step). `-`, `*` and `+` bullets are optional.
- A node is written `label | sub {class}`.
- `dir="TB"` draws top-down, `dir="LR"` left to right. `auto` (the default) uses TB unless it would
  be wider than about 760 px, then LR. Connectors are rounded elbows.
- Several top-level lines make a forest, with no root box.
- Phones: an indented file-tree list in HTML with guide lines. The text reflows and never shrinks.

## `<hc-quadrant>` 2×2 matrix

```html
<hc-quadrant title="Positioning" x="Mechanistic/physical ↔ Socio-cognitive" y="Static ↔ Closed-loop adaptive"
  q1="Adaptive minds" q2="Adaptive mechanics" q3="Static mechanics" q4="Static minds">
AI Economist, 0.16, 0.66
Socrates, 0.8, 0.22
G-SED, 0.7, 0.88, accent
</hc-quadrant>
```

- Axis syntax: `Low ↔ High` (two poles with an arrow between them), `Low ← Title → High`, or
  `Title` alone. ASCII `<->`, `<-` and `->` work too.
- Quadrants: `q1` top-right, `q2` top-left, `q3` bottom-left, `q4` bottom-right. Titles sit in the
  outer corners. q1 gets a soft accent tint.
- Rows: `label, x, y[, class]` with x and y in 0..1 (`|` also works as the separator). The class is
  `accent|good|warn|bad|muted|ghost` or `s1..s8`.
- Each label tries 8 positions around its point at three distances. It avoids other labels, points,
  quadrant titles and the plot edge, and draws a leader line when it has to move away.
- Phones: the same chart drawn smaller (288 px plot, 12 px text).

## `<hc-venn>` 2 or 3 sets

```html
<hc-venn title="What G-SED combines">
A: Agent-based models | scale, heterogeneity
B: LLM agents | language, beliefs
C: Policy optimisation
A&B: Generative ABMs
A&B&C: G-SED
</hc-venn>
```

- `A:`, `B:` and `C:` name the sets. Text after `|` goes in that set's own region.
- `A&B:`, `A&C:`, `B&C:` and `A&B&C:` hold overlap text. Keep it to one to three words.
- Fills use `--c1..--c3` at 14 % opacity, so they work in both themes.
- Desktop: set labels sit outside the circles with short leader lines. Phones: a narrower SVG with
  each set label inside its own region.

## Responsive behaviour (all directives)

Each directive renders a desktop SVG and a phone layout. The phone layout shows at a viewport of
640 px or less. Cycle, tree, quadrant and venn also switch when their own figure is too narrow for
the desktop SVG to keep text at 11 px or more. A container query does this: the wrapper
`div.hc-dg.hc-swNNN` uses buckets in `53-diagrams.css`.

---

## CSS components (plain HTML)

### `.layer-stack`: architecture layers

```html
<ol class="layer-stack">            <!-- add layer-stack--up to put L1 at the bottom, arrows up -->
  <li class="layer">                <!-- layer--accent highlights; layer--muted dims -->
    <span class="layer-tag">L1</span>
    <h4 class="layer-title">Synthetic population</h4>
    <p class="layer-desc">Census-calibrated agents with demographic strata.</p>
    <div class="layer-io">
      <span class="layer-io-label">In</span><span class="layer-chip">census marginals</span>
      <span class="layer-io-arrow">→</span>
      <span class="layer-io-label">Out</span><span class="layer-chip layer-chip--out">agents</span>
    </div>
  </li>
  ...
</ol>
```

Tags cycle through `--c1`, `--c3`, `--c5`, `--c2`. Arrows are drawn in the gap between layers.
Each card is a hairline-bordered box, and the coloured tag carries the layer colour.

### `.spectrum`: continuum with markers

```html
<div class="spectrum">
  <div class="spectrum-poles"><span>Static</span><span>Closed-loop adaptive</span></div>
  <div class="spectrum-track">
    <span class="spectrum-band" style="--from:55%;--to:100%"></span>          <!-- optional range -->
    <span class="spectrum-mark" style="--at:8%"><span class="spectrum-label">SubPOP<small>survey replay</small></span></span>
    <span class="spectrum-mark spectrum-mark--accent spectrum-mark--above" style="--at:94%">
      <span class="spectrum-label">G-SED</span></span>
  </div>
</div>
```

Labels alternate above and below. Force a side with `spectrum-mark--above` or `--below`. Labels
near the ends shift inward so they never overflow. Colour marks with `--accent`, `--good`, `--warn`
or `--bad`. Override the bar gradient with `--spectrum-from` and `--spectrum-to`. Phones: the dots
are numbered and the labels stack below as a numbered list, so close markers never collide.

### `.pipeline`: numbered stages

```html
<ol class="pipeline">
  <li><span class="pipeline-title">Pre-train</span><span class="pipeline-desc">General LLM.</span></li>
  <li class="is-accent"><span class="pipeline-title">Belief alignment</span>...</li>
</ol>
```

Equal columns with arrows between them. Below 760 px the stages stack vertically with down arrows.
Use 3 to 6 stages.

### `.timeline`: dated events

```html
<ol class="timeline timeline--split">   <!-- --split: two-sided at 900 px and wider -->
  <li class="is-done"><time>2020</time><h4 class="timeline-title">AI Economist</h4>
      <p class="timeline-body">RL planner sets taxes.</p></li>
  <li class="is-accent">...</li>        <!-- is-done (green ring), is-accent (filled), is-future (dashed) -->
</ol>
```
