"""Inspect delivered PDFs offline with Poppler. Report evidence for manual review."""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path


def probe(data, warnings, tool, *options):
    # All reads see the exact bytes we hashed, even if the edition is replaced.
    result = subprocess.run(
        [tool, *options, "-"],
        input=data,
        check=False,
        capture_output=True,
        env={**os.environ, "LC_ALL": "C"},
        timeout=60,
    )
    messages = result.stderr.decode("utf-8", errors="replace").strip()
    if result.returncode:
        raise ValueError(f"{tool} exited {result.returncode}: {messages}")
    if messages:
        warnings.append({"command": " ".join((tool, *options)), "message": messages})
    return result.stdout


def opening_images(listing: str, pages: int) -> list[dict]:
    """Count raster occurrences on the opening pages, excluding image masks."""
    lines = listing.splitlines()
    if (
        len(lines) < 2
        or lines[0].split()[:5] != ["page", "num", "type", "width", "height"]
        or set(lines[1].strip()) != {"-"}
    ):
        raise ValueError("unexpected pdfimages header")
    sizes: list[list[tuple[int, int]]] = [[] for _ in range(pages)]
    for line in lines[2:]:
        fields = line.split()
        if len(fields) < 5:
            raise ValueError("incomplete pdfimages row")
        page, width, height = map(int, (fields[0], fields[3], fields[4]))
        if not 1 <= page <= pages or min(width, height) <= 0:
            raise ValueError("invalid page or dimensions in pdfimages row")
        if fields[2] == "image":
            sizes[page - 1].append((width, height))
        elif fields[2] not in {"mask", "smask", "stencil"}:
            raise ValueError(f"unexpected pdfimages type {fields[2]!r}")
    result = []
    for number, images in enumerate(sizes, 1):
        largest = max(images, key=lambda size: size[0] * size[1], default=None)
        result.append(
            {"page": number, "count": len(images), "largest_px": list(largest) if largest else None}
        )
    return result


def rendered_pages(data, warnings, count: int) -> list[str]:
    """Hash RGB renders, including vector drawing and text, at a fixed long edge."""
    hashes = []
    for page in range(1, count + 1):
        frame = probe(
            data,
            warnings,
            "pdftoppm",
            "-f",
            str(page),
            "-l",
            str(page),
            "-singlefile",
            "-scale-to",
            "1024",
        )
        if not frame.startswith(b"P6\n"):
            raise ValueError("missing RGB page rendering")
        hashes.append(hashlib.sha256(frame).hexdigest())
    return hashes


def compare_opening(reference, candidate):
    expected = reference["render_sha256"]
    observed = candidate.pop("render_sha256")
    return {
        "reference_sha256": reference["sha256"],
        "reference_warnings": reference["warnings"],
        "renderer": "pdftoppm -singlefile -scale-to 1024",
        "reference_renders": expected,
        "candidate_renders": observed,
        "changed_pages": [
            page for page, value in enumerate(observed, 1) if expected[page - 1] != value
        ],
        "missing_pages": list(range(len(observed) + 1, len(expected) + 1)),
    }


BOX_FIELDS = ("MediaBox", "CropBox", "BleedBox", "TrimBox", "ArtBox")
PAGE_FIELD = re.compile(r"Page\s+([0-9]+)\s+(\w+):\s*(.*)")


def page_geometry(listing: str, count: int) -> list[dict]:
    """Read numbered fields from pdfinfo -box -f 1 -l N, independent of line order."""
    pages = [{"page": i + 1} for i in range(count)]
    for line in listing.splitlines():
        match = PAGE_FIELD.fullmatch(line)
        if not match:
            continue
        number, key, raw = match.groups()
        if key not in (*BOX_FIELDS, "rot"):
            continue
        position = int(number)
        if not 1 <= position <= count:
            raise ValueError("unexpected page number in pdfinfo geometry")
        page: dict = pages[position - 1]
        field = "rotation" if key == "rot" else key
        if field in page:
            raise ValueError(f"duplicate {key} on page {position}")
        if key == "rot":
            angle = int(raw)
            if angle not in (0, 90, 180, 270):
                raise ValueError(f"invalid rotation on page {position}")
            page[field] = angle
        else:
            coords = [float(x) for x in raw.split()]
            if len(coords) != 4 or not all(map(math.isfinite, coords)):
                raise ValueError(f"invalid {key} on page {position}")
            page[field] = coords
    if any(len(row) != len(BOX_FIELDS) + 2 for row in pages):
        raise ValueError("incomplete pdfinfo geometry")
    return pages


def compare_geometry(reference: list[dict], candidate: list[dict]) -> dict:
    changes = []
    for expected, observed in zip(reference, candidate, strict=False):
        fields = [k for k in (*BOX_FIELDS, "rotation") if expected[k] != observed[k]]
        if fields:
            changes.append({"page": expected["page"], "fields": fields})
    return {
        "reference": reference,
        "candidate": candidate,
        "changes": changes,
        "missing_pages": list(range(len(candidate) + 1, len(reference) + 1)),
    }


