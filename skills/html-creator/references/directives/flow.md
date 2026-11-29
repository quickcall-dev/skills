# `<hc-flow>` flowcharts

Mermaid-style text in, static SVG out. The builder lays out the graph at build time (layered / Sugiyama layout). The output works with JavaScript off, prints, and follows the light/dark theme through CSS variables.

```html
<hc-flow dir="LR" title="Ingestion pipeline" caption="What the reader should notice.">
SRC[(Raw export)] --> PARSE[Parse] --> CHECK{Valid?}
CHECK -->|yes| LOAD[Load]
CHECK -->|no| FIX[Repair]:::warn
FIX -.->|retry| CHECK
</hc-flow>
```

## Attributes

| Attribute | Values | Default | Effect |
|---|---|---|---|
| `dir` | `TB` (`TD`), `LR` | header line, else `TB` | Flow direction. `RL` and `BT` are read as `LR` and `TB`. |
| `mobile` | `auto`, `TB`, `LR`, `same` | `auto` | Phone layout (≤640 px). `auto` re-lays out as TB when an LR graph is wider than 640 px, or when a TB graph is wider than 420 px. `same` always uses the desktop SVG. |
| `wrap` | px, for example `140` | 172 for TB, 152 for LR | Maximum label width before wrapping. By default the builder narrows labels until the graph fits in 1000 px. |
| `title`, `caption`, `id`, `alt`, `width`, `number` | | | Standard figure chrome. See `Context.figure`. |

## DSL

One statement per line. `%%` starts a comment. Trailing `;` is ignored. A `flowchart LR` or `graph TD` header line is optional.

**Nodes.** Give the label on first use. Later mentions only need the ID.

| Syntax | Shape | Use for |
|---|---|---|
| `A[Text]` | rectangle | step |
| `A(Text)` | rounded | soft step |
| `A([Text])` | stadium | start / end |
| `A{Text}` | diamond | decision |
| `A((Text))` | circle | event, junction |
| `A[(Text)]` | cylinder | data store |
| `A{{Text}}` | hexagon | preparation, merge |
| `A[[Text]]` | subroutine | reusable procedure |
| `A>Text]` | flag | signal, output |
| `A[/Text/]` | parallelogram | input / output |

- `A["Quoted (any) text"]`: quote labels that contain brackets.
- `A[Title | sub text]`: the sub text shows smaller and muted on a second line.
- `\n` or `<br>` forces a line break.

**Sub- and superscripts in labels.** These work in node labels, sub text and edge labels. Scripts render as smaller, shifted text, and boxes are sized to fit them.

| Write | Renders | Rule |
|---|---|---|
| `M_φ`, `u_0`, `H_t`, `ED_i ∈ 0..1` | M with subscript φ, … | `_` + one character, when a non-word character or the end of the label follows |
| `r_{i,t}`, `μ_{φ0}` | r with subscript "i,t" | `_{...}` takes any text |
| `x^2`, `x^{t+1}` | x with superscript 2, … | same rules with `^` |
| `stance_index`, `snake_case_words` | unchanged | `_` followed by two or more word characters is literal |
| `a\_b`, `2\^n` | `a_b`, `2^n` | a backslash makes `_` or `^` literal |

Use braces when more than one character goes in the script: write `φ_{t+1}`, not `φ_t+1`. Screen readers get the plain text, with the markup removed.

**Edges.**

| Syntax | Meaning |
|---|---|
| `A --> B` | arrow |
| `A --- B` | line with no arrow |
| `A -.-> B` | dashed (use for feedback, optional, async) |
| `A ==> B` | thick (use for the main path) |
| `A --o B`, `A --x B` | circle or cross head |
| `A <--> B` | arrow at both ends |
| `A ~~~ B` | invisible: affects the layout only |
| `A -->\|label\| B`, `A -- label --> B` | labelled edge (`-. label .->`, `== label ==>` also work) |
| `A --> B --> C` | chain |
| `A --> B & C`, `A & B --> C` | fan out, fan in |

**Styling and groups.**

- `class A,B accent`: one of `accent muted good warn bad ghost`. Inline form: `A[Text]:::good`.
- `group G "Label": A B C` draws a box around its members. The Mermaid form also works: `subgraph G [Label]` … `end`. Each node belongs to at most one group. Nested subgraphs are flattened.
- `classDef`, `style`, `linkStyle`, `click` and `direction` lines are ignored, so you can paste Mermaid source.

A line that does not parse gives a build warning and is skipped. The build does not crash. With `--strict`, the build fails on any warning.

## Layout behaviour

- **Cycles.** An edge that goes back up the flow becomes a loop drawn in the accent colour. It runs around the outside of the graph and enters the side of its target. Its label sits on the loop.
- **Long edges.** Edges that skip layers get their own straight lane between the nodes. They never cross a node.
- **Decisions.** When a diamond has branches far to the side, those branches leave from the side corners.
- **Groups.** The members of a group stay next to each other in each layer. Other nodes are pushed out of the box.
- **Small screens.** The phone layout targets 358 px. It uses tighter padding, narrower wrapping (132 → 104 px), near-square diamonds, wrapped group headers, and loop labels tucked inside the loop. If the diagram is still too wide, members of a group stack one below another, and then whole groups stack. Text stays at least 11 px on screen. A diagram that still cannot fit scrolls inside its figure; the text does not shrink further.
- **Accessibility.** Each figure has an `aria-label` and a visually hidden list of every connection.

## Copy-paste examples

Layered architecture with a convergence loop:

```html
<hc-flow dir="TB" title="Four-layer architecture">
L1[Population synthesis | L1]:::accent --> L2[Behavioral inference | L2]
L2 -->|interactive| G([Game mode])
L2 -->|stated| S([Survey mode])
G & S --> L3[Policy iteration | L3]
L3 --> L4{Converged?}
L4 -.->|not converged| L3
L4 -->|converged| OUT[(Policy)]:::good
</hc-flow>
```

Fan-out and fan-in:

```html
<hc-flow dir="TB" title="Parallel evaluation" width="prose">
P[Candidate] --> A1[Equity audit] & A2[Cost model] & A3[Simulation]
A1 & A2 & A3 --> M{{Merge scores}} --> R([Report])
</hc-flow>
```

Phases as groups:

```html
<hc-flow dir="LR" title="Train offline, serve online">
group T "Offline training": D1 D2 D3
group S "Online serving": API CACHE MODEL
D1[(Logs)] --> D2[Features] --> D3[[Train]]
D3 -->|publish| MODEL[Registry]
API([Request]) --> CACHE{Cache hit?}
CACHE -->|miss| MODEL
CACHE -->|hit| OUT[Response]
MODEL --> OUT
</hc-flow>
```

## Tips

- Keep a figure to 15 nodes or fewer. Split bigger processes into an overview figure plus detail figures.
- Use groups for phases or system boundaries. Do not use them for decoration. One or two groups per figure is enough.
- Use dashed edges for feedback loops and optional paths. Use thick edges only for the one main path.
- Keep labels short: 2–5 words, with detail in the `| sub text`. Keep edge labels to 1–3 words.
- LR suits pipelines of up to about 5 steps. Use TB for deeper processes, because TB reads well on phones without a re-layout.
- Declare nodes in reading order. The first declared source goes at the top/left, and the layout is deterministic.
