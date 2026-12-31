"""Turns the Markdown of the test pages into what the site's wiki editors save.

The site uses Plate now. Its older pages are from BlockNote, and it converts those when they are opened.
"""
import re
from typing import Any, Literal, NamedTuple

Editor = Literal["plate", "blocknote"]


class Block(NamedTuple):
    kind: str  # heading, text, bullet, number, todo, quote, code, table, image, callout, line or contents
    text: str = ""
    level: int = 1  # Of a heading or a list, or the number of a numbered item
    extra: str = ""  # The icon, address, language or whether it's checked


_INLINE = re.compile(r"\*\*(?P<bold>.+?)\*\*|\*(?P<italic>.+?)\*|`(?P<code>.+?)`|\[(?P<label>.+?)]\((?P<url>.+?)\)")
_LINES = (
    ("heading", re.compile(r"(?P<marks>#{1,4}) (?P<text>.+)")),
    ("todo", re.compile(r"(?P<spaces> *)- \[(?P<extra>[ x])] (?P<text>.+)")),
    ("bullet", re.compile(r"(?P<spaces> *)- (?P<text>.+)")),
    ("number", re.compile(r"(?P<number>\d+)\. (?P<text>.+)")),
    ("quote", re.compile(r"> (?P<text>.+)")),
    ("callout", re.compile(r"!!! (?P<extra>\S+) (?P<text>.+)")),
    ("image", re.compile(r"!\[(?P<text>.*)]\((?P<extra>.+)\)")),
    ("line", re.compile(r"---")),
    ("contents", re.compile(r"\[TOC]")),
)


def parse(markdown: str) -> list[Block]:
    """One line is one block, except for code and tables."""
    blocks = []
    lines = iter(markdown.strip().splitlines())
    for line in lines:
        if not line.strip():
            continue
        if line.startswith("```"):
            code = []
            for part in lines:
                if part.startswith("```"):
                    break
                code.append(part)
            blocks.append(Block("code", "\n".join(code), extra=line[3:]))
            continue
        if line.startswith("|"):
            if blocks and blocks[-1].kind == "table":
                blocks[-1] = blocks[-1]._replace(text=f"{blocks[-1].text}\n{line}")
            else:
                blocks.append(Block("table", line))
            continue
        for kind, pattern in _LINES:
            if match := pattern.fullmatch(line):
                found = match.groupdict()
                level = len(found.get("marks") or "") or int(found.get("number") or 0) \
                    or len(found.get("spaces") or "") // 2 + 1
                blocks.append(Block(kind, found.get("text") or "", level, found.get("extra") or ""))
                break
        else:
            blocks.append(Block("text", line))
    return blocks


def _inline(text: str) -> list[tuple[str, str, str]]:
    """The text in pieces of (style, text, address)."""
    pieces = []
    position = 0
    for match in _INLINE.finditer(text):
        if match.start() > position:
            pieces.append(("", text[position:match.start()], ""))
        if match["url"]:
            pieces.append(("link", match["label"], match["url"]))
        else:
            style = next(style for style in ("bold", "italic", "code") if match[style])
            pieces.append((style, match[style], ""))
        position = match.end()
    if position < len(text) or not pieces:
        pieces.append(("", text[position:], ""))
    return pieces


# ---------- Plate ----------

def _plate_text(text: str) -> list[dict[str, Any]]:
    children: list[dict[str, Any]] = []
    for style, piece, url in _inline(text):
        if style == "link":
            children.append({"type": "a", "url": url, "children": [{"text": piece}]})
        else:
            children.append({"text": piece, **({style: True} if style else {})})
    return children


def _plate(block: Block) -> dict[str, Any]:
    empty = [{"text": ""}]
    match block.kind:
        case "heading":
            return {"type": f"h{block.level}", "children": _plate_text(block.text)}
        case "bullet":
            return {"type": "p", "indent": block.level, "listStyleType": "disc", "children": _plate_text(block.text)}
        case "number":
            return {"type": "p", "indent": 1, "listStyleType": "decimal", "listStart": block.level,
                    "children": _plate_text(block.text)}
        case "todo":
            return {"type": "p", "indent": block.level, "listStyleType": "todo", "checked": block.extra == "x",
                    "children": _plate_text(block.text)}
        case "quote":
            return {"type": "blockquote", "children": [{"type": "p", "children": _plate_text(block.text)}]}
        case "callout":
            return {"type": "callout", "icon": block.extra, "children": _plate_text(block.text)}
        case "code":
            return {"type": "code_block", "lang": block.extra or None, "children": [
                {"type": "code_line", "children": [{"text": line}]} for line in block.text.split("\n")
            ]}
        case "image":
            return {"type": "img", "url": block.extra, "caption": [{"text": block.text}], "children": empty}
        case "line":
            return {"type": "hr", "children": empty}
        case "contents":
            return {"type": "toc", "children": empty}
        case "table":
            rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in block.text.split("\n")]
            return {"type": "table", "children": [
                {"type": "tr", "children": [
                    {"type": "td" if index else "th", "children": [{"type": "p", "children": _plate_text(cell)}]}
                    for cell in row
                ]}
                # Without the line under the header
                for index, row in enumerate(row for row in rows if set("".join(row)) - set("-: "))
            ]}
    return {"type": "p", "children": _plate_text(block.text)}


# ---------- BlockNote ----------

_BLOCKNOTE_TYPES = {
    "heading": "heading", "text": "paragraph", "bullet": "bulletListItem", "number": "numberedListItem",
    "todo": "checkListItem", "quote": "blockquote", "code": "codeBlock", "image": "image",
}


def _blocknote(block: Block) -> dict[str, Any]:
    if block.kind not in _BLOCKNOTE_TYPES:
        raise ValueError(f"A BlockNote page can't have a {block.kind}")
    props: dict[str, Any] = {
        "heading": {"level": block.level}, "todo": {"checked": block.extra == "x"}, "code": {"language": block.extra},
        "image": {"url": block.extra, "caption": block.text},
    }.get(block.kind, {})
    content: list[dict[str, Any]] = []
    for style, text, url in [] if block.kind == "image" else _inline(block.text):
        if style == "link":
            content.append({"type": "link", "href": url, "content": [{"type": "text", "text": text, "styles": {}}]})
        else:
            content.append({"type": "text", "text": text, "styles": {style: True} if style else {}})
    return {"type": _BLOCKNOTE_TYPES[block.kind], "props": props, "content": content, "children": []}


def render(blocks: list[Block], editor: Editor) -> list[dict[str, Any]]:
    return [_plate(block) if editor == "plate" else _blocknote(block) for block in blocks]
