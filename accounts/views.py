from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from . import otp
from .serializers import (
    LoginSerializer,
    OtpTargetSerializer,
    ProfileSerializer,
    SignupSerializer,
    UserSerializer,
    VerifyOtpSerializer,
)


class PublicView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]  # limits come from each view's throttle_scope


def _otp_response(user, destination, verb, http_status=status.HTTP_200_OK):
    code = otp.send_otp(user)
    return Response(
        {'message': f'OTP {verb} to {destination}', 'destination': destination, **otp.dev_payload(code)},
        status=http_status,
    )


class SignupView(PublicView):
    """Create an (unverified) account and send an OTP to the phone number."""

    throttle_scope = 'signup'

    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return _otp_response(user, user.phone, 'sent', status.HTTP_201_CREATED)


class LoginView(PublicView):
    """Send an OTP to a registered phone number (login is completed by verify-otp)."""

    throttle_scope = 'login'

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            if 'non_field_errors' in serializer.errors:
                return Response({'detail': 'No account found for this phone number. Please sign up.'}, status=status.HTTP_404_NOT_FOUND)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        return _otp_response(serializer.validated_data['user'], serializer.validated_data['phone'], 'sent')


class VerifyOtpView(PublicView):
    """Verify the OTP, mark the account verified and return {user, access, refresh}."""

    throttle_scope = 'verify_otp'

    def post(self, request):
        serializer = VerifyOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        otp.verify_otp(user, serializer.validated_data['code'])
        if not user.is_verified:
            user.is_verified = True
            user.save(update_fields=['is_verified'])
        refresh = RefreshToken.for_user(user)
        return Response({
            'user': UserSerializer(user).data,
            'access': str(refresh.access_token),
            'refresh': str(refresh),
        })


class RefreshView(TokenRefreshView):
    """Exchange a refresh token for a new access token (and a rotated refresh token)."""

    authentication_classes = []


class LogoutView(APIView):
    """Blacklist the given refresh token so it can never be used again.

    Idempotent: an already-invalid/expired token still yields 204, since the
    client's goal (be logged out) is met either way.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = request.data.get('refresh')
        if not token:
            return Response({'refresh': ['This field is required.']}, status=status.HTTP_400_BAD_REQUEST)
        try:
            RefreshToken(token).blacklist()
        except TokenError:
            pass
        return Response(status=status.HTTP_204_NO_CONTENT)


class ResendOtpView(PublicView):
    throttle_scope = 'resend_otp'

    def post(self, request):
        serializer = OtpTargetSerializer(data=request.data)
        if not serializer.is_valid():
            raise NotFound('Account not found.')
        return _otp_response(serializer.validated_data['user'], serializer.validated_data['destination'], 'resent')


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = ProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
