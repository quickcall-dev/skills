# Math: inline TeX, `\[ \]`, and `<hc-eq>`

The builder converts TeX to native MathML Core at build time (`scripts/hc/mathml.py`).
No KaTeX, no MathJax, no network. Every modern browser renders the output.
The original TeX is kept in `<annotation encoding="application/x-tex">` for copy and screen readers.

| Write | Gets |
|---|---|
| `\( ... \)` in prose | inline math on the text baseline |
| `\[ ... \]` in prose | unnumbered display math |
| `<hc-eq>...</hc-eq>` | numbered display equation with label, anchor, scroll box, symbol legend |

Do not use `$...$` in prose (dollar amounts are common). `$...$` is used only inside
`<hc-eq>` legend descriptions and `<hc-algo>` bodies.

## `<hc-eq>`

```html
<hc-eq id="eq-belief" label="Belief update">
EB_i(t+1) = (1-\lambda_i)\cdot EB_i(t) + \lambda_i\cdot EB_i(0)
---
\lambda_i: memory decay rate in [0,1]
EB_i(t): enforcement belief of agent $i$ at time $t$
</hc-eq>
<p>... as shown in <a href="#eq-belief">Eq. 3</a>.</p>
```

| Attribute | Values | Default | Effect |
|---|---|---|---|
| `id` | any id | `eq-<n>` | anchor for `<a href="#...">`; the block highlights on `:target` |
| `label` (alias `title`) | text | none | small caps heading above the equation |
| `number` | `auto` / `no` / `(3)` / `A.1` | `auto` | `auto` uses the document counter; explicit text does not advance it; `\tag{x}` in the body is used when `number="auto"` |
| `ref-label` | text | `Eq. <n>` | written to `data-ref-label` for cross-reference scripts |

Body rules:

- Everything before a line containing only `---` is the equation.
- **Multi-line**: `\\` splits rows. With `&` the rows align like `aligned` (`&=`). Without `&`,
  the first row is flush left and later rows are indented (good for one long formula).
- **Legend**: each line after `---` is `symbol: description`. The symbol is TeX; the split is
  the first `:` outside braces (so `\:` is safe). Descriptions are plain text (escaped) and may
  contain `$...$` inline TeX.
- Long equations never widen the page: the equation scrolls inside its own box with a fade hint
  on the clipped side, and the number stays pinned right.

## Supported TeX subset

| Area | Commands |
|---|---|
| Scripts | `x^2 x_i x_i^2 x' f''` `{}^{14}C`, nested scripts |
| Fractions | `\frac \dfrac \tfrac \cfrac \binom \dbinom \tbinom` `a \over b` |
| Roots | `\sqrt{x} \sqrt[n]{x}` |
| Groups and fences | `{}` `\left( .. \middle| .. \right)` with `( ) [ ] \{ \} | \| \langle \rangle \lfloor \rfloor \lceil \rceil \lvert \rvert \lVert \rVert / .` and `\big \Big \bigg \Bigg` (`l/r/m` forms) |
| Big operators (limits under/over in display) | `\sum \prod \coprod \bigcup \bigcap \bigoplus \bigotimes \bigvee \bigwedge` |
| Integrals (limits beside) | `\int \iint \iiint \oint` |
| Limit words | `\max \min \lim \sup \inf \limsup \liminf \det \Pr \gcd \argmax \argmin` `\arg\max \arg\min` `\operatorname*{..}` `\mathop{..}` `\limits \nolimits` |
| Function names | `\log \ln \lg \exp \sin \cos \tan \sinh \cosh \tanh \arcsin \arccos \arctan \arg \dim \ker \deg \mod \Tr \rank \sgn \diag \softmax \Var \Cov \KL` `\operatorname{..}` |
| Greek | all lower/upper, `\varepsilon \vartheta \varpi \varrho \varsigma \varphi \varkappa \varGamma ..` |
| Fonts | `\mathbb \mathcal \mathscr \mathfrak \mathbf \mathrm \mathit \mathsf \mathtt \boldsymbol \bm` (Unicode math alphabets) |
| Text | `\text \textrm \mbox \textbf \textit \emph \textsf \texttt` (may contain `$..$`) |
| Accents | `\hat \widehat \bar \overline \tilde \widetilde \vec \dot \ddot \check \breve \acute \grave \underline \overrightarrow` |
| Braces | `\underbrace{..}_{..} \overbrace{..}^{..} \overset \underset \stackrel` |
| Relations | `= \ne \le \ge \leq \geq \ll \gg \approx \sim \simeq \cong \equiv \propto \in \notin \ni \subset \subseteq \supset \supseteq \mid \parallel \perp \vdash \models \prec \succ \coloneqq \not` |
| Arrows | `\to \rightarrow \leftarrow \gets \leftrightarrow \Rightarrow \Leftarrow \iff \implies \mapsto \longrightarrow \uparrow \downarrow \hookrightarrow \rightleftharpoons` |
| Binary | `+ - \times \cdot \pm \mp \div \ast \star \circ \bullet \cup \cap \land \lor \wedge \vee \oplus \otimes \setminus` |
| Symbols | `\nabla \partial \infty \forall \exists \neg \emptyset \ell \hbar \top \bot \ldots \cdots \vdots \ddots \dots \prime \angle` |
| Spacing | `\, \: \; \quad \qquad \! \ ` `~` `\hspace{1em}` `\phantom` |
| Environments | `matrix pmatrix bmatrix Bmatrix vmatrix Vmatrix smallmatrix cases dcases rcases aligned align split gathered array{lcr}` with `&` and `\\` |
| Misc | `\boxed \color{..} \textcolor{..}{..} \displaystyle \textstyle \pmod \bmod` |
| Ignored | `\label{..}` (silently), `\tag{..}` inside inline math (warning; use `number=`) |

Unknown commands render as a red `<merror>` box with the command name and add a build
warning (fails under `--strict` when the builder passes `warn`). The converter never crashes.

Self-test: `python scripts/hc/mathml.py --selftest` (parses ~50 expressions in both modes and
checks well-formed XML). Quick look: `python scripts/hc/mathml.py '\frac{a}{b}'`.

## Limitations

- No macros (`\newcommand`), no `\substack`, no `\sideset`, no equation-internal `\tag` numbering of rows.
- Spacing follows TeX atom classes approximately; the browser's operator dictionary does the rest.
- `\overline` / `\widehat` stretch using the math font; the result depends on the installed math font
  (STIX Two Math on macOS, Cambria Math on Windows).
