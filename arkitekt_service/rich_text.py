"""``KursivLike``: rich text on a service's GraphQL, a list of Plate nodes (see kursiv).

Its own scalar, not JSON, so a client maps it to ``kursiv.Descendants`` and writes Markdown.
A schema using it (comments do) registers :data:`SCALAR_MAP` in ``StrawberryConfig(scalar_map=)``.
The scalar only takes a list; what a field holds (a comment's subset, a document) its resolver checks.
"""

from typing import NewType

import strawberry
from strawberry.types.scalar import ScalarDefinition

KursivLike = NewType("KursivLike", list)


def _nodes(value: object) -> object:
    if not isinstance(value, list):
        raise ValueError("Rich text is a list of nodes")  # noqa: TRY004 - strawberry reports a ValueError
    return value


SCALAR_MAP: dict[object, ScalarDefinition] = {
    KursivLike: strawberry.scalar(
        name="KursivLike",
        description="Rich text: a list of Plate nodes (paragraphs of text, links, mentions). A client may write it as Markdown (kursiv)",
        serialize=lambda v: v,
        parse_value=_nodes,
    )
}
