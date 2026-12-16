# aii-publish

Number mathematical statements across an ordered set of Markdown chapters. Build a
linked HTML edition with MathML, a PDF with XeLaTeX, or a Pandoc JSON document for
an existing publishing pipeline. A separate index connects each labelled statement
to its number in this edition.

The [worked example](examples/finite.md) derives the variational free energy bound
for a finite law and checks the answer with two state probabilities. Insert a new
display before the first sum and rebuild. The references follow the sums while
the source identifiers stay fixed.

| Reader goal | Output | First check |
| --- | --- | --- |
| Follow a mathematical argument | HTML with MathML | Activate an equation link with the keyboard |
| Review a print edition | PDF with XeLaTeX | Inspect long displays, margins and internal references |
| Inspect a delivered PDF | [Edition report](docs/pdf-review.md) via `aii-pdf-audit` | Check the digest, structure, warnings and opening pages |
| Check a complete manuscript before rendering | JSON on standard output via `--check` | Find unresolved links and conflicting numbering passes |
| Connect statements to source IDs | JSON index via `--index` | Check the label and number of each cited result |
| Reuse the numbering pass in a template | Pandoc JSON via `-o work.json` | Select the final writer with `--target` |

To [compare a cover and graphical abstracts](docs/pdf-review.md#preserve-a-reviewed-cover-and-graphical-abstracts),
give the PDF inspector a reviewed edition and an optional expected author.
The visual check also covers vector artwork and text. Add
[`--compare-page-boxes`](docs/pdf-review.md#compare-the-physical-page-boxes-before-printing)
to flag a changed print size, crop, trim or rotation even when the
normalized images still match.

## Build the example

Install Python 3.11 or later and Pandoc with the standard Markdown reader.
The PDF command also needs XeLaTeX with AMS math fonts and the packages used
by Pandoc's default LaTeX template. Use trusted sources and preambles only.
Pandoc and TeX can read files and execute document instructions. No network
service or Python runtime dependency is needed after installation for this example.

Run from a checkout with [uv](https://docs.astral.sh/uv/).

```sh
uv sync --frozen
out=$(mktemp -d)
uv run --frozen aii-publish examples/finite.md --toc \
  --index "$out/finite-index.json" -o "$out/finite.html"
printf '%s\n' "$out/finite.html"
```

Open the printed path. Expect Definition 1, Theorem 1 and two equations.
Follow the link to Equation (2). At posterior weights 0.60 and 0.40 the
minimum is ln 2 nats. The [illustrated example in aii-visualize](https://github.com/ActiveInferenceInstitute/aii-visualize#draw-the-variational-bound)
uses different joint masses. Both observations have probability 0.5, yet
their posteriors differ.

For print, keep the same shell session and use the PDF toolchain above.

```sh
uv run --frozen aii-publish examples/finite.md --toc --side-mm 10 -o "$out/finite.pdf"
```

With Poppler's `pdfinfo` and `pdfimages` installed, inspect the file you just
generated. The command also accepts local PDFs made by other renderers.

```sh
uv run --frozen aii-pdf-audit "$out/finite.pdf" > "$out/review.json"
```

[Read the edition report](docs/pdf-review.md) before making accessibility
claims. A successful default audit means the tools could inspect the PDF.
The simple XeLaTeX example can produce an untagged edition.

Alternatively install with `python -m pip install .` and call `aii-publish`
directly in that environment. The same interface is available through
`python -m aii_publish`. The output extension selects the writer. Supply
sources in reading order and a different file for each output.

## Check a whole manuscript before rendering

Use the same resolved Markdown sources and chapter order as the final edition.
List appendices too. For example, check the supplied work with the strict rule
that every numbered item must have a stable identifier.

```sh
uv run --frozen aii-publish --check --require-labels examples/finite.md
```

For a larger work, replace the last argument with the ordered chapter paths or
a single Pandoc JSON file from the reader. On success the command prints the
navigation index and exits with status zero. It writes no files and runs no
TeX engine or citation processor. An invalid work produces a diagnostic on
standard error and exits with status one. Pass writer options only when
rendering. Both HTML and PDF builds run this preflight on the source they
actually receive. If a check fails, the existing edition and its index stay
intact. Add `--require-labels` to the render command when every numbered
item needs an identifier.

Two useful checks during migration are to run `--check` alone to inventory
anonymous items with a null label, then add `--require-labels` to list the
kinds and numbers needing an identifier. A number can change as chapters move.
Choose identifiers that describe the underlying statement.

The preflight also checks local fragment links to formalism identifiers and
citations using prefixes declared by statement labels in the same work.
For example, after `#rem:prior` labels a remark, `[@rem:prir]` fails even
though `rem:` is a custom prefix. Keep such prefixes separate from bibliography
keys. An unrelated citation like `[@ex:pandoc2020]` remains a citation when
the work has no statement using `ex:`.

For links within a manuscript, `[the cost](#eq%3Acost)` and
`[the cost](#eq:cost)` both require a target named `eq:cost`. The publisher
decodes the fragment once and sends the exact ID to both writers so the LaTeX
link matches its label. It preserves link text, titles, unrelated fragments and
links to other documents such as `notes.html#eq%3Acost`.

The [template filter](https://github.com/docxology/template/blob/daa3a7d0b5880eb8a542a8f59021cac3ef4dd20f/infrastructure/rendering/formalism.lua)
can warn and preserve an undeclared citation as literal text. Run the preflight
on the original assembled source before applying the chosen filter. A successful
preflight covers the shared syntax described here. It does not test a template's
custom classes, counter resets, bibliography, figures or rendered page layout.
Pandoc can silently omit raw TeX from HTML. The preflight requests a native
adapter for known statement environments such as `theorem`, their proofs
(`proof`) and standalone multiline environments such as `align`. Convert
them to supported Markdown before numbering or keep the native production
path and verify the results there. Arbitrary TeX commands and environments
outside this vocabulary still need review.

## Write once, cite by identifier

```markdown
# Inference {#sec:updates subtitle="How does a cue change a belief?"}

See [@def:evidence] and [@eq:marginal].

::: {.definition #def:evidence title="Evidence"}
For a finite state space the evidence is the marginal

$$p(o)=\sum_s p(o,s).$$ {#eq:marginal}
:::
```

The definition and equation receive independent numbers. References can
appear before their targets. Inline mathematics, external prose such as
“Equation (32)”, literal code, theorem identifiers inside code and ordinary
bibliographic keys are left to their respective readers. Use
`--bibliography references.bib` to resolve publications with citeproc.
Avoid using reserved prefixes for bibliography entries.

| Markdown source | Reserved prefix | Displayed reference |
| --- | --- | --- |
| `$$...$$ {#eq:sum}` | `eq:` | Equation (1) |
| `.assumption` | `asm:` | Assumption 1 |
| `.definition` | `def:` | Definition 1 |
| `.theorem` | `thm:` | Theorem 1 |
| `.proposition` | `prop:` | Proposition 1 |
| `.lemma` | `lem:` | Lemma 1 |
| `.corollary` | `cor:` | Corollary 1 |
| `.axiom` | `ax:` | Axiom 1 |
| `.claim` | `claim:` | Claim 1 |
| `.example` | `example:` | Example 1 |
| `.remark` | `remark:` | Remark 1 |
| `.conjecture` | `conj:` | Conjecture 1 |
| `.algorithm` | `alg:` | Algorithm 1 |

Use one statement class per fenced Div. Counters run through the whole work,
including appendices, and restart with each invocation. A display without a
label gets a number and a null label in the index. Give any statement that
readers should cite a unique label starting with an ASCII letter and containing
only letters, digits, periods, underscores, colons and hyphens. Reserve that ID
throughout the document, including headings. Duplicate identifiers, conflicting
labels, unresolved formalism citations, manual display tags and ambiguous
statement classes fail the build. A single `aligned` environment inside a
display receives one number. Use separate displays for distinct references.
Numbered statement classes conflict with `.theorem-box` and `.unnumbered`.
Use the original source before adding template markers. Reusing a generated
equation span or an already numbered statement can otherwise duplicate its number.

### Existing manuscript conventions

- A native `\begin{equation}\label{eq:loss} ... \end{equation}` on its own
  is numbered in the same sequence. In prose, `\eqref{eq:loss}` yields a
  linked parenthesized number. A standalone `\ref{eq:loss}` or
  `\ref{def:cue}` in prose links to the bare number of a declared item.
  With the standard PDF template each labelled display has a LaTeX label
  and a named PDF destination. Pandoc writers using either `\hyperref` or
  `\hyperlink` can resolve it. Run `pdfinfo -dests work.pdf` to inspect the
  destination names.
  Native TeX support is limited to the single
  equation environment and these explicit references. General TeX macros
  and multiline environments may require a native preprocessor.
- A labelled heading like `### Definition: Fixpoint semantics {#def:fixpoint}`
  shares the definition counter with fenced statements. Its numbered title
  stays in the heading hierarchy. Matching requires the English kind and
  its reserved prefix.
- The older form `::: definition {#def:model}` followed by a body and a
  closing `:::` is accepted for simple non-nested blocks. Prefer Pandoc's
  native fenced Div syntax for new work.
- `subtitle="..."` on a heading appends its plain text to the visible title
  and table of contents. Existing heading IDs and `.unnumbered` are
  preserved. The adapter adds no automatic section numbers to authored
  tutorial chapter names.

## Integrate with a larger publication

Resolve the project's source templates before parsing. Assemble all chapters of
one work together. Run the numbering stage once, before citation formatting.

```sh
out=$(mktemp -d)
pandoc examples/finite.md -t json -o "$out/source.json"
uv run --frozen aii-publish "$out/source.json" --target latex \
  --index "$out/finite-index.json" -o "$out/numbered.json"
pandoc -f json -t latex "$out/numbered.json" -o "$out/numbered.tex"
```

Use `--target html` for HTML-oriented JSON (the default) and have the final
writer produce MathML and style the `.aii-equation` and `.equation-number`
spans. The LaTeX target emits AMS equations with tags and labels, so the host
template needs `amsmath`. Direct PDF builds support `-B macros.tex` for
additional header definitions. Pass `--toc` or `--bibliography` to the final
writer. A separate host filter may still be needed for figures, tables and
section references. Assign one numbering mechanism to each type of statement.
Never feed the same numbered tree through two equation filters.

By default, `-o work.json` stages a tree for downstream processing. It
can retain raw TeX statements for a native adapter. Its index covers only
items numbered by this pass. Use `--check` on the assembled source before
staging when your template allows anonymous items. Add `--require-labels`
to the JSON command to run preflight and enforce labels in one pass.

The Python API `aii_publish.number_document(tree, target="html")` takes a
Pandoc JSON object and returns a new tree and an index. The source object is
unchanged. Like JSON staging, the API defaults to adapter mode. Set
`preflight=True` before final rendering. Setting `require_labels=True`
also enables preflight. For example, the final equation in the sample has this record
inside the index's `formalisms` array.

```json
{"kind": "equation", "number": 2, "label": "eq:vfe"}
```

The `sections` array records `level`, `label`, `title` and `subtitle`. Pair a
label with a work ID and revision when linking to a scientific claim. A number
belongs to an edition. Identical letters in two models do not establish a
shared ontology term, and a link to a theorem does not by itself establish
the assumptions of a displayed equation.

For a cross-repository preview, [aii-config](https://github.com/ActiveInferenceInstitute/aii-config)
discovers committed chapters and invokes this tool per work. Compare the
preview with the order used by the native publication build. A profile can
group statements under one ontology term while retaining different assumptions.

## Verify an edition

The default A4 PDF uses 10 mm side margins, 14 mm above and 18 mm below.
The HTML print stylesheet requests the same margins. Browser print settings
and custom TeX headers can override them. Use `--side-mm` from 5 through 40
for the chosen printer. Inspect long displays, the table of contents,
captions, deep headings and footers on the actual final pages. Check link
targets, text alternatives and mathematical readings in the HTML edition.
The PDF is a print rendition and does not claim PDF/UA conformance.

Run `uv run --frozen pytest --cov=aii_publish --cov-fail-under=75`.
Tests use real Pandoc parses, citation insertion and conflict cases, and
compare Markdown and native TeX output. With XeLaTeX and Poppler's
`pdftotext` installed the print test also measures left and right text
positions in the sample PDF. See [AGENTS.md](AGENTS.md) for the full checks.

## Distribution versions

The package uses the UTC release date. Git tags use `vYYYY.MM.DD` and Python metadata omits leading zeros. Further releases on the same day append `.1`, `.2` and so on. For example, the tag `v2027.01.04.1` corresponds to Python version `2027.1.4.1`. Earlier tags and published artifacts retain their original identities.

Statement identifiers, numbering conventions and publication schema versions remain independent of the package date. Pinned editions continue to identify their original manuscript inputs.

## Active Inference Skills

See the [repository skill bundle](skills/README.md) for portable procedures, pinned sources, and installation instructions.

## Diagnose an ordered work before native rendering

Use the same source order as the working edition. This command checks the
combined work first so a forward reference into a later chapter can resolve.

```sh
aii-publish --check --diagnostics --require-labels examples/finite.md
```

The response uses `aii-publish/preflight-v1`. Read `status` as one of
`pass`, `native-adapter`, `unresolved-reference`, `missing-label` or
`processing-error`. Exit 0 indicates a pass. Exit 1 reports the first finding.
With a native block, `kind` names its environment and `source` identifies
the first chapter in which the reader independently reproduced it. If a
construct spans files and cannot be located independently, inspect the full
work. The reader leaves the source unchanged and writes no edition. Run the
ordinary `--check` for a human diagnostic or a successful numbering index.
Stage an intermediate JSON tree for a native adapter when necessary.
