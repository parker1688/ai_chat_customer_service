# api/admin/learning.py
"""
学习系统管理API
提供学习状态监控、样本管理、优化建议审核等功能
"""
from flask import Blueprint, request, g, current_app, jsonify
from flasgger import swag_from
from middleware.auth import require_admin
from services.learning_service import LearningService
from services.tenant_strategy_service import TenantStrategyService
from extensions import db
from models.learning_sample import LearningSample
from models.learning_task import LearningTask
from models.knowledge_base import KnowledgeBase
from models.tenant import TenantConfig
from models.operation_log import OperationLog
from datetime import datetime, timedelta
from io import BytesIO
from sqlalchemy import func, case
import json
import re

bp = Blueprint("admin_learning", __name__, url_prefix="/api/admin/learning")
learning_service = LearningService()
tenant_strategy_service = TenantStrategyService()


INTENT_KEY_TO_CONFIG = {
    "recharge": "finance_recharge_keywords",
    "withdraw": "finance_withdraw_keywords",
    "pending": "finance_pending_keywords",
    "activity": "finance_activity_keywords",
}


KEYWORD_STOPWORDS = {
    "请问", "一下", "这个", "那个", "我们", "你们", "他们", "就是", "已经", "还是", "可以",
    "怎么", "为什么", "多少", "是否", "如果", "然后", "现在", "今天", "明天", "刚刚", "马上",
    "帮我", "需要", "想问", "咨询", "处理", "查询", "问题", "情况", "客服", "人工",
}


LEARNING_SAMPLE_IMPORT_ALLOWED_SOURCES = {'ai', 'human', 'knowledge', 'system'}
LEARNING_SAMPLE_IMPORT_HEADER_ALIASES = {
    'question': ['问题标准问法', '问题问法', '问题', '标准问法'],
    'similar': ['相似问法', '相似问法逗号隔开'],
    'answer': ['回复内容', '答案', '标准回复', '易发系列', '横版平台', '竖版平台', '开云系列', 'pg系列', '娱乐场系列'],
    'category': ['分类', '类型', '意图'],
    'keywords': ['关键词', '关键词空格隔开'],
    'platform': ['适用平台系列', '平台', '平台系列'],
}


def success(data=None):
    return {
        "code": 0,
        "message": "success",
        "data": data or {}
    }


def error(message, code=400):
    return {
        "code": code,
        "message": message
    }


def _normalize_keyword_word(raw):
    word = str(raw or "").strip().lower()
    if not word:
        return ""
    word = re.sub(r"\s+", "", word)
    if not word:
        return ""
    if len(word) < 2 or len(word) > 20:
        return ""
    if word in KEYWORD_STOPWORDS:
        return ""
    if re.fullmatch(r"[0-9]+", word):
        return ""
    return word


def _normalize_import_header(raw):
    text = str(raw or '').strip().lower()
    text = re.sub(r'[\s\n\r\t（）()【】\[\]]+', '', text)
    return text


def _get_import_aliases(field_name):
    return {_normalize_import_header(item) for item in LEARNING_SAMPLE_IMPORT_HEADER_ALIASES.get(field_name, [])}


def _extract_import_value(row_map, field_name):
    aliases = _get_import_aliases(field_name)
    for key, value in row_map.items():
        if key in aliases and value not in (None, ''):
            return value
    return None


def _extract_import_answer(row_map):
    aliases = _get_import_aliases('answer')
    for key, value in row_map.items():
        if key in aliases and value not in (None, ''):
            return str(value).strip(), key
    return '', None


def _split_import_questions(question, similar_raw=None):
    items = []
    seen = set()

    def _append(text):
        value = str(text or '').strip()
        if not value or value in seen:
            return
        seen.add(value)
        items.append(value)

    _append(question)
    if similar_raw:
        normalized = str(similar_raw).replace('；', ',').replace(';', ',').replace('，', ',')
        parts = re.split(r'[,\n]+', normalized)
        for part in parts:
            _append(part)
    return items


def _infer_learning_sample_intent(raw_category, question):
    text = f"{raw_category or ''} {question or ''}".lower()
    if any(token in text for token in ('提现', '提款', '出款')):
        return 'withdraw'
    if any(token in text for token in ('充值', '存款', '入款')):
        return 'recharge'
    if any(token in text for token in ('活动', '优惠', '奖励', '返利')):
        return 'activity'
    if any(token in text for token in ('游戏', '玩法', '规则')):
        return 'game_rule'
    if any(token in text for token in ('登录', '账号', '密码', '保险箱')):
        return 'account'
    return None


def _iter_learning_import_rows(file_storage, filename, expand_similar_questions=True):
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    content = file_storage.read()

    if ext != 'xlsx':
        raise ValueError('unsupported_learning_sample_import_format')

    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    for sheet in workbook.worksheets:
        rows = sheet.iter_rows(values_only=True)
        header = next(rows, None)
        if not header:
            continue

        header_keys = [_normalize_import_header(cell) for cell in header]
        if not any(key in _get_import_aliases('question') for key in header_keys):
            continue

        if not any(key in _get_import_aliases('answer') for key in header_keys):
            continue

        for row_index, row in enumerate(rows, start=2):
            row_map = {}
            for index, key in enumerate(header_keys):
                if not key:
                    continue
                row_map[key] = row[index] if index < len(row) else None

            question = str(_extract_import_value(row_map, 'question') or '').strip()
            answer, answer_field = _extract_import_answer(row_map)
            if not question or not answer:
                yield {
                    'sheet_name': sheet.title,
                    'row_index': row_index,
                    'status': 'invalid',
                    'reason': 'missing_question_or_answer',
                }
                continue

            similar_raw = _extract_import_value(row_map, 'similar') if expand_similar_questions else None
            questions = _split_import_questions(question, similar_raw)
            category = _extract_import_value(row_map, 'category')
            keywords = _extract_import_value(row_map, 'keywords')
            platform = _extract_import_value(row_map, 'platform')

            for question_item in questions:
                yield {
                    'sheet_name': sheet.title,
                    'row_index': row_index,
                    'status': 'ready',
                    'question': question_item,
                    'answer': answer,
                    'intent': _infer_learning_sample_intent(category, question_item),
                    'extra_data': {
                        'import': {
                            'filename': filename,
                            'sheet_name': sheet.title,
                            'row_index': row_index,
                            'answer_field': answer_field,
                            'category': str(category).strip() if category not in (None, '') else None,
                            'platform': str(platform).strip() if platform not in (None, '') else None,
                            'keywords': str(keywords).strip() if keywords not in (None, '') else None,
                        }
                    }
                }


def _write_learning_sample_import_audit(tenant_id, detail):
    log = OperationLog(
        operator=str(getattr(g, 'admin_username', 'admin') or 'admin'),
        operator_type='admin',
        operator_id=int(getattr(g, 'admin_id', 0) or 0),
        module='learning_samples',
        action='import',
        resource_type='tenant',
        resource_id=tenant_id,
        resource_name=f'tenant:{tenant_id}',
        description='导入学习样本',
        detail=detail,
        status='success',
        request_method=request.method,
        request_path=request.path,
        request_id=getattr(g, 'request_id', None),
        ip_address=request.remote_addr,
        user_agent=request.headers.get('User-Agent'),
    )
    db.session.add(log)
    db.session.commit()
    return log.id


