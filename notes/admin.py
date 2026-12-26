from django.contrib import admin

from .models import Note


@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'owner', 'tags', 'updated_at')
    search_fields = ('title', 'content', 'tags', 'owner__email')
    raw_id_fields = ('owner',)
