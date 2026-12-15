# Review the PDF readers receive

A source configuration records the intended cover and alternative text. The
PDF can differ after a renderer, template or packaging change. Inspect the
file you plan to distribute and repeat after any replacement. Keep the
report alongside the edition and its source revision.

## Inspect one or more local editions

Install Poppler with `pdfinfo` and `pdfimages` on the command path. Use
the [worked example](../README.md#build-the-example) or any local PDF from
a trusted source. The inspector runs offline, without Pandoc or TeX. It reads
each file once into memory and feeds the same bytes to each tool via standard
input. It prints JSON and leaves the inputs alone. Choose a fresh, separate
path for shell redirection.

```sh
uv run --frozen aii-pdf-audit paper.pdf supplement.pdf > review.json
```

The report contains `schema_version` 1, an `editions` array of successful
inspections and an `errors` array with the path and diagnostic for each
failed inspection. Check paths and diagnostics for private details before
sharing. Record `pdfinfo -v` and `pdfimages -v` with your build log.

| Field on each edition | Interpretation |
| --- | --- |
| `path`, `sha256`, `pages` | The supplied file, digest of the inspected bytes and page count |
| `tagged` | Whether Poppler reports a tagging flag |
| `structure_listed` | Whether `pdfinfo -struct` returned a nonempty listing |
| `opening_images` | One record for each of the first five available pages |
| `warnings` | Diagnostic output from tools which exited successfully, grouped by command |
| `unmet` | Requested checks that failed on this edition |

Each opening page records its one-based `page`, the `count` of raster image
occurrences and `largest_px` as width and height of the first image with the
largest pixel area. Masks are excluded. A page with no detected raster image
has zero occurrences and a null size. Vector drawings and text can still
form a complete cover. Pixel area alone cannot identify the cover, its
physical size or what an image communicates.

## Choose which observations should stop a build

```sh
uv run --frozen aii-pdf-audit --require-structure --fail-on-warnings paper.pdf
```

* `--require-structure` adds `structure` to `unmet` unless both the tagging
  flag and the structure listing are present.
* `--fail-on-warnings` adds `warnings` if any successful tool emitted
  diagnostics. A tagged edition can still generate structure warnings.

Exit 0 means every inspection completed and any requested checks passed.
Exit 1 means at least one requested check failed. Exit 2 indicates an invalid
invocation or inspection error, including missing tools, unreadable files,
unrecognized output or a 60-second timeout per command. Inspection errors
take priority over failed checks. Other PDFs in the batch are still inspected.

## Follow up with a reader

1. Compare the digest with the release file. If structure is missing, review
   the native renderer's tagging support and inspect a regenerated edition.
   Keep an accessible reading alternative available during remediation.
2. Read the cover and graphical abstracts in sequence. Compare the actual
   artwork with its description in the accessibility tree. Check that the
   descriptions explain axes, units, uncertainty and important conclusions.
3. Navigate headings and links with a keyboard and a screen reader. Follow a
   forward equation reference. Check the expression, assumptions, indices
   and return path with someone who understands the mathematics.
4. Record the reader, software version, pages tested and remaining gaps.
   Repeat after addressing each warning or changing the edition. No exit
   status certifies accessibility, reading order or PDF/UA conformance.

## Preserve a reviewed cover and graphical abstracts

When revising the body of a paper, choose a previously reviewed PDF as a
reference. To compare physical pages 1 through 5 and check the author field
on each candidate, install `pdftoppm` alongside the two inspection tools.

```sh
aii-pdf-audit --compare-opening reviewed.pdf --opening-pages 5 \
  --expected-author "Daniel Ari Friedman" revised.pdf > comparison.json
```

Use `--opening-pages 1` for the cover alone. The permitted range is one
through five and the default is five. A shorter reference is an input
error. A candidate with missing or changed opening pages fails the
`opening` check. The optional `author` check compares the PDF Author
metadata after removing surrounding whitespace with the supplied name.
Missing metadata also fails. The name can include multiple authors when
that is the expected value. Check printed names and affiliations separately.

The comparison renders both files in the same process environment with
Poppler at 1,024 pixels on the long edge. It hashes the RGB PPM output for
each page. Text and vector drawings can therefore change a digest even
when the raster image inventory is empty. The `opening_comparison` field
records both sets of render digests, the reference PDF digest, the renderer
options, reference diagnostics and one-based lists of changed and missing
pages. The candidate file retains its own `sha256`. The optional warning
gate includes diagnostics from the reference.

An unchanged rendering is evidence at this scale and renderer version.
Font substitutions and renderer changes can affect pixels. Physical
dimensions, alternative text, legibility and scientific correctness need
independent review. Inspect intentional changes before replacing the
reference. Neither optional check alters the default report.

## Compare the physical page boxes before printing

A page and a proportional enlargement can render to the same 1,024-pixel
preview. A printer can also use a trim boundary that clips labels outside it.
When retaining a reviewed page layout, add the optional geometry check.

```sh
aii-pdf-audit --compare-opening reviewed.pdf --opening-pages 5 \
  --compare-page-boxes revised.pdf > print-review.json
```

This switch requires a reference. It uses `pdfinfo -box` on the same bytes
and page range as the rendering check. For each selected page,
`page_geometry.reference` and `page_geometry.candidate` record rotation in
degrees and five rectangles in PDF points. The four coordinates give the
lower left and upper right corners in page coordinates.

| Field | What to inspect |
| --- | --- |
| `MediaBox` | Extent of the physical page |
| `CropBox` | Visible region used for display and printing |
| `BleedBox` | Area that may extend past the cut |
| `TrimBox` | Intended finished page |
| `ArtBox` | Region containing meaningful artwork |

`changes` lists one-based page numbers and the fields that differ.
`missing_pages` lists absent pages. Either adds `page_boxes` to `unmet`
and yields exit 1, even if the pixel comparison passed. Missing pages
also fail the existing `opening` check. Incomplete, duplicate or invalid
geometry observations are inspection errors with exit 2.

The comparison tests numeric values as reported by the local Poppler
version. It cannot distinguish a defaulted box from an identical explicit
box or detect differences below the printed precision. A matching rectangle
says nothing about the position of the content inside it. Check equation
edges, figure labels and actual margins at print size before approval.
