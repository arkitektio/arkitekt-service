"""A comment on an object, and whom it mentions."""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.db import models
from koherent.fields import ProvenanceField
from koherent.trash import Trashable


class Comment(Trashable):
    """A remark on one row of a model that declares :class:`~arkitekt_service.comments.fields.Comments`.

    The comments on one row are its thread. A reply points at the comment it
    answers; trashing a comment takes its replies along.
    """

    organization = models.ForeignKey(
        "authentikate.Organization", on_delete=models.CASCADE, related_name="+"
    )
    content_type = models.ForeignKey(
        "contenttypes.ContentType", on_delete=models.CASCADE, related_name="+"
    )
    object_id = models.CharField(max_length=200, help_text="The row's primary key")
    target = GenericForeignKey("content_type", "object_id")
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="replies",
        help_text="The comment this answers; null starts a thread",
    )
    descendants = models.JSONField(
        default=list, help_text="The body: rich-text nodes (see `document`)"
    )
    text = models.TextField(default="", help_text="The body's text, for search")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    provenance = ProvenanceField()

    class Meta(Trashable.Meta):
        ordering = ["created_at", "pk"]
        indexes = [
            models.Index(
                fields=["organization", "content_type", "object_id"],
                name="comment_object_idx",
            )
        ]


class CommentMention(models.Model):
    """Someone a comment names, by their subject: they need not have used this service yet."""

    comment = models.ForeignKey(
        Comment, on_delete=models.CASCADE, related_name="mentions"
    )
    sub = models.CharField(max_length=1000)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["comment", "sub"], name="one_mention_per_comment_sub"
            )
        ]
        indexes = [models.Index(fields=["sub"], name="comment_mention_sub_idx")]