def _build_learning_sample_import_summary(upload, tenant_id, source, expand_similar_questions=True):
    existing_hashes = {
        row[0]
        for row in db.session.query(LearningSample.question_hash).filter_by(
            tenant_id=tenant_id,
            source=source,
        ).all()
    }

    imported_count = 0
    skipped_count = 0
    invalid_count = 0
    sheets = {}
    preview = []
    import_items = []

    for item in _iter_learning_import_rows(upload, upload.filename, expand_similar_questions=expand_similar_questions):
        sheet_name = item.get('sheet_name') or 'unknown'
        sheet_summary = sheets.setdefault(sheet_name, {'imported': 0, 'skipped': 0, 'invalid': 0})

        if item.get('status') != 'ready':
            invalid_count += 1
            sheet_summary['invalid'] += 1
            continue

        import hashlib
        question = item['question']
        question_hash = hashlib.md5(question.encode('utf-8')).hexdigest()

        if question_hash in existing_hashes:
            skipped_count += 1
            sheet_summary['skipped'] += 1
            continue

        existing_hashes.add(question_hash)
        imported_count += 1
        sheet_summary['imported'] += 1
        import_items.append(item)
        if len(preview) < 20:
            preview.append({
                'question': question,
                'sheet_name': sheet_name,
                'intent': item.get('intent'),
            })

    return {
        'tenant_id': tenant_id,
        'filename': upload.filename,
        'source': source,
        'expand_similar_questions': expand_similar_questions,
        'imported_count': imported_count,
        'skipped_count': skipped_count,
        'invalid_count': invalid_count,
        'sheets': sheets,
        'preview': preview,
        'import_items': import_items,
    }


def _split_csv_keywords(raw):
    result = []
    seen = set()
    for item in str(raw or "").split(","):
        word = _normalize_keyword_word(item)
        if not word or word in seen:
            continue
        seen.add(word)
        result.append(word)
    return result


def _build_existing_keyword_map(tenant_id):
    existing = {}
    for intent, config_key in INTENT_KEY_TO_CONFIG.items():
        value = tenant_strategy_service.get_config_value(tenant_id, config_key)
        existing[intent] = _split_csv_keywords(value)
    return existing


def _calc_learning_keyword_suggestions(tenant_id, days=7, top_k=8):
    days = max(1, min(int(days or 7), 30))
    top_k = max(1, min(int(top_k or 8), 20))
    cutoff = datetime.utcnow() - timedelta(days=days)
    existing_map = _build_existing_keyword_map(tenant_id)

    rows = (
        LearningSample.query
        .filter(
            LearningSample.tenant_id == tenant_id,
            LearningSample.created_at >= cutoff,
            LearningSample.question.isnot(None),
            LearningSample.intent.in_(list(INTENT_KEY_TO_CONFIG.keys())),
        )
        .order_by(LearningSample.created_at.desc())
        .all()
    )

    buckets = {
        intent: {
            "weights": {},
            "counts": {},
            "last_seen": {},
            "sample_count": 0,
        }
        for intent in INTENT_KEY_TO_CONFIG.keys()
    }

    for sample in rows:
        intent = (sample.intent or "").strip().lower()
        if intent not in buckets:
            continue

        buckets[intent]["sample_count"] += 1
        tokens = LearningSample._tokenize_text(sample.question or "")
        token_set = set()
        for token in tokens:
            normalized = _normalize_keyword_word(token)
            if normalized:
                token_set.add(normalized)

        if not token_set:
            continue

        weight = 1.0
        rating = sample.user_rating if sample.user_rating is not None else 0
        if rating and rating <= 2:
            weight = 1.8
        elif rating and rating <= 3:
            weight = 1.3
        if sample.issues:
            weight += 0.2

        for token in token_set:
            if token in existing_map.get(intent, []):
                continue
            buckets[intent]["weights"][token] = buckets[intent]["weights"].get(token, 0.0) + weight
            buckets[intent]["counts"][token] = buckets[intent]["counts"].get(token, 0) + 1
            prev_seen = buckets[intent]["last_seen"].get(token)
            if prev_seen is None or (sample.created_at and sample.created_at > prev_seen):
                buckets[intent]["last_seen"][token] = sample.created_at

    suggestions = {}
    total_candidates = 0
    for intent, stats in buckets.items():
        ranked = sorted(
            stats["weights"].items(),
            key=lambda item: (item[1], stats["counts"].get(item[0], 0)),
            reverse=True,
        )
        items = []
        for word, score in ranked[:top_k]:
            items.append({
                "keyword": word,
                "score": round(float(score), 3),
                "count": int(stats["counts"].get(word, 0)),
                "last_seen_at": (
                    stats["last_seen"].get(word).isoformat()
                    if stats["last_seen"].get(word)
                    else None
                ),
            })

        total_candidates += len(items)
        suggestions[intent] = {
            "sample_count": int(stats["sample_count"]),
            "current_keywords": existing_map.get(intent, []),
            "suggestions": items,
        }

    return {
        "tenant_id": tenant_id,
        "window_days": days,
        "generated_at": datetime.utcnow().isoformat(),
        "total_samples": len(rows),
        "total_candidates": total_candidates,
        "intents": suggestions,
    }


DEFAULT_LEARNING_POLICY = {
    'llm_candidate_enabled': False,
    'llm_min_intent_confidence': 0.85,
    'auto_apply_enabled': True,
    'high_risk_manual_review_required': True,
    'auto_apply_base_quality': 0.8,
    'auto_apply_high_risk_quality': 0.9,
    'auto_apply_min_improvement': 0.1,
    'high_risk_intents': ['withdraw', 'recharge', 'refund', 'billing', 'payment'],
    'high_risk_user_levels': ['risk'],
}

# 三档预设策略
POLICY_PRESETS = {
    'conservative': {
        'label': '保守模式',
        'description': '禁用 LLM 候选，仅接受高质量优化结果，自动应用阈值最高，适合金融/支付类场景。',
        'policy': {
            'llm_candidate_enabled': False,
            'llm_min_intent_confidence': 0.92,
            'auto_apply_enabled': True,
            'high_risk_manual_review_required': True,
            'auto_apply_base_quality': 0.90,
            'auto_apply_high_risk_quality': 0.95,
            'auto_apply_min_improvement': 0.15,
            'high_risk_intents': ['withdraw', 'recharge', 'refund', 'billing', 'payment', 'loan'],
            'high_risk_user_levels': ['risk', 'vip'],
        },
    },
    'balanced': {
        'label': '均衡模式',
        'description': '启用 LLM 候选（高置信度），自动应用阈值适中，兼顾效果与安全，推荐默认使用。',
        'policy': {
            'llm_candidate_enabled': True,
            'llm_min_intent_confidence': 0.85,
            'auto_apply_enabled': True,
            'high_risk_manual_review_required': True,
            'auto_apply_base_quality': 0.82,
            'auto_apply_high_risk_quality': 0.90,
            'auto_apply_min_improvement': 0.10,
            'high_risk_intents': ['withdraw', 'recharge', 'refund', 'billing', 'payment'],
            'high_risk_user_levels': ['risk'],
        },
    },
    'aggressive': {
        'label': '激进模式',
        'description': '全面启用 LLM 候选，自动应用阈值较低，快速积累知识库，适合低风险/测试场景。',
        'policy': {
            'llm_candidate_enabled': True,
            'llm_min_intent_confidence': 0.75,
            'auto_apply_enabled': True,
            'high_risk_manual_review_required': False,
            'auto_apply_base_quality': 0.72,
            'auto_apply_high_risk_quality': 0.82,
            'auto_apply_min_improvement': 0.05,
            'high_risk_intents': ['withdraw', 'recharge'],
            'high_risk_user_levels': ['risk'],
        },
    },
}


LEARNING_POLICY_CONFIG_KEY = 'learning.policy'
LEARNING_POLICY_SNAPSHOT_KEY = 'learning.policy.snapshot.latest'


def _normalize_learning_policy(payload):
    data = payload or {}

    merged = {**DEFAULT_LEARNING_POLICY, **data}

    # 布尔项
    merged['llm_candidate_enabled'] = bool(merged.get('llm_candidate_enabled'))
    merged['auto_apply_enabled'] = bool(merged.get('auto_apply_enabled'))
    merged['high_risk_manual_review_required'] = bool(merged.get('high_risk_manual_review_required', True))

    # 数值项（含边界）
    def _to_float(name, minimum, maximum):
        value = merged.get(name)
        try:
            value = float(value)
        except Exception:
            value = DEFAULT_LEARNING_POLICY[name]
        value = max(minimum, min(maximum, value))
        merged[name] = round(value, 4)

    _to_float('llm_min_intent_confidence', 0.0, 1.0)
    _to_float('auto_apply_base_quality', 0.0, 1.0)
    _to_float('auto_apply_high_risk_quality', 0.0, 1.0)
    _to_float('auto_apply_min_improvement', 0.0, 1.0)

    # 分层阈值保障：高风险不低于普通阈值
    if merged['auto_apply_high_risk_quality'] < merged['auto_apply_base_quality']:
        merged['auto_apply_high_risk_quality'] = merged['auto_apply_base_quality']

    # 列表项
    for key in ('high_risk_intents', 'high_risk_user_levels'):
        val = merged.get(key)
        if not isinstance(val, list):
            val = DEFAULT_LEARNING_POLICY[key]
        merged[key] = [str(v).strip() for v in val if str(v).strip()]

    return merged


