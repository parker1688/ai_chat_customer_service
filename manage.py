from flask.cli import FlaskGroup
from app import create_app
from extensions import db

app = create_app()

cli = FlaskGroup(create_app=create_app)


@cli.command("create-admin")
def create_admin():
    from models.admin import Admin

    admin = Admin(username="admin")
    admin.set_password("admin123")

    db.session.add(admin)
    db.session.commit()

    print("Admin created")


@cli.command("create-test-data")
def create_test_data():

    from models.tenant import Tenant

    tenant = Tenant(
        platform_name="测试平台",
        platform_code="test",
        plan_type="free",
        daily_quota=1000,
        status=1
    )

    db.session.add(tenant)
    db.session.commit()

    print("Test data created")


if __name__ == "__main__":
    cli()