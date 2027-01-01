from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import User


class EnvelopeTests(APITestCase):
    """Every API response is {"status": ..., "data": ...}; the HTTP code stays meaningful."""

    def setUp(self):
        cache.clear()  # throttle counters outlive a test
        self.user = User.objects.create_user('asha@example.com', name='Asha', phone='9876543210')

    def assertEnvelope(self, response, code, status, data):
        self.assertEqual(response.status_code, code)
        self.assertEqual(response.json(), {'status': status, 'data': data})

    def test_success(self):
        self.client.force_authenticate(self.user)
        self.assertEnvelope(self.client.get('/api/notes/'), 200, 'success', {
            'filters': {'search': None, 'tag': [], 'url': None, 'ordering': None},
            'stats': {'notes': 0, 'this_week': 0, 'tags': []},
            'count': 0, 'previous': None, 'next': None, 'results': [],
        })

    def test_success_without_content_has_empty_data(self):
        r = self.client.post('/api/auth/logout/', {'refresh': 'junk'}, format='json')
        self.assertEnvelope(r, 200, 'success', {})

    def test_error(self):
        self.assertEnvelope(
            self.client.get('/api/notes/'), 401, 'error',
            {'message': 'Authentication credentials were not provided.', 'errors': {}},
        )

    def test_invalid_token_error_has_the_same_keys(self):
        self.assertEnvelope(
            self.client.get('/api/notes/', HTTP_AUTHORIZATION='Bearer junk'), 401, 'error',
            {'message': 'Given token not valid for any token type', 'errors': {}},
        )

    def test_whole_request_errors_are_the_message(self):
        self.client.force_authenticate(self.user)
        r = self.client.post('/api/notes/', {}, format='json')
        self.assertEnvelope(r, 400, 'error', {'message': 'Add a title, content or link.', 'errors': {}})

    def test_field_errors_are_listed_under_errors(self):
        r = self.client.post('/api/auth/login/', {}, format='json')
        self.assertEnvelope(r, 400, 'error', {
            'message': 'Please correct the errors below.',
            'errors': {'phone': ['This field is required.']},
        })

    @override_settings(DEBUG=False)
    def test_unknown_api_url(self):
        self.assertEnvelope(self.client.get('/api/nope/'), 404, 'error', {'message': 'Not found.', 'errors': {}})

    @override_settings(DEBUG=False)
    def test_unknown_non_api_url_stays_a_normal_page(self):
        self.assertEqual(self.client.get('/nope/')['Content-Type'], 'text/html; charset=utf-8')

    def test_server_error(self):
        self.client.force_authenticate(self.user)
        self.client.raise_request_exception = False
        with patch('notes.views.NoteViewSet.list', side_effect=RuntimeError), self.assertLogs('django.request'):
            r = self.client.get('/api/notes/')
        self.assertEnvelope(r, 500, 'error', {'message': 'Something went wrong. Please try again.', 'errors': {}})