def _load_learning_policy(tenant_id):
    raw = TenantConfig.get_config(tenant_id, LEARNING_POLICY_CONFIG_KEY)
    if raw:
        try:
            policy = json.loads(raw)
        except Exception:
            policy = {}
        return _normalize_learning_policy(policy), 'tenant_config'
    return _normalize_learning_policy({}), 'default'


def _load_learning_policy_snapshot(tenant_id):
    raw = TenantConfig.get_config(tenant_id, LEARNING_POLICY_SNAPSHOT_KEY)
    if not raw:
        return None

    try:
        snapshot = json.loads(raw)
    except Exception:
        return None

    if not isinstance(snapshot, dict):
        return None

    policy = snapshot.get('policy') or {}
    snapshot['policy'] = _normalize_learning_policy(policy)
    return snapshot


def _save_learning_policy_snapshot(tenant_id, previous_policy, previous_source, reason):
    snapshot = {
        'policy': _normalize_learning_policy(previous_policy or {}),
        'previous_source': previous_source,
        'captured_at': datetime.utcnow().isoformat(),
        'captured_by': int(getattr(g, 'admin_id', 0) or 0),
        'captured_by_name': str(getattr(g, 'admin_username', 'admin') or 'admin'),
        'reason': reason,
        'request_id': getattr(g, 'request_id', None),
    }
    TenantConfig.set_config(tenant_id, LEARNING_POLICY_SNAPSHOT_KEY, json.dumps(snapshot, ensure_ascii=False))
    return snapshot


def _write_learning_policy_audit(tenant_id, action, description, detail):
    log = OperationLog(
        operator=str(getattr(g, 'admin_username', 'admin') or 'admin'),
        operator_type='admin',
        operator_id=int(getattr(g, 'admin_id', 0) or 0),
        module='learning_policy',
        action=action,
        resource_type='tenant',
        resource_id=tenant_id,
        resource_name=f'tenant:{tenant_id}',
        description=description,
        detail=detail,
        status='success',
        request_method=request.method,
        request_path=request.path,
        request_id=getattr(g, 'request_id', None),
        ip_address=request.remote_addr,
        user_agent=request.headers.get('User-Agent'),
    )
    db.session.add(log)
    db.session.commit()
    return log.id


def _safe_percent(numerator, denominator):
    if not denominator:
        return 0.0
    return round(float(numerator) * 100.0 / float(denominator), 2)


def _build_status_metrics(tenant_ids):
    if not tenant_ids:
        return {
            'total_samples': 0,
            'pending_samples': 0,
            'optimized_count': 0,
            'applied_count': 0,
            'today_samples': 0,
            'avg_rating': 0.0,
            'optimization_rate': 0.0,
            'auto_apply_rate': 0.0,
            'health_score': 0.0,
        }

    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

    total_samples = LearningSample.query.filter(
        LearningSample.tenant_id.in_(tenant_ids)
    ).count()

    today_samples = LearningSample.query.filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.created_at >= today_start
    ).count()

    status_rows = db.session.query(
        LearningSample.status,
        func.count(LearningSample.id)
    ).filter(
        LearningSample.tenant_id.in_(tenant_ids)
    ).group_by(LearningSample.status).all()
    status_map = {row[0]: row[1] for row in status_rows}

    pending_samples = status_map.get('pending', 0)
    optimized_only = status_map.get('optimized', 0)
    applied_count = status_map.get('applied', 0)
    optimized_count = optimized_only + applied_count

    avg_rating = db.session.query(func.avg(LearningSample.user_rating)).filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.user_rating.isnot(None)
    ).scalar() or 0

    optimization_rate = _safe_percent(optimized_count, max(total_samples, 1))
    auto_apply_rate = _safe_percent(applied_count, max(optimized_count, 1))

    score_quality = min(100.0, max(0.0, (float(avg_rating) / 5.0) * 60.0))
    score_throughput = min(40.0, max(0.0, (1.0 - (pending_samples / max(total_samples, 1))) * 40.0))
    health_score = round(score_quality + score_throughput, 2)

    return {
        'total_samples': total_samples,
        'pending_samples': pending_samples,
        'optimized_count': optimized_count,
        'applied_count': applied_count,
        'today_samples': today_samples,
        'avg_rating': round(float(avg_rating), 2),
        'optimization_rate': optimization_rate,
        'auto_apply_rate': auto_apply_rate,
        'health_score': health_score,
    }


def _normalize_status_payload(base_status, tenant_ids, total_tenants):
    metrics = _build_status_metrics(tenant_ids)
    payload = {
        'total_tenants': total_tenants,
        'timestamp': datetime.utcnow().isoformat(),
        'status': base_status.get('status', 'idle') if isinstance(base_status, dict) else 'idle',
        'last_learning': base_status.get('last_learning') if isinstance(base_status, dict) else None,
        **metrics,
    }

    # 兼容旧字段
    payload['total_pending'] = metrics['pending_samples']
    payload['total_optimized'] = metrics['optimized_count']
    payload['total_applied'] = metrics['applied_count']

    return payload


