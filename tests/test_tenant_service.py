from services.tenant_service import TenantService


def test_create_tenant(db_session):

    data = {
        "platform_name": "新棋牌",
        "platform_code": "newqp",
        "contact_email": "test@test.com"
    }

    tenant = TenantService.create(data, created_by=1)

    assert tenant.id is not None
    assert tenant.platform_name == "新棋牌"


def test_verify_credentials(tenant):

    result = TenantService.verify_credentials(
        tenant.app_id,
        tenant.app_secret
    )

    assert result.id == tenant.id


def test_check_quota(tenant):

    ok = TenantService.check_quota(tenant.id)

    assert ok is True


def test_freeze_tenant(tenant):

    TenantService.freeze(tenant.id)

    assert tenant.status == 2