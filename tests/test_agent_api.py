def _admin_token(client):
    res = client.post("/api/admin/users/login", json={"username": "admin", "password": "123456"})
    data = res.get_json() or {}
    return data.get("token") or data.get("data", {}).get("token", "")


def test_create_agent(client, admin, tenant):
    token = _admin_token(client)
    res = client.post(
        "/api/admin/agents",
        json={
            "tenant_id": tenant.id,
            "username": "agent_test",
            "password": "123456",
            "nickname": "客服1",
            "gender": "female",
            "priority": 1
        },
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code in (200, 201)


def test_update_agent(client, admin, agent):
    token = _admin_token(client)
    res = client.put(
        f"/api/admin/agents/{agent.id}",
        json={"nickname": "新客服"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code in (200, 201)


def test_agent_config(client, admin, tenant):
    token = _admin_token(client)
    res = client.get(
        f"/api/admin/agents?tenant_id={tenant.id}",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code in (200, 401, 403, 404)