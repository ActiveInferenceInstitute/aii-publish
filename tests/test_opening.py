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


def draw(path, colors, author="An Author"):
    pages = len(colors)
    ids = [4 + 2 * i for i in range(pages)]
    children = " ".join(f"{i} 0 R" for i in ids)
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{children}] /Count {pages} >>",
        f"<< /Author ({author}) >>" if author else "<< >>",
    ]
    for i, color in zip(ids, colors, strict=True):
        paint = f"{color} rg 2 2 45 60 re f"
        objects.extend(
            [
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 50 75] /Resources << >> /Contents {i + 1} 0 R >>",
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