def inspect_pdf(path: Path, *, count: int = 0, author: bool = False, boxes: bool = False) -> dict:
    """Read a local file once. Do not infer figure descriptions or reading order."""
    data = path.read_bytes()
    warnings: list[dict] = []
    info = probe(data, warnings, "pdfinfo", "-enc", "UTF-8").decode("utf-8")
    fields = {}
    for line in info.splitlines():
        name, _, value = line.partition(":")
        if name in {"Pages", "Tagged"} or (author and name == "Author"):
            if name in fields:
                raise ValueError(f"ambiguous pdfinfo field {name}")
            fields[name] = value.strip()
    pages = int(fields.get("Pages", "0"))
    if pages < 1 or fields.get("Tagged") not in {"yes", "no"}:
        raise ValueError("invalid page count or tagging flag from pdfinfo")
    structure = probe(data, warnings, "pdfinfo", "-struct")
    limit = min(5, pages)
    images = probe(data, warnings, "pdfimages", "-list", "-f", "1", "-l", str(limit))
    record: dict = {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "pages": pages,
        "tagged": fields["Tagged"] == "yes",
        "structure_listed": bool(structure.strip()),
        "opening_images": opening_images(images.decode("ascii"), limit),
        "warnings": warnings,
    }
    if author:
        record["author"] = fields.get("Author") or None
    if boxes:
        opening = min(count, pages)
        listing = probe(
            data, warnings, "pdfinfo", "-enc", "UTF-8", "-box", "-f", "1", "-l", str(opening)
        )
        record["boxes"] = page_geometry(listing.decode("utf-8"), opening)
    if count:
        record["render_sha256"] = rendered_pages(data, warnings, min(count, pages))
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("editions", type=Path, nargs="+", help="local PDF paths")
    parser.add_argument(
        "--require-structure",
        action="store_true",
        help="require both a tagging flag and a nonempty structure listing",
    )
    parser.add_argument(
        "--fail-on-warnings", action="store_true", help="flag diagnostics from Poppler"
    )
    parser.add_argument("--expected-author", help="require exact PDF Author metadata")
    parser.add_argument(
        "--compare-opening",
        type=Path,
        metavar="REFERENCE",
        help="compare rendered cover and opening pages with a reviewed PDF",
    )
    parser.add_argument(
        "--opening-pages",
        type=int,
        choices=range(1, 6),
        help="number of physical pages to compare, default 5",
    )
    parser.add_argument(
        "--compare-page-boxes",
        action="store_true",
        help="also compare reported print boxes and rotation for the selected opening pages",
    )
    args = parser.parse_args(argv)
    if args.compare_page_boxes and not args.compare_opening:
        parser.error("--compare-page-boxes requires --compare-opening")
    if args.opening_pages and not args.compare_opening:
        parser.error("--opening-pages requires --compare-opening")
    if args.expected_author is not None and not args.expected_author.strip():
        parser.error("--expected-author must be nonempty")
    count = (args.opening_pages or 5) if args.compare_opening else 0
    reference = None
    if args.compare_opening:
        try:
            reference = inspect_pdf(
                args.compare_opening, count=count, boxes=args.compare_page_boxes
            )
            if reference["pages"] < count:
                raise ValueError("reference has fewer pages than requested")
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            error = {"path": str(args.compare_opening), "error": str(exc)}
            print(json.dumps({"schema_version": 1, "editions": [], "errors": [error]}, indent=2))
            return 2
    editions, errors = [], []
    for path in args.editions:
        try:
            record = inspect_pdf(
                path,
                count=count,
                author=args.expected_author is not None,
                boxes=args.compare_page_boxes,
            )
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            errors.append({"path": str(path), "error": str(exc)})
            continue
        unmet = []
        if args.require_structure and not (record["tagged"] and record["structure_listed"]):
            unmet.append("structure")
        if args.expected_author is not None and record["author"] != args.expected_author.strip():
            unmet.append("author")
        if reference is not None:
            comparison = compare_opening(reference, record)
            record["opening_comparison"] = comparison
            if comparison["changed_pages"] or comparison["missing_pages"]:
                unmet.append("opening")
            if args.compare_page_boxes:
                geometry = compare_geometry(reference["boxes"], record.pop("boxes"))
                record["page_geometry"] = geometry
                if geometry["changes"] or geometry["missing_pages"]:
                    unmet.append("page_boxes")
        if args.fail_on_warnings and (record["warnings"] or (reference and reference["warnings"])):
            unmet.append("warnings")
        editions.append({**record, "unmet": unmet})
    print(json.dumps({"schema_version": 1, "editions": editions, "errors": errors}, indent=2))
    if errors:
        return 2
    return int(any(item["unmet"] for item in editions))


if __name__ == "__main__":
    raise SystemExit(main())
