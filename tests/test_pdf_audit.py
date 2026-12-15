"""Exercise the edition inspector with real PDF objects and Poppler."""

import hashlib
import json
import shutil

import pytest

from aii_publish.pdf_audit import main, opening_images, page_geometry

tools = pytest.mark.skipif(
    not all(shutil.which(name) for name in ("pdfinfo", "pdfimages")), reason="requires Poppler"
)


def edition(tagged):
    """Build one page with a two-pixel image and optional logical structure."""
    extra = b"/MarkInfo << /Marked true >> /StructTreeRoot 6 0 R" if tagged else b""
    paint = b"q 40 0 0 20 0 0 cm /I Do Q"
    if tagged:
        paint = b"/Figure << /MCID 0 >> BDC " + paint + b" EMC"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R " + extra + b" >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 50 50] /Contents 4 0 R "
            b"/StructParents 0 /Resources << /XObject << /I 5 0 R >> >> >>"
        ),
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(paint), paint),
        (
            b"<< /Type /XObject /Subtype /Image /Width 2 /Height 1 /BitsPerComponent 8 "
            b"/ColorSpace /DeviceRGB /Length 6 >>\nstream\n\xff\xff\xff\0\0\0\nendstream"
        ),
    ]
    if tagged:
        objects.extend(
            [
                b"<< /Type /StructTreeRoot /K 7 0 R /ParentTree << /Nums [0 [8 0 R]] >> >>",
                b"<< /Type /StructElem /S /Document /P 6 0 R /K 8 0 R >>",
                b"<< /Type /StructElem /S /Figure /P 7 0 R /Pg 3 0 R /K 0 /Alt (White and black) >>",
            ]
        )
    pdf = b"%PDF-1.7\n"
    entries = b"0000000000 65535 f \n"
    for i, obj in enumerate(objects, 1):
        entries += b"%010d 00000 n \n" % len(pdf)
        pdf += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    n = len(objects) + 1
    return pdf + (
        b"xref\n0 %d\n%strailer\n<< /Root 1 0 R /Size %d >>\nstartxref\n%d\n%%%%EOF\n"
        % (n, entries, n, len(pdf))
    )


@tools
def test_report_and_optional_structure_gate(tmp_path, capsys):
    tagged = tmp_path / "study.pdf"
    bare = tmp_path / "art.pdf"
    tagged.write_bytes(edition(True))
    bare.write_bytes(edition(False))
    paths = [str(tagged), str(bare)]
    assert main(paths) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["schema_version"] == 1 and not report["errors"]
    top, bottom = report["editions"]
    assert top["tagged"] and top["structure_listed"]
    assert not bottom["tagged"] and not bottom["structure_listed"]
    for doc, file, source in ((top, tagged, edition(True)), (bottom, bare, edition(False))):
        assert file.read_bytes() == source
        assert doc["sha256"] == hashlib.sha256(source).hexdigest()
        assert doc["pages"] == 1 and doc["path"] == str(file)
        assert doc["opening_images"] == [{"page": 1, "count": 1, "largest_px": [2, 1]}]
    assert main(["--require-structure", *paths]) == 1
    top, bottom = json.loads(capsys.readouterr().out)["editions"]
    assert not top["unmet"] and bottom["unmet"] == ["structure"]
    assert main(["--require-structure", str(tagged)]) == 0


@tools
def test_inspection_errors_are_distinct_from_missing_evidence(tmp_path, capsys):
    good = tmp_path / "good.pdf"
    bad = tmp_path / "broken.pdf"
    good.write_bytes(edition(False))
    bad.write_bytes(b"not a PDF")
    files = [str(bad), str(good), str(tmp_path / "missing.pdf")]
    assert main(["--require-structure", *files]) == 2
    report = json.loads(capsys.readouterr().out)
    assert [row["path"] for row in report["errors"]] == files[::2]
    assert "pdfinfo" in report["errors"][0]["error"]
    assert report["editions"][0]["unmet"] == ["structure"]


def test_raster_counts_ignore_masks_and_distinguish_empty_pages():
    lines = """page num type width height color
---------------------------
1 0 image 120 40 rgb
1 1 smask 120 40 gray
1 2 image 90 80 rgb
2 3 mask 900 300 gray
"""
    assert opening_images(lines, 2) == [
        {"page": 1, "count": 2, "largest_px": [90, 80]},
        {"page": 2, "count": 0, "largest_px": None},
    ]
    with pytest.raises(ValueError):
        opening_images("unexpected format", 1)
    with pytest.raises(ValueError):
        opening_images(lines.replace("image", "unknown"), 2)
    with pytest.raises(ValueError):
        opening_images(lines.replace("---------------------------", "1 2 image 4 5"), 2)
    with pytest.raises(ValueError):
        opening_images(lines + "9 4 image 90 90 gray\n", 2)


@tools
def test_structure_warning_is_preserved_and_can_block(tmp_path, capsys):
    src = tmp_path / "invalid-tag.pdf"
    # Change the root role without invalidating the byte offsets.
    src.write_bytes(edition(True).replace(b"/S /Document", b"/S /Absentee"))
    assert main(["--require-structure", "--fail-on-warnings", str(src)]) == 1
    row = json.loads(capsys.readouterr().out)["editions"][0]
    assert row["tagged"] and not row["structure_listed"]
    assert row["warnings"][0]["command"] == "pdfinfo -struct"
    assert row["unmet"] == ["structure", "warnings"]


def test_missing_tools_report_an_inspection_failure(tmp_path, capsys, monkeypatch):
    src = tmp_path / "file.pdf"
    src.write_bytes(edition(True))
    monkeypatch.setenv("PATH", str(tmp_path))
    assert main([str(src)]) == 2
    report = json.loads(capsys.readouterr().out)
    assert not report["editions"] and "pdfinfo" in report["errors"][0]["error"]


def test_numbered_geometry_rejects_missing_duplicate_or_invalid_observations():
    listing = """Page    1 rot: 0
Page    1 MediaBox: -1.25 0.00 50.00 74.00
Page    1 CropBox:  0.00 0.00 50.00 74.00
Page    1 ArtBox:   0.00 0.00 50.00 74.00
Page    1 TrimBox:  0.00 0.00 50.00 74.00
Page    1 BleedBox: 0.00 0.00 50.00 74.00
"""
    assert page_geometry(listing, 1)[0]["MediaBox"] == [-1.25, 0, 50, 74]
    for invalid in (
        listing.replace("rot: 0", "rot: 45"),
        listing.replace("-1.25", "nan"),
        listing.replace("-1.25", ""),
        listing.replace("1 MediaBox", "2 MediaBox"),
        listing.replace("BleedBox", "unknown"),
        listing + "Page 1 rot: 0",
    ):
        with pytest.raises(ValueError):
            page_geometry(invalid, 1)
