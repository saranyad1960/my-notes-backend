from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import RegexValidator
from django.db import models

# International (E.164) format: "+", country code, number; 15 digits at most.
# The apps check the number per country, so only the format is enforced here.
PHONE_MAX_LENGTH = 16
validate_phone_number = RegexValidator(
    r'^\+[1-9][0-9]{1,14}\Z', 'Enter the phone number with its country code, such as +919876543210.',
)


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError('Email is required')
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault('is_staff', True)
        extra.setdefault('is_superuser', True)
        extra.setdefault('phone', None)
        extra.setdefault('is_verified', True)
        return self.create_user(email, password, **extra)

    def get_by_identifier(self, identifier):
        """Find a user by email (contains '@') or phone number."""
        identifier = (identifier or '').strip()
        if '@' in identifier:
            return self.filter(email__iexact=identifier).first()
        return self.filter(phone=identifier).first()


class User(AbstractUser):
    """Logs in with email or phone; `name` replaces first/last name.

    `is_verified` is False until the signup OTP is confirmed; only verified
    accounts can log in.
    """

    username = None
    first_name = None
    last_name = None
    name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    phone = models.CharField(
        max_length=PHONE_MAX_LENGTH, unique=True, null=True, validators=[validate_phone_number],
    )
    is_verified = models.BooleanField(default=False)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name']

    objects = UserManager()

    def __str__(self):
        return self.email


class Otp(models.Model):
    """One active OTP per user; only a keyed hash of the code is stored."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='otp')
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    last_sent_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
