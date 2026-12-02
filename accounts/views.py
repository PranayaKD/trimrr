"""Transport views for authentication, profile lifecycle, API keys, and password resets."""
from django.contrib import messages
from django.contrib.auth import logout as django_logout
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.views import View
from django_ratelimit.decorators import ratelimit
from rest_framework import serializers as drf_serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.authentication import APIKeyAuthentication
from accounts.models import APIKey
from accounts.serializers import (
    APIKeyCreateResponseSerializer,
    APIKeyCreateSerializer,
    APIKeyRevokeSerializer,
    APIKeySerializer,
    AccountDeleteSerializer,
    ForgotPasswordSerializer,
    LogoutSerializer,
    ProfileSerializer,
    ProfileUpdateSerializer,
    RegisterSerializer,
    ResetPasswordSerializer,
)
from accounts.services import (
    AccountValidationError,
    blacklist_refresh_token,
    create_api_key,
    delete_user_account,
    issue_password_reset_token,
    list_api_keys,
    redeem_password_reset_token,
    revoke_api_key,
    update_user_profile,
)


class DenyAPIKeyAuthentication(BasePermission):
    """Reject X-API-Key callers with 403 on privileged key/session management routes."""

    message = 'API key authentication is not permitted for this endpoint.'

    def has_permission(self, request, view):
        return not isinstance(request.auth, APIKey)


def _flush_active_session(request) -> None:
    """Log out an active Django session if present on the underlying HttpRequest."""
    raw_request = getattr(request, '_request', request)
    session = getattr(raw_request, 'session', None)
    if session is not None and session.session_key:
        django_logout(raw_request)


def _validation_error_from_domain(exc: AccountValidationError) -> drf_serializers.ValidationError:
    return drf_serializers.ValidationError(
        exc.details or {'non_field_errors': [exc.message]}
    )


class RegisterView(APIView):
    """Register a new user account via JSON API."""

    authentication_classes = ()
    permission_classes = [AllowAny]
    throttle_scope = 'auth_register'

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {'message': 'Account created successfully.'},
            status=status.HTTP_201_CREATED,
        )


class ThrottledTokenObtainPairView(TokenObtainPairView):
    """JWT login endpoint guarded by auth_login throttle scope."""

    throttle_scope = 'auth_login'


class ThrottledTokenRefreshView(TokenRefreshView):
    """JWT refresh rotation endpoint guarded by auth_refresh throttle scope."""

    throttle_scope = 'auth_refresh'


class LogoutView(APIView):
    """Blacklist submitted refresh token and log out any active Django session."""

    authentication_classes = [APIKeyAuthentication, JWTAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated, DenyAPIKeyAuthentication]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            blacklist_refresh_token(
                serializer.validated_data['refresh'],
                user=request.user,
            )
        except AccountValidationError as exc:
            raise _validation_error_from_domain(exc)

        _flush_active_session(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProfileView(APIView):
    """Retrieve, update allowlisted fields, or delete the authenticated user's account."""

    authentication_classes = [APIKeyAuthentication, JWTAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = ProfileSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request):
        if isinstance(request.auth, APIKey):
            raise PermissionDenied('API key authentication cannot update profile settings.')

        serializer = ProfileUpdateSerializer(
            data=request.data,
            context={'user': request.user},
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            updated_user = update_user_profile(
                request.user,
                first_name=data.get('first_name'),
                last_name=data.get('last_name'),
                email=data.get('email'),
            )
        except AccountValidationError as exc:
            raise _validation_error_from_domain(exc)

        return Response(ProfileSerializer(updated_user).data, status=status.HTTP_200_OK)

    def delete(self, request):
        if isinstance(request.auth, APIKey):
            raise PermissionDenied('API key authentication cannot delete an account.')

        serializer = AccountDeleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        delete_user_account(request.user)
        _flush_active_session(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ForgotPasswordView(APIView):
    """Issue a hashed single-use password reset token with uniform response."""

    authentication_classes = ()
    permission_classes = [AllowAny]
    throttle_scope = 'password_reset'

    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issue_password_reset_token(serializer.validated_data['email'])
        return Response(
            {'message': 'If this email exists, a reset link has been sent.'},
            status=status.HTTP_200_OK,
        )


class ResetPasswordView(APIView):
    """Redeem a password reset token via JSON API."""

    authentication_classes = ()
    permission_classes = [AllowAny]
    throttle_scope = 'password_reset'

    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            redeem_password_reset_token(
                serializer.validated_data['token'],
                serializer.validated_data['password'],
            )
        except AccountValidationError as exc:
            raise _validation_error_from_domain(exc)

        return Response(
            {'message': 'Password reset successful.'},
            status=status.HTTP_200_OK,
        )


class ResetPasswordWebView(View):
    """Render and process the HTML password reset confirmation form."""

    template_name = 'account/password_reset_confirm.html'

    def _render_form(self, request, token, errors, status_code=200):
        return render(
            request,
            self.template_name,
            {
                'token': token,
                'errors': errors,
                'error': errors[0] if errors else '',
            },
            status=status_code,
        )

    def get(self, request):
        token = request.GET.get('token', '').strip()
        errors = [] if token else ['Reset link is missing a token.']
        return self._render_form(request, token, errors)

    @method_decorator(ratelimit(key='ip', rate='5/h', method='POST', block=False))
    def post(self, request):
        token = (request.POST.get('token') or request.GET.get('token', '')).strip()
        if getattr(request, 'limited', False):
            return self._render_form(
                request,
                token,
                ['Too many password reset attempts. Please try again later.'],
                status_code=429,
            )

        password = request.POST.get('password', '')
        password2 = request.POST.get('password2', '')

        if not token:
            return self._render_form(request, token, ['Invalid or expired token.'], status_code=400)

        if not password or password != password2:
            err = 'Passwords do not match.' if password else 'Password is required.'
            return self._render_form(request, token, [err], status_code=400)

        try:
            redeem_password_reset_token(token, password)
        except AccountValidationError as exc:
            if exc.details:
                errors = [
                    msg
                    for msgs in exc.details.values()
                    for msg in (msgs if isinstance(msgs, list) else [msgs])
                ]
            else:
                errors = [exc.message]
            return self._render_form(request, token, errors, status_code=400)

        messages.success(request, 'Password reset successful. Please log in.')
        return redirect('account_login')


class APIKeyListCreateView(APIView):
    """List and create developer API keys for Session or JWT authenticated users."""

    authentication_classes = [APIKeyAuthentication, JWTAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated, DenyAPIKeyAuthentication]

    def get(self, request):
        keys = list_api_keys(request.user)
        return Response(
            {'results': APIKeySerializer(keys, many=True).data},
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = APIKeyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            api_key, raw_key = create_api_key(
                request.user,
                serializer.validated_data['name'],
            )
        except AccountValidationError as exc:
            raise _validation_error_from_domain(exc)

        payload = APIKeyCreateResponseSerializer(
            api_key,
            context={'raw_key': raw_key},
        ).data
        return Response(payload, status=status.HTTP_201_CREATED)


class APIKeyRevokeView(APIView):
    """Idempotently revoke an owned developer API key."""

    authentication_classes = [APIKeyAuthentication, JWTAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated, DenyAPIKeyAuthentication]

    def post(self, request, key_id):
        api_key = revoke_api_key(request.user, key_id)
        return Response(
            APIKeyRevokeSerializer(api_key).data,
            status=status.HTTP_200_OK,
        )
