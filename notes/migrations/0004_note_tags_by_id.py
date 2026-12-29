import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    """Tags are now chosen by id, so the links replace the old text column."""

    dependencies = [
        ('notes', '0003_tag_note_tag_links'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='tag',
            options={'ordering': ['name']},
        ),
        migrations.AddField(
            model_name='tag',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.RemoveField(model_name='note', name='tags'),
        migrations.RenameField(model_name='note', old_name='tag_links', new_name='tags'),
    ]
