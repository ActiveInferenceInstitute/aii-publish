"""Compare vector-only artwork and author metadata with the real Poppler tools."""

import json
import shutil
from hashlib import sha256

import pytest

from aii_publish.pdf_audit import main

pytestmark = pytest.mark.skipif(
    not all(shutil.which(x) for x in ("pdftoppm", "pdfinfo", "pdfimages")),
    reason="requires Poppler with pdftoppm",
)


def draw(path, colors, author="An Author", *, box="", scale=1):
    pages = len(colors)
    ids = [4 + 2 * i for i in range(pages)]
    children = " ".join(f"{i} 0 R" for i in ids)
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{children}] /Count {pages} >>",
        f"<< /Author ({author}) >>" if author else "<< >>",
    ]
    for i, color in zip(ids, colors, strict=True):
        paint = f"{color} rg {2 * scale} {2 * scale} {45 * scale} {60 * scale} re f"
        objects.extend(
            [
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {50 * scale} {75 * scale}] {box} /Resources << >> /Contents {i + 1} 0 R >>",
                f"<< /Length {len(paint)} >>\nstream\n{paint}\nendstream",
            ]
        )
    data = "%PDF-1.7\n"
    refs = "0000000000 65535 f \n"
    for i, item in enumerate(objects, 1):
        refs += f"{len(data):010d} 00000 n \n"
        data += f"{i} 0 obj\n{item}\nendobj\n"
    n = len(objects) + 1
    data += f"xref\n0 {n}\n{refs}trailer\n<< /Root 1 0 R /Info 3 0 R /Size {n} >>\nstartxref\n{len(data)}\n%%EOF\n"
    path.write_bytes(data.encode("ascii"))
    return str(path)


def test_changed_vector_and_changed_author(tmp_path, capsys):
    base = draw(tmp_path / "base.pdf", ["0 0 0", "1 0 0"])
    image = draw(tmp_path / "new.pdf", ["0 0 0", "0 0 0"])
    credit = draw(tmp_path / "other.pdf", ["0 0 0", "1 0 0"], "Some Institute")
    args = ["--expected-author", "An Author", "--compare-opening", base, "--opening-pages", "2"]
    assert main([*args, image, credit, base]) == 1
    a, b, c = json.loads(capsys.readouterr().out)["editions"]
    assert a["unmet"] == ["opening"] and a["opening_comparison"]["changed_pages"] == [2]
    assert all(i["count"] == 0 for i in a["opening_images"])
    assert b["unmet"] == ["author"] and b["author"] == "Some Institute"
    assert b["opening_comparison"]["changed_pages"] == []
    assert c["unmet"] == []
    assert b["sha256"] != c["sha256"] == a["opening_comparison"]["reference_sha256"]
    assert c["sha256"] == sha256((tmp_path / "base.pdf").read_bytes()).hexdigest()
    assert main([*args, base]) == 0


def test_expected_author_ignores_surrounding_whitespace(tmp_path, capsys):
    pdf = draw(tmp_path / "base.pdf", ["0 0 0"], "An Author")
    assert main(["--expected-author", "  An Author  ", pdf]) == 0
    assert json.loads(capsys.readouterr().out)["editions"][0]["unmet"] == []
    assert main(["--expected-author", " Another ", pdf]) == 1
    assert json.loads(capsys.readouterr().out)["editions"][0]["unmet"] == ["author"]


def test_short_edition_and_missing_author(tmp_path, capsys):
    base = draw(tmp_path / "base.pdf", ["0 0 0"] * 5)
    short = draw(tmp_path / "short.pdf", ["0 0 0"], "")
    assert main(["--compare-opening", base, "--expected-author", "An Author", short]) == 1
    record = json.loads(capsys.readouterr().out)["editions"][0]
    assert record["unmet"] == ["author", "opening"]
    assert record["opening_comparison"]["missing_pages"] == [2, 3, 4, 5]
    assert record["author"] is None
    assert main(["--compare-opening", short, base]) == 2
    report = json.loads(capsys.readouterr().out)
    assert not report["editions"] and report["errors"][0]["path"] == short
    assert main(["--compare-opening", short, "--opening-pages", "1", base]) == 0


def test_default_schema_and_option_boundaries(tmp_path, capsys):
    original = draw(tmp_path / "base.pdf", ["0 0 0"])
    assert main([original]) == 0
    record = json.loads(capsys.readouterr().out)["editions"][0]
    assert "author" not in record and "opening_comparison" not in record
    for args in [
        ["--opening-pages", "2"],
        ["--expected-author", "  "],
        ["--compare-opening", original, "--opening-pages", "6"],
    ]:
        with pytest.raises(SystemExit) as error:
            main([*args, original])
        assert error.value.code == 2


def test_same_render_different_print_geometry(tmp_path, capsys):
    reference = draw(tmp_path / "original.pdf", ["0 0 0"])
    scaled = draw(tmp_path / "scaled.pdf", ["0 0 0"], scale=2)
    trimmed = draw(tmp_path / "trim.pdf", ["0 0 0"], box="/TrimBox [2 3 48 72]")
    cropped = draw(tmp_path / "crop.pdf", ["0 0 0"], box="/CropBox [0 0 48 74]")
    args = ["--compare-opening", reference, "--opening-pages", "1"]
    paths = [scaled, trimmed, cropped, reference]
    before = [sha256((tmp_path / path).read_bytes()).hexdigest() for path in paths]
    assert main([*args, *paths]) == 0
    ordinary = json.loads(capsys.readouterr().out)["editions"]
    assert all("page_geometry" not in r for r in ordinary)
    assert all(r["opening_comparison"]["changed_pages"] == [] for r in ordinary)
    assert main([*args, "--compare-page-boxes", *paths]) == 1
    a, b, c, d = rows = json.loads(capsys.readouterr().out)["editions"]
    assert [r["sha256"] for r in rows] == before
    assert [r["unmet"] for r in rows] == [["page_boxes"]] * 3 + [[]]
    assert a["page_geometry"]["candidate"][0]["MediaBox"] == [0, 0, 100, 150]
    assert a["page_geometry"]["reference"][0]["MediaBox"] == [0, 0, 50, 75]
    assert b["page_geometry"]["changes"] == [{"page": 1, "fields": ["TrimBox"]}]
    assert "CropBox" in c["page_geometry"]["changes"][0]["fields"]
    assert d["page_geometry"]["changes"] == []


def test_geometry_page_limit_rotation_and_short_candidate(tmp_path, capsys):
    base = draw(tmp_path / "base.pdf", ["1 0 0"] * 2)
    short = draw(tmp_path / "one.pdf", ["1 0 0"], box="/Rotate 90")
    with pytest.raises(SystemExit) as e:
        main(["--compare-page-boxes", base])
    assert e.value.code == 2
    args = ["--compare-page-boxes", "--compare-opening", base, "--opening-pages", "2"]
    assert main([*args, short, base]) == 1
    a, b = json.loads(capsys.readouterr().out)["editions"]
    assert a["unmet"] == ["opening", "page_boxes"]
    assert a["page_geometry"]["missing_pages"] == [2]
    assert a["page_geometry"]["changes"] == [{"page": 1, "fields": ["rotation"]}]
    assert b["unmet"] == []
    assert len(b["page_geometry"]["reference"]) == 2
