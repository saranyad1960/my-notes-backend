from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User

from .models import Note


class NoteTests(APITestCase):
    def setUp(self):
        self.asha = User.objects.create_user('asha@example.com', name='Asha', phone='9876543210')
        self.ravi = User.objects.create_user('ravi@example.com', name='Ravi', phone='9876500000')
        self.client.force_authenticate(self.asha)

    def note(self, owner=None, **fields):
        return Note.objects.create(owner=owner or self.asha, **fields)

    def titles(self, query=''):
        return sorted(n['title'] for n in self.client.get(f'/api/notes/{query}').data['results'])

    def test_login_required(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/notes/').status_code, 401)
        self.assertEqual(self.client.post('/api/notes/', {'title': 'x'}).status_code, 401)

    def test_create_is_owned_by_caller_and_normalizes_tags(self):
        r = self.client.post(
            '/api/notes/', {'title': 'Django', 'tags': ' python , web ,,', 'owner': self.ravi.pk},
            format='json',
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['tags'], 'python,web')
        self.assertNotIn('owner', r.data)
        self.assertEqual(Note.objects.get().owner, self.asha)

    def test_empty_note_is_rejected(self):
        r = self.client.post('/api/notes/', {'title': '  ', 'tags': 'a'}, format='json')
        self.assertEqual(r.status_code, 400)
        note = self.note(title='keep')
        r = self.client.patch(f'/api/notes/{note.pk}/', {'title': ''}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_list_shows_only_own_notes_paginated(self):
        for i in range(21):
            self.note(title=f'n{i}')
        self.note(owner=self.ravi, title='secret')
        r = self.client.get('/api/notes/')
        self.assertEqual(r.data['count'], 21)
        self.assertEqual(len(r.data['results']), 20)
        self.assertEqual(len(self.client.get('/api/notes/?page=2').data['results']), 1)

    def test_cannot_read_change_or_delete_another_users_note(self):
        other = self.note(owner=self.ravi, title='secret')
        url = f'/api/notes/{other.pk}/'
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {'title': 'x'}).status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertEqual(Note.objects.get(pk=other.pk).title, 'secret')

    def test_update_and_delete_own_note(self):
        url = f'/api/notes/{self.note(title="old").pk}/'
        self.assertEqual(self.client.patch(url, {'title': 'new'}).data['title'], 'new')
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(Note.objects.exists())

    def test_search_tag_and_url_filters(self):
        self.note(title='Python basics', tags='#python')
        self.note(title='Java', content='not python', tags='java')
        self.note(title='Web', tags='pythonic,c++', url='https://example.com/a')
        self.assertEqual(self.titles('?search=python'), ['Java', 'Python basics'])
        self.assertEqual(self.titles('?tag=Python'), ['Python basics'])
        self.assertEqual(self.titles('?tag=c%2B%2B'), ['Web'])
        self.assertEqual(self.titles('?url=https://example.com/a'), ['Web'])

    def test_tags_are_counted_per_owner_ignoring_case_and_hash(self):
        self.note(title='a', tags='#Python,web')
        self.note(title='b', tags='python,python')
        self.note(title='c', tags='')
        self.note(owner=self.ravi, title='d', tags='secret')
        r = self.client.get('/api/tags/')
        self.assertEqual(r.data, {'tags': [{'name': 'python', 'count': 2}, {'name': 'web', 'count': 1}]})
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/tags/').status_code, 401)

    def test_stats_count_only_own_notes(self):
        old = self.note(title='old', tags='python,web')
        Note.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=8))
        self.note(title='new', tags='#Python')
        self.note(owner=self.ravi, title='x', tags='secret')
        self.assertEqual(self.client.get('/api/stats/').data, {'notes': 2, 'tags': 2, 'this_week': 1})
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/stats/').status_code, 401)
