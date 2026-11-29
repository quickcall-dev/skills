# `<hc-chart>` and `<hc-spark>`

Build-time charts. The builder turns a small table into static SVG (or HTML for
meters). The output needs no JavaScript, prints, and follows the light/dark theme
through CSS tokens. Module: `scripts/hc/charts.py`. Styles: `assets/css/51-charts.css`.

```html
<hc-chart type="hbar" title="Agreement with human answers" caption="Held-out split." unit="%" sort="desc" highlight="G-SED">
method | agreement
Uniform prior | 31
Demographic prompting | 52
G-SED | 74
</hc-chart>
```

## Pick the chart from the question

| The reader needs to... | Use | Notes |
|---|---|---|
| compare categories | `hbar` | Default. Best when names are long. Values sit at bar ends. |
| compare a few short categories or periods | `bar` | Vertical columns. Falls back to `hbar` when labels do not fit. |
| compare groups across categories | `bar` / `hbar` with 2+ value columns | Grouped bars plus a legend. Keep to 4 or fewer series. |
| see parts of a whole for each category | `stacked100` | Likert answers, splits. Segment labels show only where they fit. |
| see totals and what they are made of | `stacked` | Prints the total at the bar end. Use `orient="v"` for columns. |
| follow change over time | `line` | End-of-line labels instead of a legend. Use `area="yes"` for one series. |
| relate two measures per item | `scatter` | Labeled points. `xref`/`yref` draw quadrant lines. |
| compare before → after | `dot` (columns `label,a,b`) | Dumbbell: hollow dot = a, filled dot = b. |
| compare values that span orders of magnitude | `dot` with `scale="log"` | Bars on a log axis mislead. Dots do not. |
| compare two time points per item | `slope` | `color="change"` colors rises and falls. |
| check results against a threshold | `target` | Bullet chart with a target tick, a shaded passing zone, and ✓/✗ status. |
| explain contributions to a total | `waterfall` | First row is the start. Value `total` prints the running sum. |
| show a distribution | `histogram` | Raw values. Bins use nice edges. |
| read a matrix | `heatmap` | Sequential ramp from one hue. `scale="diverging" center="0"` gives two hues. |
| show one value against its scale | `progress` (alias `meter`) | HTML bars. `target` column adds a tick and pass/fail color. |
| show 2–4 parts of one whole | `donut` | **Bars are almost always better.** More than 4 slices render as `hbar` with a warning. |
| show a trend inside a sentence | `<hc-spark>` | 1em-high inline sparkline. |

When the answer is one number, write the number. Do not draw a chart for it.

## Attributes

| Attribute | Applies to | Meaning |
|---|---|---|
| `type` | all | One of the types above. Aliases: `column`, `barh`, `dumbbell`, `bullet`, `meter`, `pie`→donut, `area`→line with area, `hist`, `matrix`. |
| `title`, `caption`, `id`, `alt`, `width`, `number="no"` | all | Figure chrome (`Context.figure`). Charts are numbered figures. |
| `unit` | all | Suffix added to values and ticks: `%`, `ms`, ` pts`. Long units go only on the last tick. |
| `prefix` | all | Prefix such as `$`. |
| `decimals` | all | Fixed number of decimals. By default it follows the source cells. |
| `x`, `y` | axis charts | Axis titles. The y title sits above the axis, not rotated. |
| `min`, `max` | axis charts | Domain overrides. Bars always include zero. |
| `scale="log"` | `hbar`, `dot`, `bar` | Log10 axis with power-of-ten ticks. |
| `sort="desc\|asc"` | category charts | Sort rows by value (stacked: by total; dot: by the last column). |
| `highlight="Label[,Label]"` | all | Accent color on these categories or series. Everything else is muted. |
| `labels="yes\|no"` | bars, stacked, scatter, heatmap | Value labels. By default bars show values when there are 12 or fewer. Without values, a value axis is drawn. |
| `legend="top\|bottom\|none"` | multi-series | Legend placement. Lines use direct labels unless `top` or `bottom` is set. |
| `stack="yes\|100"` | `bar`, `hbar` | Same as `stacked` / `stacked100`. |
| `orient="v"` | `stacked`, `stacked100` | Vertical columns on desktop. Phones always get horizontal bars. |
| `area="yes"`, `markers="yes"` | `line` | Light area wash. A dot on every point. |
| `xref`, `yref`, `xref-label`, `yref-label`, `xunit`, `xmin`, `xmax` | `scatter` | Reference lines and x-axis settings. |
| `zero="yes"` | `dot`, `slope` | Start the axis at zero. |
| `color="change"` | `slope` | Rises in `--c1` and falls in `--c2`, instead of one color. |
| `direction="≥\|≤"` | `target`, `progress` | Default pass direction (`>=`, `<=`, `higher`, `lower`, `min`, `max` also work). |
| `bins` | `histogram` | Approximate bin count. Defaults to Sturges' rule. |
| `scale="diverging"`, `center` | `heatmap` | Two-hue scale around `center` (default 0). |
| `table="show"` | all | Show the data table under the chart. It is always there for screen readers. |
| `value`, `max`, `target`, `label` | `progress` without body | A single meter. |
| `center-label` | `donut` | Small text under the total (default `total`). |