def _build_report_metrics(tenant_ids, days):
    now = datetime.utcnow()
    start_date = now - timedelta(days=days)
    previous_start = start_date - timedelta(days=days)

    if not tenant_ids:
        return {
            'week_stats': {'new_samples': 0, 'optimized': 0, 'applied': 0},
            'avg_improvement': 0.0,
            'satisfaction_change': 0.0,
            'trends': [],
            'issues_distribution': {},
            'before_after_apply': {
                'baseline_rating': 0.0,
                'estimated_after_rating': 0.0,
                'estimated_delta': 0.0,
            },
            'apply_source_distribution': {},
            'rollback_signal': {
                'level': 'low',
                'rejected_rate': 0.0,
                'low_rating_applied_rate': 0.0,
            },
        }

    week_new = LearningSample.query.filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.created_at >= start_date
    ).count()

    week_optimized = LearningSample.query.filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.status.in_(['optimized', 'applied']),
        LearningSample.optimized_at >= start_date
    ).count()

    week_applied = LearningSample.query.filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.status == 'applied',
        LearningSample.optimized_at >= start_date
    ).count()

    avg_improvement = db.session.query(func.avg(LearningSample.improvement_score)).filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.optimized_at >= start_date,
        LearningSample.improvement_score.isnot(None)
    ).scalar() or 0

    current_avg = db.session.query(func.avg(LearningSample.user_rating)).filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.created_at >= start_date,
        LearningSample.user_rating.isnot(None)
    ).scalar() or 0

    previous_avg = db.session.query(func.avg(LearningSample.user_rating)).filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.created_at >= previous_start,
        LearningSample.created_at < start_date,
        LearningSample.user_rating.isnot(None)
    ).scalar() or 0

    trend_rows = db.session.query(
        func.date(LearningSample.created_at).label('date'),
        func.avg(LearningSample.user_rating).label('avg_rating'),
        func.avg(LearningSample.improvement_score).label('avg_improvement_score'),
        func.count(LearningSample.id).label('samples'),
        func.sum(case((LearningSample.status.in_(['optimized', 'applied']), 1), else_=0)).label('optimized')
    ).filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.created_at >= start_date
    ).group_by(
        func.date(LearningSample.created_at)
    ).order_by(
        func.date(LearningSample.created_at)
    ).all()

    trends = []
    for row in trend_rows:
        samples = int(row.samples or 0)
        optimized = int(row.optimized or 0)
        fallback_improvement = (optimized / samples) if samples else 0
        trends.append({
            'date': str(row.date),
            'avg_rating': round(float(row.avg_rating or 0), 2),
            'improvement_score': round(float(row.avg_improvement_score or fallback_improvement), 4),
            'samples': samples,
            'optimized': optimized,
        })

    issue_rows = db.session.query(
        LearningSample.issues
    ).filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.created_at >= start_date,
        LearningSample.issues.isnot(None)
    ).all()
    issues_distribution = {}
    for (issues,) in issue_rows:
        if not isinstance(issues, list):
            continue
        for issue in issues:
            issues_distribution[issue] = issues_distribution.get(issue, 0) + 1

    # 效果指标：应用前后估算、应用来源分布、回滚信号
    applied_samples = LearningSample.query.filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.status == 'applied',
        LearningSample.optimized_at >= start_date
    ).all()
    apply_source_distribution = {}
    for sample in applied_samples:
        extra = sample.extra_data or {}
        apply_source = extra.get('apply_source') or 'unknown'
        apply_source_distribution[apply_source] = apply_source_distribution.get(apply_source, 0) + 1

    baseline_rating = db.session.query(func.avg(LearningSample.user_rating)).filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.status.in_(['optimized', 'applied']),
        LearningSample.optimized_at >= start_date,
        LearningSample.user_rating.isnot(None)
    ).scalar() or 0

    # 估算应用后评分：以历史评分 + 提升分数*5（上限 5 分）
    estimated_after_rating = min(5.0, float(baseline_rating) + float(avg_improvement) * 5.0)
    estimated_delta = estimated_after_rating - float(baseline_rating)

    rejected_count = LearningSample.query.filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.status.in_(['rejected', 'rework']),
        func.coalesce(LearningSample.reviewed_at, LearningSample.optimized_at) >= start_date
    ).count()

    low_rating_applied_count = LearningSample.query.filter(
        LearningSample.tenant_id.in_(tenant_ids),
        LearningSample.status == 'applied',
        LearningSample.optimized_at >= start_date,
        LearningSample.user_rating.isnot(None),
        LearningSample.user_rating <= 2
    ).count()

    rejected_rate = _safe_percent(rejected_count, max(week_optimized + rejected_count, 1))
    low_rating_applied_rate = _safe_percent(low_rating_applied_count, max(week_applied, 1))

    rollback_level = 'low'
    if rejected_rate >= 30 or low_rating_applied_rate >= 40:
        rollback_level = 'high'
    elif rejected_rate >= 15 or low_rating_applied_rate >= 20:
        rollback_level = 'medium'

    return {
        'week_stats': {
            'new_samples': week_new,
            'optimized': week_optimized,
            'applied': week_applied,
        },
        'avg_improvement': round(float(avg_improvement), 4),
        'satisfaction_change': round(float(current_avg) - float(previous_avg), 2),
        'trends': trends,
        'issues_distribution': issues_distribution,
        'before_after_apply': {
            'baseline_rating': round(float(baseline_rating), 2),
            'estimated_after_rating': round(float(estimated_after_rating), 2),
            'estimated_delta': round(float(estimated_delta), 2),
        },
        'apply_source_distribution': apply_source_distribution,
        'rollback_signal': {
            'level': rollback_level,
            'rejected_rate': rejected_rate,
            'low_rating_applied_rate': low_rating_applied_rate,
        },
    }


def _normalize_report_payload(base_report, tenant_ids, days, tenant_id=None):
    metrics = _build_report_metrics(tenant_ids, days)
    report = base_report if isinstance(base_report, dict) else {}

    # 确保前端需要字段完整
    normalized = {
        'tenant_id': tenant_id,
        'trends': report.get('trends') or metrics['trends'],
        'issues_distribution': report.get('issues_distribution') or metrics['issues_distribution'],
        'week_stats': metrics['week_stats'],
        'avg_improvement': metrics['avg_improvement'],
        'satisfaction_change': metrics['satisfaction_change'],
        'before_after_apply': metrics['before_after_apply'],
        'apply_source_distribution': metrics['apply_source_distribution'],
        'rollback_signal': metrics['rollback_signal'],
        'effect_metrics': {
            'before_after_apply': metrics['before_after_apply'],
            'apply_source_distribution': metrics['apply_source_distribution'],
            'rollback_signal': metrics['rollback_signal'],
        },
    }

    # 保留已有信息，避免破坏旧消费方
    for key in ('summary', 'quality_distribution', 'scene_stats', 'root_causes', 'recent_tasks', 'report_date', 'period'):
        if key in report:
            normalized[key] = report[key]

    # 统一趋势字段，前端按 improvement_score 读取
    fixed_trends = []
    for item in normalized.get('trends', []):
        if not isinstance(item, dict):
            continue
        samples = item.get('samples') or 0
        optimized = item.get('optimized') or 0
        improvement_score = item.get('improvement_score')
        if improvement_score is None:
            improvement_score = (optimized / samples) if samples else 0
        fixed_trends.append({
            **item,
            'improvement_score': float(improvement_score or 0),
        })
    normalized['trends'] = fixed_trends

    return normalized


