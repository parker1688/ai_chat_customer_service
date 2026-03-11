import json
from unittest.mock import patch


def get_token(client):

    res = client.post(
        "/v1/auth/token",
        json={
            "app_id": "test_app",
            "app_secret": "test_secret"
        }
    )

    data = res.get_json()

    return data["access_token"]


@patch("core.doubao.DoubaoService.chat_completion")
def test_send_message(mock_ai, client, tenant):

    mock_ai.return_value = "充值请点击钱包"

    token = get_token(client)

    res = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "user_id": "player1001",
            "question": "怎么充值"
        }
    )

    assert res.status_code == 200

    data = res.get_json()

    assert "answer" in data
    assert data["intent"] == "recharge"


def test_missing_params(client):

    res = client.post(
        "/v1/chat",
        json={}
    )

    assert res.status_code == 400


def test_invalid_token(client):

    res = client.post(
        "/v1/chat",
        headers={"Authorization": "Bearer invalidtoken"},
        json={
            "user_id": "player1",
            "question": "充值"
        }
    )

    assert res.status_code == 401


def test_quota_exceeded(client, tenant):

    tenant.daily_quota = 0

    token = get_token(client)

    res = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "user_id": "player1",
            "question": "充值"
        }
    )

    assert res.status_code == 403


def test_feedback(client):

    res = client.post(
        "/v1/feedback",
        json={
            "conversation_id": "conv_1",
            "rating": 5,
            "feedback": "很好",
            "resolved": True
        }
    )

    assert res.status_code == 200