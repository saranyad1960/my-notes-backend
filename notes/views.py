from datetime import timedelta # Calculates a time difference, such as the last 7 days.

from django.db.models import Count, Q # Count totals related rows; Q supports OR (|), AND (&) and NOT (~) conditions and used to create complex database queries.
from django.utils import timezone
from rest_framework import viewsets # Used here to implement CRUD operations without writing every HTTP method manually.
from rest_framework.filters import OrderingFilter # Sorts results using the ?ordering= query parameter.
from rest_framework.generics import ListCreateAPIView # Ready-made GET (list) and POST (create).
from rest_framework.pagination import PageNumberPagination # Used to split API results into multiple pages.
from rest_framework.permissions import IsAuthenticated # Ensures only logged-in users can access these APIs.
from rest_framework.response import Response # Returns API responses, usually in JSON format.
from rest_framework.views import APIView # Base class for creating API views with methods such as GET and POST.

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


class NoteViewSet(viewsets.ModelViewSet): # Handles all CRUD operations for notes.

    """CRUD for the caller's own notes. Filters: ?search=text, ?tag=3,7 (tag ids, any of them), ?url=page-url
    Sorting: ?ordering=-created_at (newest first) or ?ordering=created_at (oldest first).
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
        params = self.request.query_params

        search = params.get('search')
        if search:
            
            qs = qs.filter(Q(title__icontains=search) | Q(content__icontains=search))

        filters = NoteFilterSerializer(data=params)
        filters.is_valid(raise_exception=True)
        tag_ids = filters.validated_data.get('tag')
        if tag_ids:
            # distinct: a note with several of the tags must appear only once.
            qs = qs.filter(tags__in=tag_ids).distinct()

        url = params.get('url')
        if url:
            qs = qs.filter(url=url)

        return qs

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    def get_success_headers(self, data):
        # DRF would use the note's `url` field (the web page it is about) as Location.
        return {'Location': self.reverse_action('detail', args=[data['id']])}

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response()  # 200, not 204: a 204 can't carry the response envelope


class TagListView(ListCreateAPIView):
    """List the caller's tags, most used first, or create one."""

    serializer_class = TagSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = StandardPagination

    def get_queryset(self):
        return (
            Tag.objects.filter(owner=self.request.user)
            .annotate(count=Count('notes')).order_by('-count', 'name')
        )

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class StatsView(APIView):
    """Totals for the caller's notes; `this_week` means added in the last 7 days."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        notes = Note.objects.filter(owner=request.user)
        return Response({
            'notes': notes.count(),
            'tags': Tag.objects.filter(owner=request.user).count(),
            'this_week': notes.filter(created_at__gte=timezone.now() - timedelta(days=7)).count(),
        })
