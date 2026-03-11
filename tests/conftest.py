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


@pytest.fixture
def tenant(db_session):

    t = Tenant(
        platform_name="测试棋牌",
        platform_code="testqp",
        app_id="test_app",
        app_secret="test_secret",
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
        name="小游",
        gender="female",
        priority=1,
        is_active=True
    )

    db_session.add(a)
    db_session.commit()

    return a