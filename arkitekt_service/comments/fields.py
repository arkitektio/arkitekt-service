"""What a model declares to take comments."""

from typing import Any

from django.contrib.contenttypes.fields import GenericRelation


class Comments(GenericRelation):
    """``comments = Comments()``: the model takes comments. Deleting or trashing a row takes its comments along."""

    def __init__(self, **kwargs: Any) -> None:  # noqa: ANN401 -- GenericRelation's own
        kwargs.setdefault("related_query_name", "+")
        super().__init__(
            "arkitekt_comments.Comment",
            content_type_field="content_type",
            object_id_field="object_id",
            **kwargs,
        )


def takes_comments(model: type) -> bool:
    """Whether ``model`` declares :class:`Comments`."""
    return any(isinstance(f, Comments) for f in model._meta.private_fields)  # type: ignore[attr-defined]