@bp.route("/status", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取学习系统状态"
})
def get_learning_status():
    """获取学习系统整体状态"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        
        from models.tenant import Tenant
        if tenant_id:
            tenant_ids = [tenant_id]
            base_status = learning_service.get_learning_status(tenant_id)
            return success(_normalize_status_payload(base_status, tenant_ids, total_tenants=1))

        tenants = Tenant.query.filter_by(status=1).all()
        tenant_ids = [t.id for t in tenants]
        return success(_normalize_status_payload({}, tenant_ids, total_tenants=len(tenant_ids)))
    except Exception as e:
        current_app.logger.error(f"获取学习状态失败: {str(e)}")
        return error("get_learning_status_failed", 500)


@bp.route("/samples", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取学习样本列表"
})
def get_samples():
    """获取学习样本列表"""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        tenant_id = request.args.get("tenant_id", type=int)
        status = request.args.get("status")  # pending, rework, optimized, applied, rejected
        source = request.args.get("source")  # ai, human, knowledge
        min_rating = request.args.get("min_rating", type=float)
        search = str(request.args.get('search') or '').strip()
        rating = request.args.get('rating', type=float)
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")

        if rating is not None and min_rating is None:
            min_rating = rating

        query = LearningSample.query

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        if status:
            query = query.filter_by(status=status)
        if source:
            query = query.filter_by(source=source)
        if search:
            query = query.filter(LearningSample.question.ilike(f"%{search}%"))
        if min_rating is not None:
            query = query.filter(LearningSample.user_rating >= min_rating)
        if start_date:
            query = query.filter(LearningSample.created_at >= datetime.fromisoformat(start_date))
        if end_date:
            query = query.filter(LearningSample.created_at <= datetime.fromisoformat(end_date))

        pagination = query.order_by(LearningSample.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        # 增强返回数据，添加租户名称
        items = []
        for sample in pagination.items:
            item_dict = sample.to_dict()
            if sample.tenant:
                item_dict['tenant_name'] = sample.tenant.platform_name
            items.append(item_dict)

        return success({
            'items': items,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        })
    except Exception as e:
        current_app.logger.error(f"获取学习样本失败: {str(e)}")
        return error("get_samples_failed", 500)


@bp.route("/samples/<int:sample_id>", methods=["PUT"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "修改学习样本"
})
def update_learning_sample(sample_id):
    """修改学习样本内容，仅支持修改 pending/rejected/rework 状态的样本"""
    try:
        data = request.json or {}
        sample = db.session.get(LearningSample, sample_id)
        if not sample:
            return error("sample_not_found", 404)

        # 仅允许修改特定状态的样本
        if sample.status not in ('pending', 'rejected', 'rework'):
            return error(f"cannot_edit_sample_with_status_{sample.status}", 400)

        # 更新允许修改的字段
        editable_fields = {
            'question': str,
            'answer': str,
            'intent': (str, type(None)),
            'scene': (str, type(None)),
            'user_level': (str, type(None)),
            'issues': (list, type(None)),
            'user_rating': (int, float, type(None)),
            'review_comment': (str, type(None)),
        }

        extra_data = sample.extra_data or {}
        modified_fields = []
        before_snapshot = {
            'question': sample.question,
            'answer': sample.answer,
            'status': sample.status,
        }

        for field, type_spec in editable_fields.items():
            if field not in data:
                continue

            value = data[field]
            
            # 类型检查
            if isinstance(type_spec, tuple):
                allowed_types = type_spec
                if value is not None and not isinstance(value, allowed_types):
                    return error(f"invalid_type_for_field_{field}", 400)
            else:
                if value is not None and not isinstance(value, type_spec):
                    return error(f"invalid_type_for_field_{field}", 400)

            # 必填字段检查
            if field in ('question', 'answer'):
                value_str = str(value or '').strip()
                if not value_str:
                    return error(f"field_{field}_cannot_be_empty", 400)
                value = value_str

            setattr(sample, field, value)
            modified_fields.append(field)

        # 重新计算问题哈希（如果问题被修改）
        if 'question' in data:
            import hashlib
            sample.question_hash = hashlib.md5(sample.question.encode('utf-8')).hexdigest()

        # 修改后状态回到 pending，标记需要重新学习
        sample.status = 'pending'
        sample.optimized_answer = None
        sample.improvement_score = None
        sample.optimized_at = None
        sample.reviewed_by = g.admin_id
        sample.reviewed_at = datetime.utcnow()
        sample.updated_at = datetime.utcnow()

        # 记录修改历史，保留编辑前原文，避免“原答案丢失”
        modify_history = extra_data.get('modify_history') or []
        modify_history.append({
            'modified_by': g.admin_id,
            'modified_at': datetime.utcnow().isoformat(),
            'fields_changed': modified_fields,
            'before': before_snapshot,
            'after': {
                'question': sample.question,
                'answer': sample.answer,
                'status': sample.status,
            }
        })
        extra_data['modify_history'] = modify_history[-10:]  # 只保留最近10条修改
        sample.extra_data = extra_data

        db.session.commit()

        return success({
            'sample_id': sample.id,
            'status': sample.status,
            'message': '样本已修改，状态已重置为待处理'
        })
    except Exception as e:
        current_app.logger.error(f"修改学习样本失败: {str(e)}")
        return error("update_sample_failed", 500)


@bp.route("/samples/import", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "导入学习样本"
})
def import_learning_samples():
    """从 Excel 导入学习样本，并可选自动触发一轮学习。"""
    try:
        tenant_id = int(request.form.get('tenant_id') or 0)
        default_rating = float(request.form.get('default_rating') or 2)
        source = str(request.form.get('source') or 'knowledge').strip().lower()
        expand_similar_questions = str(request.form.get('expand_similar_questions', 'true')).strip().lower() != 'false'
        auto_trigger_learning = str(request.form.get('auto_trigger_learning', 'false')).strip().lower() == 'true'
        upload = request.files.get('file')

        if not tenant_id:
            return error('tenant_id_required', 400)
        if upload is None or not upload.filename:
            return error('file_required', 400)
        if source not in LEARNING_SAMPLE_IMPORT_ALLOWED_SOURCES:
            return error('invalid_source', 400)
        if default_rating <= 0 or default_rating > 4:
            return error('default_rating_must_be_between_1_and_4', 400)
        if not upload.filename.lower().endswith('.xlsx'):
            return error('unsupported_learning_sample_import_format', 400)

        summary = _build_learning_sample_import_summary(
            upload,
            tenant_id=tenant_id,
            source=source,
            expand_similar_questions=expand_similar_questions,
        )

        for item in summary.pop('import_items', []):
            import hashlib
            question = item['question']
            question_hash = hashlib.md5(question.encode('utf-8')).hexdigest()

            sample = LearningSample(
                tenant_id=tenant_id,
                question=question,
                question_hash=question_hash,
                answer=item['answer'],
                source=source,
                intent=item.get('intent'),
                user_rating=default_rating,
                status='pending',
                resolved=False,
                extra_data=item.get('extra_data') or {},
            )
            sample.analyze_issues()
            db.session.add(sample)

        db.session.commit()

        trigger_result = None
        if auto_trigger_learning and summary['imported_count'] > 0:
            trigger_result = learning_service.trigger_learning_async(tenant_id, force=True)

        payload = {
            **summary,
            'default_rating': default_rating,
            'auto_trigger_learning': auto_trigger_learning,
            'trigger_result': trigger_result,
        }
        audit_log_id = _write_learning_sample_import_audit(tenant_id, payload)
        payload['audit_log_id'] = audit_log_id
        return success(payload)
    except ValueError as e:
        db.session.rollback()
        current_app.logger.error(f"导入学习样本失败: {str(e)}")
        return error(str(e), 400)
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"导入学习样本失败: {str(e)}", exc_info=True)
        return error('import_learning_samples_failed', 500)


@bp.route("/samples/import/preview", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "预览学习样本导入结果"
})
def preview_learning_samples_import():
    """在正式导入前预览可识别的学习样本。"""
    try:
        tenant_id = int(request.form.get('tenant_id') or 0)
        source = str(request.form.get('source') or 'knowledge').strip().lower()
        expand_similar_questions = str(request.form.get('expand_similar_questions', 'true')).strip().lower() != 'false'
        upload = request.files.get('file')

        if not tenant_id:
            return error('tenant_id_required', 400)
        if upload is None or not upload.filename:
            return error('file_required', 400)
        if source not in LEARNING_SAMPLE_IMPORT_ALLOWED_SOURCES:
            return error('invalid_source', 400)
        if not upload.filename.lower().endswith('.xlsx'):
            return error('unsupported_learning_sample_import_format', 400)

        summary = _build_learning_sample_import_summary(
            upload,
            tenant_id=tenant_id,
            source=source,
            expand_similar_questions=expand_similar_questions,
        )
        summary.pop('import_items', None)
        return success(summary)
    except ValueError as e:
        current_app.logger.error(f"预览学习样本导入失败: {str(e)}")
        return error(str(e), 400)
    except Exception as e:
        current_app.logger.error(f"预览学习样本导入失败: {str(e)}", exc_info=True)
        return error('preview_learning_samples_import_failed', 500)


@bp.route("/optimizations", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取优化建议列表"
})
def get_optimizations():
    """获取优化建议列表（已优化的样本）"""
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))
        tenant_id = request.args.get("tenant_id", type=int)
        status = request.args.get("status", "pending")  # pending, rework, applied, rejected

        query = LearningSample.query.filter(
            LearningSample.status.in_(['optimized', 'applied', 'rework', 'rejected'])
        )

        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        if status:
            if status == 'pending':
                query = query.filter(LearningSample.status == 'optimized')
            else:
                query = query.filter_by(status=status)

        pagination = query.order_by(
            func.coalesce(LearningSample.optimized_at, LearningSample.reviewed_at, LearningSample.created_at).desc()
        ).paginate(
            page=page, per_page=per_page, error_out=False
        )

        items = []
        for sample in pagination.items:
            item_dict = sample.to_dict()
            if sample.tenant:
                item_dict['tenant_name'] = sample.tenant.platform_name
            items.append(item_dict)

        return success({
            'items': items,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'pages': pagination.pages
        })
    except Exception as e:
        current_app.logger.error(f"获取优化建议失败: {str(e)}")
        return error("get_optimizations_failed", 500)


@bp.route("/apply/<int:sample_id>", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "应用优化建议"
})
def apply_optimization(sample_id):
    """应用优化建议到知识库"""
    try:
        sample = db.session.get(LearningSample, sample_id)
        if not sample:
            return error("sample_not_found", 404)

        if sample.status not in ['optimized', 'pending']:
            return error("invalid_status", 400)

        # 应用前快照（用于后续批次回滚）
        existing = KnowledgeBase.query.filter_by(
            tenant_id=sample.tenant_id,
            content=sample.question
        ).first()
        if existing:
            rollback_snapshot = {
                'mode': 'update',
                'knowledge_id': existing.id,
                'previous_title': existing.title,
                'previous_content': existing.content,
                'previous_response': existing.response,
                'previous_keywords': existing.keywords,
                'previous_is_active': existing.is_active,
                'new_response': sample.optimized_answer,
            }
        else:
            rollback_snapshot = {
                'mode': 'create',
                'knowledge_id': None,
                'new_response': sample.optimized_answer,
            }

        # 应用到知识库
        kb = sample.apply_to_knowledge_base(created_by=g.admin_id)
        
        if not kb:
            return error("apply_failed", 500)

        apply_batch_id = f"manual-{sample.tenant_id}-{sample.id}-{int(datetime.utcnow().timestamp())}"
        rollback_snapshot['knowledge_id'] = kb.id
        sample.extra_data = {
            **(sample.extra_data or {}),
            'apply_source': 'manual',
            'apply_batch_id': apply_batch_id,
            'knowledge_id': kb.id,
            'applied_by': g.admin_id,
            'applied_at': datetime.utcnow().isoformat(),
            'rollback_snapshot': rollback_snapshot,
        }
        db.session.commit()

        return success({
            'sample_id': sample.id,
            'knowledge_id': kb.id,
            'apply_batch_id': apply_batch_id,
            'status': 'applied'
        })
    except Exception as e:
        current_app.logger.error(f"应用优化失败: {str(e)}")
        return error("apply_optimization_failed", 500)


@bp.route("/reject/<int:sample_id>", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "拒绝优化建议"
})
def reject_optimization(sample_id):
    """退回优化建议并进入下一轮重做"""
    try:
        data = request.json or {}
        sample = db.session.get(LearningSample, sample_id)
        if not sample:
            return error("sample_not_found", 404)

        if sample.status != 'optimized':
            return error("invalid_status", 400)

        comment = str(data.get('comment') or '').strip()
        reviewed_at = datetime.utcnow()
        extra_data = sample.extra_data or {}
        rework_meta = {
            **(extra_data.get('rework') or {}),
            'last_rejected_optimized_answer': sample.optimized_answer,
            'last_rejected_improvement_score': sample.improvement_score,
            'last_rejected_at': reviewed_at.isoformat(),
            'last_rejected_by': g.admin_id,
        }
        if comment:
            rework_meta['last_rejected_comment'] = comment

        sample.status = 'rework'
        sample.reviewed_by = g.admin_id
        sample.reviewed_at = reviewed_at
        sample.review_comment = comment
        sample.extra_data = {
            **extra_data,
            'rework': rework_meta,
        }
        sample.optimized_answer = None
        sample.improvement_score = None
        sample.optimized_at = None

        db.session.commit()

        return success({
            'sample_id': sample.id,
            'status': 'rework'
        })
    except Exception as e:
        current_app.logger.error(f"拒绝优化失败: {str(e)}")
        return error("reject_optimization_failed", 500)


@bp.route("/rollback/batch", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "按批次回滚学习应用"
})
def rollback_learning_batch():
    """根据 apply_batch_id 回滚已应用优化。"""
    try:
        data = request.json or {}
        tenant_id = int(data.get("tenant_id") or 0)
        apply_batch_id = str(data.get("apply_batch_id") or "").strip()
        dry_run = bool(data.get("dry_run", False))

        if not tenant_id:
            return error("tenant_id_required", 400)
        if not apply_batch_id:
            return error("apply_batch_id_required", 400)

        candidates = LearningSample.query.filter_by(
            tenant_id=tenant_id,
            status='applied'
        ).all()

        targets = []
        for sample in candidates:
            extra = sample.extra_data or {}
            if str(extra.get('apply_batch_id') or '').strip() == apply_batch_id:
                targets.append(sample)

        def _write_rollback_audit(result_payload):
            log = OperationLog(
                operator=str(getattr(g, 'admin_username', 'admin') or 'admin'),
                operator_type='admin',
                operator_id=int(getattr(g, 'admin_id', 0) or 0),
                module='learning',
                action='rollback_batch',
                resource_type='tenant',
                resource_id=tenant_id,
                resource_name=f"tenant:{tenant_id}",
                description='按批次回滚学习应用',
                detail={
                    'apply_batch_id': apply_batch_id,
                    'dry_run': dry_run,
                    **result_payload,
                },
                status='success',
                request_method=request.method,
                request_path=request.path,
                request_id=getattr(g, 'request_id', None),
                ip_address=request.remote_addr,
                user_agent=request.headers.get('User-Agent'),
            )
            db.session.add(log)
            db.session.commit()
            return log.id

        if not targets:
            payload = {
                'tenant_id': tenant_id,
                'apply_batch_id': apply_batch_id,
                'dry_run': dry_run,
                'target_count': 0,
                'rolled_back': 0,
                'skipped': 0,
                'details': [],
            }
            audit_log_id = _write_rollback_audit(payload)
            payload['audit_log_id'] = audit_log_id
            return success(payload)

        rolled_back = 0
        skipped = 0
        details = []

        for sample in targets:
            extra = sample.extra_data or {}
            snapshot = extra.get('rollback_snapshot') or {}
            mode = snapshot.get('mode')
            knowledge_id = extra.get('knowledge_id') or snapshot.get('knowledge_id')

            kb = db.session.get(KnowledgeBase, knowledge_id) if knowledge_id else None
            if kb is None:
                kb = KnowledgeBase.query.filter_by(
                    tenant_id=tenant_id,
                    content=sample.question
                ).first()

            if kb is None:
                skipped += 1
                details.append({'sample_id': sample.id, 'status': 'skipped', 'reason': 'knowledge_not_found'})
                continue

            if mode == 'create':
                expected_new_response = snapshot.get('new_response') or sample.optimized_answer
                if kb.content != sample.question or kb.response != expected_new_response:
                    skipped += 1
                    details.append({'sample_id': sample.id, 'status': 'skipped', 'reason': 'knowledge_changed'})
                    continue

                if not dry_run:
                    db.session.delete(kb)
                    sample.status = 'optimized'
                    sample.reviewed_by = g.admin_id
                    sample.reviewed_at = datetime.utcnow()
                    sample.review_comment = f"rollback batch {apply_batch_id}"
                    sample.extra_data = {
                        **extra,
                        'rollback': {
                            'by': g.admin_id,
                            'at': datetime.utcnow().isoformat(),
                            'batch_id': apply_batch_id,
                            'mode': mode,
                        }
                    }

                rolled_back += 1
                details.append({'sample_id': sample.id, 'knowledge_id': kb.id, 'status': 'rolled_back', 'mode': mode})
                continue

            if mode == 'update':
                if not dry_run:
                    kb.title = snapshot.get('previous_title')
                    kb.content = snapshot.get('previous_content')
                    kb.response = snapshot.get('previous_response')
                    kb.keywords = snapshot.get('previous_keywords')
                    kb.is_active = snapshot.get('previous_is_active', kb.is_active)
                    kb.updated_at = datetime.utcnow()

                    sample.status = 'optimized'
                    sample.reviewed_by = g.admin_id
                    sample.reviewed_at = datetime.utcnow()
                    sample.review_comment = f"rollback batch {apply_batch_id}"
                    sample.extra_data = {
                        **extra,
                        'rollback': {
                            'by': g.admin_id,
                            'at': datetime.utcnow().isoformat(),
                            'batch_id': apply_batch_id,
                            'mode': mode,
                        }
                    }

                rolled_back += 1
                details.append({'sample_id': sample.id, 'knowledge_id': kb.id, 'status': 'rolled_back', 'mode': mode})
                continue

            skipped += 1
            details.append({'sample_id': sample.id, 'status': 'skipped', 'reason': 'missing_snapshot'})

        if not dry_run:
            db.session.commit()

        payload = {
            'tenant_id': tenant_id,
            'apply_batch_id': apply_batch_id,
            'dry_run': dry_run,
            'target_count': len(targets),
            'rolled_back': rolled_back,
            'skipped': skipped,
            'details': details[:50],
        }
        audit_log_id = _write_rollback_audit(payload)
        payload['audit_log_id'] = audit_log_id

        return success(payload)
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"批次回滚失败: {str(e)}", exc_info=True)
        return error("rollback_learning_batch_failed", 500)


@bp.route("/trigger", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "手动触发学习"
})
def trigger_learning():
    """手动触发学习任务"""
    try:
        data = request.json or {}
        tenant_id = data.get("tenant_id")
        force = data.get("force", False)

        if tenant_id:
            # 异步触发指定租户的学习
            result = learning_service.trigger_learning_async(tenant_id, force)
        else:
            # 触发所有租户学习
            result = learning_service.trigger_all_learning_async(force=force)

        return success(result)
    except Exception as e:
        current_app.logger.error(f"触发学习失败: {str(e)}")
        return error("trigger_learning_failed", 500)


@bp.route("/report", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取学习报告"
})
def get_learning_report():
    """获取学习报告"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        days = int(request.args.get("days", 7))

        from models.tenant import Tenant

        if tenant_id:
            report = learning_service.get_learning_report(tenant_id, days)
            if report and report.get('error'):
                report = {}
            return success(_normalize_report_payload(report, [tenant_id], days=days, tenant_id=tenant_id))

        tenants = Tenant.query.filter_by(status=1).all()
        tenant_ids = [t.id for t in tenants]
        return success(_normalize_report_payload({}, tenant_ids, days=days, tenant_id=None))
    except Exception as e:
        current_app.logger.error(f"获取学习报告失败: {str(e)}", exc_info=True)
        return success(_normalize_report_payload({}, [], days=7, tenant_id=None))