## Body formats

The first row is the header. Cells split on `|` when the first line has one, else on `,`.
Blank lines and lines that start with `#` are ignored. Numbers may have thousands
separators, `%`, `$`, the Unicode minus `−`, or a `K`/`M`/`B` suffix (`2.9M`). Empty
cells, `-`, `NA` and `n/a` are treated as missing. Any other non-number gives a build
warning, and that cell is skipped.

| Type | Columns |
|---|---|
| `bar`, `hbar`, `stacked`, `stacked100`, `heatmap` | `label, series1[, series2 ...]` |
| `line` | `x, series1[, series2 ...]`. If every x is a number, x is spaced linearly. Otherwise x is a category. Empty cells break the line. |
| `scatter` | `x, y[, label][, group]`. Columns named `label`/`name` and `group`/`series` are found by name. |
| `dot` | `label, a[, b]` |
| `slope` | `label, left, right`. The header names become the column titles. |
| `target` | `label, value, target[, direction]` or named columns `value, target, min, max, direction` |
| `waterfall` | `label, value`. Row 1 = start, later rows = changes, value `total` (or `=`) = running sum. |
| `histogram` | Optional header line, then raw numbers separated by spaces, commas or new lines. |
| `progress` | `label, value[, max][, target]` |
| `donut` | `label, value` (at most 4 rows) |

## Examples

Benchmark targets (bullet):

```html
<hc-chart type="target" title="RADIUS targets vs. measured (illustrative)">
metric | value | target | direction
Top-Rank Agreement (TRA) | 0.75 | 0.72 | ≥
Rank Correlation (RC) | 0.64 | 0.68 | ≥
W1 ÷ EB | 1.04 | 1.10 | ≤
</hc-chart>
```

When a target is written relative to a baseline (for example `W1 ≤ 1.10·EB`), chart the
ratio (`W1 ÷ EB`, target 1.10). The builder warns on non-numeric targets.

Counts across orders of magnitude:

```html
<hc-chart type="dot" scale="log" sort="desc" title="Training data" x="Count (log scale)">
item | count
SocSci210 · responses | 2.9M
SocSci210 · participants | 400,491
SubPOP · questions | 3,362
</hc-chart>
```

Before → after:

```html
<hc-chart type="dot" title="Calibration gap" x="W1 distance">
subgroup | Before | After
Rural, 65+ | 0.41 | 0.22
Low income | 0.36 | 0.21
</hc-chart>
```

Line with a highlighted series:

```html
<hc-chart type="line" y="Top-rank agreement" x="Step (k)" highlight="3-stage">
step | SFT only | 3-stage
0 | 0.52 | 0.52
10 | 0.62 | 0.74
</hc-chart>
```

Sparkline in prose:

```html
TRA rose across stages <hc-spark values="0.58,0.61,0.66,0.71,0.74" label="TRA by stage" />.
```

`<hc-spark>` attributes: `values` (or body), `type="line|bar"`, `label` (used in the aria
text), `unit`. A line spark ends in an accent dot. A bar spark colors the last bar.

## What you get for free

- **Ticks:** nice 1-2-5 steps, thousands separators, and compact `10K`/`2M` once an axis
  reaches 10,000. Values of a million or more print as `2.9M`.
- **Bars:** zero baseline, rounded data end only, a gap between touching segments, and the
  value at the bar end.
- **Direct labels:** line ends, scatter points (placed so they avoid collisions; a label
  that does not fit is left to the table), and slope ends (nudged apart).
- **Color:** series follow `--c1..--c8` in a fixed order. `highlight` uses `--accent` and
  mutes the rest. `target` and `progress` use `--good` / `--bad`, always with a ✓/✗ word.
  Heatmaps mix `--accent` (or `--c2`↔`--c1`) into the surface with `color-mix()`.
- **Responsive:** a 720 px desktop SVG and a 360 px phone SVG. CSS swaps them when the
  figure body is narrower than 620 px (container query), so text stays at least 11 px.
  On phones, labels go above bars, vertical bars become horizontal, ticks thin out,
  and wide heatmaps are transposed.
- **Accessibility:** `role="img"` with a written summary (extremes, changes, pass counts),
  a `<title>` tooltip on every mark, and a data table (hidden for screen readers, or
  visible with `table="show"`).

## Limits

- One value axis per chart. Never put two measures with different units on one chart.
  Use two charts, or a log dot plot for counts.
- At most 8 series. More gives a warning (fold small ones into "Other").
- Waterfall and stacked charts do not support negative stacking (negatives count as 0).
- `donut` allows at most 4 slices. Above that it renders `hbar`.
- Heatmap column labels wrap to 3 lines. If they still do not fit, they are cut with an ellipsis (the table keeps the full text).
- Dates on a line x axis are treated as categories (evenly spaced), except plain numbers and years.
