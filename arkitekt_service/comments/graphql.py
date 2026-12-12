"""A service's comments over its GraphQL: types, and resolvers it mounts with its own rules.

::

    from arkitekt_service.comments import graphql as comment_types

    api = comment_types.resolvers(fetch=lambda model, id, info: get_for_org(model, info, pk=id))

    @kante.type
    class Query:
        comments_for: list[comment_types.Comment] = kante.django_field(resolver=api.comments_for, extensions=[...])

An object is named by its structure's identifier and its id; ``fetch`` loads it, held to the
request's organization (and a guest to their collaborations). Every resolver loads the object
first: who cannot see it sees none of its comments and posts none.
"""

import datetime
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any

import strawberry
import strawberry_django
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Model, QuerySet
from django.utils import timezone
from koherent import trash as koherent_trash
from strawberry.scalars import JSON
from strawberry_django.pagination import OffsetPaginationInput

from arkitekt_service.comments import document, models

Fetch = Callable[[Any, Any, Any], Any]
#: Whether the caller may edit or delete others' comments: a service's moderators.
Moderates = Callable[[strawberry.Info], bool]


def _page(
    queryset: QuerySet[Any], pagination: OffsetPaginationInput | None
) -> list[Any]:
    if pagination is None:
        return list(queryset)
    offset = pagination.offset or 0
    if pagination.limit is None or pagination.limit < 0:
        return list(queryset[offset:])
    return list(queryset[offset : offset + pagination.limit])


def _atomic() -> AbstractContextManager[None]:
    return transaction.atomic()  # pyright: ignore[reportReturnType] -- Django ships no stubs here


def _set(found: models.Comment, **values: object) -> None:
    """Change ``found``'s columns, a history row recording it."""
    for name, value in values.items():
        setattr(found, name, value)
    found.save(update_fields=list(values))


def _sub(user: object) -> str | None:
    return getattr(user, "sub", None) if user is not None else None


@strawberry_django.type(
    models.Comment,
    description="A remark on an object; a thread is the comments on one object, replies under what they answer.",
)
class Comment:
    id: strawberry.ID
    identifier: str = strawberry_django.field(
        description="The structure of the object it is on: @mikro/entity"
    )
    object: strawberry.ID = strawberry_django.field(
        description="The id of the object it is on"
    )
    descendants: JSON = strawberry_django.field(
        description="The body: paragraphs and quotes of text, links and mentions"
    )
    text: str = strawberry_django.field(description="The body as plain text")
    created_at: datetime.datetime
    edited_at: datetime.datetime | None
    resolved_at: datetime.datetime | None = strawberry_django.field(
        description="When it was resolved; null while it is open"
    )

    @strawberry_django.field(description="The subject of who wrote it")
    def author(self) -> str | None:
        return _sub(self.created_by)  # type: ignore[attr-defined]

    @strawberry_django.field(description="The subject of who resolved it")
    def resolved_by(self) -> str | None:
        return _sub(self.resolved_by)  # type: ignore[attr-defined]

    @strawberry_django.field(description="The comment it answers")
    def parent(self) -> strawberry.ID | None:
        pk = self.parent_id  # type: ignore[attr-defined]
        return strawberry.ID(str(pk)) if pk is not None else None

    @strawberry_django.field(description="The subjects of whom it mentions")
    def mentions(self) -> list[str]:
        return list(self.mentions.values_list("sub", flat=True))  # type: ignore[attr-defined]

    @strawberry_django.field(description="The comments answering it, oldest first")
    def replies(self) -> list["Comment"]:
        return list(models.Comment.objects.filter(parent=self))  # type: ignore[arg-type,misc]


@strawberry.input(description="A comment on an object, or a reply to one on it")
class CreateCommentInput:
    identifier: str = strawberry.field(
        description="The structure of the object: @mikro/entity"
    )
    object: strawberry.ID = strawberry.field(description="The object's id")
    descendants: JSON = strawberry.field(
        description="The body: paragraphs and quotes of text, links and mentions"
    )
    parent: strawberry.ID | None = strawberry.field(
        default=None, description="The comment it answers, on the same object"
    )


@strawberry.input(description="A new body for one's own comment")
class UpdateCommentInput:
    id: strawberry.ID
    descendants: JSON


@strawberry.input(description="Resolve a comment, or reopen it")
class ResolveCommentInput:
    id: strawberry.ID
    resolved: bool = True


@dataclass(frozen=True)
class Resolvers:
    """The resolvers of a service's comments, each to be mounted with the service's own extensions."""

    comments_for: Callable[..., list[Comment]]
    mentioning_me: Callable[..., list[Comment]]
    create_comment: Callable[..., Comment]
    update_comment: Callable[..., Comment]
    resolve_comment: Callable[..., Comment]
    delete_comment: Callable[..., strawberry.ID]


