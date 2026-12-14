"""Inspect delivered PDFs offline with Poppler. Report evidence for manual review."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path


def probe(data, warnings, tool, *options):
    # All three reads see the exact bytes we hashed, even if the edition is replaced.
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


def inspect_pdf(path: Path) -> dict:
    """Read a local file once. Do not infer figure descriptions or reading order."""
    data = path.read_bytes()
    warnings: list[dict] = []
    info = probe(data, warnings, "pdfinfo", "-enc", "UTF-8").decode("utf-8")
    fields = {}
    for line in info.splitlines():
        name, _, value = line.partition(":")
        if name in {"Pages", "Tagged"}:
            if name in fields:
                raise ValueError(f"ambiguous pdfinfo field {name}")
            fields[name] = value.strip()
    pages = int(fields.get("Pages", "0"))
    if pages < 1 or fields.get("Tagged") not in {"yes", "no"}:
        raise ValueError("invalid page count or tagging flag from pdfinfo")
    structure = probe(data, warnings, "pdfinfo", "-struct")
    limit = min(5, pages)
    images = probe(data, warnings, "pdfimages", "-list", "-f", "1", "-l", str(limit))
    return {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "pages": pages,
        "tagged": fields["Tagged"] == "yes",
        "structure_listed": bool(structure.strip()),
        "opening_images": opening_images(images.decode("ascii"), limit),
        "warnings": warnings,
    }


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
    args = parser.parse_args(argv)
    editions, errors = [], []
    for path in args.editions:
        try:
            record = inspect_pdf(path)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            errors.append({"path": str(path), "error": str(exc)})
            continue
        unmet = []
        if args.require_structure and not (record["tagged"] and record["structure_listed"]):
            unmet.append("structure")
        if args.fail_on_warnings and record["warnings"]:
            unmet.append("warnings")
        editions.append({**record, "unmet": unmet})
    print(json.dumps({"schema_version": 1, "editions": editions, "errors": errors}, indent=2))
    if errors:
        return 2
    return int(any(item["unmet"] for item in editions))


if __name__ == "__main__":
    raise SystemExit(main())
