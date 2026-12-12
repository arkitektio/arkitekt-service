"""A comment's body: the rich-text nodes protocols are written in, a small subset of them.

Blocks are paragraphs and quotes. Inside them: text (bold, italic, underline, strikethrough,
code), links, and mentions of a person (``{"type": "mention", "user": <sub>}``) or of an object
(``{"type": "object", "identifier": "@mikro/entity", "object": "7"}``). Anything else is refused.
"""

import json
from dataclasses import dataclass, field

BLOCKS = {"p", "blockquote"}
LINK = "a"
MENTION = "mention"
OBJECT = "object"
MARKS = {"bold", "italic", "underline", "strikethrough", "code"}
SCHEMES = ("https://", "http://", "mailto:")
#: The largest body, as JSON.
MAX_BYTES = 64 * 1024
MAX_DEPTH = 8


@dataclass
class Body:
    """What a valid body says: its text, whom it mentions, the objects it names."""

    text: str
    mentions: list[str] = field(default_factory=list)
    objects: list[tuple[str, str]] = field(default_factory=list)


def _leaf(node: dict) -> str:
    stray = set(node) - {"text"} - MARKS
    if stray:
        raise ValueError(f"Text cannot carry {', '.join(sorted(stray))}")
    if not isinstance(node["text"], str):
        raise ValueError("Text must be a string")
    return node["text"]


def _inline(node: dict, body: Body, depth: int) -> str:
    if "text" in node:
        return _leaf(node)
    kind = node.get("type")
    if kind == LINK:
        url = node.get("url")
        if not isinstance(url, str) or not url.startswith(SCHEMES):
            raise ValueError("A link needs an http(s) or mailto url")
        return _children(node, body, depth, inline_only=True)
    if kind == MENTION:
        user = node.get("user")
        if not isinstance(user, str) or not user:
            raise ValueError("A mention names a user by their subject")
        body.mentions.append(user)
        return f"@{node.get('label') or user}"
    if kind == OBJECT:
        identifier, obj = node.get("identifier"), node.get("object")
        if not (isinstance(identifier, str) and identifier.startswith("@")):
            raise ValueError("An object is named by its structure: @mikro/entity")
        if not isinstance(obj, str | int) or str(obj) == "":
            raise ValueError("An object is named by its id")
        body.objects.append((identifier, str(obj)))
        return str(node.get("label") or f"{identifier}:{obj}")
    raise ValueError(f"A comment cannot hold {kind!r}")


def _children(node: dict, body: Body, depth: int, *, inline_only: bool) -> str:
    if depth > MAX_DEPTH:
        raise ValueError("A comment nests too deep")
    children = node.get("children")
    if not isinstance(children, list) or not children:
        raise ValueError(f"{node.get('type')!r} needs children")
    parts = []
    for child in children:
        if not isinstance(child, dict):
            raise ValueError("Every node is an object")
        if not inline_only and child.get("type") in BLOCKS:
            parts.append("\n" + _block(child, body, depth + 1))
        else:
            parts.append(_inline(child, body, depth + 1))
    return "".join(parts)


def _block(node: dict, body: Body, depth: int) -> str:
    if node.get("type") not in BLOCKS:
        raise ValueError(
            f"A comment is paragraphs and quotes, not {node.get('type')!r}"
        )
    return _children(node, body, depth, inline_only=node["type"] == "p")


def read(descendants: object) -> Body:
    """Check ``descendants`` is a body a comment may hold, and what it says."""
    if not isinstance(descendants, list) or not descendants:
        raise ValueError("A comment needs at least one paragraph")
    if len(json.dumps(descendants)) > MAX_BYTES:
        raise ValueError(f"A comment is at most {MAX_BYTES // 1024} KiB")
    body = Body(text="")
    lines = []
    for block in descendants:
        if not isinstance(block, dict):
            raise ValueError("Every node is an object")
        lines.append(_block(block, body, 1))
    body.text = "\n".join(lines).strip()
    if not body.text and not body.mentions and not body.objects:
        raise ValueError("A comment cannot be empty")
    body.mentions = list(dict.fromkeys(body.mentions))
    return body