def resolvers(fetch: Fetch, moderates: Moderates | None = None) -> Resolvers:
    """Resolvers for a service's comments; ``fetch(model, id, info)`` loads an object held to the request."""

    def _organization(info: strawberry.Info) -> object:
        return info.context.request.organization

    def _target(info: strawberry.Info, identifier: str, object_id: object) -> Model:
        from arkitekt_service.service.service import Service

        structure = Service.hosting(identifier)
        if structure is None:
            raise ValueError(f"No structure {identifier!r} is hosted here")
        return fetch(structure.model, object_id, info)

    def _comment(info: strawberry.Info, id: object) -> models.Comment:
        try:
            found = models.Comment.objects.get(pk=id, organization=_organization(info))
        except (ObjectDoesNotExist, ValueError):
            raise ValueError(f"No comment {id} here") from None
        _target(info, found.identifier, found.object)
        return found

    def _own(info: strawberry.Info, found: models.Comment) -> None:
        if found.created_by_id == info.context.request.user.pk:  # type: ignore[attr-defined]
            return
        if moderates is not None and moderates(info):
            return
        raise PermissionError("Only its author changes or deletes a comment")

    def _read(info: strawberry.Info, descendants: object) -> document.Body:
        from arkitekt_service.service.service import Service

        body = document.read(descendants)
        for identifier, object_id in body.objects:
            if (
                Service.hosting(identifier) is not None
            ):  # another service's: its own to check
                _target(info, identifier, object_id)
        return body

    def _mention(found: models.Comment, body: document.Body) -> None:
        found.mentions.all().delete()  # type: ignore[attr-defined]
        models.CommentMention.objects.bulk_create(  # pyright: ignore[reportAttributeAccessIssue]
            models.CommentMention(comment=found, sub=sub) for sub in body.mentions
        )

    def comments_for(
        info: strawberry.Info,
        identifier: str,
        object: strawberry.ID,
        resolved: bool | None = None,
        pagination: OffsetPaginationInput | None = None,
    ) -> list[Comment]:
        """The threads on an object, oldest first: comments that answer none, each with its replies."""
        _target(info, identifier, object)
        found = models.Comment.objects.filter(
            organization=_organization(info),
            identifier=identifier,
            object=str(object),
            parent__isnull=True,
        )
        if resolved is not None:
            found = found.filter(resolved_at__isnull=not resolved)
        return _page(found.order_by("created_at", "pk"), pagination)  # type: ignore[return-value]

    def mentioning_me(
        info: strawberry.Info,
        resolved: bool | None = None,
        pagination: OffsetPaginationInput | None = None,
    ) -> list[Comment]:
        """The comments naming the caller, newest first. Members only."""
        from arkitekt_service.collaborations.guests import guest_of

        sub = _sub(info.context.request.user)
        if sub is None or guest_of(info) is not None:
            return []
        found = models.Comment.objects.filter(
            organization=_organization(info), mentions__sub=sub
        )
        if resolved is not None:
            found = found.filter(resolved_at__isnull=not resolved)
        return _page(found.order_by("-created_at", "-pk"), pagination)  # type: ignore[return-value]

    def create_comment(info: strawberry.Info, input: CreateCommentInput) -> Comment:
        """Comment on an object, or answer a comment on it."""
        _target(info, input.identifier, input.object)
        parent = None
        if input.parent is not None:
            parent = _comment(info, input.parent)
            if (parent.identifier, parent.object) != (
                input.identifier,
                str(input.object),
            ):
                raise ValueError("A reply answers a comment on the same object")
        body = _read(info, input.descendants)
        with _atomic():
            made = models.Comment.objects.create(
                organization=_organization(info),
                identifier=input.identifier,
                object=str(input.object),
                parent=parent,
                descendants=input.descendants,
                text=body.text,
                created_by=info.context.request.user,
            )
            _mention(made, body)
        return made  # type: ignore[return-value]

    def update_comment(info: strawberry.Info, input: UpdateCommentInput) -> Comment:
        """Change one's own comment's body."""
        found = _comment(info, input.id)
        _own(info, found)
        body = _read(info, input.descendants)
        with _atomic():
            _set(
                found,
                descendants=input.descendants,
                text=body.text,
                edited_at=timezone.now(),
            )
            _mention(found, body)
        return found  # type: ignore[return-value]

    def resolve_comment(info: strawberry.Info, input: ResolveCommentInput) -> Comment:
        """Resolve a comment (whoever sees it), or reopen it."""
        found = _comment(info, input.id)
        _set(
            found,
            resolved_at=timezone.now() if input.resolved else None,
            resolved_by=info.context.request.user if input.resolved else None,
        )
        return found  # type: ignore[return-value]

    def delete_comment(info: strawberry.Info, id: strawberry.ID) -> strawberry.ID:
        """Trash one's own comment with its replies: restorable until purged."""
        found = _comment(info, id)
        _own(info, found)
        koherent_trash.trash(found)
        return id

    return Resolvers(
        comments_for=comments_for,
        mentioning_me=mentioning_me,
        create_comment=create_comment,
        update_comment=update_comment,
        resolve_comment=resolve_comment,
        delete_comment=delete_comment,
    )
