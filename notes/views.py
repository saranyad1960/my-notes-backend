import re
from collections import Counter # Counts how many times each tag occurs.
from datetime import timedelta # Calculates a time difference, such as the last 7 days.

from django.db.models import Q # supports OR (|), AND (&) and NOT (~) conditions and used to create complex database queries.
from django.utils import timezone
from rest_framework import viewsets # Used here to implement CRUD operations without writing every HTTP method manually.
from rest_framework.pagination import PageNumberPagination # Used to split API results into multiple pages.
from rest_framework.permissions import IsAuthenticated # Ensures only logged-in users can access these APIs.
from rest_framework.response import Response # Returns API responses, usually in JSON format.
from rest_framework.views import APIView # Base class for creating API views with methods such as GET and POST.

from .models import Note # Database model representing notes.
from .serializers import NoteSerializer # Converts Django model data into JSON and validates incoming JSON data.


class NotePagination(PageNumberPagination):
    page_size = 20


class NoteViewSet(viewsets.ModelViewSet): # Handles all CRUD operations for notes.

    """CRUD for the caller's own notes. Filters: ?search=text, ?tag=name, ?url=page-url"""
    # a Serializer is used to convert Python/Django objects into JSON data and convert incoming JSON data into Python objects.
    # Database → Serializer → JSON → Frontend

    serializer_class = NoteSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = NotePagination

    def get_queryset(self): 
        # Scoping here means another user's note is a 404 on every action.
        qs = Note.objects.filter(owner=self.request.user)
        params = self.request.query_params

        search = params.get('search')
        if search:
            
            qs = qs.filter(Q(title__icontains=search) | Q(content__icontains=search))

        tag = params.get('tag')
        if tag:
            # Whole-tag match, ignoring a leading "#" on either side.
            qs = qs.filter(tags__iregex=rf'(^|,)#?{re.escape(tag.lstrip("#"))}(,|$)')

        url = params.get('url')
        if url:
            qs = qs.filter(url=url)

        return qs

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


def _tag_counts(user):
    counts = Counter()
    for tags in Note.objects.filter(owner=user).values_list('tags', flat=True):
        # A set, so a tag repeated within one note counts once.
        counts.update({t.lstrip('#').lower() for t in tags.split(',')} - {''})
    return counts


class TagListView(APIView):
    """The caller's tags with how many notes use each, most used first."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        ordered = sorted(_tag_counts(request.user).items(), key=lambda item: (-item[1], item[0]))
        return Response({'tags': [{'name': name, 'count': count} for name, count in ordered]})


class StatsView(APIView):
    """Totals for the caller's notes; `this_week` means added in the last 7 days."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        notes = Note.objects.filter(owner=request.user)
        return Response({
            'notes': notes.count(),
            'tags': len(_tag_counts(request.user)),
            'this_week': notes.filter(created_at__gte=timezone.now() - timedelta(days=7)).count(),
        })
