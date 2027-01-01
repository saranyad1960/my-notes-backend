from contextlib import redirect_stdout
from datetime import timedelta
from importlib import import_module
from io import StringIO

from django.apps import apps
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Otp, User

SIGNUP = {'name': 'Asha', 'email': 'asha@example.com', 'phone': '+919876543210'}


@override_settings(DEBUG=True)  # the test runner forces DEBUG=False; dev_otp needs it on
class AuthTests(APITestCase):
    def setUp(self):
        cache.clear()  # throttle counters live in the cache and outlive a test

    def post(self, path, data):
        return self.client.post(f'/api/auth/{path}/', data, format='json')

    def signup(self, **over):
        return self.post('signup', {**SIGNUP, **over})

    def verified_user(self):
        code = self.signup().data['dev_otp']
        return self.post('verify-otp', {'destination': SIGNUP['phone'], 'code': code})

    def expire_cooldown(self):
        Otp.objects.update(last_sent_at=timezone.now() - timedelta(minutes=1))

    # signup
    def test_signup_sends_otp_and_stays_unverified(self):
        r = self.signup()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['message'], 'OTP sent to +919876543210')
        self.assertNotIn('token', r.data)
        self.assertFalse(User.objects.get(email=SIGNUP['email']).is_verified)

    def test_signup_validation(self):
        self.assertEqual(self.signup(phone='123').status_code, 400)
        self.assertEqual(self.signup(email='bad').status_code, 400)

    def test_signup_and_login_accept_any_country_number(self):
        # Short, typical and the longest international (E.164) numbers.
        for i, phone in enumerate(('+29012345', '+6581234567', '+447911123456', '+123456789012345')):
            with self.subTest(phone=phone):
                cache.clear()
                r = self.signup(email=f'u{i}@example.com', phone=phone)
                self.assertEqual(r.status_code, 201)
                self.post('verify-otp', {'destination': phone, 'code': r.data['dev_otp']})
                self.expire_cooldown()
                self.assertEqual(self.post('login', {'phone': phone}).status_code, 200)

    def test_phone_needs_the_international_format(self):
        bad = ('9876543210', '+', '+0123456', '+91 98765 43210', '+91abc', '+1234567890123456', '+91\u0669\u0668')
        for path, data in (('signup', SIGNUP), ('login', {})):
            for phone in bad:
                with self.subTest(path=path, phone=phone):
                    cache.clear()
                    r = self.post(path, {**data, 'phone': phone})
                    self.assertEqual(r.status_code, 400)
                    self.assertEqual(
                        r.data['errors']['phone'],
                        ['Enter the phone number with its country code, such as +919876543210.'],
                    )

    def test_signup_duplicate_after_verification(self):
        self.verified_user()
        self.expire_cooldown()
        r = self.signup()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['errors']['email'], ['An account with this email already exists. Please log in.'])
        self.assertEqual(r.data['errors']['phone'], ['An account with this phone number already exists. Please log in.'])
        self.assertNotIn('dev_otp', r.data)

    def test_signup_retry_while_unverified_reuses_account(self):
        self.signup()
        self.expire_cooldown()
        self.assertEqual(self.signup(name='Asha K').status_code, 201)
        self.assertEqual(User.objects.count(), 1)

    # verify
    def test_verify_otp_completes_signup_and_returns_token(self):
        r = self.verified_user()
        self.assertEqual(r.status_code, 200)
        self.assertIn('access', r.data)
        self.assertIn('refresh', r.data)
        self.assertTrue(User.objects.get(email=SIGNUP['email']).is_verified)
        me = self.client.get('/api/auth/me/', HTTP_AUTHORIZATION='Bearer ' + r.data['access'])
        self.assertEqual(me.data['phone'], SIGNUP['phone'])

    def test_refresh_rotates_and_logout_blacklists(self):
        tokens = self.verified_user().data
        r = self.post('token/refresh', {'refresh': tokens['refresh']})
        self.assertEqual(r.status_code, 200)
        self.assertIn('access', r.data)
        # old refresh was rotated out -> reuse is rejected
        self.assertEqual(self.post('token/refresh', {'refresh': tokens['refresh']}).status_code, 401)
        # logout revokes the current refresh token
        self.assertEqual(self.post('logout', {'refresh': r.data['refresh']}).status_code, 200)
        self.assertEqual(self.post('token/refresh', {'refresh': r.data['refresh']}).status_code, 401)
        self.assertEqual(self.post('logout', {}).status_code, 400)

    def test_verify_wrong_code(self):
        self.signup()
        r = self.post('verify-otp', {'destination': SIGNUP['phone'], 'code': '000000'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['message'], 'Invalid OTP. Please try again.')

    def test_verify_locks_after_max_attempts(self):
        code = self.signup().data['dev_otp']
        bad = '000000' if code != '000000' else '111111'
        for _ in range(5):
            self.post('verify-otp', {'destination': SIGNUP['phone'], 'code': bad})
        r = self.post('verify-otp', {'destination': SIGNUP['phone'], 'code': code})
        self.assertEqual(r.status_code, 400)

    def test_verify_expired(self):
        code = self.signup().data['dev_otp']
        Otp.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        r = self.post('verify-otp', {'destination': SIGNUP['phone'], 'code': code})
        self.assertEqual(r.status_code, 400)

    # login
    def test_login_sends_otp_to_phone_then_verifies(self):
        self.verified_user()
        self.expire_cooldown()
        r = self.post('login', {'phone': SIGNUP['phone']})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['message'], 'OTP sent to +919876543210')
        self.assertNotIn('access', r.data)
        v = self.post('verify-otp', {'destination': SIGNUP['phone'], 'code': r.data['dev_otp']})
        self.assertEqual(v.status_code, 200)
        self.assertIn('access', v.data)

    def test_login_unknown_or_invalid_phone(self):
        self.verified_user()
        r = self.post('login', {'phone': '+915555555555'})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.data['message'], 'No account found for this phone number. Please sign up.')
        self.assertEqual(self.post('login', {'phone': '123'}).status_code, 400)

    def test_login_unverified_account_not_found(self):
        self.signup()
        self.expire_cooldown()
        self.assertEqual(self.post('login', {'phone': SIGNUP['phone']}).status_code, 404)

    # resend
    def test_resend_cooldown_then_ok(self):
        self.signup()
        self.assertEqual(self.post('resend-otp', {'destination': SIGNUP['phone']}).status_code, 429)
        self.expire_cooldown()
        r = self.post('resend-otp', {'destination': SIGNUP['phone']})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['message'], 'OTP resent to +919876543210')

    def test_resend_without_destination_is_a_bad_request(self):
        r = self.post('resend-otp', {})
        self.assertEqual(r.status_code, 400)
        self.assertIn('destination', r.data['errors'])

    def test_non_object_body_is_a_bad_request(self):
        for path in ('logout', 'login', 'resend-otp'):
            with self.subTest(path=path):
                self.assertEqual(self.post(path, ['x']).status_code, 400)

    def test_resend_unknown_account(self):
        self.assertEqual(self.post('resend-otp', {'destination': '+911111111111'}).status_code, 404)


class ProfileUpdateTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('asha@example.com', name='Asha', phone='+919876543210')
        self.client.force_authenticate(self.user)

    def patch(self, **data):
        return self.client.patch('/api/auth/me/', data, format='json')

    def test_updates_name_and_email_but_never_phone(self):
        r = self.patch(name='  Asha K ', email='New@Example.com', phone='+911111111111')
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data['name'], r.data['email'], r.data['phone']),
                         ('Asha K', 'new@example.com', '+919876543210'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, '+919876543210')

    def test_keeping_own_email_is_allowed(self):
        self.assertEqual(self.patch(email='ASHA@example.com').status_code, 200)

    def test_rejects_taken_email_blank_name_and_bad_email(self):
        User.objects.create_user('ravi@example.com', name='Ravi', phone='+919876500000')
        r = self.patch(email='RAVI@example.com')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['errors']['email'][0], 'An account with this email already exists.')
        self.assertEqual(self.patch(name='  ').status_code, 400)
        self.assertEqual(self.patch(email='bad').status_code, 400)

    def test_login_required(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.patch(name='x').status_code, 401)


class PhoneMigrationTests(APITestCase):
    def test_saved_ten_digit_numbers_get_the_indian_country_code(self):
        for email, phone in (('a@x.com', '9876543210'), ('b@x.com', '+6581234567'), ('c@x.com', None)):
            User.objects.create_user(email, name='A', phone=phone)
        import_module('accounts.migrations.0003_international_phone').add_country_code(apps, None)
        self.assertEqual(
            list(User.objects.order_by('email').values_list('phone', flat=True)),
            ['+919876543210', '+6581234567', None],
        )


class OtpLogTests(APITestCase):
    def signup_output(self):
        cache.clear()
        with redirect_stdout(StringIO()) as out:
            self.client.post('/api/auth/signup/', SIGNUP, format='json')
        return out.getvalue()

    @override_settings(DEBUG=True)
    def test_code_is_printed_in_development(self):
        self.assertIn('[OTP] +919876543210:', self.signup_output())

    @override_settings(DEBUG=False)
    def test_nothing_is_printed_in_production(self):
        self.assertEqual(self.signup_output(), '')


class ThrottleTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_otp_endpoints_are_rate_limited_per_client(self):
        for path in ('signup', 'login', 'verify-otp', 'resend-otp'):
            with self.subTest(path=path):
                statuses = [
                    # A forged X-Forwarded-For must not buy a fresh allowance.
                    self.client.post(f'/api/auth/{path}/', {}, HTTP_X_FORWARDED_FOR=f'10.0.0.{i}').status_code
                    for i in range(40)
                ]
                self.assertEqual(statuses[-1], 429)


class AdminTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('boss@example.com', 'pw-for-tests-only', name='Boss')
        self.client.force_login(self.admin)

    def test_user_and_note_pages_open(self):
        for url in (
            '/admin/accounts/user/', '/admin/accounts/user/add/',
            f'/admin/accounts/user/{self.admin.pk}/change/',
            '/admin/notes/note/', '/admin/notes/note/add/',
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_admin_can_add_a_user(self):
        r = self.client.post('/admin/accounts/user/add/', {
            'email': 'new@example.com', 'name': 'New', 'phone': '', 'usable_password': 'true',
            'password1': 'a-long-test-passphrase', 'password2': 'a-long-test-passphrase',
        })
        self.assertEqual(r.status_code, 302)
        user = User.objects.get(email='new@example.com')
        self.assertIsNone(user.phone)
        # Otherwise a public signup with this email could overwrite the account.
        self.assertTrue(user.is_verified)

    def test_superuser_counts_as_verified(self):
        self.assertTrue(self.admin.is_verified)
