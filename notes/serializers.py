from rest_framework import serializers

from .models import Note


class NoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Note
        fields = ('id', 'title', 'content', 'tags', 'url', 'created_at', 'updated_at')

    def validate_tags(self, value):
        # Normalize: "a, b ,,c" -> "a,b,c"
        return ','.join(t.strip() for t in value.split(',') if t.strip())

    def validate(self, attrs):
        # A partial update only sends some fields, so fall back to the saved ones.
        if not any(attrs.get(f, getattr(self.instance, f, '')) for f in ('title', 'content', 'url')):
            raise serializers.ValidationError({'detail': 'Add a title, content or link.'})
        return attrs
