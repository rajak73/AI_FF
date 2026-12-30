import pytest

from app.services.oauth_service import GoogleTokenError, verify_google_id_token


def test_google_sign_in_is_refused_plainly_without_a_client_id(settings):
    # google-auth would still reject the token ("wrong audience"); say what is actually wrong.
    unset = settings.model_copy(update={"google_client_id": ""})
    with pytest.raises(GoogleTokenError, match="not set up on this server"):
        verify_google_id_token("any-token", unset)