@bp.route("/policy", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取学习策略配置"
})
def get_learning_policy():
    """获取指定租户的学习策略配置。"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        if not tenant_id:
            return error("tenant_id_required", 400)

        normalized, source = _load_learning_policy(tenant_id)
        snapshot = _load_learning_policy_snapshot(tenant_id)
        presets_summary = {
            name: {'label': p['label'], 'description': p['description']}
            for name, p in POLICY_PRESETS.items()
        }
        return success({
            'tenant_id': tenant_id,
            'policy': normalized,
            'source': source,
            'rollback_available': bool(snapshot),
            'policy_snapshot': snapshot,
            'available_presets': presets_summary,
        })
    except Exception as e:
        current_app.logger.error(f"获取学习策略失败: {str(e)}", exc_info=True)
        return error("get_learning_policy_failed", 500)


@bp.route("/policy/preset/<string:preset_name>", methods=["PUT"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "一键应用策略预设"
})
def apply_policy_preset(preset_name):
    """将指定预设策略应用到租户配置。preset_name: conservative / balanced / aggressive"""
    try:
        data = request.json or {}
        tenant_id = data.get("tenant_id")
        if not tenant_id:
            return error("tenant_id_required", 400)

        if preset_name not in POLICY_PRESETS:
            return error(f"unknown_preset: {preset_name}, choices: {list(POLICY_PRESETS)}", 400)

        tenant_id = int(tenant_id)
        before_policy, before_source = _load_learning_policy(tenant_id)
        snapshot = _save_learning_policy_snapshot(
            tenant_id,
            previous_policy=before_policy,
            previous_source=before_source,
            reason=f'apply_preset:{preset_name}',
        )
        policy = _normalize_learning_policy(POLICY_PRESETS[preset_name]['policy'])
        TenantConfig.set_config(tenant_id, LEARNING_POLICY_CONFIG_KEY, json.dumps(policy, ensure_ascii=False))
        audit_log_id = _write_learning_policy_audit(
            tenant_id=tenant_id,
            action='apply_preset',
            description='应用学习策略预设',
            detail={
                'preset': preset_name,
                'before_policy': before_policy,
                'after_policy': policy,
                'snapshot': snapshot,
            }
        )

        return success({
            'tenant_id': tenant_id,
            'preset': preset_name,
            'label': POLICY_PRESETS[preset_name]['label'],
            'policy': policy,
            'snapshot': snapshot,
            'audit_log_id': audit_log_id,
            'updated': True,
        })
    except Exception as e:
        current_app.logger.error(f"应用策略预设失败: {str(e)}", exc_info=True)
        return error("apply_policy_preset_failed", 500)


@bp.route("/policy", methods=["PUT"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "更新学习策略配置"
})
def update_learning_policy():
    """更新指定租户的学习策略配置。"""
    try:
        data = request.json or {}
        tenant_id = data.get("tenant_id")
        if not tenant_id:
            return error("tenant_id_required", 400)

        tenant_id = int(tenant_id)
        before_policy, before_source = _load_learning_policy(tenant_id)
        snapshot = _save_learning_policy_snapshot(
            tenant_id,
            previous_policy=before_policy,
            previous_source=before_source,
            reason='manual_update',
        )
        policy = _normalize_learning_policy(data.get('policy') or {})
        TenantConfig.set_config(tenant_id, LEARNING_POLICY_CONFIG_KEY, json.dumps(policy, ensure_ascii=False))
        audit_log_id = _write_learning_policy_audit(
            tenant_id=tenant_id,
            action='update_policy',
            description='更新学习策略',
            detail={
                'before_policy': before_policy,
                'after_policy': policy,
                'snapshot': snapshot,
            }
        )

        return success({
            'tenant_id': tenant_id,
            'policy': policy,
            'snapshot': snapshot,
            'audit_log_id': audit_log_id,
            'updated': True,
        })
    except Exception as e:
        current_app.logger.error(f"更新学习策略失败: {str(e)}", exc_info=True)
        return error("update_learning_policy_failed", 500)


@bp.route("/policy/rollback", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "回滚学习策略到上一版"
})
def rollback_learning_policy():
    """将租户学习策略回滚到最近一次变更前快照。"""
    try:
        data = request.json or {}
        tenant_id = int(data.get('tenant_id') or 0)
        dry_run = bool(data.get('dry_run', False))

        if not tenant_id:
            return error("tenant_id_required", 400)

        snapshot = _load_learning_policy_snapshot(tenant_id)
        if not snapshot:
            return error("policy_snapshot_not_found", 404)

        target_policy = _normalize_learning_policy(snapshot.get('policy') or {})
        current_policy, current_source = _load_learning_policy(tenant_id)
        changed = current_policy != target_policy

        if not dry_run and changed:
            rollback_snapshot = _save_learning_policy_snapshot(
                tenant_id,
                previous_policy=current_policy,
                previous_source=current_source,
                reason='rollback_policy',
            )
            TenantConfig.set_config(tenant_id, LEARNING_POLICY_CONFIG_KEY, json.dumps(target_policy, ensure_ascii=False))
        else:
            rollback_snapshot = _load_learning_policy_snapshot(tenant_id)

        audit_log_id = _write_learning_policy_audit(
            tenant_id=tenant_id,
            action='rollback_policy',
            description='回滚学习策略',
            detail={
                'dry_run': dry_run,
                'changed': changed,
                'current_policy': current_policy,
                'target_policy': target_policy,
                'source_snapshot': snapshot,
            }
        )

        return success({
            'tenant_id': tenant_id,
            'dry_run': dry_run,
            'changed': changed,
            'policy': target_policy if not dry_run else current_policy,
            'rollback_to': target_policy,
            'source_snapshot': snapshot,
            'latest_snapshot': rollback_snapshot,
            'audit_log_id': audit_log_id,
            'updated': (not dry_run) and changed,
        })
    except Exception as e:
        current_app.logger.error(f"回滚学习策略失败: {str(e)}", exc_info=True)
        return error("rollback_learning_policy_failed", 500)


@bp.route("/policy/emergency-disable-auto-apply", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "应急停用学习自动应用"
})
def emergency_disable_auto_apply():
    """一键停用租户学习自动应用，用于线上止血。"""
    try:
        data = request.json or {}
        tenant_id = int(data.get('tenant_id') or 0)
        dry_run = bool(data.get('dry_run', False))

        if not tenant_id:
            return error("tenant_id_required", 400)

        current_policy, current_source = _load_learning_policy(tenant_id)
        next_policy = {**current_policy, 'auto_apply_enabled': False}
        changed = current_policy != next_policy

        if not dry_run and changed:
            snapshot = _save_learning_policy_snapshot(
                tenant_id,
                previous_policy=current_policy,
                previous_source=current_source,
                reason='emergency_disable_auto_apply',
            )
            TenantConfig.set_config(tenant_id, LEARNING_POLICY_CONFIG_KEY, json.dumps(next_policy, ensure_ascii=False))
        else:
            snapshot = _load_learning_policy_snapshot(tenant_id)

        audit_log_id = _write_learning_policy_audit(
            tenant_id=tenant_id,
            action='emergency_disable_auto_apply',
            description='应急停用学习自动应用',
            detail={
                'dry_run': dry_run,
                'changed': changed,
                'before_policy': current_policy,
                'after_policy': next_policy,
                'snapshot': snapshot,
            }
        )

        return success({
            'tenant_id': tenant_id,
            'dry_run': dry_run,
            'changed': changed,
            'policy': next_policy if not dry_run else current_policy,
            'snapshot': snapshot,
            'audit_log_id': audit_log_id,
            'updated': (not dry_run) and changed,
        })
    except Exception as e:
        current_app.logger.error(f"应急停用自动应用失败: {str(e)}", exc_info=True)
        return error("emergency_disable_auto_apply_failed", 500)


@bp.route("/policy/history", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取学习策略变更历史"
})
def get_learning_policy_history():
    """读取学习策略审计日志，供后台展示变更/回滚历史。"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        if not tenant_id:
            return error("tenant_id_required", 400)

        limit = request.args.get("limit", default=20, type=int)
        limit = max(1, min(limit, 100))

        rows = (
            OperationLog.query
            .filter_by(
                module='learning_policy',
                resource_type='tenant',
                resource_id=tenant_id,
                status='success',
            )
            .order_by(OperationLog.operation_time.desc())
            .limit(limit)
            .all()
        )

        items = []
        for row in rows:
            detail = row.detail or {}
            snapshot = detail.get('snapshot') or detail.get('source_snapshot') or {}
            items.append({
                'id': row.id,
                'action': row.action,
                'description': row.description,
                'operator': row.operator,
                'operator_id': row.operator_id,
                'operation_time': row.operation_time.isoformat() if row.operation_time else None,
                'request_id': row.request_id,
                'dry_run': bool(detail.get('dry_run', False)),
                'changed': bool(detail.get('changed', True)),
                'before_policy': detail.get('before_policy') or detail.get('current_policy') or {},
                'after_policy': detail.get('after_policy') or detail.get('target_policy') or {},
                'preset': detail.get('preset'),
                'snapshot_reason': snapshot.get('reason'),
                'snapshot_at': snapshot.get('captured_at'),
                'snapshot_by': snapshot.get('captured_by_name'),
            })

        return success({
            'tenant_id': tenant_id,
            'items': items,
            'count': len(items),
        })
    except Exception as e:
        current_app.logger.error(f"获取学习策略历史失败: {str(e)}", exc_info=True)
        return error("get_learning_policy_history_failed", 500)


