def admin_token(client, admin):
    res = client.post(
        "/api/admin/users/login",
        json={
            "username": "admin",
            "password": "123456"
        }
    )
    data = res.get_json() or {}
    return data.get("token") or data.get("data", {}).get("token", "")


def test_create_tenant(client, admin):
    token = admin_token(client, admin)
    res = client.post(
        "/api/admin/tenants",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "platform_name": "新棋牌",
            "platform_code": "newqp",
            "contact_name": "联系人",
            "contact_email": "test@test.com"
        }
    )
    assert res.status_code in (200, 201)


def test_list_tenants(client, admin):
    token = admin_token(client, admin)
    res = client.get(
        "/api/admin/tenants",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200


def test_freeze_tenant(client, admin, tenant):
    token = admin_token(client, admin)
    res = client.post(
        f"/api/admin/tenants/{tenant.id}/freeze",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200


def test_reset_secret(client, admin, tenant):
    token = admin_token(client, admin)
    res = client.post(
        f"/api/admin/tenants/{tenant.id}/reset-secret",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200