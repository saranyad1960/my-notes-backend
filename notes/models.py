from django.conf import settings
from django.db import models


class Note(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notes')
    title = models.CharField(max_length=200, blank=True)
    content = models.TextField(blank=True)
    tags = models.CharField(max_length=300, blank=True, help_text='Comma-separated tags')
    url = models.URLField(max_length=2000, blank=True, help_text='Page the note belongs to')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        indexes = [models.Index(fields=['owner', '-updated_at'])]

    def __str__(self):
        return self.title or self.content[:40]