@bp.route("/keyword-suggestions", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取建议词（按时间窗实时更新）"
})
def get_keyword_suggestions():
    """基于最近学习样本动态计算建议词，不持久化，避免长期残留。"""
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        if not tenant_id:
            return error("tenant_id_required", 400)

        days = request.args.get("days", default=7, type=int)
        top_k = request.args.get("top_k", default=8, type=int)
        payload = _calc_learning_keyword_suggestions(tenant_id, days=days, top_k=top_k)
        return success(payload)
    except Exception as e:
        current_app.logger.error(f"获取建议词失败: {str(e)}", exc_info=True)
        return error("get_keyword_suggestions_failed", 500)


@bp.route("/keyword-suggestions/apply", methods=["POST"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "采纳建议词并写入租户策略"
})
def apply_keyword_suggestions():
    """将建议词采纳到租户策略，支持 append/replace 两种模式。"""
    try:
        data = request.get_json(silent=True) or {}
        tenant_id = int(data.get("tenant_id") or 0)
        if not tenant_id:
            return error("tenant_id_required", 400)

        intent = str(data.get("intent") or "").strip().lower()
        if intent not in INTENT_KEY_TO_CONFIG:
            return error("invalid_intent", 400)

        mode = str(data.get("mode") or "append").strip().lower()
        if mode not in {"append", "replace"}:
            return error("invalid_mode", 400)

        incoming = data.get("keywords")
        if not isinstance(incoming, list) or not incoming:
            return error("keywords_required", 400)

        new_words = []
        seen = set()
        for item in incoming:
            word = _normalize_keyword_word(item)
            if not word or word in seen:
                continue
            seen.add(word)
            new_words.append(word)

        if not new_words:
            return error("no_valid_keywords", 400)

        config_key = INTENT_KEY_TO_CONFIG[intent]
        current_csv = tenant_strategy_service.get_config_value(tenant_id, config_key)
        current_words = _split_csv_keywords(current_csv)

        if mode == "replace":
            merged_words = new_words
        else:
            merged_words = list(current_words)
            for word in new_words:
                if word not in merged_words:
                    merged_words.append(word)

        TenantConfig.set_config(tenant_id, config_key, ",".join(merged_words))
        tenant_strategy_service.invalidate_tenant(tenant_id)

        log = OperationLog(
            operator=str(getattr(g, 'admin_username', 'admin') or 'admin'),
            operator_type='admin',
            operator_id=int(getattr(g, 'admin_id', 0) or 0),
            module='learning_keyword_suggestions',
            action='apply',
            resource_type='tenant',
            resource_id=tenant_id,
            resource_name=f'tenant:{tenant_id}',
            description='采纳学习建议词',
            detail={
                'intent': intent,
                'mode': mode,
                'config_key': config_key,
                'before': current_words,
                'applied': new_words,
                'after': merged_words,
            },
            status='success',
            request_method=request.method,
            request_path=request.path,
            request_id=getattr(g, 'request_id', None),
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
        )
        db.session.add(log)
        db.session.commit()

        return success({
            "tenant_id": tenant_id,
            "intent": intent,
            "config_key": config_key,
            "mode": mode,
            "before": current_words,
            "applied": new_words,
            "after": merged_words,
            "updated": True,
            "updated_at": datetime.utcnow().isoformat(),
            "history_id": log.id,
        })
    except Exception as e:
        current_app.logger.error(f"采纳建议词失败: {str(e)}", exc_info=True)
        return error("apply_keyword_suggestions_failed", 500)


