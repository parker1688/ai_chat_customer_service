import pytest
from core.auth import generate_token, verify_token


def test_generate_token(app):
    with app.app_context():
        token = generate_token(tenant_id=1)
        assert token is not None


def test_verify_token(app):
    with app.app_context():
        token = generate_token(tenant_id=1)
        payload = verify_token(token)
        assert payload["tenant_id"] == 1


def test_invalid_token(app):
    from core.auth import AuthError
    with app.app_context():
        with pytest.raises(AuthError):
            verify_token("invalidtoken")