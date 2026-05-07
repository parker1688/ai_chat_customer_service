from datetime import time as dtime
import pytest
from app import create_app
from extensions import db
from models.tenant import Tenant
from models.admin import Admin
from models.agent import Agent


@pytest.fixture(scope="session")
def app():

    app = create_app("testing")

    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db_session(app):

    with app.app_context():
        yield db.session
        db.session.rollback()
        # 清空所有表，确保测试间完全隔离
        for table in reversed(db.metadata.sorted_tables):
            db.session.execute(table.delete())
        db.session.commit()


@pytest.fixture
def tenant(db_session):

    t = Tenant(
        platform_name="测试棋牌",
        platform_code="testqp",
        contact_name="测试联系人",
        app_id="test_app",
        app_secret="test_secret",
        merchant_no="MC_TEST_001",
        api_key="apikey_test_001",
        status=1,
        daily_quota=1000
    )

    db_session.add(t)
    db_session.commit()

    return t


@pytest.fixture
def admin(db_session):

    a = Admin(
        username="admin",
        role="super_admin",
        status=1
    )

    a.set_password("123456")

    db_session.add(a)
    db_session.commit()

    return a


@pytest.fixture
def agent(db_session, tenant):

    a = Agent(
        tenant_id=tenant.id,
        username="agent_fixture",
        nickname="小游",
        gender="female",
        priority=1,
        status=1,
        active_time_start=dtime(0, 0),
        active_time_end=dtime(23, 59)
    )
    a.set_password("123456")

    db_session.add(a)
    db_session.commit()

    return a