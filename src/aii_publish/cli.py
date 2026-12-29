"""CLI for numbering one work in the declared source order."""

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from .numbering import PreflightError, number_document

STYLE = """
<style>
@page { margin: 14mm SIDEmm 18mm; }
html, body { color: black; background: white; }
body { max-width: 74ch; margin: 0 auto; padding: 1.3em; font-size: 1.08em; line-height: 1.55; }
a, a:visited { color: #9b1515; text-underline-offset: 0.15em; }
a:focus-visible { outline: 2px solid black; }
h1, h2, h3, h4, h5, h6 { line-height: 1.2; break-after: avoid; }
.aii-equation { display: grid; grid-template-columns: minmax(0, 1fr) auto;
  gap: 1em; align-items: center; margin: 1em 0; break-inside: avoid; }
.aii-equation math, .aii-equation .math { max-width: 100%; overflow-x: auto; }
.equation-number { font-variant-numeric: tabular-nums; }
.theorem, .definition, .proposition, .lemma { padding-left: 1em; border-left: 2px solid black; }
@media print {
  body { max-width: none; padding: 0; font-size: 11pt; }
  .aii-equation math, .aii-equation .math { overflow: visible; }
}
</style>
"""


PANDOC_TIMEOUT_ENV = "AII_PUBLISH_PANDOC_TIMEOUT"
DEFAULT_PANDOC_TIMEOUT = 120.0
# poll() accepts a signed 32-bit millisecond interval. Leave room for rounding.
MAX_PANDOC_TIMEOUT = (2**31 - 1) // 1000
MAX_DIAGNOSTIC_BYTES = 2000


class PandocError(ValueError):
    """A Pandoc invocation failed or exceeded its bounded timeout."""


class PandocTimeout(PandocError):
    """A Pandoc invocation exceeded the configured timeout."""


def resolve_pandoc_timeout(timeout=None):
    if timeout is None:
        raw = os.environ.get(PANDOC_TIMEOUT_ENV)
        if raw is None or not raw.strip():
            return DEFAULT_PANDOC_TIMEOUT
        try:
            timeout = float(raw)
        except ValueError as exc:
            raise ValueError(f"{PANDOC_TIMEOUT_ENV} must be a positive number") from exc
    if not 0 < timeout <= MAX_PANDOC_TIMEOUT:
        raise ValueError(
            f"Pandoc timeout must be positive and finite, at most {MAX_PANDOC_TIMEOUT} seconds"
        )
    return float(timeout)


def _terminate(process):
    if process.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
    except (ProcessLookupError, OSError):
        pass
    try:
        process.wait(timeout=2)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except (ProcessLookupError, OSError):
        pass
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


def _diagnostic(file, limit=MAX_DIAGNOSTIC_BYTES):
    file.seek(0)
    return file.read(limit).decode("utf-8", errors="replace").strip()


def pandoc(options, data=None, timeout=None):
    duration = resolve_pandoc_timeout(timeout)
    with tempfile.TemporaryFile() as error_file:
        try:
            process = subprocess.Popen(
                ["pandoc", *options],
                stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=error_file,
                start_new_session=os.name == "posix",
            )
        except OSError as exc:
            raise PandocError(f"failed to start pandoc: {exc}") from exc
        try:
            stdout, _ = process.communicate(input=data, timeout=duration)
        except subprocess.TimeoutExpired as exc:
            _terminate(process)
            try:
                process.communicate(timeout=2)
            except (subprocess.TimeoutExpired, ValueError, OSError):
                pass
            diagnostic = _diagnostic(error_file)
            message = f"pandoc timed out after {duration:g}s (timeout)"
            if diagnostic:
                message = f"{message}: {diagnostic}"
            raise PandocTimeout(message) from exc
        diagnostic = _diagnostic(error_file)
    if process.returncode:
        message = f"pandoc failed with status {process.returncode}"
        if diagnostic:
            message = f"{message}: {diagnostic}"
        raise PandocError(message)
    return stdout or b""


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def render(doc, args, folder):
    if args.output.suffix == ".json":
        return encode(doc)
    help_text = pandoc(["--help"])
    no_highlight = (
        "--syntax-highlighting=none" if b"--syntax-highlighting=" in help_text else "--no-highlight"
    )
    options = ["-f", "json", "-s", "--fail-if-warnings", no_highlight]
    if args.toc:
        options.append("--toc")
    if args.bibliography:
        options.extend(["--citeproc", "--bibliography", str(args.bibliography)])
    resources = [str(p.resolve().parent) for p in args.sources]
    options.extend(["--resource-path", os.pathsep.join([".", *dict.fromkeys(resources)])])
    if args.output.suffix == ".html":
        css = folder / "layout.html"
        css.write_text(STYLE.replace("SIDE", str(args.side_mm)), encoding="utf-8")
        if "title" not in doc["meta"] and "pagetitle" not in doc["meta"]:
            options.extend(["-M", "pagetitle=" + args.sources[0].stem])
        mathml = "--math-method=mathml" if b"--math-method=" in help_text else "--mathml"
        return pandoc([*options, "-t", "html5", mathml, "-H", str(css)], encode(doc))
    pdf = folder / "edition.pdf"
    preamble = folder / "layout.tex"
    preamble.write_text("\\usepackage{amsmath,amssymb}\n", encoding="utf-8")
    geometry = f"left={args.side_mm}mm,right={args.side_mm}mm,top=14mm,bottom=18mm"
    options.extend(
        [
            "-o",
            str(pdf),
            "--pdf-engine=xelatex",
            "-V",
            "papersize=a4",
            "-V",
            "fontsize=11pt",
            "-V",
            "geometry=" + geometry,
            "-H",
            str(preamble),
        ]
    )
    if args.preamble:
        options.extend(["-H", str(args.preamble)])
    pandoc(options, encode(doc))
    return pdf.read_bytes()


