"""Dashboard user identity verification.

``firebase`` mode verifies Firebase Auth / Identity Platform ID tokens server-side.
``dev`` mode (local/test only) accepts HS256 tokens minted by ``/v1/auth/dev-login``.
The verified subject + email are mapped to a ``users`` row; organization access is
always resolved from ``memberships``, never from client-supplied headers.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

import jwt

from ..config import Settings


@dataclass(frozen=True)
class VerifiedIdentity:
    subject: str
    email: str
    email_verified: bool
    name: str | None = None


class IdentityError(Exception):
    pass


class IdentityVerifier(Protocol):
    def verify(self, token: str) -> VerifiedIdentity: ...


class DevIdentityVerifier:
    ISSUER = "agentcontrol-dev"

    def __init__(self, secret: str) -> None:
        self._secret = secret

    def mint(self, email: str, ttl_s: int = 12 * 3600) -> str:
        now = int(time.time())
        return jwt.encode(
            {"iss": self.ISSUER, "sub": f"dev:{email.lower()}", "email": email.lower(),
             "email_verified": True, "iat": now, "exp": now + ttl_s},
            self._secret, algorithm="HS256",
        )

    def verify(self, token: str) -> VerifiedIdentity:
        try:
            claims = jwt.decode(token, self._secret, algorithms=["HS256"], issuer=self.ISSUER)
        except jwt.PyJWTError as exc:
            raise IdentityError("invalid token") from exc
        return VerifiedIdentity(subject=claims["sub"], email=claims["email"], email_verified=True)


class FirebaseIdentityVerifier:
    def __init__(self, project_id: str | None) -> None:
        import firebase_admin  # type: ignore[import-not-found]
        from firebase_admin import auth  # type: ignore[import-not-found]

        if not firebase_admin._apps:
            firebase_admin.initialize_app(options={"projectId": project_id} if project_id else None)
        self._auth = auth

    def verify(self, token: str) -> VerifiedIdentity:
        try:
            claims = self._auth.verify_id_token(token, check_revoked=False)
        except Exception as exc:  # noqa: BLE001 - firebase raises many types
            raise IdentityError("invalid token") from exc
        email = claims.get("email")
        if not email:
            raise IdentityError("token has no email")
        return VerifiedIdentity(subject=f"firebase:{claims['uid']}", email=email.lower(),
                                email_verified=bool(claims.get("email_verified")), name=claims.get("name"))


def build_verifier(settings: Settings) -> IdentityVerifier:
    if settings.auth_mode == "firebase":
        return FirebaseIdentityVerifier(settings.firebase_project_id)
    return DevIdentityVerifier(settings.dev_auth_secret)
