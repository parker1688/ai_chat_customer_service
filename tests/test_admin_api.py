def admin_token(client):

    res = client.post(
        "/admin/login",
        json={
            "username": "admin",
            "password": "123456"
        }
    )

    return res.get_json()["token"]


def test_create_tenant(client):

    token = admin_token(client)

    res = client.post(
        "/admin/tenants",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "platform_name": "新棋牌",
            "platform_code": "newqp",
            "contact_email": "test@test.com"
        }
    )

    assert res.status_code == 200


def test_list_tenants(client):

    token = admin_token(client)

    res = client.get(
        "/admin/tenants",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert res.status_code == 200


def test_freeze_tenant(client, tenant):

    token = admin_token(client)

    res = client.post(
        f"/admin/tenants/{tenant.id}/freeze",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert res.status_code == 200


def test_reset_secret(client, tenant):

    token = admin_token(client)

    res = client.post(
        f"/admin/tenants/{tenant.id}/reset-secret",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert res.status_code == 200