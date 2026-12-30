from dataclasses import dataclass

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.core.config import Settings


@dataclass
class GoogleIdentity:
    email: str
    sub: str
    email_verified: bool


class GoogleTokenError(Exception):
    pass


def verify_google_id_token(token: str, settings: Settings) -> GoogleIdentity:
    if not settings.google_client_id:
        raise GoogleTokenError("Google sign-in is not set up on this server.")
    try:
        payload = google_id_token.verify_oauth2_token(
            token, google_requests.Request(), settings.google_client_id
        )
    except ValueError as exc:
        raise GoogleTokenError(str(exc)) from exc

    if not payload.get("email_verified", False):
        raise GoogleTokenError("Google account email is not verified.")

    return GoogleIdentity(
        email=payload["email"], sub=payload["sub"], email_verified=True
    )
