import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart


class EmailSender:
    """
    邮件发送服务
    """

    def __init__(
        self,
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        username="no-reply@example.com",
        password="password"
    ):
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.username = username
        self.password = password

    # ==============================
    # 通用发送
    # ==============================

    def send(self, to_email, subject, content):

        msg = MIMEMultipart()
        msg["From"] = self.username
        msg["To"] = to_email
        msg["Subject"] = subject

        msg.attach(MIMEText(content, "plain"))

        try:

            server = smtplib.SMTP(self.smtp_host, self.smtp_port)
            server.starttls()

            if self.password:
                server.login(self.username, self.password)

            server.sendmail(self.username, to_email, msg.as_string())

            server.quit()

            print(f"Email sent to {to_email}")

            return True

        except Exception as e:

            print(f"Email send failed: {e}")

            return False

    # ==============================
    # 欢迎邮件
    # ==============================

    def send_welcome(self, email, app_id, app_secret):

        subject = "Welcome to AI Chat Platform"

        content = f"""
Welcome!

Your account has been created successfully.

App ID: {app_id}
App Secret: {app_secret}

Please keep your credentials secure.

AI Chat Team
"""

        return self.send(email, subject, content)

    # ==============================
    # 配额预警
    # ==============================

    def send_quota_warning(self, email, usage):

        subject = "AI Chat Usage Warning"

        content = f"""
Your AI usage is reaching the limit.

Current usage: {usage}

Please upgrade your plan if necessary.
"""

        return self.send(email, subject, content)

    # ==============================
    # 报告邮件
    # ==============================

    def send_report(self, email, report_type):

        subject = "AI Chat Usage Report"

        content = f"""
Your {report_type} report is ready.

Please login to the dashboard to view details.
"""

        return self.send(email, subject, content)