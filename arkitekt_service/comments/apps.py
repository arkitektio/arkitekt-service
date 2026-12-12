from django.apps import AppConfig


class CommentsConfig(AppConfig):
    name = "arkitekt_service.comments"
    label = "arkitekt_comments"
    verbose_name = "Comments"
    default_auto_field = "django.db.models.BigAutoField"  # pyright: ignore[reportAssignmentType]
