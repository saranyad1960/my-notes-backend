from datetime import timedelta # Calculates a time difference, such as the last 7 days.

from django.db.models import Count, Q # Count totals related rows; Q supports OR (|), AND (&) and NOT (~) conditions and used to create complex database queries.
from django.utils import timezone
from rest_framework import viewsets # Used here to implement CRUD operations without writing every HTTP method manually.
from rest_framework.filters import OrderingFilter, SearchFilter # Handle the ?ordering= and ?search= query parameters.
from rest_framework.generics import ListCreateAPIView # Ready-made GET (list) and POST (create).
from rest_framework.pagination import PageNumberPagination # Used to split API results into multiple pages.
from rest_framework.permissions import IsAuthenticated # Ensures only logged-in users can access these APIs.
from rest_framework.response import Response # Returns API responses, usually in JSON format.

from .models import Note, Tag # Database models for notes and their tags.
from .serializers import NoteFilterSerializer, NoteSerializer, TagSerializer # NoteSerializer converts Django model data into JSON and validates incoming JSON data.


class StandardPagination(PageNumberPagination):
    page_size = 20


class StableOrderingFilter(OrderingFilter):
    def get_ordering(self, request, queryset, view):
        ordering = super().get_ordering(request, queryset, view)
        if not ordering:
            return ordering  # nothing valid requested: keep the model's default order
        # Notes with equal values need a fixed order, or pages could repeat or skip them.
        tie_breaker = '-id' if ordering[0].startswith('-') else 'id'
        return [*ordering, tie_breaker]


class ListFormatMixin:
    """Puts the applied filters, and any extra sections, ahead of the page in a list response."""

    def get_list_header(self):
        raise NotImplementedError

    def get_paginated_response(self, data):
        page = super().get_paginated_response(data).data
        return Response({
            **self.get_list_header(),
            **{key: page[key] for key in ('count', 'previous', 'next', 'results')},
        })


def tags_with_counts(user):
    """The user's tags with the number of notes on each, most used first."""
    return Tag.objects.filter(owner=user).annotate(count=Count('notes')).order_by('-count', 'name')


def note_stats(user):
    """Totals for the user's notes; `this_week` means added in the last 7 days."""
    week_ago = timezone.now() - timedelta(days=7)
    totals = Note.objects.filter(owner=user).aggregate(
        notes=Count('id'), this_week=Count('id', filter=Q(created_at__gte=week_ago)),
    )
    return {**totals, 'tags': list(tags_with_counts(user).values('id', 'name', 'count'))}


class NoteViewSet(ListFormatMixin, viewsets.ModelViewSet): # Handles all CRUD operations for notes.

    """CRUD for the caller's own notes. Filters: ?search=text, ?tag=3,7 (tag ids, any of them), ?url=page-url
    Sorting: ?ordering=-created_at (newest first) or ?ordering=created_at (oldest first).
    The list also returns the applied `filters`, and `stats`: totals for all the caller's notes,
    whatever the filters.
    """
    # a Serializer is used to convert Python/Django objects into JSON data and convert incoming JSON data into Python objects.
    # Database → Serializer → JSON → Frontend

    serializer_class = NoteSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = StandardPagination
    filter_backends = [StableOrderingFilter]
    ordering_fields = ['created_at']

    def get_queryset(self): 
        # Scoping here means another user's note is a 404 on every action.
        qs = Note.objects.filter(owner=self.request.user).prefetch_related('tags')
        filters = self.get_filters()

        if filters['search']:
            qs = qs.filter(Q(title__icontains=filters['search']) | Q(content__icontains=filters['search']))

        if filters['tag']:
            # distinct: a note with several of the tags must appear only once.
            qs = qs.filter(tags__in=filters['tag']).distinct()

        if filters['url']:
            qs = qs.filter(url=filters['url'])

        return qs

    def get_filters(self):
        serializer = NoteFilterSerializer(data=self.request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        return {**filters, 'search': filters['search'] or None, 'url': filters['url'] or None}

    def get_list_header(self):
        # The sort actually applied: fields the filter ignored are not echoed.
        ordering = StableOrderingFilter().get_ordering(self.request, Note.objects.all(), self)
        applied = ','.join(ordering[:-1]) if ordering else None  # last one is the tie breaker
        return {'filters': {**self.get_filters(), 'ordering': applied}, 'stats': note_stats(self.request.user)}

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    def get_success_headers(self, data):
        # DRF would use the note's `url` field (the web page it is about) as Location.
        return {'Location': self.reverse_action('detail', args=[data['id']])}

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response()  # 200, not 204: a 204 can't carry the response envelope


class TagSearchFilter(SearchFilter):
    def get_search_terms(self, request):
        # Tag names are stored without the leading "#".
        return [term.lstrip('#') for term in super().get_search_terms(request)]


class TagListView(ListFormatMixin, ListCreateAPIView):
    """List the caller's tags, most used first (?search=text filters by name), or create one."""

    serializer_class = TagSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = StandardPagination
    filter_backends = [TagSearchFilter]
    search_fields = ['name']

    def get_queryset(self):
        return tags_with_counts(self.request.user)

    def get_list_header(self):
        return {'filters': {'search': self.request.query_params.get('search') or None}}

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)
