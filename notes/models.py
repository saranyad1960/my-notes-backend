from django.conf import settings
from django.db import models

TAGS_MAX_LENGTH = 300


def normalize_tag(name):
    """One tag as it is stored: lowercase, without spaces around it or a leading "#"."""
    return name.strip().lstrip('#').strip().lower()[:TAGS_MAX_LENGTH]


class Tag(models.Model):
    """One tag of one user, so that it has a stable id."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='note_tags')
    name = models.CharField(max_length=TAGS_MAX_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(fields=['owner', 'name'], name='unique_tag_per_owner')]

    def __str__(self):
        return self.name


class Note(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notes')
    title = models.CharField(max_length=200, blank=True)
    content = models.TextField(blank=True)
    # Not editable in the admin, which would offer other users' tags.
    tags = models.ManyToManyField(Tag, related_name='notes', blank=True, editable=False)
    url = models.URLField(max_length=2000, blank=True, help_text='Page the note belongs to')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        indexes = [
            models.Index(fields=['owner', '-updated_at']),
            models.Index(fields=['owner', '-created_at']),
        ]

    def __str__(self):
        return self.title or self.content[:40]