def validate_output(args):
    if args.check:
        writer_options = (args.index, args.preamble, args.bibliography, args.toc, args.target)
        if any(writer_options) or args.side_mm is not None:
            raise ValueError("--check prints the index to stdout and takes no writer options")
        return
    if args.output.suffix == ".json" and args.side_mm is not None:
        raise ValueError("--side-mm is only for HTML and PDF output")
    if args.side_mm is None:
        args.side_mm = 10
    paths = args.sources + [p for p in (args.bibliography, args.preamble) if p]
    outputs = [args.output] + ([args.index] if args.index else [])
    if len({p.resolve() for p in outputs}) != len(outputs) or any(
        p.resolve() in {s.resolve() for s in paths} for p in outputs
    ):
        raise ValueError("inputs, output and index must use distinct paths")
    if args.output.suffix not in {".json", ".html", ".pdf"}:
        raise ValueError("output must have suffix .json, .html or .pdf")
    if not 5 <= args.side_mm <= 40:
        raise ValueError("side margins must be between 5 and 40 mm")
    if args.target and args.output.suffix != ".json":
        raise ValueError("--target is only for JSON output")
    if args.preamble and args.output.suffix != ".pdf":
        raise ValueError("a TeX preamble requires PDF output")
    if args.output.suffix == ".json" and (args.toc or args.bibliography):
        raise ValueError("apply TOC and bibliography options at the final rendering stage")


def read_document(sources):
    if any(p.suffix == ".json" for p in sources):
        if len(sources) != 1:
            raise ValueError("provide one Pandoc JSON input or ordered Markdown files")
        doc = json.loads(sources[0].read_bytes())
    else:
        doc = json.loads(
            pandoc(
                [
                    "-f",
                    "markdown",
                    "-t",
                    "json",
                    "--fail-if-warnings",
                    *[str(f.resolve()) for f in sources],
                ]
            )
        )
    if not isinstance(doc, dict) or not {"pandoc-api-version", "meta", "blocks"} <= doc.keys():
        raise ValueError("expected a Pandoc JSON document")
    if not isinstance(doc["blocks"], list) or not isinstance(doc["meta"], dict):
        raise TypeError("expected a Pandoc block list and metadata map")
    return doc


def diagnose(args):
    """Check the combined input first. Inspect chapters only to attribute a native block."""
    result = {"schema": "aii-publish/preflight-v1", "status": "pass"}
    try:
        number_document(
            read_document(args.sources), preflight=True, require_labels=args.require_labels
        )
    except PreflightError as problem:
        result["status"] = problem.status
        if problem.kind:
            result["kind"] = problem.kind
            for chapter in args.sources:
                try:
                    number_document(read_document([chapter]), preflight=True)
                except PreflightError as local:
                    if local.kind == problem.kind:
                        result["source"] = str(chapter)
                        break
                except (ValueError, OSError, KeyError, TypeError, IndexError):
                    continue
    except PandocTimeout as problem:
        result["status"] = "processing-error"
        result["error"] = "timeout"
        result["detail"] = str(problem)[:200]
    except (ValueError, OSError, KeyError, TypeError, IndexError):
        result["status"] = "processing-error"
    print(json.dumps(result, sort_keys=True))
    return int(result["status"] != "pass")


def publish(args):
    validate_output(args)
    doc = read_document(args.sources)
    target = args.target or ("latex" if args.output and args.output.suffix == ".pdf" else "html")
    # Only an intermediate tree can still be processed by a native adapter.
    staging = args.output is not None and args.output.suffix == ".json"
    tree, index = number_document(
        doc, target, preflight=not staging, require_labels=args.require_labels
    )
    if args.check:
        print(json.dumps(index, ensure_ascii=False, indent=2))
        return
    with tempfile.TemporaryDirectory() as temporary:
        data = render(tree, args, Path(temporary))
    if args.index:
        args.index.write_bytes(encode(index))
    args.output.write_bytes(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "sources", type=Path, nargs="+", help="ordered Markdown or a Pandoc JSON file"
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("-o", "--output", type=Path, help="write .html, .pdf or .json")
    action.add_argument(
        "--check",
        action="store_true",
        help="preflight the work and print its index without writing",
    )
    parser.add_argument(
        "--require-labels",
        action="store_true",
        help="preflight and require a stable ID on every numbered item, including for JSON",
    )
    parser.add_argument("--index", type=Path, help="write a separate JSON navigation index")
    parser.add_argument(
        "--target", choices=["html", "latex"], help="writer for JSON output (default html)"
    )
    parser.add_argument(
        "--side-mm", type=float, help="left and right print margins in mm (default 10)"
    )
    parser.add_argument("--toc", action="store_true", help="include a table of contents")
    parser.add_argument("-B", "--preamble", type=Path, help="extra LaTeX header for PDF")
    parser.add_argument(
        "--bibliography", type=Path, help="resolve bibliography citations with citeproc"
    )
    parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="with --check, emit a versioned status instead of the index",
    )
    args = parser.parse_args(argv)
    try:
        if args.diagnostics:
            if not args.check:
                raise ValueError("--diagnostics requires --check")
            validate_output(args)
            return diagnose(args)
        publish(args)
    except (ValueError, OSError, KeyError, TypeError, IndexError) as error:
        print(f"aii-publish: {error}", file=sys.stderr)
        return 1
    return 0
