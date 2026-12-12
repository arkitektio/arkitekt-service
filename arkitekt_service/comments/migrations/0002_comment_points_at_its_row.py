import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("arkitekt_comments", "0001_initial"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RemoveIndex(model_name="comment", name="comment_object_idx"),
        migrations.RemoveField(model_name="comment", name="identifier"),
        migrations.RemoveField(model_name="historicalcomment", name="identifier"),
        migrations.RenameField(
            model_name="comment", old_name="object", new_name="object_id"
        ),
        migrations.RenameField(
            model_name="historicalcomment", old_name="object", new_name="object_id"
        ),
        migrations.AlterField(
            model_name="comment",
            name="object_id",
            field=models.CharField(help_text="The row's primary key", max_length=200),
        ),
        migrations.AlterField(
            model_name="historicalcomment",
            name="object_id",
            field=models.CharField(help_text="The row's primary key", max_length=200),
        ),
        # No comment was made before this: the default never lands on a row.
        migrations.AddField(
            model_name="comment",
            name="content_type",
            field=models.ForeignKey(
                default=1,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="contenttypes.contenttype",
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="historicalcomment",
            name="content_type",
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name="+",
                to="contenttypes.contenttype",
            ),
        ),
        migrations.AddIndex(
            model_name="comment",
            index=models.Index(
                fields=["organization", "content_type", "object_id"],
                name="comment_object_idx",
            ),
        ),
    ]
