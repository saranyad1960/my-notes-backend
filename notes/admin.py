from django.contrib import admin

from .models import Note


@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'owner', 'tag_names', 'updated_at')
    search_fields = ('title', 'content', 'tags__name', 'owner__email')
    raw_id_fields = ('owner',)
    readonly_fields = ('tag_names',)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('tags')

    @admin.display(description='Tags')
    def tag_names(self, note):
        return ', '.join(tag.name for tag in note.tags.all())
