"""Two passes over Pandoc JSON, with local counters and explicit link targets."""

import re
from collections import Counter
from copy import deepcopy
from urllib.parse import unquote

from .fences import legacy_div, opening

# These are reserved citation namespaces, not substring matches on bibliography keys.
KINDS = {
    "equation": "eq",
    "assumption": "asm",
    "definition": "def",
    "theorem": "thm",
    "proposition": "prop",
    "lemma": "lem",
    "corollary": "cor",
    "axiom": "ax",
    "claim": "claim",
    "example": "example",
    "remark": "remark",
    "algorithm": "alg",
    "conjecture": "conj",
}
PREFIXES = {prefix: kind for kind, prefix in KINDS.items()}
LABEL = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]*")
NATIVE = re.compile(r"\s*\\begin\{equation\}(.*?)\\end\{equation\}\s*", re.DOTALL)
LABEL_TEX = re.compile(r"\\label\{([^}]+)\}")
LABEL_MD = re.compile(r"\{#([^}]+)\}([.,!?;:]?)")
EQREF = re.compile(r"\\eqref\s*\{([^}]+)\}")
REF = re.compile(r"\\ref\s*\{([^}]+)\}")
NATIVE_ENV = re.compile(r"\\begin\s*\{([a-zA-Z]+)\*?\}")
NATIVE_KINDS = set(KINDS) | {
    "proof",
    "align",
    "alignat",
    "flalign",
    "gather",
    "multline",
    "eqnarray",
}
SPACE = {"t": "Space"}
TEX = {"latex", "tex"}


def node(tag, value):
    return {"t": tag, "c": value}


def string(value):
    return node("Str", value)


def plain_text(items):
    """A compact text projection for the navigation index."""
    if isinstance(items, list):
        return "".join(map(plain_text, items))
    if not isinstance(items, dict):
        return ""
    tag = items.get("t")
    if tag in {"Space", "SoftBreak", "LineBreak"}:
        return " "
    if tag == "Str":
        return items["c"]
    if tag in {"Math", "Code"}:
        return items["c"][1]
    if tag in {"Link", "Span", "Image", "Cite", "Quoted"}:
        return plain_text(items["c"][1])
    return plain_text(items.get("c"))


def tex_text(item):
    if item.get("t") in {"RawBlock", "RawInline"} and item["c"][0] in TEX:
        return item["c"][1]
    return ""


class PreflightError(ValueError):
    """A portable publication finding with a stable category."""

    def __init__(self, status, message, kind=None):
        super().__init__(message)
        self.status = status
        self.kind = kind


