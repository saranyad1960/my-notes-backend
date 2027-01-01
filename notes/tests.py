from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User

from .models import Note, Tag, normalize_tag


class NoteTests(APITestCase):
    def setUp(self):
        self.asha = User.objects.create_user('asha@example.com', name='Asha', phone='9876543210')
        self.ravi = User.objects.create_user('ravi@example.com', name='Ravi', phone='9876500000')
        self.client.force_authenticate(self.asha)

    def note(self, owner=None, tags='', **fields):
        owner = owner or self.asha
        note = Note.objects.create(owner=owner, **fields)
        note.tags.set(
            Tag.objects.get_or_create(owner=owner, name=normalize_tag(name))[0]
            for name in tags.split(',') if name
        )
        return note

    def titles(self, query=''):
        return sorted(n['title'] for n in self.client.get(f'/api/notes/{query}').data['results'])

    def tag_id(self, name, owner=None):
        return Tag.objects.get(owner=owner or self.asha, name=name).pk

    def test_login_required(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/notes/').status_code, 401)
        self.assertEqual(self.client.post('/api/notes/', {'title': 'x'}).status_code, 401)

    def test_create_is_owned_by_caller_and_takes_tag_ids(self):
        python, web = self.create_tag('python').data['id'], self.create_tag('web').data['id']
        r = self.client.post(
            '/api/notes/', {'title': 'Django', 'tags': [web, python, web], 'owner': self.ravi.pk},
            format='json',
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual([(t['id'], t['name']) for t in r.data['tags']], [(python, 'python'), (web, 'web')])
        self.assertEqual(set(r.data['tags'][0]), {'id', 'name', 'created_at'})
        self.assertNotIn('owner', r.data)
        self.assertEqual(Note.objects.get().owner, self.asha)

    def test_note_tags_must_be_your_own_tag_ids(self):
        self.note(owner=self.ravi, title='x', tags='secret')
        secret = self.tag_id('secret', self.ravi)
        for value in ('1,2', 5, None, ['python'], [0], [10 ** 30], [999999], [secret], [1] * 101):
            with self.subTest(value=value):
                r = self.client.post('/api/notes/', {'title': 'a', 'tags': value}, format='json')
                self.assertEqual(r.status_code, 400)
                self.assertIsInstance(r.data['errors']['tags'], list)
        self.assertFalse(Note.objects.filter(owner=self.asha).exists())

    def test_listed_notes_show_their_tags_without_a_query_per_note(self):
        for i in range(5):
            self.note(title=f'n{i}', tags='python,web')
        with self.assertNumQueries(5):  # count, notes, their tags, note totals, tag total
            notes = self.client.get('/api/notes/').data['results']
        self.assertEqual([t['name'] for t in notes[0]['tags']], ['python', 'web'])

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
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertFalse(Note.objects.exists())

    def test_put_replaces_the_whole_note(self):
        note = self.note(title='old', content='body', tags='a', url='https://example.com/a')
        r = self.client.put(f'/api/notes/{note.pk}/', {'title': 'new'}, format='json')
        self.assertEqual(r.status_code, 200)
        note.refresh_from_db()
        self.assertEqual((note.title, note.content, note.url), ('new', '', ''))
        self.assertFalse(note.tags.exists())

    def test_put_cannot_empty_a_note(self):
        url = f'/api/notes/{self.note(title="keep").pk}/'
        self.assertEqual(self.client.put(url, {}, format='json').status_code, 400)

    def test_patch_keeps_fields_that_are_not_sent(self):
        note = self.note(title='old', content='body')
        self.client.patch(f'/api/notes/{note.pk}/', {'title': 'new'}, format='json')
        note.refresh_from_db()
        self.assertEqual((note.title, note.content), ('new', 'body'))

    def test_search_tag_and_url_filters(self):
        self.note(title='Python basics', tags='#python')
        self.note(title='Java', content='not python', tags='java')
        self.note(title='Web', tags='pythonic,c++', url='https://example.com/a')
        self.assertEqual(self.titles('?search=python'), ['Java', 'Python basics'])
        self.assertEqual(self.titles('?url=https://example.com/a'), ['Web'])

    def test_filters_by_one_or_more_tag_ids(self):
        self.note(title='a', tags='#Python,web')
        self.note(title='b', tags='java')
        self.note(title='c', tags='go')
        python, web, java = self.tag_id('python'), self.tag_id('web'), self.tag_id('java')
        self.assertEqual(self.titles(f'?tag={python}'), ['a'])
        # Any of the ids matches, and a note with two of them appears once.
        self.assertEqual(self.titles(f'?tag={python},{web},{java}'), ['a', 'b'])
        self.assertEqual(self.titles('?tag=999999'), [])
        self.assertEqual(self.titles('?tag='), ['a', 'b', 'c'])

    def test_another_users_tag_id_matches_nothing(self):
        self.note(title='mine', tags='python')
        self.note(owner=self.ravi, title='secret', tags='python')
        self.assertEqual(self.titles(f'?tag={self.tag_id("python", self.ravi)}'), [])

    def test_bad_tag_ids_are_rejected(self):
        for value in ('python', '1,,2', '1,abc', '-1', '9' * 30):
            with self.subTest(value=value):
                r = self.client.get(f'/api/notes/?tag={value}')
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.data['errors']['tag'], ['Use tag ids separated by commas, such as 3,7.'])

    def test_patch_and_put_change_a_notes_tags(self):
        note = self.note(title='a', tags='python')
        url = f'/api/notes/{note.pk}/'
        web = self.create_tag('web').data['id']

        def names(response):
            return [t['name'] for t in response.data['tags']]

        self.assertEqual(names(self.client.patch(url, {'title': 'b'}, format='json')), ['python'])
        self.assertEqual(names(self.client.patch(url, {'tags': [web]}, format='json')), ['web'])
        self.assertEqual(names(self.client.patch(url, {'tags': []}, format='json')), [])
        self.client.patch(url, {'tags': [web]}, format='json')
        self.assertEqual(names(self.client.put(url, {'title': 'c'}, format='json')), [])

    def create_tag(self, name):
        return self.client.post('/api/tags/', {'name': name}, format='json')

    def test_create_tag(self):
        r = self.create_tag('  #Python ')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(
            (r.data['id'], r.data['name'], r.data['count']), (self.tag_id('python'), 'python', 0),
        )
        self.assertEqual(self.client.get('/api/tags/').data['results'], [r.data])
        self.assertEqual(self.client.get('/api/notes/').data['stats']['tags'],
                         [{'id': r.data['id'], 'name': 'python', 'count': 0}])

    def test_duplicate_tag_is_rejected_per_user(self):
        self.note(owner=self.ravi, title='x', tags='python')
        self.assertEqual(self.create_tag('python').status_code, 201)
        r = self.create_tag('#PYTHON')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['errors']['name'], ['You already have this tag.'])

    def test_invalid_tag_names_are_rejected(self):
        for name in ('', '  ', '#', 'a,b', 'x' * 301):
            with self.subTest(name=name):
                r = self.create_tag(name)
                self.assertEqual(r.status_code, 400)
                self.assertIn('name', r.data['errors'])
        self.assertFalse(Tag.objects.exists())

    def test_search_tags_by_name(self):
        for name in ('cold lead', 'hot lead', 'python'):
            self.create_tag(name)
        self.note(owner=self.ravi, title='x', tags='secret lead')

        def names(query):
            return [t['name'] for t in self.client.get(f'/api/tags/?search={query}').data['results']]

        self.assertEqual(names('LEAD'), ['cold lead', 'hot lead'])
        self.assertEqual(names('pyt'), ['python'])
        self.assertEqual(names('%23python'), ['python'])  # a leading "#" is ignored
        self.assertEqual(names('lead cold'), ['cold lead'])  # every word must match
        self.assertEqual(names('zzz'), [])
        self.assertEqual(names(''), ['cold lead', 'hot lead', 'python'])
        self.assertEqual(self.client.get('/api/tags/?search=%00').status_code, 400)

    def test_create_tag_needs_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.create_tag('python').status_code, 401)

    def test_sorting_by_creation_date(self):
        first = self.note(title='first')
        self.note(title='second')
        first.save()  # edited last, so it leads the default "recently updated" order

        def order(query):
            return [n['title'] for n in self.client.get(f'/api/notes/{query}').data['results']]

        self.assertEqual(order(''), ['first', 'second'])
        self.assertEqual(order('?ordering=-created_at'), ['second', 'first'])
        self.assertEqual(order('?ordering=created_at'), ['first', 'second'])

    def test_sorting_is_stable_across_pages_when_dates_are_equal(self):
        ids = [self.note(title=f'n{i}').pk for i in range(21)]
        Note.objects.update(created_at=timezone.now())

        def page_ids(query):
            return [n['id'] for n in self.client.get(f'/api/notes/{query}').data['results']]

        self.assertEqual(page_ids('?ordering=created_at') + page_ids('?ordering=created_at&page=2'), ids)
        self.assertEqual(
            page_ids('?ordering=-created_at') + page_ids('?ordering=-created_at&page=2'), ids[::-1],
        )

    def test_tags_are_counted_per_owner_ignoring_case_and_hash(self):
        self.note(title='a', tags='#Python,web')
        self.note(title='b', tags='python')
        self.note(title='c', tags='')
        self.note(owner=self.ravi, title='d', tags='secret')
        r = self.client.get('/api/tags/')
        self.assertEqual(
            [(t['id'], t['name'], t['count']) for t in r.data['results']],
            [(self.tag_id('python'), 'python', 2), (self.tag_id('web'), 'web', 1)],
        )
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/tags/').status_code, 401)

    def test_tags_are_paginated(self):
        self.note(title='a', tags=','.join(f't{i:02}' for i in range(21)))
        r = self.client.get('/api/tags/')
        self.assertEqual((r.data['count'], len(r.data['results'])), (21, 20))
        self.assertEqual([t['name'] for t in self.client.get('/api/tags/?page=2').data['results']], ['t20'])

    def test_create_location_header_points_to_the_new_note(self):
        r = self.client.post('/api/notes/', {'title': 'x', 'url': 'https://example.com/a'}, format='json')
        self.assertEqual(r['Location'], f'http://testserver/api/notes/{r.data["id"]}/')

    def test_stats_count_only_own_notes(self):
        old = self.note(title='old', tags='python,web')
        Note.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=8))
        self.note(title='new', tags='#Python')
        self.note(owner=self.ravi, title='x', tags='secret')
        r = self.client.get('/api/notes/')
        self.assertEqual(r.data['stats'], {'notes': 2, 'this_week': 1, 'tags': [
            {'id': self.tag_id('python'), 'name': 'python', 'count': 2},
            {'id': self.tag_id('web'), 'name': 'web', 'count': 1},
        ]})

    def test_stats_are_totals_whatever_the_filter(self):
        self.note(title='a', tags='python')
        self.note(title='b')
        r = self.client.get('/api/notes/?search=a')
        self.assertEqual(r.data['count'], 1)  # matches of this search
        self.assertEqual(r.data['stats'], {'notes': 2, 'this_week': 2, 'tags': [
            {'id': self.tag_id('python'), 'name': 'python', 'count': 1},
        ]})

    def test_note_list_keys_are_in_a_fixed_order(self):
        data = self.client.get('/api/notes/').data
        self.assertEqual(list(data), ['filters', 'stats', 'count', 'previous', 'next', 'results'])

    def test_note_list_echoes_the_applied_filters(self):
        r = self.client.get('/api/notes/?search=a&tag=3,7&url=https://example.com/a&ordering=-created_at')
        self.assertEqual(r.data['filters'], {
            'search': 'a', 'tag': [3, 7], 'url': 'https://example.com/a', 'ordering': '-created_at',
        })
        # Blank values and unknown sort fields filter nothing, so they are not echoed.
        r = self.client.get('/api/notes/?search=&tag=&url=&ordering=title')
        self.assertEqual(r.data['filters'], {'search': None, 'tag': [], 'url': None, 'ordering': None})

    def test_null_characters_in_filters_are_rejected(self):
        for name in ('search', 'url'):
            with self.subTest(name=name):
                r = self.client.get(f'/api/notes/?{name}=%00')
                self.assertEqual(r.status_code, 400)
                self.assertIn(name, r.data['errors'])

    def test_tag_list_has_filters_before_the_page(self):
        data = self.client.get('/api/tags/?search=py').data
        self.assertEqual(list(data), ['filters', 'count', 'previous', 'next', 'results'])
        self.assertEqual(data['filters'], {'search': 'py'})
        self.assertEqual(self.client.get('/api/tags/').data['filters'], {'search': None})

    def test_separate_stats_url_is_gone(self):
        self.assertEqual(self.client.get('/api/stats/').status_code, 404)
