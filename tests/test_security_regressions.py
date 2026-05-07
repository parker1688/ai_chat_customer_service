import base64
import hashlib
import hmac
import io
import json
import time
from datetime import datetime, timedelta

from openpyxl import Workbook

from core.auth import generate_token
from core.auth import generate_admin_token
from core.cache import get_stats_cache_version, bump_stats_cache_version
from api.admin import learning as learning_api
from models.knowledge_base import KnowledgeBase
from models.operation_log import OperationLog
from models.learning_task import LearningTask
from models.learning_sample import LearningSample
from models.conversation import Conversation
from models.tenant import Tenant
from models.tenant import TenantConfig
from models.agent import Agent, TenantAgentConfig
from models.user import User
from models.user_token import UserToken
from core.learner.optimizer import ResponseOptimizer
from services.learning_service import LearningService
from services.agent_service import AgentService
from services.knowledge_service import KnowledgeService
import services.rule_engine_handlers as rule_handlers
from api.v1 import user_chat as user_chat_api
from api.v1 import tenant_users as tenant_users_api
from extensions import redis_client
from core.learner.analyzer import SampleAnalyzer


def _make_png_bytes(width=256, height=256):
    # 仅用于尺寸解析测试：构造最小 PNG 头并写入 IHDR 宽高字段。
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x06\x00\x00\x00"
        + b"\x00\x00\x00\x00"
    )


def _create_tenant_token(app, tenant_id):
    with app.app_context():
        return generate_token(tenant_id)


def _create_admin_token(app, admin_id, role="super_admin"):
    with app.app_context():
        return generate_admin_token(admin_id, role=role)


def _create_user_conversation_token(db_session, tenant):
    user = User(
        tenant_id=tenant.id,
        user_id=f"u-{tenant.id}",
        original_user_id=f"u-{tenant.id}",
        nickname="u",
        status="active",
    )
    db_session.add(user)
    db_session.flush()

    conversation = Conversation(
        id=int(time.time() * 1000000),
        tenant_id=tenant.id,
        user_id=user.user_id,
        status="active",
        last_user_activity=datetime.utcnow(),
    )
    db_session.add(conversation)
    db_session.flush()

    user_token = UserToken(user_id=user.id, conversation_id=conversation.id)
    db_session.add(user_token)
    db_session.commit()

    return user, conversation, user_token


def test_avatar_data_uri_requires_256_square():
    from api.admin.system import _validate_avatar_data_uri

    ok_png = _make_png_bytes(256, 256)
    ok_uri = "data:image/png;base64," + base64.b64encode(ok_png).decode("ascii")
    is_ok, err = _validate_avatar_data_uri(ok_uri)
    assert is_ok is True
    assert err is None

    bad_png = _make_png_bytes(128, 256)
    bad_uri = "data:image/png;base64," + base64.b64encode(bad_png).decode("ascii")
    is_ok, err = _validate_avatar_data_uri(bad_uri)
    assert is_ok is False
    assert err == "avatar_size_must_be_256x256"


def test_require_auth_invalid_token_message_is_sanitized(client):
    res = client.post(
        "/api/v1/auth/user/login",
        headers={"Authorization": "Bearer invalid.token.value"},
        json={"openid": "u1"},
    )
    body = res.get_json() or {}
    assert res.status_code == 401
    assert body.get("message") == "invalid_token"


def test_upload_rejects_oversized_file(client, db_session, tenant):
    _, conversation, user_token = _create_user_conversation_token(db_session, tenant)

    oversized = io.BytesIO(b"a" * (10 * 1024 * 1024 + 1))
    res = client.post(
        "/api/v1/chat/upload",
        headers={"X-Conversation-Token": user_token.token},
        data={
            "conversation_id": str(conversation.id),
            "type": "file",
            "file": (oversized, "big.txt"),
        },
        content_type="multipart/form-data",
    )
    body = res.get_json() or {}
    assert res.status_code == 400
    assert "File too large" in (body.get("message") or "")


def test_upload_returns_correct_size(client, db_session, tenant):
    _, conversation, user_token = _create_user_conversation_token(db_session, tenant)

    payload = b"hello-world"
    res = client.post(
        "/api/v1/chat/upload",
        headers={"X-Conversation-Token": user_token.token},
        data={
            "conversation_id": str(conversation.id),
            "type": "file",
            "file": (io.BytesIO(payload), "ok.txt"),
        },
        content_type="multipart/form-data",
    )
    body = res.get_json() or {}
    assert res.status_code == 200
    assert body.get("code") == 0
    assert body.get("data", {}).get("size") == len(payload)


def test_logout_rejects_cross_tenant_token(client, app, db_session, tenant):
    _, _, user_token = _create_user_conversation_token(db_session, tenant)

    other_tenant = Tenant(
        platform_name="另一个平台",
        platform_code="otherqp",
        contact_name="other",
        app_id="other_app",
        app_secret="other_secret",
        merchant_no="MC_OTHER_001",
        api_key="apikey_other_001",
        status=1,
        daily_quota=1000,
    )
    db_session.add(other_tenant)
    db_session.commit()

    other_tenant_token = _create_tenant_token(app, other_tenant.id)

    res = client.post(
        "/api/v1/auth/user/logout",
        headers={"Authorization": f"Bearer {other_tenant_token}"},
        json={"token": user_token.token},
    )
    body = res.get_json() or {}
    assert res.status_code == 401
    assert body.get("message") == "Invalid token"


def test_health_ready_endpoint(client):
    res = client.get("/health/ready")
    body = res.get_json() or {}
    assert res.status_code == 200
    assert body.get("status") == "ready"
    assert isinstance(body.get("dependencies"), dict)
    assert body.get("dependencies", {}).get("db") is True


def test_health_contract(client):
    res = client.get("/health")
    body = res.get_json() or {}
    assert res.status_code == 200
    assert body.get("status") == "ok"
    assert body.get("service") == "ai-chat-customer-service"
    assert isinstance(body.get("version"), str)


def test_missing_token_contract(client):
    res = client.post("/api/v1/auth/user/login", json={"openid": "u1"})
    body = res.get_json() or {}
    assert res.status_code == 401
    assert body.get("code") == 401
    assert body.get("message") == "missing_token"


def test_layered_rate_limit_algorithm(app):
    from core.rate_limit import _local_bucket, check_layered_rate_limit

    _local_bucket.clear()
    with app.app_context():
        allowed1, retry1 = check_layered_rate_limit(
            tenant_id=1,
            endpoint="unit_test_endpoint",
            total_limit_per_minute=100,
            endpoint_limit_per_minute=1,
        )
        allowed2, retry2 = check_layered_rate_limit(
            tenant_id=1,
            endpoint="unit_test_endpoint",
            total_limit_per_minute=100,
            endpoint_limit_per_minute=1,
        )

    assert allowed1 is True
    assert retry1 == 0
    assert allowed2 is False
    assert retry2 > 0


def test_layered_rate_limit_returns_429(app):
    from middleware.auth import _rate_limit_error

    with app.app_context():
        response = _rate_limit_error(3)
        body = response.get_json() or {}

    assert response.status_code == 429
    assert body.get("code") == 429
    assert body.get("message") == "rate_limited"
    assert body.get("data", {}).get("retry_after") == 3
    assert response.headers.get("Retry-After") == "3"


