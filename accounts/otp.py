import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import APIException

from .models import Otp

OTP_LENGTH = 6
OTP_TTL = timedelta(minutes=5)
RESEND_COOLDOWN = timedelta(seconds=30)  # matches the 30s timer in the app
MAX_ATTEMPTS = 5


class OtpError(APIException):
    status_code = 400
    default_detail = 'Invalid OTP. Please try again.'


class OtpThrottled(OtpError):
    status_code = 429
    default_detail = 'Please wait before requesting another OTP.'


def _hash(code):
    return salted_hmac('accounts.otp', code).hexdigest()


def send_otp(user):
    """Create a fresh OTP for `user` and deliver it. Returns the code."""
    now = timezone.now()
    existing = Otp.objects.filter(user=user).first()
    if existing and now - existing.last_sent_at < RESEND_COOLDOWN:
        raise OtpThrottled()

    code = ''.join(secrets.choice('0123456789') for _ in range(OTP_LENGTH))
    Otp.objects.update_or_create(
        user=user,
        defaults={
            'code_hash': _hash(code),
            'expires_at': now + OTP_TTL,
            'last_sent_at': now,
            'attempts': 0,
        },
    )
    # TODO: plug a real SMS/email provider in here. Dev: print to the console.
    # Never in production: anyone who can read the logs could log in with the code.
    if settings.DEBUG:
        print(f'[OTP] {user.phone or user.email}: {code}', flush=True)
    return code


def verify_otp(user, code):
    """Raise OtpError unless `code` matches the user's live OTP."""
    otp = Otp.objects.filter(user=user).first()
    if otp is None or otp.expires_at < timezone.now():
        raise OtpError('OTP expired. Please request a new one.')
    if otp.attempts >= MAX_ATTEMPTS:
        raise OtpError('Too many attempts. Please request a new OTP.')
    if not constant_time_compare(otp.code_hash, _hash(str(code))):
        otp.attempts += 1
        otp.save(update_fields=['attempts'])
        raise OtpError()
    otp.delete()


def dev_payload(code):
    """Expose the OTP in responses only while DEBUG is on."""
    return {'dev_otp': code} if settings.DEBUG else {}
