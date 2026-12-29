import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def link_existing_notes(apps, schema_editor):
    """Create tags for notes saved before tags had ids."""
    Note = apps.get_model('notes', 'Note')
    Tag = apps.get_model('notes', 'Tag')
    for note in Note.objects.exclude(tags='').iterator():
        names = {part.strip().lstrip('#').strip().lower() for part in note.tags.split(',')} - {''}
        note.tag_links.set([Tag.objects.get_or_create(owner_id=note.owner_id, name=name)[0] for name in names])


class Migration(migrations.Migration):

    dependencies = [
        ('notes', '0002_note_notes_note_owner_i_b6b830_idx'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Tag',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=300)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='note_tags', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('owner', 'name'), name='unique_tag_per_owner')],
            },
        ),
        migrations.AddField(
            model_name='note',
            name='tag_links',
            field=models.ManyToManyField(blank=True, editable=False, related_name='notes', to='notes.tag'),
        ),
        migrations.RunPython(link_existing_notes, migrations.RunPython.noop),
    ]