def test_knowledge_import_idempotency_key(client, app, db_session, tenant, admin):
    admin_token = _create_admin_token(app, admin.id)
    headers = {
        "Authorization": f"Bearer {admin_token}",
        "X-Idempotency-Key": "import-key-001",
    }

    line = "recharge||充值不到账怎么办||请提供订单号，我们会尽快核查处理结果||充值,到账\n"

    first = client.post(
        "/api/admin/knowledge/import",
        headers=headers,
        data={
            "tenant_id": str(tenant.id),
            "file": (io.BytesIO(line.encode("utf-8")), "import.txt"),
        },
        content_type="multipart/form-data",
    )
    first_body = first.get_json() or {}
    assert first.status_code == 200
    assert first_body.get("code") == 0
    assert first_body.get("data", {}).get("success_count") == 1

    second = client.post(
        "/api/admin/knowledge/import",
        headers=headers,
        data={
            "tenant_id": str(tenant.id),
            "file": (io.BytesIO(line.encode("utf-8")), "import.txt"),
        },
        content_type="multipart/form-data",
    )
    second_body = second.get_json() or {}
    assert second.status_code == 200
    assert second_body.get("code") == 0
    assert second_body.get("data", {}).get("success_count") == 1

    count = db_session.query(KnowledgeBase).filter_by(tenant_id=tenant.id, category="recharge").count()
    assert count == 1


def test_knowledge_service_prefers_multimodal_with_image_url(monkeypatch):
    service = KnowledgeService()
    calls = {"mm": 0, "text": 0}

    def _fake_mm(text, image_url):
        calls["mm"] += 1
        return [0.1] * 1536

    def _fake_text(text):
        calls["text"] += 1
        return [0.2] * 1536

    monkeypatch.setattr(service.embedding_service, "embed_multimodal", _fake_mm)
    monkeypatch.setattr(service.embedding_service, "embed", _fake_text)

    vec = service._generate_embedding({
        "content": "图文测试",
        "image_url": "https://example.com/a.jpg",
    })

    assert vec is not None
    assert len(vec) == 1536
    assert calls["mm"] == 1
    assert calls["text"] == 0


def test_admin_create_knowledge_accepts_image_url_for_embedding(client, app, db_session, tenant, admin, monkeypatch):
    from api.admin import knowledge as knowledge_api

    seen = {"image_url": None}

    def _fake_generate_embedding(data):
        seen["image_url"] = data.get("image_url")
        return [0.3] * 1536

    monkeypatch.setattr(knowledge_api.knowledge_service, "_generate_embedding", _fake_generate_embedding)

    admin_token = _create_admin_token(app, admin.id)
    payload = {
        "tenant_id": tenant.id,
        "category": "image_faq",
        "response": "请参考图片说明",
        "content": "如何根据图示完成操作",
        "image_url": "https://example.com/guide.jpg",
    }

    res = client.post(
        "/api/admin/knowledge",
        headers={"Authorization": f"Bearer {admin_token}"},
        json=payload,
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert seen["image_url"] == payload["image_url"]


def test_high_risk_sample_requires_manual_review_for_auto_apply(db_session, tenant):
    sample = LearningSample(
        tenant_id=tenant.id,
        question="提现多久到账？",
        answer="不清楚。",
        source="ai",
        intent="withdraw",
        user_level="risk",
        issues=["missing_info"],
    )

    optimizer = ResponseOptimizer(tenant.id)
    result = {
        "quality_score": 0.99,
        "improvement": 0.2,
    }

    assert optimizer._should_auto_apply(sample, result, min_improvement=0.1) is False


def test_learning_optimizer_tracks_unrelated_topic_guardrail_summary(db_session, tenant):
    sample = LearningSample(
        id=204,
        tenant_id=tenant.id,
        question="游戏进不去怎么办？",
        question_hash=hashlib.md5("游戏进不去怎么办？".encode("utf-8")).hexdigest(),
        answer="您好，当前无法进入游戏通常是网络波动或缓存异常导致，建议您先切换网络，再清理缓存后重新进入尝试。",
        source="ai",
        intent="game_rule",
        user_rating=1,
        status="pending",
        issues=["irrelevant", "missing_info"],
    )
    db_session.add(sample)
    db_session.commit()

    optimizer = ResponseOptimizer(tenant.id)
    results = optimizer.batch_optimize([sample], auto_apply=False)

    assert results == []
    assert optimizer.last_batch_summary["optimized_samples"] == 0
    assert optimizer.last_batch_summary["skipped_samples"] == 1
    assert optimizer.last_batch_summary["skip_reasons"]["unrelated_topic_injection"] == 1
    assert optimizer.last_batch_summary["skip_examples"]["unrelated_topic_injection"] == [sample.id]


def test_learning_batch_rollback_restores_previous_answer(client, app, db_session, tenant, admin):
    admin_token = _create_admin_token(app, admin.id)

    sample = LearningSample(
        tenant_id=tenant.id,
        question="提现多久到账？",
        answer="通常 24 小时内到账。",
        source="ai",
        intent="withdraw",
        status="applied",
        optimized_answer="实时到账，秒到。",
    )
    db_session.add(sample)
    db_session.flush()

    kb = KnowledgeBase(
        tenant_id=tenant.id,
        category="withdraw",
        keywords="提现,到账",
        title=sample.question,
        content=sample.question,
        response="实时到账，秒到。",
        is_active=True,
    )
    db_session.add(kb)
    db_session.flush()

    batch_id = "auto-test-rollback-batch"
    sample.extra_data = {
        "apply_source": "auto",
        "apply_batch_id": batch_id,
        "knowledge_id": kb.id,
        "rollback_snapshot": {
            "mode": "update",
            "knowledge_id": kb.id,
            "previous_title": sample.question,
            "previous_content": sample.question,
            "previous_response": "通常 24 小时内到账。",
            "previous_keywords": "提现,到账",
            "previous_is_active": True,
            "new_response": "实时到账，秒到。",
        },
    }
    db_session.commit()

    res = client.post(
        "/api/admin/learning/rollback/batch",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "tenant_id": tenant.id,
            "apply_batch_id": batch_id,
        },
    )
    body = res.get_json() or {}

    db_session.refresh(sample)
    db_session.refresh(kb)

    assert res.status_code == 200
    assert body.get("code") == 0
    data = body.get("data") or {}
    assert data.get("rolled_back") == 1
    assert sample.status == "optimized"
    assert kb.response == "通常 24 小时内到账。"


def test_learning_batch_rollback_writes_audit_log(client, app, db_session, tenant, admin):
    admin_token = _create_admin_token(app, admin.id)

    res = client.post(
        "/api/admin/learning/rollback/batch",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "tenant_id": tenant.id,
            "apply_batch_id": "non-existent-batch",
            "dry_run": True,
        },
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    data = body.get("data") or {}
    assert data.get("target_count") == 0
    assert data.get("audit_log_id")

    log = db_session.get(OperationLog, data.get("audit_log_id"))
    assert log is not None
    assert log.module == "learning"
    assert log.action == "rollback_batch"


