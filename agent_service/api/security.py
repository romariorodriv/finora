"""OAuth primitives compatible with existing Sarela session and PKCE formats."""
from base64 import b64encode, b64decode, urlsafe_b64encode
import hashlib
import hmac
import re
import secrets
from urllib.parse import urlencode

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def random_token():
    return secrets.token_urlsafe(32)


def valid_token(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", value) is not None


def matches(expected, value):
    return isinstance(expected, str) and isinstance(value, str) and hmac.compare_digest(expected, digest(value))


def challenge(verifier):
    return urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode().rstrip("=")


class Google:
    def __init__(self, settings):
        self.settings = settings
        self.cipher = AESGCM(hashlib.sha256(settings.encryption_key.encode()).digest())

    def encrypt(self, value):
        iv = secrets.token_bytes(12)
        return b64encode(iv + self.cipher.encrypt(iv, value.encode(), None)).decode()

    def decrypt(self, value):
        raw = b64decode(value, validate=True)
        return self.cipher.decrypt(raw[:12], raw[12:], None).decode()

    def authorization_url(self, state, nonce, verifier):
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": self.settings.google_client_id,
            "redirect_uri": self.settings.google_redirect, "response_type": "code",
            "scope": "openid email profile", "state": state, "nonce": nonce,
            "code_challenge_method": "S256", "code_challenge": challenge(verifier),
            "prompt": "select_account",
        })

    def identity(self, code, verifier, nonce_hash):
        from google.oauth2.id_token import verify_oauth2_token
        from google.auth.transport.requests import Request
        with httpx.Client(timeout=15, follow_redirects=False) as client:
            reply = client.post("https://oauth2.googleapis.com/token", data={
                "client_id": self.settings.google_client_id,
                "client_secret": self.settings.google_client_secret,
                "redirect_uri": self.settings.google_redirect,
                "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
            })
            reply.raise_for_status()
        class BoundedRequest(Request):
            def __call__(self, *args, **kwargs):
                kwargs["timeout"] = 10
                return super().__call__(*args, **kwargs)
        claims = verify_oauth2_token(reply.json()["id_token"], BoundedRequest(),
                                     self.settings.google_client_id)
        return validate_identity(claims, self.settings.google_client_id, nonce_hash)


def validate_identity(claims, client_id, nonce_hash):
    """Additional checks after Google library signature, audience and expiry verification."""
    subject, email = claims.get("sub"), claims.get("email")
    if (claims.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}
            or claims.get("aud") != client_id
            or claims.get("azp", client_id) != client_id
            or claims.get("email_verified") is not True
            or not isinstance(subject, str) or not subject.strip() or len(subject) > 255
            or not isinstance(email, str) or len(email) > 254
            or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
            or not matches(nonce_hash, claims.get("nonce"))):
        raise ValueError("Invalid Google identity")
    name = claims.get("name")
    return subject, email.lower(), name[:255] if isinstance(name, str) and name.strip() else "Tu cuenta"
