"""Exercise real Pandoc parses, both writer paths and publication boundaries."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from aii_publish import number_document
from aii_publish.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "finite.md"


def parse(source):
    return json.loads(subprocess.check_output(["pandoc", "-t", "json"], input=source.encode()))


def nodes(value, tag):
    if isinstance(value, dict):
        if value.get("t") == tag:
            yield value["c"]
        for child in value.values():
            yield from nodes(child, tag)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child, tag)


def test_insertion_updates_only_local_references():
    src = r"""
# 1. Starting point {#foundations .unnumbered subtitle="What changes with evidence?"}

See [@def:cue], [@eq:vfe], \eqref{eq:vfe} and Equation (32).

The proof `fep002_vfe_ge_surprisal` concerns a narrower statement.

::: {.definition #def:cue title="Cue"}
An observation $o$.
:::

$$F[q]$$ {#eq:vfe}

```
$$fake$$ {#eq:vfe}
```
"""
    for n, prefix in enumerate(["", "$$a$$\n\n"], 1):
        document = parse(prefix + src)
        original = json.dumps(document)
        output, index = number_document(document)
        assert json.dumps(document) == original
        assert index["sections"] == [
            {
                "level": 1,
                "title": "1. Starting point",
                "subtitle": "What changes with evidence?",
                "label": "foundations",
            }
        ]
        assert "unnumbered" in next(nodes(output, "Header"))[1][1]
        assert index["formalisms"][-1] == {"kind": "equation", "number": n, "label": "eq:vfe"}
        assert index["formalisms"][-2]["number"] == 1
        assert [link[1][0]["c"] for link in nodes(output, "Link")] == [
            "Definition 1",
            f"Equation ({n})",
            f"({n})",
        ]
        assert "(32)." in list(nodes(output, "Str"))
        assert next(nodes(output, "Code"))[1] == "fep002_vfe_ge_surprisal"
        assert next(nodes(output, "CodeBlock"))[1] == "$$fake$$ {#eq:vfe}"


def test_native_tex_retains_identifier_and_consecutive_displays():
    doc = parse(r"""
\begin{equation}\label{eq:free_energy}
F = 1
\end{equation}

$$x$$ {#eq:x}
$$y$$ {#eq:y}.

See \eqref{eq:free_energy} and [@eq:y].
""")
    tex, index = number_document(doc, "latex")
    assert [item["label"] for item in index["formalisms"]] == ["eq:free_energy", "eq:x", "eq:y"]
    source = "\n".join(item[1] for item in nodes(tex, "RawInline"))
    assert r"\tag{1}\label{eq:free_energy}" in source
    assert r"\tag{3}\label{eq:y}" in source
    assert [link[-1][0] for link in nodes(tex, "Link")] == ["#eq:free_energy", "#eq:y"]
    html, same_index = number_document(doc)
    assert same_index == index
    assert len(list(nodes(html, "Math"))) == 3
    assert not list(nodes(html, "RawInline"))


def test_nested_statements_and_mixed_citations():
    doc = parse("""
:::: {.theorem #thm:first}
::: {.theorem #thm:second}
Proof.
:::
::::

[see @thm:first, p. 5; @author:1999; @thm:second] and [@ex:pandoc2020].
""")
    out, index = number_document(doc)
    assert [item["label"] for item in index["formalisms"]] == ["thm:first", "thm:second"]
    assert [c[0][0]["citationId"] for c in nodes(out, "Cite")] == ["author:1999", "ex:pandoc2020"]
    assert "see" in list(nodes(out, "Str"))
    assert "5" in "".join(nodes(out, "Str"))


@pytest.mark.parametrize(
    ("src", "message"),
    [
        ("$$x$$ {#eq:a}\n\n$$y$$ {#eq:a}", "duplicate"),
        ("# Start {#eq:x}\n\n$$x$$ {#eq:x}", "duplicate"),
        ("$$x$$ {#def:x}", "wrong prefix"),
        (r"$$x\label{eq:a}$$ {#eq:x}", "multiple labels"),
        (r"$$x\tag{32}$$", "manually numbered"),
        ("$$x$$ {#eq:foo", "malformed"),
        ("See [@eq:zero].", "unresolved"),
        ("See [@thm:zero].", "unresolved"),
        (r"See \eqref{eq:missing}.", "unresolved"),
        ("::: {.definition .theorem #def:x}\nClaim.\n:::", "ambiguous"),
        ("::: {.definition #def:x}\nClaim.\n:::\n\nSee \\eqref{def:x}.", "expected an equation"),
    ],
)
def test_reject_conflicts(src, message):
    with pytest.raises(ValueError, match=message):
        number_document(parse(src))


def test_html(tmp_path):
    html = tmp_path / "finite.html"
    index = tmp_path / "index.json"
    assert main(["--toc", "--index", str(index), "-o", str(html), str(EXAMPLE)]) == 0
    text = " ".join(html.read_text().split())
    assert 'href="#eq:vfe"' in text and 'id="eq:vfe"' in text
    assert "Equation (2)" in text and 'display="block"' in text
    assert "Theorem 1" in text and "Definition 1" in text
    assert "14mm 10mm 18mm" in text
    assert text.count("Which assumptions make the bound exact?") >= 2
    assert len(json.loads(index.read_text())["formalisms"]) == 4


def test_pandoc_input_and_ordered_files(tmp_path):
    native = tmp_path / "raw.json"
    out = tmp_path / "paper.json"
    native.write_text(json.dumps(parse("$$x$$ {#eq:x}")))
    assert main(["--target", "latex", "-o", str(out), str(native)]) == 0
    assert r"\tag{1}" in next(nodes(json.loads(out.read_text()), "RawInline"))[1]
    first = tmp_path / "z.md"
    first.write_text("$$y$$\n\nSee [@eq:x].\n")
    last = tmp_path / "a.md"
    last.write_text("$$x$$ {#eq:x}\n")
    assert main(["-o", str(out), str(first), str(last)]) == 0
    assert next(nodes(json.loads(out.read_text()), "Link"))[1][0]["c"] == "Equation (2)"


@pytest.mark.parametrize(
    "flags",
    [
        ["-o", "output.txt"],
        ["-o", "a.json", "--index", "a.json"],
        ["-o", "out.pdf", "--side-mm", "nan"],
        ["-o", "out.json", "--toc"],
        ["-o", "paper.pdf", "--target", "html"],
        ["-o", "out.html", "-B", "head.tex"],
    ],
)
def test_invalid_options(flags):
    assert main([*flags, str(EXAMPLE)]) == 1


def test_error_does_not_publish(tmp_path):
    source = tmp_path / "manuscript.md"
    source.write_text("See [@def:missing].")
    output = tmp_path / "manuscript.html"
    output.write_text("prior")
    index = tmp_path / "index.json"
    assert main(["-o", str(output), "--index", str(index), str(source)]) == 1
    assert output.read_text() == "prior"
    assert not index.exists()
    assert main(["-o", str(source), str(source)]) == 1


@pytest.mark.skipif(
    not (shutil.which("xelatex") and shutil.which("pdftotext")), reason="requires print tools"
)
def test_pdf(tmp_path):
    pdf = tmp_path / "finite.pdf"
    assert main(["--toc", "-o", str(pdf), str(EXAMPLE)]) == 0
    text = subprocess.check_output(["pdftotext", str(pdf), "-"]).decode()
    assert "Equation (2)" in text and "Theorem 1" in text and "??" not in text
    boxes = subprocess.check_output(["pdftotext", "-bbox", str(pdf), "-"]).decode()
    left = min(float(x) for x in re.findall('xMin="([0-9.]+)"', boxes))
    right = max(float(x) for x in re.findall('xMax="([0-9.]+)"', boxes))
    width = float(re.search('<page width="([0-9.]+)"', boxes)[1])
    # Each side should be 10 mm within a 1 mm allowance for glyph bearings.
    assert 9 <= left * 25.4 / 72 <= 11
    assert 9 <= (width - right) * 25.4 / 72 <= 11


def test_legacy_activeblockference_fences_and_cogant_headings():
    doc = parse("""
::: definition {#def:generative-model}
**A model.** A tuple.
:::

::: algorithm {#alg:inference-step}
**One simulation step.**

1. Infer the state.
2. Update beliefs.
:::

### Definition: Fixpoint semantics {#def:fixpoint-semantics}

See [@def:generative-model], [@alg:inference-step], [@def:fixpoint-semantics].

```
::: definition {#def:generative-model}
No extra labels.
:::
```
""")
    output, index = number_document(doc)
    assert [item["kind"] for item in index["formalisms"]] == [
        "definition",
        "algorithm",
        "definition",
    ]
    assert index["sections"][0]["title"] == "Definition 2. Fixpoint semantics"
    assert [link[1][0]["c"] for link in nodes(output, "Link")] == [
        "Definition 1",
        "Algorithm 1",
        "Definition 2",
    ]
    assert ":::" not in list(nodes(output, "Str"))
    assert ":::" in next(nodes(output, "CodeBlock"))[1]


def test_unclosed_legacy_fence():
    with pytest.raises(ValueError, match="unclosed"):
        number_document(parse("::: proposition {#prop:empty}\nMissing delimiter."))


def test_check_across_chapters_and_insertion(tmp_path, capsys):
    first = tmp_path / "z.md"
    last = tmp_path / "a.md"
    first.write_text(r"""
See [@asm:prior], [@eq:cue], [again](#eq:cue) and model [@ex:pandoc2020].

Literal `[@eq:no]`, Equation (32), [external](other.html#eq:no).

::: {.assumption #asm:prior}
The prior has full support.
:::
""")
    src = r"""
$$p(o)$$ {#eq:cue}
"""
    for order, intro in enumerate(["", "$$q(s)$$ {#eq:q}\n\n"], 1):
        last.write_text(intro + src)
        assert main(["--check", "--require-labels", str(first), str(last)]) == 0
        index = json.loads(capsys.readouterr().out)
        assert index["formalisms"][0] == {"kind": "assumption", "number": 1, "label": "asm:prior"}
        assert index["formalisms"][-1] == {"kind": "equation", "number": order, "label": "eq:cue"}
        assert set(tmp_path.iterdir()) == {first, last}
        tex, same = number_document(parse(first.read_text() + "\n\n" + last.read_text()), "latex")
        assert same == index
        assert r"\tag{" + str(order) + r"}\label{eq:cue}" in str(
            list(nodes(tex, "RawInline"))[-1][1]
        )
        assert [item[2][0] for item in nodes(tex, "Link")][:3] == [
            "#asm:prior",
            "#eq:cue",
            "#eq:cue",
        ]


def test_strict_labels_gate_protects_existing_edition(tmp_path, capsys):
    src = tmp_path / "paper.md"
    src.write_text("$$a$$\n\n::: {.definition}\nCue\n:::\n\n$$b$$")
    assert main(["--check", str(src)]) == 0
    assert len(json.loads(capsys.readouterr().out)["formalisms"]) == 3
    output = tmp_path / "paper.html"
    output.write_text("existing edition")
    for mode in (["--check"], ["-o", str(output)]):
        assert main([*mode, "--require-labels", str(src)]) == 1
        captured = capsys.readouterr()
        assert not captured.out
        assert "equation 1" in captured.err and "definition 1" in captured.err
        assert "equation 2" in captured.err
        assert output.read_text() == "existing edition"


@pytest.mark.parametrize(
    ("src", "message"),
    [
        ("[missing](#eq:bad)", "eq:bad"),
        ("[missing](#eq%3Abad)", "eq:bad"),
        ("::: {.remark #rem:x}\nBody\n:::\n\n[@rem:bad]", "rem:bad"),
        ("::: {.theorem-box .definition #def:x}\n**Definition 3**\n:::", "theorem-box"),
        ("::: {.assumption .unnumbered #asm:x}\nX\n:::", "unnumbered"),
        (r"\begin{theorem}Claim\end{theorem}", "theorem"),
        (r"\begin{proof}Derivation\end{proof}", "proof"),
        (r"\begin {theorem*}Claim\end {theorem*}", "theorem"),
        (r"\begin{align*}x &= y\end{align*}", "align"),
        (r"See \ref{eq:missing}.", "eq:missing"),
        (r"See \ref {eq:missing}.", "eq:missing"),
        (r"See \eqref {eq:missing}.", "eq:missing"),
        ("$$x$$ {#eq:x}\n\n$$y$$ {#eq:x}", "duplicate"),
        ("See [@eq:bad].", "unresolved"),
    ],
)
def test_preflight_refuses_ambiguous_or_unresolved_work(tmp_path, capsys, src, message):
    path = tmp_path / "raw.json"
    path.write_text(json.dumps(parse(src)))
    assert main(["--check", str(path)]) == 1
    captured = capsys.readouterr()
    assert not captured.out and message in captured.err
    index = tmp_path / "index.json"
    index.write_text("old index")
    for suffix in ("html", "pdf", "json"):
        output = tmp_path / f"edition.{suffix}"
        output.write_text("old edition")
        flags = ["--require-labels"] if suffix == "json" else []
        assert main([str(path), *flags, "-o", str(output), "--index", str(index)]) == 1
        assert capsys.readouterr() == captured
        assert output.read_text() == "old edition"
        assert index.read_text() == "old index"


def test_native_adapter_can_stage_json_before_strict_check(tmp_path, capsys):
    source = tmp_path / "native.md"
    source.write_text(r"\begin{theorem}Retain this result.\end{theorem}")
    output = tmp_path / "stage.json"
    assert main([str(source), "--target", "latex", "-o", str(output)]) == 0
    staged = output.read_bytes()
    assert next(nodes(json.loads(staged), "RawBlock"))[1] == source.read_text()
    for dest in (output, tmp_path / "work.html"):
        assert main([str(source), "--require-labels", "-o", str(dest)]) == 1
        assert "native theorem needs a TeX adapter" in capsys.readouterr().err
    assert output.read_bytes() == staged
    with pytest.raises(ValueError, match="native theorem needs a TeX adapter"):
        number_document(parse(source.read_text()), "latex", require_labels=True)


def test_encoded_forward_links_keep_authored_text_and_resolve_in_both_writers(tmp_path):
    source = tmp_path / "links.md"
    source.write_text(r"""
See [the cost](#eq%3Aco%73t "see equation") and [elsewhere](other.html#eq%3Amissing).
Keep `[literal](#eq%3Amissing)` and [section](#a%20heading).

$$F$$ {#eq:cost}
""")
    doc = parse(source.read_text())
    tree, _ = number_document(doc, "latex", preflight=True)
    assert [link[2] for link in nodes(tree, "Link")] == [
        ["#eq:cost", "see equation"],
        ["other.html#eq%3Amissing", ""],
        ["#a%20heading", ""],
    ]
    assert next(nodes(doc, "Link"))[2][0] == "#eq%3Aco%73t"
    assert next(nodes(tree, "Code"))[1] == "[literal](#eq%3Amissing)"
    latex = subprocess.check_output(
        ["pandoc", "-f", "json", "-t", "latex"], input=json.dumps(tree).encode()
    ).decode()
    assert r"\hyperref[eq:cost]{the cost}" in latex or r"\hyperlink{eq:cost}{the cost}" in latex
    assert r"\hypertarget{eq:cost}{}" in latex
    assert r"\tag{1}\label{eq:cost}" in latex
    edition = tmp_path / "work.html"
    assert main([str(source), "-o", str(edition)]) == 0
    html = " ".join(edition.read_text().split())
    assert 'href="#eq:cost"' in html and 'id="eq:cost"' in html and ">the cost</a>" in html


@pytest.mark.skipif(
    not (shutil.which("xelatex") and shutil.which("pdfinfo")), reason="requires XeLaTeX and Poppler"
)
def test_pdf_has_a_named_destination_for_each_labelled_equation(tmp_path):
    source = tmp_path / "links.md"
    source.write_text(r"""
See [the cost](#eq%3Aco%73t) and [@eq:prior_1].

$$P$$ {#eq:prior_1}

$$x$$

$$F$$ {#eq:cost}
""")
    pdf = tmp_path / "links.pdf"
    assert main([str(source), "-o", str(pdf)]) == 0
    destinations = subprocess.check_output(["pdfinfo", "-dests", str(pdf)], text=True)
    assert sorted(re.findall(r'"(eq:[^"]+)"', destinations)) == ["eq:cost", "eq:prior_1"]


EDITION_FORMULAS = {"prior": "p=0", "posterior": "q=1"}


@pytest.fixture
def reference_editions(tmp_path):
    page_break = "\n```{=latex}\n\\clearpage\n```\n\n"

    def page(name, body, *, new_page=True):
        path = tmp_path / f"{name}.md"
        path.write_text((page_break if new_page else "") + body + "\n\n")
        return path

    cover = page("cover", "**Edition cover**", new_page=False)
    abstract = page(
        "abstract",
        r"""
**Graphical abstract**

A model connects to observed data.

```{=latex}
\begin{center}
\begin{picture}(160,24)
  \put(0,0){\framebox(60,24){Model}}
  \put(60,12){\vector(1,0){40}}
  \put(100,0){\framebox(60,24){Data}}
\end{picture}
\end{center}
```
""",
    )
    note = page("note", "**Reader orientation.** Read the chapters in the order presented.")
    prior, posterior = (
        page(
            name,
            f"# {name.title()} chapter {{#{name}}}\n\n"
            f"Compare with [@eq:{other}].\n\n"
            f"$${EDITION_FORMULAS[name]}$$ {{#eq:{name}}}",
        )
        for name, other in (("prior", "posterior"), ("posterior", "prior"))
    )
    return {
        "original": [cover, abstract, prior, posterior],
        "inserted": [cover, abstract, note, prior, posterior],
        "reordered": [cover, abstract, note, posterior, prior],
    }


def edition_formalisms(sources):
    return [
        {"kind": "equation", "number": number, "label": f"eq:{chapter.stem}"}
        for number, chapter in enumerate(sources[-2:], 1)
    ]


def test_opening_insertion_and_chapter_reorder_in_html_and_tex(tmp_path, reference_editions):
    indexes = {}
    for name, sources in reference_editions.items():
        arguments = ["--require-labels", *map(str, sources)]
        index_path = tmp_path / f"{name}-index.json"
        html_path = tmp_path / f"{name}.html"
        tex_tree = tmp_path / f"{name}.json"
        assert main(["--index", str(index_path), "-o", str(html_path), *arguments]) == 0
        index = indexes[name] = json.loads(index_path.read_bytes())
        assert index["formalisms"] == edition_formalisms(sources)
        assert [section["label"] for section in index["sections"]] == [
            chapter.stem for chapter in sources[-2:]
        ]

        html = " ".join(html_path.read_text().split())
        displays = re.findall(
            r'<span\b[^>]*\bid="(eq:[^"]+)"[^>]*>(.*?)'
            r'<span class="equation-number">\((\d+)\)</span>',
            html,
        )
        order = [(row["label"], str(row["number"])) for row in index["formalisms"]]
        assert [(label, number) for label, _, number in displays] == order
        html_refs = re.findall(r'<a\b[^>]*\bhref="#(eq:[^"]+)"[^>]*>Equation \((\d+)\)</a>', html)
        assert html_refs == order[::-1]

        options = ["--target", "latex", "--index", str(index_path), "-o", str(tex_tree)]
        assert main([*options, *arguments]) == 0
        assert json.loads(index_path.read_bytes()) == index
        tex = subprocess.check_output(
            ["pandoc", "-f", "json", "-t", "latex", str(tex_tree)], text=True
        )
        tex_refs = re.findall(
            r"\\(?:hyperref\[(eq:[^\]]+)\]|hyperlink\{(eq:[^}]+)\})\{Equation \((\d+)\)\}", tex
        )
        assert [(label or target, number) for label, target, number in tex_refs] == order[::-1]
        for label, math, number in displays:
            formula = EDITION_FORMULAS[label.removeprefix("eq:")]
            variable, operand = formula.split("=")
            expression = rf"<mi>{variable}</mi>\s*<mo>=</mo>\s*<mn>{operand}</mn>"
            block = re.search(r'<math\b[^>]*\bdisplay="block"[^>]*>(.*?)</math>', math)
            assert block and re.search(expression, block[1])
            assert f"\n{formula}\n\\tag{{{number}}}\\label{{{label}}}" in tex

    assert indexes["inserted"] == indexes["original"]


@pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("xelatex", "pdftotext", "pdfinfo")),
    reason="requires XeLaTeX and Poppler (pdftotext and pdfinfo)",
)
def test_opening_insertion_and_chapter_reorder_in_print(tmp_path, reference_editions):
    for name, sources in reference_editions.items():
        pdf = tmp_path / f"{name}.pdf"
        index_path = tmp_path / f"{name}-print-index.json"
        options = ["--require-labels", "--index", str(index_path), "-o", str(pdf)]
        assert main([*options, *map(str, sources)]) == 0
        formalisms = edition_formalisms(sources)
        assert json.loads(index_path.read_bytes())["formalisms"] == formalisms

        text = subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"], text=True)
        pages = [" ".join(page.split()) for page in text.removesuffix("\f").split("\f")]
        assert len(pages) == (4 if name == "original" else 5)
        assert "Edition cover" in pages[0]
        assert all(marker in pages[1] for marker in ("Graphical abstract", "Model", "Data"))
        if name != "original":
            assert "Reader orientation" in pages[2]

        for page, chapter, row, other in zip(
            pages[-2:], sources[-2:], formalisms, reversed(formalisms), strict=True
        ):
            assert f"{chapter.stem.title()} chapter" in page
            assert f"Compare with Equation ({other['number']})." in page
            assert re.findall(r"\((\d+)\)", page) == [str(other["number"]), str(row["number"])]

        destinations = subprocess.check_output(["pdfinfo", "-dests", str(pdf)], text=True)
        assert {
            label: int(page)
            for page, label in re.findall(
                r'^\s*(\d+)[^\n]*"(eq:[^"]+)"\s*$', destinations, re.MULTILINE
            )
        } == {row["label"]: len(pages) - 2 + row["number"] for row in formalisms}


def test_invalid_chapter_does_not_replace_reference_edition(tmp_path, capsys, reference_editions):
    *opening_and_first, last = reference_editions["inserted"]
    html = tmp_path / "edition.html"
    index = tmp_path / "edition-index.json"
    options = ["--require-labels", "--index", str(index), "-o", str(html)]
    arguments = [*options, *map(str, opening_and_first)]
    assert main([*arguments, str(last)]) == 0
    published = html.read_bytes(), index.read_bytes()
    invalid = tmp_path / "invalid.md"
    for addition, diagnostic in (
        ("$$z$$ {#eq:prior}", "duplicate document identifier 'eq:prior'"),
        ("$$z$$", "missing labels on equation 3"),
        ("Compare with [@eq:absent].", "unresolved formalism reference 'eq:absent'"),
    ):
        invalid.write_text(last.read_text() + addition + "\n")
        assert main([*arguments, str(invalid)]) == 1
        assert diagnostic in capsys.readouterr().err
        assert (html.read_bytes(), index.read_bytes()) == published


def test_preflight_does_not_write_index_or_read_a_numbered_tree(tmp_path, capsys):
    path = tmp_path / "already-numbered.json"
    path.write_text(json.dumps(number_document(parse("$$x$$ {#eq:x}"))[0]))
    assert main(["--check", str(path)]) == 1
    assert "aii-equation" in capsys.readouterr().err
    index = tmp_path / "index.json"
    assert main(["--check", "--index", str(index), str(EXAMPLE)]) == 1
    assert not index.exists()


def test_do_not_number_a_div_twice():
    source = parse("::: {.assumption #asm:finite}\nFinite support.\n:::")
    first, _ = number_document(source)
    with pytest.raises(ValueError, match="already numbered"):
        number_document(first)


def test_native_refs_distinguish_numeric_from_parenthesized(tmp_path):
    source = tmp_path / "refs.md"
    source.write_text(r"""
Numbers \ref{asm:positive}, \ref {eq:x}, \eqref {eq:x}. See \ref{sec:appendix}.

::: {.assumption #asm:positive}
Positive probability.
:::

$$q(s)$$ {#eq:x}
""")
    for writer in ("html", "latex"):
        out, _ = number_document(parse(source.read_text()), writer, preflight=True)
        links = list(nodes(out, "Link"))
        assert [link[1][0]["c"] for link in links] == ["1", "1", "(1)"]
        assert [link[2][0] for link in links] == ["#asm:positive", "#eq:x", "#eq:x"]
        assert r"\ref{sec:appendix}" in [item[1] for item in nodes(out, "RawInline")]


def test_check_refuses_invalid_document_shape_and_writer_options(tmp_path):
    source = tmp_path / "broken.json"
    source.write_text('{"pandoc-api-version": [], "meta": {}, "blocks": null}')
    assert main(["--check", str(source)]) == 1
    assert main(["--check", "--side-mm", "5", str(EXAMPLE)]) == 1
    with pytest.raises(SystemExit) as exc:
        main(["--check", "-o", str(tmp_path / "edition.pdf"), str(EXAMPLE)])
    assert exc.value.code == 2


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (r"\begin{definition}State\end{definition}", "native-adapter"),
        (r"\begin{definition}[State]\label{def:state}State\end{definition}", "native-adapter"),
        (r"See \eqref{eq:absent}.", "unresolved-reference"),
        ("$$x$$", "missing-label"),
        ("$$x$$ {#eq:x}", "pass"),
    ],
)
def test_diagnostics_keep_source_order(tmp_path, capsys, body, code):
    first = tmp_path / "start.md"
    second = tmp_path / "end.md"
    first.write_text("# Start\n\nSee @eq:last.\n")
    second.write_text("# End\n\n$$y$$ {#eq:last}\n\n" + body + "\n")
    assert main(["--check", "--require-labels", "--diagnostics", str(first), str(second)]) == int(
        code != "pass"
    )
    result = json.loads(capsys.readouterr().out)
    assert result["schema"] == "aii-publish/preflight-v1"
    assert result["status"] == code
    if code == "native-adapter":
        assert result["source"] == str(second)
        assert result["kind"] == "definition"
    assert sorted(tmp_path.iterdir()) == [second, first]


def test_diagnostics_preserve_native_block_and_report_errors(tmp_path, capsys):
    source = tmp_path / "source.md"
    assert main(["--check", "--diagnostics", str(source)]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "processing-error"
    source.write_text(r"\begin{theorem}Kept\end{theorem}")
    target = tmp_path / "preview.json"
    assert main([str(source), "-o", str(target)]) == 0
    assert r"\begin{theorem}Kept\end{theorem}" in str(
        json.loads(target.read_text())["blocks"][0]["c"][-1]
    )
    assert main([str(source), "-o", str(target), "--diagnostics"]) == 1