@bp.route("/keyword-suggestions/history", methods=["GET"])
@require_admin
@swag_from({
    "tags": ["Admin Learning"],
    "summary": "获取建议词采纳历史"
})
def get_keyword_suggestions_history():
    try:
        tenant_id = request.args.get("tenant_id", type=int)
        if not tenant_id:
            return error("tenant_id_required", 400)

        limit = request.args.get("limit", default=20, type=int)
        limit = max(1, min(limit, 100))

        rows = (
            OperationLog.query
            .filter_by(
                module='learning_keyword_suggestions',
                action='apply',
                resource_type='tenant',
                resource_id=tenant_id,
                status='success',
            )
            .order_by(OperationLog.operation_time.desc())
            .limit(limit)
            .all()
        )

        items = []
        for row in rows:
            detail = row.detail or {}
            items.append({
                'id': row.id,
                'operator': row.operator,
                'operator_id': row.operator_id,
                'intent': detail.get('intent'),
                'mode': detail.get('mode'),
                'config_key': detail.get('config_key'),
                'applied': detail.get('applied') or [],
                'before': detail.get('before') or [],
                'after': detail.get('after') or [],
                'operation_time': row.operation_time.isoformat() if row.operation_time else None,
            })

        return success({
            'tenant_id': tenant_id,
            'items': items,
            'count': len(items),
        })
    except Exception as e:
        current_app.logger.error(f"获取建议词采纳历史失败: {str(e)}", exc_info=True)
        return error("get_keyword_suggestions_history_failed", 500)