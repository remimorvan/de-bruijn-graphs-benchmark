# AGENTS.md

This file provides guidance and project conventions for AI agents and collaborators working on the paper in this directory (`paper/`).

---

## 1. What This Is

The write-up for the research project:
> **"Querying Topological Patterns in de Bruijn Graphs"**

The document is formatted for **PVLDB / VLDB** using the pinned `acmart.cls` (v2.19) and `pvldb.sty` template.
Language: **UK English**.

### Repository Context
The repository uses separate git worktrees per branch:
- `main`: Repository root (holds the top-level `README.md`).
- `code/`: Codebase for graph construction, database exports, and query benchmarking (see [code/AGENTS.md](https://github.com/remimorvan/de-bruijn-graphs-benchmark/blob/code/AGENTS.md)).
- `results/`: Benchmark run logs, timings, and CSV records.
- `paper/`: The LaTeX paper source (this directory).

---

## 2. Agent Role & Scope of Interventions

The paper is authored by researchers. AI agents are here to assist with LaTeX maintenance, typesetting, and proofreading — **NOT to author or edit the scientific content**.

### Permitted Agent Actions
- **Proofreading:** Detecting typos, spelling errors, and minor grammatical issues. The paper is written in **UK English** (e.g., *colour*, *behaviour*, *neighbour*, *optimise*, *analyse*). Direct changes to `.tex` files are permitted **only** for fixing clear, uncontroversial typos.
- **LaTeX Commands & Macros:** Assisting with macros, spacing, or math environment definitions (e.g., in `header/math.tex` or `header/macros.tex`).
- **`knowledge` Management:** Helping with `kl/` definitions, resolving undefined notions from `.diagnose`, anchor points (`\AP`), and checking quotation marks `"..."`.

### Strict Guardrail: Suggestions Only
- **Do not edit scientific content:** Never modify mathematical definitions, theorems, proofs, algorithms, benchmark interpretations, or scientific claims.
- **Do not make changes beyond correcting typos:** For any rewording, structural modifications, stylistic alternatives, or macro redesigns, **propose the suggestion to the author first**.
- **Await authorization:** It is always at the authors' discretion to decide whether to implement a proposed suggestion.

---

## 3. Organization & Folder Roles

The paper is primarily written and organized by human authors; its files will evolve across writing sessions. Rather than tracking an exhaustive file list, remember the roles of the main directories:

- **`header/`** — TeX configuration and macro definitions:
  - Package setups, the `knowledge` package configuration and link styles (`kl-config.tex`).
  - Colors and palette declarations (`palette.tex`).
  - General text macros, case boxes, and decision problem blocks (`macros.tex`).
  - Mathematical symbols, operators, and knowledgified semantic math commands (`math.tex`).
- **`kl/`** — Knowledge definitions:
  - Contains `.kl` files associating terms, abbreviations, URLs, and mathematical concepts with formatting and anchor targets.
  - *Expect more `.kl` files to be added here over time* (e.g., grouped by topic).
- **`parts/`** — Content chapters and modular sections:
  - Individual `.tex` files included into `main.tex` via `\input{parts/...}`.
  - Includes `scratchpad.tex` (temporary notes / working drafts) and reader notices.
  - *Expect more `.tex` section files to be added here as the paper grows.*
- **Root (`paper/`)** — Main document driver (`main.tex`), bibliography (`sample.bib`), and template assets.

### ⚠️ Files You Must NEVER Edit
To keep the paper compliant with VLDB formatting guidelines, **never modify**:
- `acmart.cls` (pinned ACM master class v2.19)
- `pvldb.sty` (PVLDB style file)
- `ACM-Reference-Format.bst` (pinned bibliography style)
- The required VLDB blocks in `main.tex` (`\usepackage{pvldb}` and `\vldbtopmatter`)

---

## 4. The `knowledge` Package & `knowledge-clustering`

The paper heavily relies on the **`knowledge`** LaTeX package (CTAN: [`knowledge`](https://ctan.org/pkg/knowledge)) and its companion CLI tool **[`knowledge-clustering`](https://github.com/remimorvan/knowledge-clustering/)**.

### 4.1 Active Quotation Syntax
With `\usepackage[..., quotation, ...]{knowledge}` and `\knowledgeconfigure{quotation}`, the double quote character `"` is active syntax in LaTeX:
- **Using a concept / term:**
  - `"concept"` is equivalent to `\kl{concept}`.
  - Automatically hyperlinks to the place where the notion was introduced and applies styling.
  - **IMPORTANT:** Package names, software tools, abbreviations, or notions defined in `.kl` files with formatting (such as `typewriter` or `italic`) already apply their style automatically.
    * *Example:* In `kl/basic.kl`, `\knowledge{url=..., typewriter} | knowledge` defines `knowledge` as typewriter and links to CTAN. Writing `"knowledge"` directly outputs `\texttt{knowledge}` with a link.
    * **Do NOT wrap active knowledge quotes in redundant formatting** (e.g., do **not** write `\texttt{"knowledge"}` or `\textsf{"knowledge"}`).
- **Introducing a definition:**
  - `""concept""` is equivalent to `\intro{concept}`.
  - Introduces the concept and links future uses back to this anchor point.
  - If introducing an already introduced concept, use `\reintro{concept}`.
- **Anchor Points (`\AP`):**
  - Place `\AP` immediately before a definition or environment (e.g. `\AP\begin{definition}` or `\case{...} ... \AP""definition""`).
  - Internal hyperlinks target the last `\AP` preceding the introduction of the notion rather than just the enclosing section header.
- **Scopes:**
  - Differentiate identical terms with different meanings using `"term@@scope"` (defined via `\knowledge{...} | term@scope`).
- **One-off local styling:**
  - `"displayed text@concept"` (or `\kl[concept]{displayed text}`) applies the styling/link of `concept` to arbitrary text.

### 4.2 Defining Knowledges (`kl/*.kl`)
Knowledges are defined in `.kl` files loaded in `main.tex`:
```latex
\knowledge{notion}
  | concept
  | synonym 1
  | synonym 2

\knowledge{url={https://example.org}, typewriter}
  | tool-name

\knowledge{text={e.g.}, italic}
  | eg
```
Directives include: `notion`, `url=<URL>`, `typewriter`, `italic`, `boldface`, `smallcaps`, `color=<color>`, `text=<replacement text>`.

### 4.3 Knowledgifying Math Commands
Define semantic mathematical commands using `\knowledgenewrobustcmd` (see `header/math.tex`):
```latex
\knowledgenewrobustcmd\pset[1]{\cmdkl{\mathfrak{P}(#1)}}
```
- `\cmdkl{...}` marks the clickable portion of the symbol.
- Introduce math notions in text via `\intro*\pset`.
- For relation symbols, avoid naive `\mathrel{\cmdkl{...}}` (which breaks surrounding spacing in inline text); use `\mathrel{\withkl{\kl[\command]}{\cmdkl{...}}}` as explained in the tutorial.

### 4.4 `knowledge-clustering` CLI Workflow
When compiling, LaTeX writes undefined notions to `main.diagnose`. Use `knowledge-clustering` to cluster and suggest synonyms:
- **Cluster undefined terms:**
  ```bash
  knowledge cluster -k kl/default.kl -d main.diagnose
  ```
  Suggestions are appended as commented lines in `kl/default.kl`. Review and uncomment them if accepted.
- **Find forgotten quotes:**
  ```bash
  knowledge addquotes -t parts/introduction.tex -k kl/default.kl
  ```
  Interactively checks for occurrences of defined notions that are missing quotation marks `"..."`.

---

## 5. Compilation & Modes

Compile with `make all`, from `paper/`:
```bash
make all
```
It rebuilds the figures whose sources in `figs/src/` changed, then the paper (`latexmk -pdf main-benchmark-dbg-graph-queries.tex`, which runs as many passes as `knowledge` and `hyperref` need). Do not compile the paper alone with `pdflatex` or `latexmk`: a figure whose source changed would be included out of date.

After a failed run, `latexmk` may report "Nothing to do" yet still fail with "gave an error in previous invocation"; force a rebuild with `latexmk -g -pdf main-benchmark-dbg-graph-queries.tex`, then run `make all` again.

### Document Modes (in `header/kl-config.tex`)
- **Composition mode (default during drafting):**
  - Unresolved knowledges appear highlighted in yellow (`KlWarning`).
  - Anchor points `\AP` are displayed as red corner markers in the margin.
- **Electronic mode (`\usepackage[..., electronic]{knowledge}`):**
  - Clean hyperlinks in color (`KlLink`, `KlDefn`), anchor points and warnings hidden. Suitable for PDF distribution.
- **Paper mode (`\usepackage[..., paper]{knowledge}`):**
  - Links rendered in black for print.

---

## 6. Writing & Editing Guidelines

1. **Language & Spelling (UK English):**
   - The paper is written in **UK English** (British English).
   - Use UK spellings consistently in all text and when proposing or defining knowledge synonyms: e.g., *colour* (not *color*), *behaviour*, *neighbour*, *optimise* / *-ise*, *analyse*, *modelling*, *centre*.
2. **Semantic Knowledge Linking:**
   - Any technical concept introduced or used (e.g. de Bruijn graph, unitig, k-mer, colour, reachability, bubble) should be referenced with `"..."` and defined in `kl/`.
   - Always put `\AP` right before defining statements.
3. **Template Integrity:**
   - Do **NOT** modify `acmart.cls`, `pvldb.sty`, or the required VLDB topmatter blocks in `main.tex`.
4. **Drafting & Scratchpad:**
   - Temporary notes and unverified claims belong in `parts/scratchpad.tex`.
   - Claims in the scratchpad must be checked and validated before integrating them into main paper sections.
5. **Guardrail on Comments & Query Descriptions:**
   - Before adding, deleting, or significantly altering existing explanatory comments or notation conventions, clarify with the author.