class Numbering:
    def __init__(self, target, *, preflight=False):
        if target not in {"html", "latex"}:
            raise ValueError("target must be html or latex")
        self.target = target
        self.preflight = preflight
        self.prefixes = set(PREFIXES)
        self.counts: Counter[str] = Counter()
        self.identifiers = set()
        self.labels = {}
        self.index: dict[str, list[dict]] = {"formalisms": [], "sections": []}

    def reserve(self, label):
        if label:
            if label in self.identifiers:
                raise ValueError(f"duplicate document identifier {label!r}")
            self.identifiers.add(label)

    def register(self, kind, label):
        if label:
            if not LABEL.fullmatch(label):
                raise ValueError(f"invalid formalism identifier {label!r}")
            prefix = label.partition(":")[0]
            if ":" in label and PREFIXES.get(prefix, kind) != kind:
                raise ValueError(f"wrong prefix on {kind} {label!r}")
            # A template filter can claim a custom prefix once a statement declares it.
            if self.preflight and ":" in label and kind != "equation" and prefix.isalpha():
                self.prefixes.add(prefix)
            self.reserve(label)
        self.counts[kind] += 1
        record = {"kind": kind, "number": self.counts[kind], "label": label or None}
        self.index["formalisms"].append(record)
        if label:
            self.labels[label] = record
        return record["number"]

    def block(self, item):
        tag = item["t"]
        if tag == "Header":
            level, (label, _, attrs), title = item["c"]
            kind = PREFIXES.get(label.partition(":")[0])
            if kind and kind != "equation" and title and title[0] == string(kind.title() + ":"):
                n = self.register(kind, label)
                title[0] = string(f"{kind.title()} {n}.")
            else:
                self.reserve(label)
            subtitle = dict(attrs).get("subtitle", "").strip()
            self.index["sections"].append(
                {
                    "label": label,
                    "level": level,
                    "title": plain_text(title),
                    "subtitle": subtitle,
                }
            )
            if subtitle:
                title.extend([SPACE, string("—"), SPACE, string(subtitle)])
        elif tag == "Div":
            (label, classes, attrs), blocks = item["c"]
            kinds = [kind for kind in classes if kind in KINDS and kind != "equation"]
            if len(kinds) > 1:
                raise ValueError(f"ambiguous formalism classes on {label!r}")
            if not kinds:
                self.reserve(label)
                return
            for conflict in ("theorem-box", "unnumbered"):
                if conflict in classes:
                    raise ValueError(f"{conflict} conflicts with automatic numbering on {label!r}")
            kind = kinds[0]
            if blocks and blocks[0]["t"] in {"Para", "Plain"}:
                first = blocks[0]["c"]
                if (
                    first
                    and first[0]["t"] == "Strong"
                    and re.match(rf"^{kind.title()}\s+\d+\b", plain_text(first[0]))
                ):
                    raise ValueError(f"already numbered {kind} on {label!r}")
            n = self.register(kind, label)
            title = dict(attrs).get("title", "").strip()
            name = f"{kind.title()} {n}" + (f" ({title})" if title else "")
            marker = node("Strong", [string(name + ".")])
            if blocks and blocks[0]["t"] in {"Para", "Plain"}:
                blocks[0]["c"][:0] = [marker, SPACE]
            else:
                blocks.insert(0, node("Para", [marker]))
        elif tag in {"Span", "CodeBlock", "Link", "Image", "Code", "Table", "Figure"}:
            if tag == "Span" and "aii-equation" in item["c"][0][1]:
                raise ValueError("already numbered aii-equation span, supply the source tree")
            self.reserve(item["c"][0][0])

    def equation(self, source, label, block=False):
        tex_labels = LABEL_TEX.findall(source)
        if len(tex_labels) + bool(label) > 1:
            raise ValueError(f"multiple labels on one display {label!r} {tex_labels!r}")
        label = label or (tex_labels[0] if tex_labels else "")
        body = LABEL_TEX.sub("", source).strip()
        if not body or re.search(r"\\(?:tag|label|nonumber|notag)\b", body):
            raise ValueError(f"empty or manually numbered display {label!r}")
        n = self.register("equation", label)
        if self.target == "latex":
            # Pandoc can emit either \hyperref (LaTeX label) or \hyperlink (named
            # PDF destination). A raw equation bypasses the writer's own anchors.
            anchor = ""
            if label:
                anchor = (
                    rf"\label{{{label}}}"
                    rf"\ifdefined\hypertarget\hypertarget{{{label}}}{{}}\fi"
                )
            raw = "\\begin{equation}\n" + body + f"\n\\tag{{{n}}}{anchor}\n\\end{{equation}}"
            return node("RawBlock" if block else "RawInline", ["latex", raw])
        expr = node("Math", [{"t": "DisplayMath"}, body])
        number = node("Span", [["", ["equation-number"], []], [string(f"({n})")]])
        display = node("Span", [[label, ["aii-equation"], []], [expr, number]])
        return node("Para", [display]) if block else display

    def collect(self, value):
        """Preorder assigns statement numbers before numbers inside a statement."""
        if isinstance(value, dict):
            if "t" in value:
                self.block(value)
            return {key: self.collect(child) for key, child in value.items()}
        if not isinstance(value, list):
            return value
        result = []
        i = 0
        while i < len(value):
            item = value[i]
            i += 1
            if isinstance(item, dict):
                if fence := opening(item, KINDS):
                    item, i = legacy_div(value, i - 1, fence[0], fence[1], KINDS)
                if item.get("t") == "Math" and item["c"][0]["t"] == "DisplayMath":
                    j = i
                    while j < len(value) and value[j]["t"] in {"Space", "SoftBreak"}:
                        j += 1
                    match = None
                    if j < len(value) and value[j]["t"] == "Str":
                        match = LABEL_MD.fullmatch(value[j]["c"])
                        if value[j]["c"].startswith("{#") and not match:
                            raise ValueError(f"malformed display identifier {value[j]['c']!r}")
                    result.append(self.equation(item["c"][1], match[1] if match else ""))
                    if match:
                        i = j + 1
                        if match[2]:
                            result.append(string(match[2]))
                    continue
                tex = tex_text(item)
                if native := NATIVE.fullmatch(tex):
                    result.append(self.equation(native[1], "", item["t"] == "RawBlock"))
                    continue
                if r"\begin{equation}" in tex:
                    raise ValueError("isolate each native equation as its own block")
                if self.preflight and tex:
                    for env in NATIVE_ENV.findall(tex):
                        if env in NATIVE_KINDS:
                            raise PreflightError(
                                "native-adapter",
                                f"native {env} needs a TeX adapter before numbering",
                                env,
                            )
            result.append(self.collect(item))
        return result

    def reference(self, label, style="citation"):
        record = self.labels.get(label)
        if not record:
            raise PreflightError(
                "unresolved-reference", f"unresolved formalism reference {label!r}"
            )
        kind, n = record["kind"], record["number"]
        if style == "eqref" and kind != "equation":
            raise ValueError(f"expected an equation for {label!r}")
        number = f"({n})" if kind == "equation" else str(n)
        text = {"eqref": number, "ref": str(n), "citation": f"{kind.title()} {number}"}[style]
        return node("Link", [["", [], []], [string(text)], ["#" + label, ""]])

    def claimed(self, key):
        prefix, colon, _ = key.partition(":")
        return key in self.labels or (colon and prefix in self.prefixes)

    def citations(self, item):
        citations = item["c"][0]
        if not any(self.claimed(c["citationId"]) for c in citations):
            return [item]
        result: list[dict] = []
        for c in citations:
            if result:
                result.extend([string(","), SPACE])
            key = c["citationId"]
            if not self.claimed(key):
                # Keep full structured citation data for downstream citeproc.
                result.append(node("Cite", [[c], [string(f"[@{key}]")]]))
                continue
            if c["citationPrefix"]:
                result.extend(c["citationPrefix"] + [SPACE])
            result.append(self.reference(key))
            result.extend(c["citationSuffix"])
        return result

    def resolve_fragment(self, target):
        href, _ = target
        if not href.startswith("#"):
            return
        # Pandoc escapes percent signs in TeX reference keys. Use the actual
        # label for both writers, leaving author text, titles and other URLs intact.
        label = unquote(href[1:])
        if label in self.labels:
            target[0] = "#" + label
        elif self.preflight and self.claimed(label):
            self.reference(label)

    def resolve(self, value):
        if isinstance(value, dict):
            return {key: self.resolve(child) for key, child in value.items()}
        if not isinstance(value, list):
            return value
        result = []
        for item in value:
            if isinstance(item, dict):
                if item.get("t") == "Link":
                    self.resolve_fragment(item["c"][2])
                if item.get("t") == "Cite":
                    result.extend(self.citations(item))
                    continue
                if match := EQREF.fullmatch(tex_text(item)):
                    link = self.reference(match[1], "eqref")
                    result.append(node("Para", [link]) if item["t"] == "RawBlock" else link)
                    continue
                if match := REF.fullmatch(tex_text(item)):
                    label = match[1]
                    if label in self.labels or (self.preflight and self.claimed(label)):
                        link = self.reference(label, "ref")
                        result.append(node("Para", [link]) if item["t"] == "RawBlock" else link)
                        continue
                    if self.target == "html" and not self.preflight:
                        # The HTML writer drops raw TeX, so rendering an
                        # unresolved \ref would silently delete authored text.
                        # Preflight keeps the raw TeX visible for inspection and
                        # for a downstream native adapter.
                        raise PreflightError(
                            "unresolved-reference",
                            f"\\ref to undeclared label {label!r} cannot be rendered in HTML",
                        )
            result.append(self.resolve(item))
        return result


def number_document(document, target="html", *, preflight=False, require_labels=False):
    """Return a numbered tree and index without mutating the Pandoc input.

    Preflight before final rendering. Requiring labels implies preflight so
    unsupported native statements cannot silently bypass the label check.
    """
    numbering = Numbering(target, preflight=preflight or require_labels)
    output = deepcopy(document)
    output["blocks"] = numbering.resolve(numbering.collect(output["blocks"]))
    if require_labels:
        missing = [
            f"{item['kind']} {item['number']}"
            for item in numbering.index["formalisms"]
            if not item["label"]
        ]
        if missing:
            raise PreflightError("missing-label", "missing labels on " + ", ".join(missing))
    return output, numbering.index
