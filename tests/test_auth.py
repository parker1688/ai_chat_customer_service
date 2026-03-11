from core.auth import generate_token, verify_token


def test_generate_token():

    token = generate_token(tenant_id=1)

    assert token is not None


def test_verify_token():

    token = generate_token(tenant_id=1)

    payload = verify_token(token)

    assert payload["tenant_id"] == 1


def test_invalid_token():

    payload = verify_token("invalidtoken")

    assert payload is None