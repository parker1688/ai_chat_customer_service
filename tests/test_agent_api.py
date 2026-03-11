def test_create_agent(client, tenant):

    res = client.post(
        f"/admin/tenants/{tenant.id}/agents",
        json={
            "name": "客服1",
            "gender": "female",
            "priority": 1
        }
    )

    assert res.status_code == 200


def test_update_agent(client, agent):

    res = client.put(
        f"/admin/agents/{agent.id}",
        json={
            "name": "新客服"
        }
    )

    assert res.status_code == 200


def test_agent_config(client, tenant):

    res = client.get(
        f"/admin/tenants/{tenant.id}/agent-config"
    )

    assert res.status_code == 200