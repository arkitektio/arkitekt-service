"""KursivLike: a list of nodes in and out, anything else refused."""

import strawberry
from strawberry.schema.config import StrawberryConfig

from arkitekt_service.rich_text import SCALAR_MAP, KursivLike


@strawberry.type
class Query:
    @strawberry.field
    def echo(self, body: KursivLike) -> KursivLike:
        return body


SCHEMA = strawberry.Schema(Query, config=StrawberryConfig(scalar_map=SCALAR_MAP))
ECHO = "query E($body: KursivLike!) { echo(body: $body) }"


def test_rich_text_is_a_list_of_nodes() -> None:
    nodes = [{"type": "p", "children": [{"text": "hi"}]}]
    assert SCHEMA.execute_sync(ECHO, {"body": nodes}).data == {"echo": nodes}
    refused = SCHEMA.execute_sync(ECHO, {"body": "**hi**"})
    assert refused.errors and "list of nodes" in refused.errors[0].message