def test_learning_policy_rollback_restores_previous_policy(client, app, db_session, tenant, admin):
    admin_token = _create_admin_token(app, admin.id)

    policy_v1 = {
        "llm_candidate_enabled": False,
        "auto_apply_enabled": True,
        "auto_apply_base_quality": 0.88,
        "auto_apply_high_risk_quality": 0.92,
    }
    res_v1 = client.put(
        "/api/admin/learning/policy",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"tenant_id": tenant.id, "policy": policy_v1},
    )
    assert res_v1.status_code == 200
    assert (res_v1.get_json() or {}).get("code") == 0

    policy_v2 = {
        "llm_candidate_enabled": True,
        "auto_apply_enabled": False,
        "auto_apply_base_quality": 0.75,
        "auto_apply_high_risk_quality": 0.86,
    }
    res_v2 = client.put(
        "/api/admin/learning/policy",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"tenant_id": tenant.id, "policy": policy_v2},
    )
    assert res_v2.status_code == 200
    assert (res_v2.get_json() or {}).get("code") == 0

    rollback_res = client.post(
        "/api/admin/learning/policy/rollback",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"tenant_id": tenant.id},
    )
    rollback_body = rollback_res.get_json() or {}
    rollback_data = rollback_body.get("data") or {}

    assert rollback_res.status_code == 200
    assert rollback_body.get("code") == 0
    assert rollback_data.get("updated") is True
    assert rollback_data.get("changed") is True
    assert rollback_data.get("policy", {}).get("llm_candidate_enabled") is False
    assert rollback_data.get("policy", {}).get("auto_apply_enabled") is True
    assert rollback_data.get("audit_log_id")

    verify_res = client.get(
        f"/api/admin/learning/policy?tenant_id={tenant.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    verify_body = verify_res.get_json() or {}
    verify_policy = (verify_body.get("data") or {}).get("policy") or {}

    assert verify_res.status_code == 200
    assert verify_body.get("code") == 0
    assert verify_policy.get("llm_candidate_enabled") is False
    assert verify_policy.get("auto_apply_enabled") is True

    log = db_session.get(OperationLog, rollback_data.get("audit_log_id"))
    assert log is not None
    assert log.module == "learning_policy"
    assert log.action == "rollback_policy"


def test_learning_policy_rollback_returns_404_without_snapshot(client, app, db_session, tenant, admin):
    admin_token = _create_admin_token(app, admin.id)
    (
        db_session.query(TenantConfig)
        .filter(
            TenantConfig.tenant_id == tenant.id,
            TenantConfig.config_key.in_(["learning.policy", "learning.policy.snapshot.latest"]),
        )
        .delete(synchronize_session=False)
    )
    db_session.commit()

    res = client.post(
        "/api/admin/learning/policy/rollback",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"tenant_id": tenant.id},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 404
    assert body.get("message") == "policy_snapshot_not_found"


def test_learning_policy_emergency_disable_auto_apply(client, app, db_session, tenant, admin):
    admin_token = _create_admin_token(app, admin.id)

    res_update = client.put(
        "/api/admin/learning/policy",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "tenant_id": tenant.id,
            "policy": {
                "auto_apply_enabled": True,
                "llm_candidate_enabled": True,
                "auto_apply_base_quality": 0.8,
                "auto_apply_high_risk_quality": 0.9,
            },
        },
    )
    assert res_update.status_code == 200
    assert (res_update.get_json() or {}).get("code") == 0

    res = client.post(
        "/api/admin/learning/policy/emergency-disable-auto-apply",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"tenant_id": tenant.id},
    )
    body = res.get_json() or {}
    data = body.get("data") or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert data.get("updated") is True
    assert data.get("policy", {}).get("auto_apply_enabled") is False
    assert data.get("audit_log_id")

    verify_res = client.get(
        f"/api/admin/learning/policy?tenant_id={tenant.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    verify_body = verify_res.get_json() or {}
    verify_policy = (verify_body.get("data") or {}).get("policy") or {}

    assert verify_res.status_code == 200
    assert verify_body.get("code") == 0
    assert verify_policy.get("auto_apply_enabled") is False

    log = db_session.get(OperationLog, data.get("audit_log_id"))
    assert log is not None
    assert log.module == "learning_policy"
    assert log.action == "emergency_disable_auto_apply"


def test_learning_policy_history_returns_recent_actions(client, app, tenant, admin):
    admin_token = _create_admin_token(app, admin.id)

    res_update = client.put(
        "/api/admin/learning/policy",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "tenant_id": tenant.id,
            "policy": {
                "auto_apply_enabled": True,
                "llm_candidate_enabled": True,
                "auto_apply_base_quality": 0.81,
                "auto_apply_high_risk_quality": 0.91,
            },
        },
    )
    assert res_update.status_code == 200
    assert (res_update.get_json() or {}).get("code") == 0

    res_disable = client.post(
        "/api/admin/learning/policy/emergency-disable-auto-apply",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"tenant_id": tenant.id},
    )
    assert res_disable.status_code == 200
    assert (res_disable.get_json() or {}).get("code") == 0

    history_res = client.get(
        f"/api/admin/learning/policy/history?tenant_id={tenant.id}&limit=5",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    history_body = history_res.get_json() or {}
    history_data = history_body.get("data") or {}
    actions = [item.get("action") for item in (history_data.get("items") or [])]

    assert history_res.status_code == 200
    assert history_body.get("code") == 0
    assert history_data.get("count", 0) >= 2
    assert "update_policy" in actions
    assert "emergency_disable_auto_apply" in actions


def test_learning_samples_import_from_excel_and_trigger_learning(client, app, db_session, tenant, admin, monkeypatch):
    admin_token = _create_admin_token(app, admin.id)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "FAQ问答-0"
    sheet.append(["问题标准问法", "相似问法", "关键词", "适用平台系列", "回复内容"])
    sheet.append([
        "充值未到账怎么办？",
        "我充值成功了怎么没到账,充值后余额没变",
        "充值 未到账",
        "all",
        "您好，请您先核对订单状态，如仍未到账请提供订单号，我们为您进一步核查。",
    ])

    file_obj = io.BytesIO()
    workbook.save(file_obj)
    file_obj.seek(0)

    triggered = {}

    def _fake_trigger_learning(_tenant_id, force=False):
        triggered['tenant_id'] = _tenant_id
        triggered['force'] = force
        return {'status': 'triggered', 'task_id': 'celery-import-1', 'tenant_id': _tenant_id}

    monkeypatch.setattr(learning_api.learning_service, 'trigger_learning_async', _fake_trigger_learning)

    res = client.post(
        "/api/admin/learning/samples/import",
        headers={"Authorization": f"Bearer {admin_token}"},
        data={
            "tenant_id": str(tenant.id),
            "default_rating": "2",
            "source": "knowledge",
            "expand_similar_questions": "true",
            "auto_trigger_learning": "true",
            "file": (file_obj, "learning_samples.xlsx"),
        },
        content_type="multipart/form-data",
    )
    body = res.get_json() or {}
    data = body.get('data') or {}

    samples = LearningSample.query.filter_by(tenant_id=tenant.id, source='knowledge').all()
    questions = {sample.question for sample in samples}

    assert res.status_code == 200
    assert body.get('code') == 0
    assert data.get('imported_count') == 3
    assert data.get('trigger_result', {}).get('status') == 'triggered'
    assert triggered == {'tenant_id': tenant.id, 'force': True}
    assert '充值未到账怎么办？' in questions
    assert '我充值成功了怎么没到账' in questions
    assert '充值后余额没变' in questions


def test_learning_samples_import_preview_from_excel(client, app, tenant, admin):
    admin_token = _create_admin_token(app, admin.id)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "问题库"
    sheet.append(["问题标准问法", "相似问法", "关键词", "适用平台系列", "回复内容"])
    sheet.append([
        "怎么提款？",
        "我要提现,在哪提现",
        "提现 提款",
        "all",
        "您好，请先绑定本人收款账户，再根据页面提示提交提现申请。",
    ])

    file_obj = io.BytesIO()
    workbook.save(file_obj)
    file_obj.seek(0)

    res = client.post(
        "/api/admin/learning/samples/import/preview",
        headers={"Authorization": f"Bearer {admin_token}"},
        data={
            "tenant_id": str(tenant.id),
            "source": "knowledge",
            "expand_similar_questions": "true",
            "file": (file_obj, "learning_preview.xlsx"),
        },
        content_type="multipart/form-data",
    )
    body = res.get_json() or {}
    data = body.get('data') or {}

    assert res.status_code == 200
    assert body.get('code') == 0
    assert data.get('imported_count') == 3
    assert data.get('skipped_count') == 0
    assert len(data.get('preview') or []) == 3


def test_operation_logs_filter_by_request_id(client, app, db_session, admin):
    log1 = OperationLog(
        operator="admin",
        operator_type="admin",
        operator_id=admin.id,
        module="user",
        action="view",
        status="success",
        request_id="req-aaa",
    )
    log2 = OperationLog(
        operator="admin",
        operator_type="admin",
        operator_id=admin.id,
        module="user",
        action="view",
        status="success",
        request_id="req-bbb",
    )
    db_session.add_all([log1, log2])
    db_session.commit()

    admin_token = _create_admin_token(app, admin.id)
    res = client.get(
        "/api/admin/logs/operation",
        headers={"Authorization": f"Bearer {admin_token}"},
        query_string={"request_id": "req-aaa"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    data = body.get("data") or {}
    assert data.get("total") == 1
    items = data.get("items") or []
    assert len(items) == 1
    assert items[0].get("request_id") == "req-aaa"


def test_admin_stats_trend_days_query_budget(client, app, admin):
    admin_token = _create_admin_token(app, admin.id)
    res = client.get(
        "/api/admin/stats/trend",
        headers={"Authorization": f"Bearer {admin_token}"},
        query_string={"days": 9999},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    data = body.get("data") or {}
    trend = data.get("trend") or []
    assert len(trend) == 90


def test_admin_stats_ranking_limit_query_budget(client, app, admin):
    admin_token = _create_admin_token(app, admin.id)
    res = client.get(
        "/api/admin/stats/tenant-ranking",
        headers={"Authorization": f"Bearer {admin_token}"},
        query_string={"limit": 9999},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    items = body.get("data") or []
    assert len(items) <= 50


def test_admin_rule_engine_health_endpoint(client, app, admin):
    admin_token = _create_admin_token(app, admin.id)
    res = client.get(
        "/api/admin/stats/rule-engine-health",
        headers={"Authorization": f"Bearer {admin_token}"},
        query_string={"hours": 24},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    data = body.get("data") or {}
    assert data.get("period_hours") == 24
    assert data.get("top_n") == 5
    assert isinstance((data.get("conversation") or {}).get("escalation_rate"), float)
    assert (data.get("tickets") or {}).get("tenant_filter_supported") is False
    handlers = data.get("handlers") or {}
    assert isinstance(handlers.get("dispatch_top"), list)
    assert isinstance(handlers.get("fallback_reason_top"), list)


def test_admin_rule_engine_health_hours_query_budget(client, app, admin):
    admin_token = _create_admin_token(app, admin.id)
    res = client.get(
        "/api/admin/stats/rule-engine-health",
        headers={"Authorization": f"Bearer {admin_token}"},
        query_string={"hours": 9999},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    data = body.get("data") or {}
    assert data.get("period_hours") == 168


def test_admin_rule_engine_health_topn_aggregation(client, app, db_session, admin, tenant):
    now = datetime.utcnow()
    db_session.add_all([
        OperationLog(
            operator="system",
            operator_type="system",
            operator_id=0,
            module="rule_engine",
            action="dispatch",
            resource_type="handler",
            resource_id=tenant.id,
            resource_name="HumanTransferHandler",
            operation_time=now,
            status="success",
        ),
        OperationLog(
            operator="system",
            operator_type="system",
            operator_id=0,
            module="rule_engine",
            action="dispatch",
            resource_type="handler",
            resource_id=tenant.id,
            resource_name="HumanTransferHandler",
            operation_time=now,
            status="success",
        ),
        OperationLog(
            operator="system",
            operator_type="system",
            operator_id=0,
            module="rule_engine",
            action="dispatch",
            resource_type="handler",
            resource_id=tenant.id,
            resource_name="FinancePendingHandler",
            operation_time=now,
            status="success",
        ),
        OperationLog(
            operator="system",
            operator_type="system",
            operator_id=0,
            module="rule_engine",
            action="fallback",
            resource_type="handler",
            resource_id=tenant.id,
            resource_name="invalid_handler_names",
            operation_time=now,
            status="success",
        ),
        OperationLog(
            operator="system",
            operator_type="system",
            operator_id=0,
            module="rule_engine",
            action="fallback",
            resource_type="handler",
            resource_id=tenant.id,
            resource_name="all_invalid",
            operation_time=now,
            status="success",
        ),
    ])
    db_session.commit()

    admin_token = _create_admin_token(app, admin.id)
    res = client.get(
        "/api/admin/stats/rule-engine-health",
        headers={"Authorization": f"Bearer {admin_token}"},
        query_string={"hours": 24, "tenant_id": tenant.id, "top_n": 2},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    data = body.get("data") or {}
    handlers = data.get("handlers") or {}
    dispatch_top = handlers.get("dispatch_top") or []
    fallback_top = handlers.get("fallback_reason_top") or []

    assert data.get("top_n") == 2
    assert dispatch_top
    assert dispatch_top[0].get("handler") == "HumanTransferHandler"
    assert dispatch_top[0].get("count") == 2
    fallback_names = {item.get("reason") for item in fallback_top}
    assert "invalid_handler_names" in fallback_names


def test_stats_cache_namespace_version_bump():
    v1 = get_stats_cache_version()
    v2 = bump_stats_cache_version()
    assert v2 >= v1 + 1


def test_stats_cache_tenant_namespace_version_bump():
    tenant_id = 98765
    v1 = get_stats_cache_version(tenant_id=tenant_id)
    v2 = bump_stats_cache_version(tenant_id=tenant_id)
    assert v2 >= v1 + 1


def test_admin_learning_trigger_all_uses_service_path(client, app, admin, monkeypatch):
    admin_token = _create_admin_token(app, admin.id)

    def _fake_trigger_all(force=False):
        return {
            "status": "triggered",
            "total": 0,
            "triggered": 0,
            "skipped": 0,
            "failed": 0,
            "items": [],
        }

    monkeypatch.setattr(learning_api.learning_service, "trigger_all_learning_async", _fake_trigger_all)

    res = client.post(
        "/api/admin/learning/trigger",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert (body.get("data") or {}).get("status") == "triggered"


def test_learning_task_create_task_is_idempotent_by_task_id(db_session, tenant):
    existing = LearningTask(
        id=1,
        tenant_id=tenant.id,
        round=1,
        trigger_type="manual",
        status="running",
        started_at=datetime.utcnow(),
        task_id="celery-task-fixed-id",
    )
    db_session.add(existing)
    db_session.commit()

    task = LearningTask.create_task(
        tenant_id=tenant.id,
        trigger_type="manual",
        task_id="celery-task-fixed-id",
    )

    assert task.id == existing.id
    assert task.round == existing.round
    assert LearningTask.query.filter_by(tenant_id=tenant.id).count() == 1


def test_learning_service_trigger_async_already_running(db_session, tenant):
    service = LearningService()
    running = LearningTask(
        id=2,
        tenant_id=tenant.id,
        round=1,
        trigger_type="manual",
        status="running",
        started_at=datetime.utcnow(),
        task_id="running-task-1",
    )
    db_session.add(running)
    db_session.commit()

    result = service.trigger_learning_async(tenant.id, force=False)

    assert result.get("status") == "already_running"
    assert result.get("task_id") == "running-task-1"


def test_learning_service_trigger_async_timeout_then_trigger(db_session, tenant, monkeypatch):
    service = LearningService()
    expired = LearningTask(
        id=3,
        tenant_id=tenant.id,
        round=1,
        trigger_type="manual",
        status="running",
        started_at=datetime.utcnow() - timedelta(hours=2),
        task_id="expired-task-1",
    )
    db_session.add(expired)
    db_session.commit()

    class _DummyTask:
        id = "celery-new-1"

    captured = {}

    def _fake_apply_async(*, args, queue, routing_key):
        captured["args"] = args
        captured["queue"] = queue
        captured["routing_key"] = routing_key
        return _DummyTask()

    import tasks.learning as learning_tasks
    monkeypatch.setattr(learning_tasks.run_learning_task, "apply_async", _fake_apply_async)

    result = service.trigger_learning_async(tenant.id, force=True)
    db_session.refresh(expired)

    assert result.get("status") == "triggered"
    assert result.get("task_id") == "celery-new-1"
    assert expired.status == "failed"
    assert expired.error_message == "timeout"
    assert captured == {
        "args": (tenant.id, True),
        "queue": "learning",
        "routing_key": "learning",
    }


def test_learning_analyzer_trends_runs_on_sqlite(db_session, tenant):
    now = datetime.utcnow()
    s1 = LearningSample(
        id=101,
        tenant_id=tenant.id,
        question="q1",
        question_hash=hashlib.md5(b"q1").hexdigest(),
        answer="a1",
        source="ai",
        user_rating=2.5,
        status="pending",
        created_at=now - timedelta(days=1),
    )
    s2 = LearningSample(
        id=102,
        tenant_id=tenant.id,
        question="q2",
        question_hash=hashlib.md5(b"q2").hexdigest(),
        answer="a2",
        source="ai",
        user_rating=4.5,
        status="optimized",
        created_at=now,
    )
    db_session.add_all([s1, s2])
    db_session.commit()

    analyzer = SampleAnalyzer(tenant.id)
    trends = analyzer.analyze_trends(days=7, interval="day")

    assert isinstance(trends, list)
    assert len(trends) >= 1


def test_learning_sample_create_from_conversation_uses_real_answer_field(db_session, tenant):
    conversation = Conversation(
        id=201,
        tenant_id=tenant.id,
        user_id="learning-user-1",
        question="充值多久到账？",
        answer="通常充值后会即时到账，如遇延迟请提供订单号。",
        intent_type="recharge",
        intent_confidence=0.9,
        user_rating=2,
        resolved=False,
        status="closed",
    )
    db_session.add(conversation)
    db_session.commit()

    sample = LearningSample.create_from_conversation(conversation)

    assert sample is not None
    assert sample.answer == conversation.answer
    assert sample.source == "ai"
    assert sample.question == conversation.question


def test_learning_sample_generated_ids_are_unique_in_batch():
    ids = [LearningSample._generate_sample_id() for _ in range(3000)]

    assert len(ids) == len(set(ids))


def test_learning_sample_apply_to_knowledge_base_uses_current_schema(db_session, tenant):
    sample = LearningSample(
        id=202,
        tenant_id=tenant.id,
        question="提现多久到账？",
        question_hash=hashlib.md5("提现多久到账？".encode("utf-8")).hexdigest(),
        answer="不知道。",
        source="ai",
        intent="withdraw",
        user_rating=2,
        status="optimized",
        optimized_answer="您好，提现通常 24 小时内到账，具体以银行处理时间为准。",
    )
    db_session.add(sample)
    db_session.commit()

    kb = sample.apply_to_knowledge_base()

    assert kb is not None
    assert kb.content == sample.question
    assert kb.response == sample.optimized_answer
    assert kb.title == sample.question
    assert sample.status == "applied"


def test_learning_optimizer_auto_apply_creates_knowledge_record(db_session, tenant, monkeypatch):
    sample = LearningSample(
        id=203,
        tenant_id=tenant.id,
        question="怎么充值",
        question_hash=hashlib.md5("怎么充值".encode("utf-8")).hexdigest(),
        answer="充值支持微信和支付宝，如失败请提供订单号。",
        source="ai",
        intent="recharge",
        user_rating=1,
        status="pending",
        issues=["too_short", "missing_info"],
    )
    db_session.add(sample)
    db_session.commit()

    optimizer = ResponseOptimizer(tenant.id)
    monkeypatch.setattr(
        optimizer,
        "optimize",
        lambda _sample: {
            "sample_id": sample.id,
            "original": sample.answer,
            "optimized": "充值支持微信、支付宝和银行卡，如充值失败请提供订单号，我们会尽快协助核实。",
            "applied_strategies": ["too_short", "missing_info"],
            "quality_score": 0.9,
            "improvement": 0.2,
            "similarity": 0.7,
            "fact_coverage_ratio": 1.0,
            "novel_token_ratio": 0.2,
            "strategy": "auto",
        }
    )
    monkeypatch.setattr(optimizer, "_should_auto_apply", lambda *_args, **_kwargs: True)

    results = optimizer.batch_optimize([sample], auto_apply=True)

    db_session.refresh(sample)
    kb = KnowledgeBase.query.filter_by(tenant_id=tenant.id, content=sample.question).first()

    assert len(results) == 1
    assert sample.status == "applied"
    assert kb is not None
    assert kb.response == sample.optimized_answer


def test_agent_select_session_keep_skips_none_session_id(db_session, tenant, monkeypatch):
    agent = Agent(
        tenant_id=tenant.id,
        username=f"agent_{tenant.id}_none_session",
        nickname="会话客服",
        status=1,
        priority=10,
        max_concurrent=3,
    )
    agent.set_password("123456")
    db_session.add(agent)
    db_session.flush()

    config = TenantAgentConfig(
        tenant_id=tenant.id,
        strategy="fallback_only",
        session_keep=True,
        default_agent_id=agent.id,
    )
    db_session.add(config)
    db_session.commit()

    def _boom_get(_key):
        raise AssertionError("session_id 为 None 时不应读取缓存")

    def _boom_setex(_key, _ttl, _value):
        raise AssertionError("session_id 为 None 时不应写入缓存")

    monkeypatch.setattr(redis_client, "get", _boom_get, raising=False)
    monkeypatch.setattr(redis_client, "setex", _boom_setex, raising=False)

    selected = AgentService().select_agent(
        tenant_id=tenant.id,
        session_id=None,
        user_id="u-none",
        question="q",
        intent=None,
    )

    assert selected is not None
    assert selected.id == agent.id


def test_agent_service_get_available_agents_filters_full_load(db_session, tenant):
    busy_agent = Agent(
        tenant_id=tenant.id,
        username=f"agent_{tenant.id}_busy",
        nickname="忙碌客服",
        status=1,
        priority=9,
        max_concurrent=1,
    )
    busy_agent.set_password("123456")

    free_agent = Agent(
        tenant_id=tenant.id,
        username=f"agent_{tenant.id}_free",
        nickname="空闲客服",
        status=1,
        priority=8,
        max_concurrent=2,
    )
    free_agent.set_password("123456")

    db_session.add_all([busy_agent, free_agent])
    db_session.flush()

    conv = Conversation(
        id=int(time.time() * 1000000),
        tenant_id=tenant.id,
        agent_id=busy_agent.id,
        user_id="u-load",
        status="active",
        last_user_activity=datetime.utcnow(),
    )
    db_session.add(conv)
    db_session.commit()

    available = AgentService().get_available_agents(tenant.id)
    available_ids = [item["agent"].id for item in available]

    assert busy_agent.id not in available_ids
    assert free_agent.id in available_ids


def test_agent_service_assign_conversation_updates_agent(db_session, tenant):
    agent = Agent(
        tenant_id=tenant.id,
        username=f"agent_{tenant.id}_assign",
        nickname="分配客服",
        status=1,
        priority=5,
        max_concurrent=5,
    )
    agent.set_password("123456")
    db_session.add(agent)
    db_session.flush()

    conversation = Conversation(
        id=int(time.time() * 1000000) + 1,
        tenant_id=tenant.id,
        user_id="u-assign",
        status="pending",
        last_user_activity=datetime.utcnow(),
    )
    db_session.add(conversation)
    db_session.commit()

    updated = AgentService().assign_conversation(agent.id, conversation.id)
    db_session.refresh(conversation)

    assert updated is not None
    assert conversation.agent_id == agent.id
    assert conversation.status == "active"


def test_agent_select_avoids_full_agent_under_default_strategy(db_session, tenant):
    full_agent = Agent(
        tenant_id=tenant.id,
        username=f"agent_{tenant.id}_full",
        nickname="满载客服",
        status=1,
        priority=100,
        max_concurrent=1,
    )
    full_agent.set_password("123456")

    free_agent = Agent(
        tenant_id=tenant.id,
        username=f"agent_{tenant.id}_free_default",
        nickname="空闲客服",
        status=1,
        priority=1,
        max_concurrent=2,
    )
    free_agent.set_password("123456")

    db_session.add_all([full_agent, free_agent])
    db_session.flush()

    active_conv = Conversation(
        id=int(time.time() * 1000000) + 3,
        tenant_id=tenant.id,
        agent_id=full_agent.id,
        user_id="u-full-agent",
        status="active",
        last_user_activity=datetime.utcnow(),
    )
    db_session.add(active_conv)
    db_session.commit()

    selected = AgentService().select_agent(
        tenant_id=tenant.id,
        session_id="session-default-capacity",
        user_id="u-new",
        question="help",
    )

    assert selected is not None
    assert selected.id == free_agent.id


def test_chat_init_returns_and_persists_session_id(client, app, db_session, tenant, agent):
    tenant_token = _create_tenant_token(app, tenant.id)

    res = client.post(
        "/api/v1/chat/init",
        headers={"Authorization": f"Bearer {tenant_token}"},
        json={"user_id": "u-init-session", "user_info": {"nickname": "u"}},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    data = body.get("data") or {}
    session_id = data.get("session_id")
    conversation_id = data.get("conversation_id")

    assert session_id
    assert conversation_id

    conversation = db_session.get(Conversation, conversation_id)
    assert conversation is not None
    assert conversation.session_id == session_id


def test_tenant_users_sync_accepts_business_fields(client, app, db_session, tenant):
    tenant_token = _create_tenant_token(app, tenant.id)
    payload = {
        "users": [
            {
                "user_id": "sync-u-1",
                "nickname": "同步用户",
                "total_recharge": 123.45,
                "total_withdraw": 12.34,
                "game_level": 9,
                "recharge_records": [{"order_id": "r1", "amount": 100}],
                "withdraw_records": [{"order_id": "w1", "amount": 10}],
                "game_records": [{"game": "斗地主", "result": "win"}],
                "activities": [{"id": "act1", "name": "新人活动"}],
            }
        ]
    }

    res = client.post(
        "/api/v1/tenant/users/sync",
        headers={"Authorization": f"Bearer {tenant_token}"},
        json=payload,
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert (body.get("data") or {}).get("created") == 1

    user = User.query.filter_by(tenant_id=tenant.id, original_user_id="sync-u-1").first()
    assert user is not None
    assert float(user.total_recharge or 0) == 123.45
    assert float(user.total_withdraw or 0) == 12.34
    assert (user.extra_info or {}).get("activities")


def test_chat_send_response_contains_ai_source(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    metric_calls = {"source": None}

    monkeypatch.setattr(user_chat_api, "_generate_ai_reply", lambda _tid, _u, _c: ("命中本地知识", "knowledge"))
    monkeypatch.setattr(user_chat_api, "record_chat_source", lambda source: metric_calls.__setitem__("source", source))

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "充值多久到账"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert (body.get("data") or {}).get("response", {}).get("source") == "knowledge"
    assert metric_calls["source"] == "knowledge"


def test_tenant_users_sync_idempotency_key_returns_cached_result(client, app, tenant, monkeypatch):
    tenant_token = _create_tenant_token(app, tenant.id)
    calls = {"count": 0}

    def _fake_sync(_tenant_id, _users):
        calls["count"] += 1
        return {"created": 1, "updated": 0, "errors": []}

    monkeypatch.setattr(tenant_users_api.user_service, "sync_tenant_users", _fake_sync)

    payload = {"users": [{"user_id": "idem-u-1", "nickname": "A"}]}
    headers = {
        "Authorization": f"Bearer {tenant_token}",
        "X-Idempotency-Key": "tenant-sync-idem-001",
    }

    res1 = client.post("/api/v1/tenant/users/sync", headers=headers, json=payload)
    res2 = client.post("/api/v1/tenant/users/sync", headers=headers, json=payload)

    assert res1.status_code == 200
    assert res2.status_code == 200
    assert (res1.get_json() or {}).get("code") == 0
    assert (res2.get_json() or {}).get("code") == 0
    assert calls["count"] == 1


def test_tenant_users_sync_rejects_invalid_signature(client, app, tenant):
    tenant_token = _create_tenant_token(app, tenant.id)
    app.config["TENANT_SYNC_REQUIRE_SIGNATURE"] = True
    app.config["TENANT_SYNC_SIGN_SECRET"] = "sync-test-secret"
    app.config["TENANT_SYNC_TIMESTAMP_MAX_SKEW"] = 300

    payload = {"users": [{"user_id": "sig-u-1", "nickname": "签名用户"}]}
    body_text = json.dumps(payload, ensure_ascii=False)
    timestamp = str(int(time.time()))

    bad_sig = hmac.new(
        b"wrong-secret",
        f"{tenant.id}\n{timestamp}\n".encode("utf-8") + body_text.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    res = client.post(
        "/api/v1/tenant/users/sync",
        headers={
            "Authorization": f"Bearer {tenant_token}",
            "X-Timestamp": timestamp,
            "X-Nonce": "nonce-invalid-sign",
            "X-Signature": bad_sig,
            "Content-Type": "application/json",
        },
        data=body_text.encode("utf-8"),
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 401
    assert body.get("message") == "invalid_sync_signature"

    app.config["TENANT_SYNC_REQUIRE_SIGNATURE"] = False


def test_tenant_users_sync_rejects_replayed_nonce(client, app, tenant):
    tenant_token = _create_tenant_token(app, tenant.id)
    app.config["TENANT_SYNC_REQUIRE_SIGNATURE"] = True
    app.config["TENANT_SYNC_SIGN_SECRET"] = "sync-test-secret"
    app.config["TENANT_SYNC_TIMESTAMP_MAX_SKEW"] = 300
    app.config["TENANT_SYNC_NONCE_TTL"] = 300

    payload = {"users": [{"user_id": "nonce-u-1", "nickname": "防重放用户"}]}
    body_text = json.dumps(payload, ensure_ascii=False)
    timestamp = str(int(time.time()))
    nonce = "nonce-replay-001"

    sign_payload = f"{tenant.id}\n{timestamp}\n".encode("utf-8") + body_text.encode("utf-8")
    signature = hmac.new(b"sync-test-secret", sign_payload, hashlib.sha256).hexdigest()

    headers = {
        "Authorization": f"Bearer {tenant_token}",
        "X-Timestamp": timestamp,
        "X-Nonce": nonce,
        "X-Signature": signature,
        "Content-Type": "application/json",
    }

    res1 = client.post("/api/v1/tenant/users/sync", headers=headers, data=body_text.encode("utf-8"))
    res2 = client.post("/api/v1/tenant/users/sync", headers=headers, data=body_text.encode("utf-8"))

    body1 = res1.get_json() or {}
    body2 = res2.get_json() or {}

    assert res1.status_code == 200
    assert body1.get("code") == 0
    assert res2.status_code == 200
    assert body2.get("code") == 401
    assert body2.get("message") == "replayed_sync_nonce"

    app.config["TENANT_SYNC_REQUIRE_SIGNATURE"] = False


def test_integration_docs_accessible_by_tenant(client, app, tenant):
    tenant_token = _create_tenant_token(app, tenant.id)

    res = client.get(
        "/api/admin/integration-docs/tenant",
        headers={"Authorization": f"Bearer {tenant_token}"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert (body.get("data") or {}).get("viewer_type") == "tenant"
    assert "租户对接 API 文档" in ((body.get("data") or {}).get("content") or "")


def test_integration_docs_accessible_by_admin(client, app, admin):
    admin_token = _create_admin_token(app, admin.id)

    res = client.get(
        "/api/admin/integration-docs/tenant",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert (body.get("data") or {}).get("viewer_type") == "admin"
    assert (body.get("data") or {}).get("format") == "markdown"


def test_finance_rule_engine_asks_order_id_for_multiple_unresolved(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    now = datetime.utcnow()

    user.extra_info = {
        "recharge_records": [
            {"order_id": "R10001", "status": "pending", "amount": 100, "created_at": now.isoformat()},
            {"order_id": "R10002", "status": "processing", "amount": 200, "created_at": now.isoformat()},
        ]
    }
    db_session.commit()

    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "充值未到账"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    response = (body.get("data") or {}).get("response") or {}
    assert response.get("source") == "rule_engine"
    assert "请您提供订单号" in (response.get("content") or "")


def test_finance_rule_engine_escalates_on_third_repeat_inquiry(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    now = datetime.utcnow()

    user.extra_info = {
        "recharge_records": [
            {"order_id": "R20001", "status": "pending", "amount": 88, "created_at": now.isoformat()},
        ]
    }
    db_session.commit()

    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    last_body = {}
    for _ in range(3):
        res = client.post(
            "/api/v1/chat/send",
            headers={"X-Conversation-Token": user_token.token},
            json={"content": "订单号R20001充值未到账"},
        )
        assert res.status_code == 200
        last_body = res.get_json() or {}

    response = ((last_body.get("data") or {}).get("response") or {})
    escalation = ((last_body.get("data") or {}).get("escalation") or {})

    assert response.get("source") == "rule_engine_escalated"
    assert escalation.get("ticket_id") is not None


def test_finance_rule_engine_supports_tenant_custom_keywords(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    now = datetime.utcnow()

    user.extra_info = {
        "recharge_records": [
            {"order_id": "R30001", "status": "pending", "amount": 66, "created_at": now.isoformat()},
        ]
    }
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="finance_recharge_keywords", config_value="上钻,加钻"))
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="finance_pending_keywords", config_value="没给"))
    db_session.commit()

    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "我上钻没给，订单号R30001"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert ((body.get("data") or {}).get("response") or {}).get("source") == "rule_engine"


def test_tenant_strategy_api_accessible_and_updatable_by_tenant(client, app, tenant):
    tenant_token = _create_tenant_token(app, tenant.id)

    get_res = client.get(
        "/api/admin/tenant-strategy",
        headers={"Authorization": f"Bearer {tenant_token}"},
    )
    get_body = get_res.get_json() or {}

    assert get_res.status_code == 200
    assert get_body.get("code") == 0
    assert (get_body.get("data") or {}).get("viewer_type") == "tenant"

    put_res = client.put(
        "/api/admin/tenant-strategy",
        headers={"Authorization": f"Bearer {tenant_token}"},
        json={
            "finance_recharge_keywords": "上钻,加钻",
            "finance_pending_keywords": "没给",
            "finance_repeat_inquiry_threshold": 4,
            "custom_strategies": [
                {"key": "vip_priority_rule", "value": "enabled"},
                {"key": "human_transfer_keywords", "value": "人工,转人工"},
            ],
        },
    )
    put_body = put_res.get_json() or {}

    assert put_res.status_code == 200
    assert put_body.get("code") == 0
    strategy = (put_body.get("data") or {}).get("strategy") or {}
    custom = (put_body.get("data") or {}).get("custom_strategies") or []
    assert strategy.get("finance_recharge_keywords") == "上钻,加钻"
    assert strategy.get("finance_pending_keywords") == "没给"
    assert int(strategy.get("finance_repeat_inquiry_threshold")) == 4
    assert any(item.get("key") == "vip_priority_rule" and item.get("value") == "enabled" for item in custom)
    assert any(item.get("key") == "human_transfer_keywords" for item in custom)

    replace_res = client.put(
        "/api/admin/tenant-strategy",
        headers={"Authorization": f"Bearer {tenant_token}"},
        json={
            "custom_strategies": [
                {"key": "vip_priority_rule", "value": "disabled"},
            ],
        },
    )
    replace_body = replace_res.get_json() or {}
    assert replace_res.status_code == 200
    assert replace_body.get("code") == 0
    custom_after = (replace_body.get("data") or {}).get("custom_strategies") or []
    assert len(custom_after) == 1
    assert custom_after[0].get("key") == "vip_priority_rule"
    assert custom_after[0].get("value") == "disabled"


def test_tenant_strategy_api_accessible_by_admin_with_tenant_id(client, app, admin, tenant):
    admin_token = _create_admin_token(app, admin.id)

    res = client.get(
        f"/api/admin/tenant-strategy?tenant_id={tenant.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert (body.get("data") or {}).get("viewer_type") == "admin"
    assert (body.get("data") or {}).get("tenant_id") == tenant.id


def test_tenant_strategy_update_writes_audit_log_for_tenant(client, app, tenant, db_session):
    tenant_token = _create_tenant_token(app, tenant.id)

    res = client.put(
        "/api/admin/tenant-strategy",
        headers={"Authorization": f"Bearer {tenant_token}"},
        json={
            "finance_repeat_inquiry_threshold": 4,
            "custom_strategies": [{"key": "vip_priority_rule", "value": "enabled"}],
        },
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    log_id = (body.get("data") or {}).get("audit_log_id")
    assert log_id is not None

    log = db_session.get(OperationLog, log_id)
    assert log is not None
    assert log.module == "tenant_strategy"
    assert log.operator_type == "tenant"
    assert log.resource_id == tenant.id
    detail = log.detail or {}
    assert "finance_repeat_inquiry_threshold" in (detail.get("fixed_changed") or {})
    assert any(item.get("key") == "vip_priority_rule" for item in (detail.get("custom_added") or []))


def test_tenant_strategy_update_writes_audit_log_for_admin(client, app, admin, tenant, db_session):
    admin_token = _create_admin_token(app, admin.id)

    res = client.put(
        "/api/admin/tenant-strategy",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "tenant_id": tenant.id,
            "finance_identify_max_rounds": 5,
        },
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    log_id = (body.get("data") or {}).get("audit_log_id")
    assert log_id is not None

    log = db_session.get(OperationLog, log_id)
    assert log is not None
    assert log.module == "tenant_strategy"
    assert log.operator_type == "admin"
    assert log.operator_id == admin.id
    detail = log.detail or {}
    assert "finance_identify_max_rounds" in (detail.get("fixed_changed") or {})


def test_tenant_strategy_templates_accessible_by_tenant(client, app, tenant):
    tenant_token = _create_tenant_token(app, tenant.id)

    res = client.get(
        "/api/admin/tenant-strategy/templates",
        headers={"Authorization": f"Bearer {tenant_token}"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert (body.get("data") or {}).get("viewer_type") == "tenant"
    templates = (body.get("data") or {}).get("templates") or []
    assert any(item.get("id") == "rule_switches" for item in templates)


def test_tenant_strategy_templates_accessible_by_admin(client, app, admin):
    admin_token = _create_admin_token(app, admin.id)

    res = client.get(
        "/api/admin/tenant-strategy/templates",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert (body.get("data") or {}).get("viewer_type") == "admin"


def test_custom_strategy_can_disable_activity_rule_engine(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="strategy_custom:activity_recommendation_enabled", config_value="false"))
    db_session.commit()

    monkeypatch.setattr(user_chat_api.knowledge_service, "search_knowledge", lambda **kwargs: [])
    monkeypatch.setattr(user_chat_api.llm_service, "chat", lambda prompt: "来自LLM兜底")

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "最近有什么活动优惠"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    response = ((body.get("data") or {}).get("response") or {})
    assert response.get("source") == "doubao"


def test_rule_engine_human_transfer_intent_escalates(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "我要人工客服"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    response = ((body.get("data") or {}).get("response") or {})
    escalation = ((body.get("data") or {}).get("escalation") or {})
    assert response.get("source") == "rule_engine_escalated"
    assert escalation.get("ticket_id") is not None


def test_rule_engine_invalid_handler_order_falls_back_safely(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    now = datetime.utcnow()

    user.extra_info = {
        "recharge_records": [
            {"order_id": "R70001", "status": "failed", "amount": 108, "created_at": now.isoformat()},
        ]
    }
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="strategy_custom:rule_handler_order", config_value="bad_handler,another_one"))
    db_session.commit()

    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "订单号R70001充值未到账"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    response = ((body.get("data") or {}).get("response") or {})
    assert response.get("source") == "rule_engine_escalated"


def test_rule_engine_handler_metrics_are_recorded(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    metric_calls = {"hit": 0, "duration": 0}

    monkeypatch.setattr(rule_handlers, "record_rule_handler_hit", lambda *args, **kwargs: metric_calls.__setitem__("hit", metric_calls["hit"] + 1))
    monkeypatch.setattr(rule_handlers, "record_rule_handler_duration", lambda *args, **kwargs: metric_calls.__setitem__("duration", metric_calls["duration"] + 1))

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "我要人工客服"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert metric_calls["hit"] >= 1
    assert metric_calls["duration"] >= 1


def test_rule_engine_handler_fallback_metric_recorded_for_invalid_order(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="strategy_custom:rule_handler_order", config_value="x1,x2"))
    db_session.commit()

    fallback_calls = []
    monkeypatch.setattr(rule_handlers, "record_rule_handler_fallback", lambda tenant_id, reason: fallback_calls.append(reason))

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "我要人工客服"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    assert "all_invalid" in fallback_calls
    assert "invalid_handler_names" in fallback_calls


def test_custom_strategy_appends_escalation_suffix(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    now = datetime.utcnow()
    user.extra_info = {
        "recharge_records": [
            {"order_id": "R40001", "status": "failed", "amount": 99, "created_at": now.isoformat()},
        ]
    }
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="strategy_custom:finance_escalate_reply_suffix", config_value="【请保持电话畅通】"))
    db_session.commit()

    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "订单号R40001充值未到账"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    response = ((body.get("data") or {}).get("response") or {})
    assert response.get("source") == "rule_engine_escalated"
    assert "【请保持电话畅通】" in (response.get("content") or "")


def test_rule_engine_uses_tenant_repeat_threshold_config(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    now = datetime.utcnow()

    user.extra_info = {
        "recharge_records": [
            {"order_id": "R50001", "status": "pending", "amount": 188, "created_at": now.isoformat()},
        ]
    }
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="finance_repeat_inquiry_threshold", config_value="2"))
    db_session.commit()

    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    first = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "订单号R50001充值未到账"},
    )
    second = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "订单号R50001充值未到账"},
    )

    first_body = first.get_json() or {}
    second_body = second.get_json() or {}

    assert first.status_code == 200
    assert second.status_code == 200
    assert ((first_body.get("data") or {}).get("response") or {}).get("source") == "rule_engine"
    assert ((second_body.get("data") or {}).get("response") or {}).get("source") == "rule_engine_escalated"


def test_rule_engine_uses_tenant_identify_max_rounds_config(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    now = datetime.utcnow()

    user.extra_info = {
        "recharge_records": [
            {"order_id": "R61001", "status": "pending", "amount": 20, "created_at": now.isoformat()},
            {"order_id": "R61002", "status": "pending", "amount": 30, "created_at": now.isoformat()},
        ]
    }
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="finance_identify_max_rounds", config_value="2"))
    db_session.commit()

    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    first = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "充值未到账"},
    )
    second = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "充值未到账"},
    )

    first_body = first.get_json() or {}
    second_body = second.get_json() or {}

    assert first.status_code == 200
    assert second.status_code == 200
    assert ((first_body.get("data") or {}).get("response") or {}).get("source") == "rule_engine"
    assert ((second_body.get("data") or {}).get("response") or {}).get("source") == "rule_engine_escalated"


def test_rule_engine_uses_tenant_lookback_minutes_config(client, db_session, tenant, monkeypatch):
    user, conversation, user_token = _create_user_conversation_token(db_session, tenant)
    old_time = datetime.utcnow() - timedelta(minutes=3)

    user.extra_info = {
        "recharge_records": [
            {"order_id": "R62001", "status": "pending", "amount": 50, "created_at": old_time.isoformat()},
        ]
    }
    db_session.add(TenantConfig(tenant_id=tenant.id, config_key="finance_multi_order_lookback_minutes", config_value="1"))
    db_session.commit()

    monkeypatch.setattr(user_chat_api, "_LOCAL_COUNTER_CACHE", {})

    res = client.post(
        "/api/v1/chat/send",
        headers={"X-Conversation-Token": user_token.token},
        json={"content": "订单号R62001充值未到账"},
    )
    body = res.get_json() or {}

    assert res.status_code == 200
    assert body.get("code") == 0
    response = ((body.get("data") or {}).get("response") or {})
    assert response.get("source") == "rule_engine"
    assert "最近1分钟" in (response.get("content") or "")
