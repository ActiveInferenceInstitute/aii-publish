# Working on aii-publish

## Follow a statement through the build

1. Reproduce the source form in [the publication tests](tests/test_publication.py). Include an earlier reference, the target and another statement kind. Exercise the actual Pandoc reader.
2. Handle legacy block syntax in [fences.py](src/aii_publish/fences.py). Keep counter allocation, identifier checks and reference resolution in [numbering.py](src/aii_publish/numbering.py). Writer choices and print geometry belong in [cli.py](src/aii_publish/cli.py).
3. Insert a display before the target in a temporary copy. Check the index, HTML link destinations and TeX tags. Only the affected counter and its local references should move. Preserve literal code, quoted external numbers, authored chapter names and citation keys.
4. Add a refusal test for malformed or ambiguous inputs. Use separate source and output paths. Keep one numbering pass per document.

## Preflight an assembled source

Run `uv run --frozen aii-publish --check --require-labels examples/finite.md`.
For a multi-chapter work, replace the example with all resolved sources in
reading order and compare the resulting index to the publication index.
Exercise a forward citation, a local link with a missing target and a second
numbering attempt. Preserve the native build when a work requires a TeX
adapter. Record those cases separately from broken references.

Compare the same invalid source across `--check`, direct HTML, direct PDF
and JSON with `--require-labels`. Expect matching diagnostics and unchanged
edition and index bytes. Stage a native theorem as plain JSON and verify
that the downstream adapter still receives the full block. Check one
percent-encoded local fragment in real HTML and LaTeX. Its destination must
equal the authored target ID in both writers.

## Check print and web output

Install Pandoc before testing. The PDF test requires XeLaTeX, AMS fonts and Poppler’s `pdftotext`. Review skips before making a print claim.

```sh
uv run --frozen pytest -q -rs tests/test_publication.py -k 'insertion or native_tex or html or pdf'
```

Build the [worked example](README.md#build-the-example) from trusted sources. Inspect the MathML, heading subtitles, contents links, long expressions and physical margins. Keep screenshots and generated editions outside the checkout.

## Inspect the delivered PDF

Use [the review procedure](docs/pdf-review.md) on the exact edition. Keep
observations about PDF tags and raster dimensions separate from manual
judgments about descriptions and reading order. The
[inspector tests](tests/test_pdf_audit.py) generate small tagged and
untagged PDFs and exercise Poppler directly. Install `pdfinfo` and
`pdfimages`, then run `uv run --frozen pytest -q -rs tests/test_pdf_audit.py`.
Use `pdftoppm` for [opening comparisons](tests/test_opening.py). Check
a vector-only edit, a missing page, an attribution change, a proportional enlargement, a trim-only edit and the default
report independently. Record skipped probes. When updating Poppler, compare the same input digests,
image counts, structure flags and diagnostics with the previous version.

## Run the full checks

Run from the checkout root with uv. Repeat with Python 3.11 and 3.15 using separate project environments. The [verification workflow](.github/workflows/verify.yml) defines the matrix.

```sh
uv lock --check
uv sync --frozen
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen mypy src
uv run --frozen pytest --cov=aii_publish --cov-fail-under=75 --durations=5
uv build --wheel
```

Add a regression test for each behavior change. Keep the examples runnable offline after installation. Compare a dependency update with the locked baseline on both interpreters and retain the commands, versions and observed changes.

## Keep diagnostics compatible

Run the publication tests with real Pandoc. Check a forward reference across
chapters, both native definition shapes and an unchanged intermediate tree.
The [machine-readable check](README.md#diagnose-an-ordered-work-before-native-rendering)
must keep its status codes independent of the wording printed on stderr.
