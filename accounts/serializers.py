from rest_framework import serializers
from rest_framework.exceptions import NotFound

from .models import User, validate_phone_number


class PhoneField(serializers.CharField):
    def __init__(self, **kwargs):
        # The format check also limits the length, so there is no separate max_length.
        super().__init__(validators=[validate_phone_number], **kwargs)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'name', 'email', 'phone')


class ProfileSerializer(UserSerializer):
    """Profile edits. Phone is the login identity, so it can't be changed here."""

    # Declared to replace the model's case-sensitive uniqueness check.
    email = serializers.EmailField(max_length=254)

    class Meta(UserSerializer.Meta):
        read_only_fields = ('phone',)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exclude(pk=self.instance.pk).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return value


class SignupSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone = PhoneField()

    def validate_email(self, value):
        value = value.lower()
        # An unverified account may re-submit signup; see create().
        if User.objects.filter(is_verified=True, email__iexact=value).exists():
            raise serializers.ValidationError('An account with this email already exists. Please log in.')
        return value

    def validate_phone(self, value):
        if User.objects.filter(is_verified=True, phone=value).exists():
            raise serializers.ValidationError('An account with this phone number already exists. Please log in.')
        return value

    def validate(self, attrs):
        # Unverified accounts holding the *other* identifier would collide on save.
        clash = User.objects.filter(is_verified=False).filter(email__iexact=attrs['email']) | \
            User.objects.filter(is_verified=False, phone=attrs['phone'])
        if clash.count() > 1:
            raise serializers.ValidationError('Email or phone is already pending verification.')
        return attrs

    def create(self, validated_data):
        unverified = User.objects.filter(is_verified=False)
        pending = (
            unverified.filter(email__iexact=validated_data['email']).first()
            or unverified.filter(phone=validated_data['phone']).first()
        )
        if pending:  # retry of an unverified signup: refresh the details
            pending.name = validated_data['name']
            pending.email = validated_data['email']
            pending.phone = validated_data['phone']
            pending.save()
            return pending
        return User.objects.create_user(**validated_data)


class LoginSerializer(serializers.Serializer):
    phone = PhoneField()

    def validate(self, attrs):
        user = User.objects.filter(phone=attrs['phone'], is_verified=True).first()
        if user is None:
            raise NotFound('No account found for this phone number. Please sign up.')
        attrs['user'] = user
        return attrs


class OtpTargetSerializer(serializers.Serializer):
    """Identifies the account an OTP belongs to (phone or email)."""

    destination = serializers.CharField()

    def validate(self, attrs):
        user = User.objects.get_by_identifier(attrs['destination'])
        if user is None:
            raise NotFound('Account not found.')
        attrs['user'] = user
        return attrs


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class VerifyOtpSerializer(OtpTargetSerializer):
    code = serializers.RegexField(r'^\d{6}$', error_messages={'invalid': 'Enter the 6-digit OTP.'})
