from celery import shared_task
from celery.utils.log import get_task_logger

from services.billing_service import BillingService
from services.tenant_service import TenantService

logger = get_task_logger(__name__)

billing_service = BillingService()
tenant_service = TenantService()


# ===================================
# 记录API调用
# ===================================

@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3}
)
def record_api_call(self, tenant_id, tokens, cost):

    try:

        billing_service.record_api_call(
            tenant_id,
            tokens,
            cost
        )

    except Exception as e:

        logger.error(e)
        raise


# ===================================
# 检查配额
# ===================================

@shared_task(bind=True)
def check_quota(self):

    try:

        tenants = tenant_service.get_near_limit_tenants(0.8)

        for tenant in tenants:

            usage = tenant_service.get_usage(tenant.id)

            send_quota_warning.delay(tenant.id, usage)

    except Exception as e:

        logger.error(e)
        raise


# ===================================
# 生成账单
# ===================================

@shared_task(bind=True)
def generate_invoice(self):

    try:

        billing_service.generate_monthly_invoice()

        logger.info("invoice generated")

    except Exception as e:

        logger.error(e)
        raise


# ===================================
# 配额预警
# ===================================

@shared_task(bind=True)
def send_quota_warning(self, tenant_id, usage):

    try:

        billing_service.send_quota_warning(
            tenant_id,
            usage
        )

    except Exception as e:

        logger.error(e)
        raise