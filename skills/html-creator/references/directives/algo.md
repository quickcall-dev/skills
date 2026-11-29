# `<hc-algo>` pseudocode

Indentation-based pseudocode rendered as a framed, line-numbered algorithm
(`scripts/hc/algo.py`, styles in `assets/css/52-math.css`).

```html
<hc-algo title="Algorithm 1: Inference pipeline" caption="One simulation step.">
Require: Population personas $\{P_1, \ldots, P_N\}$, policy vector $\phi_t$
Ensure: Collective behavior array $B$
for each agent $i \in \{1..N\}$ do
    X_i <- FormatChatML(P_i, $\phi_t$, Q)
    Y_i ~ vLLMInference(X_i, temperature=0.2)   # low temperature keeps answers stable
    if not isValid then
        Y_i := GeneratePriorDeterministic(P_i)   // fallback
    end if
end for
return B
</hc-algo>
```

## Attributes

| Attribute | Effect |
|---|---|
| `title` | figure title bar. A title starting `Algorithm N` / `Procedure N` turns off figure numbering (the title already numbers it) unless `number` is set |
| `caption` | figure caption under the algorithm |
| `id`, `width`, `number`, `alt` | passed to the standard figure chrome (`Context.figure`, kind `algorithm`) |
| `line-numbers="no"` | hide the line-number gutter |

## Body rules

| Syntax | Renders as |
|---|---|
| Leading `Require:` `Ensure:` `Input:` `Output:` `Given:` `Returns:` `Parameters:` `Initialize:` lines | unnumbered header (no keyword bolding) |
| Indentation (spaces or tabs, any consistent unit) | nesting level, drawn as vertical guides |
| `for each do if then else elif while return end function procedure in not and or break continue repeat until to ...` | bold keywords (lowercase, or Capitalized for block words) |
| `# comment`, `// comment` (after whitespace) | muted italic comment with ▷ |
| `$...$` | inline TeX → MathML |
| `Name(args)` | call name in small caps |
| `<-`, `:=`, `←` | ← |
| `X_i`, `p_comp`, `EB_i`, `α_risk` (base ≤ 3 letters, subscript ≤ 6) | italic variable with subscript |
| single letters (`B`, `Q`, `i`) | italic variable |
| `stance_index` and other long snake_case names | monospace identifier |
| `"strings"` | monospace string |

Long lines wrap with a hanging indent at the current level; nothing overflows on phones.
A line can be at most one level deeper than the previous one (accidental extra indent is clamped).

Prefer `$...$` for real math (sets, Greek with scripts); the auto-subscript rule covers
plain identifiers only.
