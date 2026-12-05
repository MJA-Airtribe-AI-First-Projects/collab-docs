"""Small HS256 JWT implementation and session-aware DRF authentication."""
import base64
import binascii
import hashlib
import hmac
import json
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import AuthSession, User

ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
REFRESH_TOKEN_LIFETIME = timedelta(days=7)
JWT_ISSUER = "collab-docs"


def _signing_key():
    key = settings.JWT_SECRET_KEY
    if len(key) < 32:
        raise ImproperlyConfigured("JWT_SECRET_KEY must contain at least 32 characters.")
    return key.encode("utf-8")


def _b64encode(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def encode_token(claims):
    header = {"alg": "HS256", "typ": "JWT"}
    head = _b64encode(json.dumps(header, separators=(",", ":")).encode())
    body = _b64encode(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{head}.{body}".encode("ascii")
    signature = hmac.new(_signing_key(), signing_input, hashlib.sha256).digest()
    return f"{head}.{body}.{_b64encode(signature)}"


def decode_token(token, expected_type):
    try:
        head, body, signature = token.split(".")
        signing_input = f"{head}.{body}".encode("ascii")
        expected_signature = hmac.new(
            _signing_key(), signing_input, hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected_signature, _b64decode(signature)):
            raise ValueError
        header = json.loads(_b64decode(head))
        claims = json.loads(_b64decode(body))
        if not isinstance(header, dict) or not isinstance(claims, dict):
            raise ValueError
        if header != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError
        if claims.get("iss") != JWT_ISSUER or claims.get("type") != expected_type:
            raise ValueError
        if int(claims["exp"]) <= int(timezone.now().timestamp()):
            raise ValueError
        uuid.UUID(claims["sub"])
        uuid.UUID(claims["sid"])
        uuid.UUID(claims["jti"])
        return claims
    except (
        AttributeError,
        binascii.Error,
        KeyError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
        UnicodeDecodeError,
    ):
        raise AuthenticationFailed("Invalid or expired token.")


def _token_claims(user, session, token_type, lifetime, jti=None):
    now = timezone.now()
    return {
        "iss": JWT_ISSUER,
        "sub": str(user.pk),
        "sid": str(session.pk),
        "jti": str(jti or uuid.uuid4()),
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + lifetime).timestamp()),
    }


def create_session_token_pair(user):
    refresh_jti = uuid.uuid4()
    expires_at = timezone.now() + REFRESH_TOKEN_LIFETIME
    session = AuthSession.objects.create(
        user=user,
        refresh_jti=refresh_jti,
        refresh_expires_at=expires_at,
    )
    access_claims = _token_claims(user, session, "access", ACCESS_TOKEN_LIFETIME)
    refresh_claims = _token_claims(
        user, session, "refresh", REFRESH_TOKEN_LIFETIME, refresh_jti
    )
    return {
        "access": encode_token(access_claims),
        "refresh": encode_token(refresh_claims),
    }


class SessionJWTAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        authorization = request.headers.get("Authorization", "").split()
        if not authorization:
            return None
        if len(authorization) != 2 or authorization[0].lower() != "bearer":
            raise AuthenticationFailed("Use Authorization: Bearer <access-token>.")

        claims = decode_token(authorization[1], "access")
        try:
            session = AuthSession.objects.select_related("user").get(
                pk=claims["sid"], user_id=claims["sub"], revoked_at__isnull=True
            )
        except AuthSession.DoesNotExist:
            raise AuthenticationFailed("This login session has been revoked.")
        if session.refresh_expires_at <= timezone.now():
            raise AuthenticationFailed("This login session has expired.")
        return session.user, claims

    def authenticate_header(self, request):
        return self.keyword
