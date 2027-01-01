from rest_framework import serializers
from rest_framework.fields import empty

from .models import TAGS_MAX_LENGTH, Note, Tag, normalize_tag

TAG_IDS_MAX_LENGTH = 300  # characters in the ?tag= filter
MAX_TAGS_PER_NOTE = 100
MAX_ID = 2 ** 63 - 1  # largest id the database can hold


class TagIdsField(serializers.RegexField):
    """Comma-separated tag ids, such as "3,7", read as a list of numbers."""

    def __init__(self, **kwargs):
        # Up to 18 digits each, so an id always fits the database's integer.
        super().__init__(
            r'^\d{1,18}(\s*,\s*\d{1,18})*$', max_length=TAG_IDS_MAX_LENGTH, allow_blank=True,
            error_messages={'invalid': 'Use tag ids separated by commas, such as 3,7.'}, **kwargs,
        )

    def run_validation(self, data=empty):
        value = super().run_validation(data)
        return [int(tag_id) for tag_id in value.split(',')] if value else []


class TagSummarySerializer(serializers.Serializer):
    """A tag as it appears inside a note."""

    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(max_length=TAGS_MAX_LENGTH)
    created_at = serializers.DateTimeField(read_only=True)


class TagSerializer(TagSummarySerializer):
    count = serializers.IntegerField(read_only=True)  # notes using the tag

    def validate_name(self, value):
        if ',' in value:
            raise serializers.ValidationError('A tag cannot contain a comma.')
        name = normalize_tag(value)
        if not name:
            raise serializers.ValidationError('Enter a tag name.')
        return name

    def create(self, validated_data):
        # get_or_create stays correct when the same tag is sent twice at once.
        tag, created = Tag.objects.get_or_create(**validated_data)
        if not created:
            raise serializers.ValidationError({'name': ['You already have this tag.']})
        tag.count = 0
        return tag


class NoteFilterSerializer(serializers.Serializer):
    """Validates the note list's filters; the list echoes them back, unset ones as null or []."""

    search = serializers.CharField(allow_blank=True, default=None)
    tag = TagIdsField(default=list)
    url = serializers.CharField(allow_blank=True, default=None)


class NoteTagsField(serializers.ListField):
    """Takes a list of the caller's tag ids and returns the tags themselves."""

    child = serializers.IntegerField(min_value=1, max_value=MAX_ID)

    def run_validation(self, data=empty):
        try:
            ids = set(super().run_validation(data))
        except serializers.ValidationError:
            # One message for the field; ListField would nest one per list position.
            raise serializers.ValidationError(
                f'Send a list of up to {MAX_TAGS_PER_NOTE} tag ids, such as [3, 7].'
            )
        tags = list(Tag.objects.filter(owner=self.context['request'].user, pk__in=ids))
        if len(tags) != len(ids):
            raise serializers.ValidationError('You have no tag with one of these ids.')
        return tags

    def to_representation(self, tags):
        return TagSummarySerializer(tags.all(), many=True).data


class NoteSerializer(serializers.ModelSerializer):
    # default: PUT replaces the whole note, so tags left out are removed.
    tags = NoteTagsField(default=list, max_length=MAX_TAGS_PER_NOTE)

    class Meta:
        model = Note
        fields = ('id', 'title', 'content', 'tags', 'url', 'created_at', 'updated_at')
        # PUT replaces the whole note, so a field left out is cleared. PATCH ignores defaults.
        extra_kwargs = {field: {'default': ''} for field in ('title', 'content', 'url')}

    def validate(self, attrs):
        # A partial update only sends some fields, so fall back to the saved ones.
        if not any(attrs.get(f, getattr(self.instance, f, '')) for f in ('title', 'content', 'url')):
            raise serializers.ValidationError('Add a title, content or link.')
        return attrs
