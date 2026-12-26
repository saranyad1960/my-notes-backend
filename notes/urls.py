from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register('notes', views.NoteViewSet, basename='note')

urlpatterns = [
    path('tags/', views.TagListView.as_view()),
    path('stats/', views.StatsView.as_view()),
    *router.urls,
]
