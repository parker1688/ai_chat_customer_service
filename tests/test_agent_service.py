from services.agent_service import AgentService


def test_create_agent(app, db_session, tenant):
    with app.app_context():
        svc = AgentService()
        data = {
            "tenant_id": tenant.id,
            "username": "agent_test",
            "password": "123456",
            "nickname": "客服1",
            "gender": "female",
            "priority": 1
        }
        agent = svc.create_agent(data, created_by=1)
        assert agent.id is not None
        assert agent.nickname == "客服1"


def test_select_by_time(app, tenant, agent):
    with app.app_context():
        svc = AgentService()
        result = svc.select_by_time(tenant.id)
        assert result is not None
        assert result.id == agent.id


def test_select_random(app, tenant, agent):
    with app.app_context():
        svc = AgentService()
        result = svc.select_random(tenant.id)
        assert result.id == agent.id