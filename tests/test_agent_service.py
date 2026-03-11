from services.agent_service import AgentService


def test_create_agent(db_session, tenant):

    data = {
        "name": "客服1",
        "gender": "female",
        "priority": 1
    }

    agent = AgentService.create_agent(tenant.id, data)

    assert agent.id is not None
    assert agent.name == "客服1"


def test_select_by_time(tenant, agent):

    result = AgentService.select_by_time(tenant.id)

    assert result is not None
    assert result.id == agent.id


def test_select_random(tenant, agent):

    result = AgentService.select_random(tenant.id)

    assert result.id == agent.id