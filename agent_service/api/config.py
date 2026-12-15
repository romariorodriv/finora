"""Reuse the production environment and schema without creating any tables."""
from dataclasses import dataclass, field
import os
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    db_url: str = field(repr=False)
    db_user: str = field(repr=False)
    db_password: str = field(repr=False)
    frontend: str
    google_client_id: str
    google_client_secret: str = field(repr=False)
    google_redirect: str
    encryption_key: str = field(repr=False)
    secure_cookies: bool = True

    @classmethod
    def from_env(cls):
        return cls(
            os.environ["DB_URL"].removeprefix("jdbc:"),
            os.environ["DB_USERNAME"], os.environ["DB_PASSWORD"],
            os.environ["FRONTEND_BASE_URL"].rstrip("/"),
            os.environ["GOOGLE_CLIENT_ID"], os.environ["GOOGLE_CLIENT_SECRET"],
            os.environ["GOOGLE_LOGIN_REDIRECT_URI"], os.environ["TOKEN_ENCRYPTION_KEY"],
            os.getenv("SARELA_INSECURE_LOCAL_COOKIES") != "1",
        )

    def __post_init__(self):
        for value in (self.frontend, self.google_redirect):
            parsed = urlsplit(value)
            if (not parsed.hostname or parsed.username or parsed.password or
                    (not self.secure_cookies and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}) or
                    (parsed.scheme != "https" and
                     not (not self.secure_cookies and parsed.scheme == "http" and
                          parsed.hostname in {"localhost", "127.0.0.1", "::1"}))):
                raise ValueError("Invalid frontend or Google redirect origin")
        frontend = urlsplit(self.frontend)
        if frontend.path or frontend.query or frontend.fragment:
            raise ValueError("FRONTEND_BASE_URL must be an origin")
        if not self.db_url.startswith(("postgresql://", "postgres://")):
            raise ValueError("PostgreSQL URL required")
        if not all((self.google_client_id, self.google_client_secret, self.encryption_key)):
            raise ValueError("Google credentials and encryption key required")

    def cookie(self, name):
        return ("__Host-" if self.secure_cookies else "") + "sarela_" + name
