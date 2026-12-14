"""Normalize the older '::: definition {#def:...}' convention in Pandoc blocks.

A parsed code block never enters this path. Restrict legacy syntax to
non-nested statements and use standard Pandoc Divs to express nesting.
"""

import re


def opening(block, kinds):
    if block.get("t") != "Para":
        return None
    content = block["c"]
    if len(content) < 5 or content[0] != {"t": "Str", "c": ":::"}:
        return None
    if [v["t"] for v in content[:5]] != ["Str", "Space", "Str", "Space", "Str"]:
        return None
    kind = content[2]["c"]
    if kind not in kinds or kind == "equation":
        return None
    match = re.fullmatch(r"\{#([^}]+)\}", content[4]["c"])
    if not match or (len(content) > 5 and content[5]["t"] != "SoftBreak"):
        raise ValueError(f"invalid {kind} fence")
    return match[1], kind


def closing(block):
    # Markdown can attach a closing marker to the final list item.
    if block["t"] in {"OrderedList", "BulletList"}:
        items = block["c"][1] if block["t"] == "OrderedList" else block["c"]
        return bool(items and items[-1] and closing(items[-1][-1]))
    if block["t"] not in {"Para", "Plain"}:
        return False
    content = block["c"]
    if not content or content[-1] != {"t": "Str", "c": ":::"}:
        return False
    if len(content) > 1 and content[-2]["t"] != "SoftBreak":
        return False
    del content[-2:]
    return True


def legacy_div(blocks, start, label, kind, kinds):
    opener = blocks[start]
    del opener["c"][:6]
    body = []
    for i in range(start, len(blocks)):
        block = blocks[i]
        if i > start and (opening(block, kinds) or block["t"] == "Header"):
            break
        closed = closing(block)
        if block["t"] != "Para" or block["c"]:
            body.append(block)
        if closed:
            return {"t": "Div", "c": [[label, [kind], []], body]}, i + 1
    raise ValueError(f"unclosed legacy fence {label!r}")
