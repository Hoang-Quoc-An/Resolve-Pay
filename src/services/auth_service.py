"""JWT and OTP controls shared by customer-facing and staff-facing endpoints."""

import base64
import hashlib
import hmac
import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any

SESSION_TTL_MINUTES = 15
STAFF_SESSION_TTL_MINUTES = 480
OTP_LOCK_MINUTES = 30
OTP_WINDOW_MINUTES = 10
MAX_OTP_ATTEMPTS = 5

# Signing material. Deployments override AUTH_SECRET_KEY; the literal default
# keeps local runs and tests reproducible and is rejected in production by
# src.config.Settings.
_SECRET_ROOT = os.getenv("AUTH_SECRET_KEY", "p240-demo-auth-session").encode()
TOKEN_SECRET = _SECRET_ROOT
STAFF_TOKEN_SECRET = hashlib.sha256(_SECRET_ROOT + b":staff").digest()


class AuthService:
    otp_attempts: dict[str, list[datetime]] = {}
    otp_locked_until: dict[str, datetime] = {}

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    @staticmethod
    def _iso(value: datetime) -> str:
        return value.replace(microsecond=0).isoformat().replace("+00:00", "Z")

    @staticmethod
    def _b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).decode().rstrip("=")

    @staticmethod
    def _unb64(value: str) -> bytes:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

    @classmethod
    def issue_session(cls, customer_id: str) -> str:
        issued_at = cls._now()
        expires_at = issued_at + timedelta(minutes=SESSION_TTL_MINUTES)
        header = cls._b64(b'{"alg":"HS256","typ":"JWT"}')
        payload = cls._b64(
            json.dumps(
                {
                    "authenticated_user_id": customer_id,
                    "issued_at": cls._iso(issued_at),
                    "expires_at": cls._iso(expires_at),
                },
                separators=(",", ":"),
            ).encode()
        )
        signing_input = f"{header}.{payload}"
        signature = cls._b64(hmac.new(TOKEN_SECRET, signing_input.encode(), hashlib.sha256).digest())
        return f"{signing_input}.{signature}"

    @classmethod
    def decode_session_token(cls, token: str) -> dict[str, Any]:
        try:
            header, payload, signature = token.split(".")
            decoded_header = json.loads(cls._unb64(header))
            if decoded_header != {"alg": "HS256", "typ": "JWT"}:
                raise ValueError("unsupported JWT header")
            expected = cls._b64(hmac.new(TOKEN_SECRET, f"{header}.{payload}".encode(), hashlib.sha256).digest())
            if not hmac.compare_digest(signature, expected):
                raise ValueError("invalid signature")
            result = json.loads(cls._unb64(payload))
            expires_at = datetime.fromisoformat(result["expires_at"].replace("Z", "+00:00"))
            if expires_at <= cls._now() or not result.get("authenticated_user_id"):
                raise ValueError("expired token")
            return result
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("invalid session token") from exc

    @classmethod
    def record_otp_attempt(cls, phone: str) -> int:
        now = cls._now()
        attempts = [
            item for item in cls.otp_attempts.get(phone, []) if item > now - timedelta(minutes=OTP_WINDOW_MINUTES)
        ]
        attempts.append(now)
        cls.otp_attempts[phone] = attempts
        if len(attempts) >= MAX_OTP_ATTEMPTS:
            cls.otp_locked_until[phone] = now + timedelta(minutes=OTP_LOCK_MINUTES)
        return len(attempts)

    @classmethod
    def is_locked(cls, phone: str) -> bool:
        return cls.otp_locked_until.get(phone, datetime.min.replace(tzinfo=UTC)) > cls._now()

    @classmethod
    def clear_attempts(cls, phone: str) -> None:
        cls.otp_attempts.pop(phone, None)
        cls.otp_locked_until.pop(phone, None)


class StaffAuthService:
    """Signed sessions for the staff portal.

    Approval endpoints historically accepted a bare ``approver_id`` as the
    bearer credential. That stays supported for the internal test suite, but the
    portal issues a signed token so an approver identity cannot be forged from
    the browser.
    """

    @classmethod
    def issue_session(cls, approver_id: str, role: str) -> tuple[str, str]:
        """Return ``(token, expires_at)`` for a verified staff member."""
        issued_at = AuthService._now()
        expires_at = issued_at + timedelta(minutes=STAFF_SESSION_TTL_MINUTES)
        header = AuthService._b64(b'{"alg":"HS256","typ":"JWT"}')
        payload = AuthService._b64(
            json.dumps(
                {
                    "approver_id": approver_id,
                    "role": role,
                    "issued_at": AuthService._iso(issued_at),
                    "expires_at": AuthService._iso(expires_at),
                },
                separators=(",", ":"),
            ).encode()
        )
        signing_input = f"{header}.{payload}"
        signature = AuthService._b64(hmac.new(STAFF_TOKEN_SECRET, signing_input.encode(), hashlib.sha256).digest())
        return f"{signing_input}.{signature}", AuthService._iso(expires_at)

    @classmethod
    def decode_session_token(cls, token: str) -> dict[str, Any]:
        try:
            header, payload, signature = token.split(".")
            if json.loads(AuthService._unb64(header)) != {"alg": "HS256", "typ": "JWT"}:
                raise ValueError("unsupported JWT header")
            expected = AuthService._b64(
                hmac.new(STAFF_TOKEN_SECRET, f"{header}.{payload}".encode(), hashlib.sha256).digest()
            )
            if not hmac.compare_digest(signature, expected):
                raise ValueError("invalid signature")
            result = json.loads(AuthService._unb64(payload))
            expires_at = datetime.fromisoformat(result["expires_at"].replace("Z", "+00:00"))
            if expires_at <= AuthService._now() or not result.get("approver_id"):
                raise ValueError("expired token")
            return result
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("invalid staff session token") from exc

    @classmethod
    def approver_id_from_token(cls, token: str) -> str | None:
        """Return the approver id behind a signed token, or None when unsigned."""
        try:
            return str(cls.decode_session_token(token)["approver_id"])
        except ValueError:
            return None
