from celery import shared_task
from celery.utils.log import get_task_logger

from utils.email import EmailSender
from extensions import db
from models.tenant import Tenant


logger = get_task_logger(__name__)

email_sender = EmailSender()


# ===================================
# 通用邮件发送任务
# ===================================

@shared_task(
    name="send_email_task",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3}
)
def send_email_task(self, to_email, subject, content):

    try:

        logger.info(f"Sending email to {to_email}")

        result = email_sender.send(
            to_email=to_email,
            subject=subject,
            content=content
        )

        return {
            "success": result,
            "email": to_email
        }

    except Exception as e:

        logger.error(f"Email send failed: {e}")

        raise


# ===================================
# 欢迎邮件
# ===================================

@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3}
)
def send_welcome_email(self, email, app_id, app_secret):

    try:

        logger.info(f"Sending welcome email to {email}")

        email_sender.send_welcome(
            email,
            app_id,
            app_secret
        )

        return {"success": True}

    except Exception as e:

        logger.error(f"Welcome email failed: {e}")

        raise


# ===================================
# 配额预警
# ===================================

@shared_task(bind=True)
def send_quota_warning(self, tenant_id, usage):

    try:

        tenant = db.session.get(Tenant, tenant_id)

        if not tenant:
            logger.error(f"Tenant not found: {tenant_id}")
            return

        logger.info(f"Sending quota warning to {tenant.contact_email}")

        email_sender.send_quota_warning(
            tenant.contact_email,
            usage
        )

        return {"success": True}

    except Exception as e:

        logger.error(f"Quota warning email failed: {e}")

        raise


# ===================================
# 报告邮件
# ===================================

@shared_task(bind=True)
def send_report_email(self, tenant_id, report_type):

    try:

        tenant = db.session.get(Tenant, tenant_id)

        if not tenant:
            logger.error(f"Tenant not found: {tenant_id}")
            return

        logger.info(f"Sending report email to {tenant.contact_email}")

        email_sender.send_report(
            tenant.contact_email,
            report_type
        )

        return {"success": True}

    except Exception as e:

        logger.error(f"Report email failed: {e}")

        raise