import random
import uuid
from locust import HttpUser, task, between


QUESTIONS = [
    "怎么充值",
    "怎么提现",
    "充值不到账怎么办",
    "怎么联系客服",
    "有什么活动",
    "VIP有什么优惠",
    "充值最低多少",
]


def random_user():
    return f"user_{random.randint(1000,9999)}"


def random_question():
    return random.choice(QUESTIONS)


def random_rating():
    return random.randint(1,5)


class ChatUser(HttpUser):

    wait_time = between(1, 3)

    token = None
    session_id = None
    conversation_id = None

    # =========================
    # 初始化
    # =========================

    def on_start(self):

        response = self.client.post(
            "/v1/auth/token",
            json={
                "app_id": "test_app",
                "app_secret": "test_secret"
            }
        )

        if response.status_code == 200:

            data = response.json()

            self.token = data["access_token"]

        self.session_id = f"sess_{uuid.uuid4().hex[:8]}"


    # =========================
    # 发送消息
    # =========================

    @task(3)
    def send_message(self):

        user_id = random_user()

        payload = {
            "user_id": user_id,
            "question": random_question(),
            "session_id": self.session_id
        }

        with self.client.post(
            "/v1/chat",
            headers={
                "Authorization": f"Bearer {self.token}"
            },
            json=payload,
            catch_response=True
        ) as response:

            if response.status_code != 200:

                response.failure("API status error")

                return

            data = response.json()

            if "answer" not in data:

                response.failure("Missing answer")

            else:

                self.conversation_id = data.get("conversation_id")

                response.success()


    # =========================
    # 提交反馈
    # =========================

    @task(1)
    def submit_feedback(self):

        if not self.conversation_id:
            return

        payload = {
            "conversation_id": self.conversation_id,
            "rating": random_rating(),
            "feedback": "自动化测试反馈",
            "resolved": True
        }

        self.client.post(
            "/v1/feedback",
            headers={
                "Authorization": f"Bearer {self.token}"
            },
            json=payload
        )


    # =========================
    # 获取历史
    # =========================

    @task(1)
    def get_history(self):

        user_id = random_user()

        self.client.get(
            "/v1/history",
            headers={
                "Authorization": f"Bearer {self.token}"
            },
            params={
                "user_id": user_id,
                "limit": 10
            }
        )


    # =========================
    # 切换客服
    # =========================

    @task(1)
    def switch_agent(self):

        payload = {
            "session_id": self.session_id,
            "preferred_style": "专业型"
        }

        self.client.post(
            "/v1/chat/switch_agent",
            headers={
                "Authorization": f"Bearer {self.token}"
            },
            json=payload
        )