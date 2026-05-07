from services.tenant_service import TenantService


def test_create_tenant(app, db_session):
    with app.app_context():
        svc = TenantService()
        data = {
            "platform_name": "新棋牌",
            "platform_code": "newqp",
            "contact_name": "联系人",
            "contact_email": "test@test.com"
        }
        tenant = svc.create(data, created_by=1)
        assert tenant.id is not None
        assert tenant.platform_name == "新棋牌"


def test_verify_credentials(app, tenant):
    with app.app_context():
        svc = TenantService()
        result = svc.verify_credentials(tenant.app_id, tenant.app_secret)
        assert result.id == tenant.id


def test_check_quota(app, tenant):
    with app.app_context():
        svc = TenantService()
        ok = svc.check_quota(tenant.id)
        assert ok is True


def test_freeze_tenant(app, tenant):
    with app.app_context():
        svc = TenantService()
        result = svc.freeze(tenant.id)
        assert result.status == 2