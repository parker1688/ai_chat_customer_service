# -*- coding: utf-8 -*-
"""
话术优化器 - 运营级别
包含：多种优化策略、质量评估、A/B测试支持、版本管理
"""
import logging
import re
import hashlib
import json
import uuid
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime

from sqlalchemy import func

from extensions import db
from models.learning_sample import LearningSample
from models.knowledge_base import KnowledgeBase
from models.tenant import TenantConfig
from core.monitor import metrics_collector

logger = logging.getLogger(__name__)


class ResponseOptimizer:
    """回复优化器 - 运营级别"""

    def __init__(self, tenant_id: int):
        self.tenant_id = tenant_id
        self.logger = logging.getLogger(f"{__name__}.tenant_{tenant_id}")
        self.last_batch_summary: Dict[str, Any] = {}

        # 优化策略配置
        self.strategies = {
            'too_short': self._expand_response,
            'too_many_negatives': self._positive_rewrite,
            'irrelevant': self._regenerate_response,
            'missing_info': self._add_missing_info,
            'wrong_info': self._correct_info
        }

        # 意图模板库
        self.templates = self._load_templates()
        self.policy = self._load_learning_policy()

    def _reset_batch_summary(self, total_samples: int) -> None:
        self.last_batch_summary = {
            'total_samples': total_samples,
            'optimized_samples': 0,
            'applied_samples': 0,
            'skipped_samples': 0,
            'skip_reasons': {},
            'skip_examples': {},
        }

    def _record_batch_skip(self, reason: str, sample_id: Optional[int]) -> None:
        if not isinstance(self.last_batch_summary, dict):
            return

        self.last_batch_summary['skipped_samples'] = self.last_batch_summary.get('skipped_samples', 0) + 1
        skip_reasons = self.last_batch_summary.setdefault('skip_reasons', {})
        skip_reasons[reason] = skip_reasons.get(reason, 0) + 1

        if sample_id is None:
            return

        examples = self.last_batch_summary.setdefault('skip_examples', {}).setdefault(reason, [])
        if len(examples) < 10:
            examples.append(sample_id)

    def _record_batch_optimized(self, applied: bool = False) -> None:
        if not isinstance(self.last_batch_summary, dict):
            return

        self.last_batch_summary['optimized_samples'] = self.last_batch_summary.get('optimized_samples', 0) + 1
        if applied:
            self.last_batch_summary['applied_samples'] = self.last_batch_summary.get('applied_samples', 0) + 1

    def _load_learning_policy(self) -> Dict[str, Any]:
        """加载租户学习策略（缺省可运行）。"""
        defaults = {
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

        try:
            raw = TenantConfig.get_config(self.tenant_id, 'learning.policy')
            if not raw:
                return defaults
            loaded = json.loads(raw) if isinstance(raw, str) else dict(raw)
            merged = {**defaults, **loaded}
            if not isinstance(merged.get('high_risk_intents'), list):
                merged['high_risk_intents'] = defaults['high_risk_intents']
            if not isinstance(merged.get('high_risk_user_levels'), list):
                merged['high_risk_user_levels'] = defaults['high_risk_user_levels']
            return merged
        except Exception as e:
            self.logger.warning(f"Failed to load learning policy, fallback to defaults: {e}")
            return defaults

    def _is_high_risk_sample(self, sample: LearningSample) -> bool:
        intent = (sample.intent or '').lower()
        scene = (sample.scene or '').lower()
        user_level = (sample.user_level or '').lower()

        if intent in [i.lower() for i in self.policy.get('high_risk_intents', [])]:
            return True
        if user_level in [u.lower() for u in self.policy.get('high_risk_user_levels', [])]:
            return True
        if scene in ('withdraw', 'recharge', 'billing', 'payment', 'refund'):
            return True
        return False

    def _llm_candidate_enabled_for_sample(self, sample: LearningSample) -> bool:
        if not self.policy.get('llm_candidate_enabled', False):
            return False
        if not sample.intent:
            return False
        if (sample.intent_confidence or 0) < float(self.policy.get('llm_min_intent_confidence', 0.85)):
            return False
        return any(issue in (sample.issues or []) for issue in ('irrelevant', 'missing_info', 'too_short'))

    def _generate_llm_candidate(self, sample: LearningSample) -> Optional[str]:
        """受控调用 LLM 生成候选回答。"""
        try:
            from services.llm_service import llm_service

            rework = (sample.extra_data or {}).get('rework') or {}
            feedback = (sample.review_comment or '').strip()
            previous_candidate = rework.get('last_rejected_optimized_answer')

            prompt = (
                "你是资深客服质检优化助手。请根据以下信息输出一条可直接回复用户的中文答案。\n"
                f"意图: {sample.intent or 'general'}\n"
                f"用户问题: {sample.question}\n"
                f"当前回答: {sample.answer}\n"
                "要求: 1) 100-220字；2) 正向、具体、可执行；3) 避免编造政策；"
                "4) 如信息不足，提示用户提供订单号/时间等必要信息。\n"
            )

            if previous_candidate:
                prompt += f"上一版候选回答: {previous_candidate}\n"
            if feedback:
                prompt += (
                    f"人工退回原因: {feedback}\n"
                    "请严格根据人工退回原因修正，不要重复上一版被指出的问题。\n"
                )

            prompt += "只输出最终回复，不要解释。"

            candidate = llm_service.chat(prompt)
            if not candidate:
                return None
            return candidate.strip()
        except Exception as e:
            self.logger.warning(f"Generate LLM candidate failed for sample {sample.id}: {e}")
            return None

    def _validate_llm_candidate(self, sample: LearningSample, candidate: str) -> bool:
        """规则校验，避免 LLM 候选破坏稳定性。"""
        if not candidate:
            return False
        if len(candidate) < 40 or len(candidate) > 300:
            return False

        blocked = ['作为AI', '我不能', '无法访问', '系统未知']
        if any(term in candidate for term in blocked):
            return False

        q_words = self._extract_overlap_tokens(sample.question or '')
        c_words = self._extract_overlap_tokens(candidate)
        if q_words and c_words:
            overlap = len(q_words & c_words) / len(q_words)
            if overlap < 0.05:
                return False

        return True

    def _extract_overlap_tokens(self, text: str) -> set:
        """提取中英文混合文本的重叠校验 token，避免中文场景被空格分词误伤。"""
        normalized = (text or '').strip().lower()
        if not normalized:
            return set()

        tokens = set(re.findall(r'[a-z0-9]+', normalized))
        for chunk in re.findall(r'[\u4e00-\u9fff]+', normalized):
            if len(chunk) == 1:
                tokens.add(chunk)
                continue
            for index in range(len(chunk) - 1):
                tokens.add(chunk[index:index + 2])

        return tokens

    def _should_auto_apply(
        self,
        sample: LearningSample,
        result: Dict[str, Any],
        min_improvement: float
    ) -> bool:
        if not self.policy.get('auto_apply_enabled', True):
            return False

        # 运营安全闸门：高风险样本默认强制人工审核，不允许自动应用。
        if self.policy.get('high_risk_manual_review_required', True) and self._is_high_risk_sample(sample):
            return False

        required_quality = float(self.policy.get('auto_apply_base_quality', 0.8))
        if self._is_high_risk_sample(sample):
            required_quality = max(required_quality, float(self.policy.get('auto_apply_high_risk_quality', 0.9)))

        required_improvement = max(
            float(min_improvement),
            float(self.policy.get('auto_apply_min_improvement', 0.1))
        )

        return (result.get('quality_score', 0) >= required_quality and
                result.get('improvement', 0) >= required_improvement)

    def _load_templates(self) -> Dict[str, str]:
        """加载意图模板"""
        return {
            'recharge': (
                '您好，关于充值问题，您可以通过个人中心-充值完成。'
                '我们支持微信支付、支付宝、银行卡等多种方式，充值后即时到账。'
                '如遇问题，请提供充值订单号，我们会尽快为您处理。'
            ),
            'withdraw': (
                '您好，提现请确保已完成实名认证。在个人中心-提现申请即可，'
                '通常24小时内到账，具体以银行处理时间为准。大额提现可能需要审核。'
                '如有疑问，请提供提现申请单号。'
            ),
            'activity': (
                '您好，当前活动详情请查看活动中心。您可以根据自己的游戏偏好'
                '参与适合的活动。活动奖励将在活动结束后7个工作日内发放。'
                '具体规则以活动页面展示为准。'
            ),
            'game_rule': (
                '您好，游戏规则可以在游戏内查看帮助说明，或咨询在线客服'
                '获取详细规则说明。我们建议您先了解基础规则，再逐步进阶。'
            ),
            'account': (
                '您好，账号相关问题请确保信息填写正确。如需修改密码或绑定信息，'
                '可在个人中心-账号安全中操作。如遇异常，请联系人工客服处理。'
            ),
            'general': (
                '您好，感谢您的咨询。我们会尽快为您处理，如有其他问题欢迎继续提问。'
            )
        }

    def optimize(
        self,
        sample: LearningSample,
        strategy: str = 'auto'
    ) -> Optional[Dict[str, Any]]:
        """
        优化单个样本
        :param sample: 学习样本
        :param strategy: 优化策略 (auto, conservative, aggressive)
        :return: 优化结果
        """
        try:
            if not sample.issues:
                self.logger.debug(f"Sample {sample.id} has no issues to optimize")
                self._record_batch_skip('no_issues', sample.id)
                return None

            optimized = sample.answer
            applied_strategies = []

            # 根据问题类型应用优化策略
            for issue in sample.issues:
                if issue in self.strategies:
                    optimized = self.strategies[issue](sample, optimized)
                    applied_strategies.append(issue)

            # 高置信样本，或带人工反馈的退回重做样本，可引入 LLM 候选
            if self._llm_candidate_enabled_for_sample(sample) or (sample.status == 'rework' and (sample.review_comment or '').strip()):
                llm_candidate = self._generate_llm_candidate(sample)
                if llm_candidate and self._validate_llm_candidate(sample, llm_candidate):
                    candidate_quality = self._evaluate_quality(
                        original=sample.answer,
                        optimized=llm_candidate,
                        sample=sample
                    )
                    current_quality = self._evaluate_quality(
                        original=sample.answer,
                        optimized=optimized,
                        sample=sample
                    )
                    if candidate_quality >= current_quality + 0.05:
                        optimized = llm_candidate
                        applied_strategies.append('llm_candidate')

            similarity = self._calculate_similarity(sample.answer, optimized)
            if similarity < 0.12 and not (sample.status == 'rework' and (sample.review_comment or '').strip()):
                self.logger.info(
                    f"Skip optimization for sample {sample.id}: low semantic similarity ({similarity:.2f})"
                )
                self._record_batch_skip('low_semantic_similarity', sample.id)
                return None

            # 事实保真门禁：防止优化结果脱离原始业务事实
            allow_loose_guard = sample.status == 'rework' and (sample.review_comment or '').strip()
            length_ratio = len((optimized or '').strip()) / max(len((sample.answer or '').strip()), 1)
            if length_ratio > 2.2 and not allow_loose_guard:
                self.logger.info(
                    f"Skip optimization for sample {sample.id}: excessive expansion ratio ({length_ratio:.2f})"
                )
                self._record_batch_skip('excessive_expansion_ratio', sample.id)
                return None

            coverage_ratio, missing_tokens = self._fact_coverage_ratio(
                original=sample.answer,
                optimized=optimized,
                intent=sample.intent
            )
            min_coverage = 0.7 if self._is_high_risk_sample(sample) else 0.6
            if coverage_ratio < min_coverage and not allow_loose_guard:
                self.logger.info(
                    f"Skip optimization for sample {sample.id}: low fact coverage ({coverage_ratio:.2f}), "
                    f"missing={missing_tokens[:5]}"
                )
                self._record_batch_skip('low_fact_coverage', sample.id)
                return None

            novel_ratio = self._novel_token_ratio(sample.answer, optimized)
            max_novel_ratio = 0.52 if self._is_high_risk_sample(sample) else 0.58
            if novel_ratio > max_novel_ratio and not allow_loose_guard:
                self.logger.info(
                    f"Skip optimization for sample {sample.id}: excessive novel content ratio ({novel_ratio:.2f})"
                )
                self._record_batch_skip('excessive_novel_content_ratio', sample.id)
                return None

            has_injection, injected_terms = self._has_unrelated_topic_injection(sample, optimized)
            if has_injection and not allow_loose_guard:
                self.logger.info(
                    f"Skip optimization for sample {sample.id}: unrelated topic injected, terms={injected_terms[:5]}"
                )
                self._record_batch_skip('unrelated_topic_injection', sample.id)
                return None

            if optimized == sample.answer:
                self.logger.debug(f"No optimization applied for sample {sample.id}")
                self._record_batch_skip('no_change', sample.id)
                return None

            # 质量评估
            quality_score = self._evaluate_quality(
                original=sample.answer,
                optimized=optimized,
                sample=sample
            )

            # 预估提升
            improvement = self._estimate_improvement(
                sample=sample,
                optimized=optimized,
                quality_score=quality_score
            )

            # 检查相似度（防止过度优化）
            similarity = self._calculate_similarity(sample.answer, optimized)

            result = {
                'sample_id': sample.id,
                'original': sample.answer,
                'optimized': optimized,
                'applied_strategies': applied_strategies,
                'quality_score': quality_score,
                'improvement': improvement,
                'similarity': similarity,
                'fact_coverage_ratio': coverage_ratio,
                'novel_token_ratio': novel_ratio,
                'strategy': strategy
            }

            self.logger.info(
                f"Optimized sample {sample.id}: improvement={improvement:.2f}, "
                f"quality={quality_score:.2f}, strategies={applied_strategies}"
            )

            return result

        except Exception as e:
            self.logger.error(f"Failed to optimize sample {sample.id}: {e}", exc_info=True)
            return None

    def batch_optimize(
        self,
        samples: List[LearningSample],
        min_improvement: float = 0.1,
        auto_apply: bool = False
    ) -> List[Dict[str, Any]]:
        """
        批量优化
        :param samples: 样本列表
        :param min_improvement: 最小提升阈值
        :param auto_apply: 是否自动应用到知识库
        :return: 优化结果列表
        """
        results = []
        applied_count = 0
        apply_batch_id = f"auto-{self.tenant_id}-{uuid.uuid4().hex[:12]}"
        self._reset_batch_summary(len(samples))

        for sample in samples:
            try:
                result = self.optimize(sample)
                if result and result['improvement'] >= min_improvement:
                    results.append(result)

                    # 更新样本
                    sample.optimized_answer = result['optimized']
                    sample.improvement_score = result['improvement']
                    sample.status = 'optimized'
                    sample.optimized_at = datetime.utcnow()

                    # 自动应用到知识库
                    applied = False
                    if auto_apply and self._should_auto_apply(sample, result, min_improvement=min_improvement):
                        apply_result = self._apply_to_knowledge_base(sample, result)
                        if apply_result:
                            applied_count += 1
                            applied = True
                            sample.status = 'applied'
                            kb = apply_result['knowledge']
                            snapshot = apply_result['snapshot']
                            sample.extra_data = {
                                **(sample.extra_data or {}),
                                'apply_source': 'auto',
                                'apply_batch_id': apply_batch_id,
                                'knowledge_id': kb.id,
                                'applied_at': datetime.utcnow().isoformat(),
                                'rollback_snapshot': snapshot,
                                'auto_apply_policy': {
                                    'base_quality': float(self.policy.get('auto_apply_base_quality', 0.8)),
                                    'high_risk_quality': float(self.policy.get('auto_apply_high_risk_quality', 0.9)),
                                    'high_risk': self._is_high_risk_sample(sample),
                                    'high_risk_manual_review_required': bool(self.policy.get('high_risk_manual_review_required', True)),
                                }
                            }

                    db.session.commit()
                    self._record_batch_optimized(applied=applied)

                    # 记录指标
                    metrics_collector.record_optimization(
                        tenant_id=self.tenant_id,
                        improvement=result['improvement'],
                        quality=result['quality_score'],
                        strategies=result['applied_strategies']
                    )

                elif result:
                    self._record_batch_skip('below_min_improvement', sample.id)

            except Exception as e:
                self.logger.error(f"Failed to optimize sample {sample.id}: {e}")
                self._record_batch_skip('optimization_error', sample.id)
                continue

        self.last_batch_summary['applied_samples'] = applied_count

        self.logger.info(
            f"Batch optimized {len(results)} samples, "
            f"applied {applied_count} to knowledge base"
        )

        return results

    def _expand_response(self, sample: LearningSample, current: str) -> str:
        """扩展回答策略"""
        # 获取意图对应的扩展模板
        intent = sample.intent or 'general'
        source_text = f"{sample.question or ''} {sample.answer or ''}"
        expansion_templates = {
            'recharge': ' 您可以通过以下方式充值：微信支付、支付宝、银联卡。充值遇到问题请提供订单号。',
            'withdraw': ' 提现注意事项：①需实名认证 ②24小时内到账 ③大额需审核 ④节假日顺延。',
            'activity': ' 活动详情：①活动时间 ②参与条件 ③奖励规则 ④发放时间。具体请查看活动页面。',
            'game_rule': ' 游戏规则说明：①基础玩法 ②计分规则 ③特殊道具 ④常见问题。建议先体验新手教程。',
            'account': ' 账号安全建议：①定期修改密码 ②绑定手机/邮箱 ③开启二次验证 ④勿共享账号。'
        }

        # 防止意图误判时强插规则说明导致语义跑偏。
        if intent == 'game_rule' and not self._has_rule_context(source_text):
            return current

        # 如果回答已经包含关键信息，不再扩展
        if intent in expansion_templates:
            key_info = expansion_templates[intent][:20]  # 取前20字作为特征
            if key_info in current:
                return current

            return current + expansion_templates[intent]

        return current + ' 如有其他问题，欢迎继续咨询。'

    def _positive_rewrite(self, sample: LearningSample, current: str) -> str:
        """正向改写策略（减少否定词）"""
        # 否定词映射
        negative_map = {
            '不能': '可以',
            '无法': '可以尝试',
            '不行': '可以',
            '没有': '有',
            '不提供': '提供',
            '不支持': '支持',
            '不会': '会',
            '不要': '请',
            '不是': '是',
            '不可以': '可以',
            '不允许': '允许'
        }

        # 先替换否定词
        for neg, pos in negative_map.items():
            current = current.replace(neg, pos)

        # 处理"不"单独出现的情况
        words = current.split()
        for i, word in enumerate(words):
            if word == '不' and i + 1 < len(words):
                # 将"不 X"转换为"可以 X"
                words[i] = '可以'
        current = ' '.join(words)

        # 添加正向引导
        if sample.intent in ['recharge', 'withdraw']:
            if '问题' in current or '失败' in current:
                current += ' 我们已经收到您的问题，正在优先处理。'

        return current

    def _regenerate_response(self, sample: LearningSample, current: str) -> str:
        """重新生成回答（保守策略，优先保留原始事实信息）。"""
        normalized = (current or '').strip()
        if not normalized:
            intent = sample.intent or 'general'
            return self.templates.get(intent, self.templates['general'])

        # 对已有有效回答不做整段模板替换，避免语义漂移。
        if len(normalized) >= 20:
            return normalized

        intent = sample.intent or 'general'
        template = self.templates.get(intent, self.templates['general'])
        return f"{normalized} {template}".strip()

    def _add_missing_info(self, sample: LearningSample, current: str) -> str:
        """补充缺失信息"""
        intent = sample.intent or 'general'

        # 各意图需要补充的信息
        required_info = {
            'recharge': ['渠道', '方式', '时间', '限额'],
            'withdraw': ['时间', '手续费', '限额', '审核'],
            'activity': ['规则', '奖励', '时间', '参与'],
            'game_rule': ['玩法', '规则', '技巧', '说明'],
            'account': ['安全', '密码', '绑定', '验证']
        }

        if intent in required_info:
            missing = [info for info in required_info[intent] if info not in current]
            if missing:
                # 从模板获取缺失信息
                template = self.templates.get(intent, '')
                for info in missing[:2]:  # 最多补充2条
                    if info in template:
                        # 提取包含该信息的句子
                        sentences = template.split('。')
                        for sent in sentences:
                            if info in sent:
                                current += f' {sent}。'
                                break

        return current

    def _correct_info(self, sample: LearningSample, current: str) -> str:
        """纠正错误信息"""
        # 常见错误信息映射
        error_map = {
            '不支持微信': '支持微信支付',
            '不支持支付宝': '支持支付宝',
            '无法提现': '可以提现',
            '没有活动': '有活动',
            '不提供客服': '提供客服'
        }

        for wrong, correct in error_map.items():
            if wrong in current:
                current = current.replace(wrong, correct)

        return current

    def _evaluate_quality(
        self,
        original: str,
        optimized: str,
        sample: LearningSample
    ) -> float:
        """
        评估优化质量
        :return: 0-1 质量分数
        """
        score = 0.5  # 基础分

        # 长度适中（50-200字）
        if 50 <= len(optimized) <= 200:
            score += 0.2
        elif len(optimized) > 200:
            score += 0.1

        # 否定词减少
        neg_words = ['不', '没', '无法', '不能']
        old_neg = sum(1 for w in neg_words if w in original)
        new_neg = sum(1 for w in neg_words if w in optimized)
        if new_neg < old_neg:
            score += 0.1 * (old_neg - new_neg)

        # 信息完整性
        if sample.intent in ['recharge', 'withdraw', 'activity']:
            key_terms = ['微信', '支付宝', '银行卡', '时间', '限额']
            matches = sum(1 for t in key_terms if t in optimized)
            score += 0.05 * min(matches, 3)

        # 语言流畅度（简单规则）
        if '。' in optimized and len(optimized.split('。')) >= 2:
            score += 0.1

        return min(1.0, max(0.0, score))

    def _estimate_improvement(
        self,
        sample: LearningSample,
        optimized: str,
        quality_score: float
    ) -> float:
        """
        预估提升幅度
        :return: 0-1 提升分数
        """
        improvement = 0.0

        # 基于问题类型
        for issue in sample.issues:
            if issue == 'too_short' and len(optimized) > len(sample.answer):
                improvement += 0.1
            elif issue == 'too_many_negatives':
                neg_words = ['不', '没', '无法']
                old_neg = sum(1 for w in neg_words if w in sample.answer)
                new_neg = sum(1 for w in neg_words if w in optimized)
                if new_neg < old_neg:
                    improvement += 0.1
            elif issue == 'irrelevant':
                # 检查关键词重叠
                q_words = self._extract_overlap_tokens(sample.question)
                a_words = self._extract_overlap_tokens(optimized)
                overlap = len(q_words & a_words) / len(q_words) if q_words else 0
                improvement += 0.1 * overlap

        # 基于质量评分
        improvement += quality_score * 0.2

        # 基于原评分
        if sample.user_rating:
            if sample.user_rating < 3:
                improvement += 0.1
            elif sample.user_rating < 4:
                improvement += 0.05

        return min(0.3, improvement)

    def _calculate_similarity(self, text1: str, text2: str) -> float:
        """
        计算文本相似度
        :return: 0-1 相似度
        """
        if not text1 or not text2:
            return 0.0

        # 中英文混合 token 重叠度，避免中文空格分词失真
        words1 = self._extract_overlap_tokens(text1)
        words2 = self._extract_overlap_tokens(text2)

        if not words1 or not words2:
            return 0.0

        intersection = words1 & words2
        union = words1 | words2

        return len(intersection) / len(union)

    def _extract_key_info(self, text: str) -> str:
        """提取关键信息"""
        # 简单实现：取前5个词
        words = text.split()[:5]
        return ' '.join(words)

    def _extract_critical_tokens(self, text: str, intent: Optional[str] = None) -> List[str]:
        """提取原答案中的关键事实 token（数字、时效、金额、意图关键字）。"""
        source = (text or '').strip()
        if not source:
            return []

        tokens: List[str] = []

        def _append(token: str):
            token = (token or '').strip()
            if not token:
                return
            if token not in tokens:
                tokens.append(token)

        # 数值和时效信息优先保留，例如“110元”“24小时”“1点”
        number_tokens = re.findall(r'\d+(?:\.\d+)?(?:元|块|天|小时|分钟|点|次|%|倍)?', source)
        for token in number_tokens:
            _append(token)

        intent_keywords = {
            'withdraw': ['提现', '到账', '审核', '手续费', '银行卡', '最低金额', '实名'],
            'recharge': ['充值', '到账', '微信', '支付宝', '银行卡', '订单号'],
            'account': ['登录', '密码', '验证码', '手机号', '绑定', '账号'],
            'activity': ['活动', '规则', '奖励', '时间', '参与'],
        }
        common_keywords = ['最低', '最高', '每日', '凌晨', '订单号', '实名', '绑定']

        for keyword in common_keywords:
            if keyword in source:
                _append(keyword)

        intent_key = (intent or '').lower()
        for keyword in intent_keywords.get(intent_key, []):
            if keyword in source:
                _append(keyword)

        return tokens[:15]

    def _fact_coverage_ratio(self, original: str, optimized: str, intent: Optional[str] = None) -> Tuple[float, List[str]]:
        """计算优化后对原始关键事实的覆盖率。"""
        critical_tokens = self._extract_critical_tokens(original, intent=intent)
        if not critical_tokens:
            return 1.0, []

        target = (optimized or '').strip()
        missing = [token for token in critical_tokens if token not in target]
        covered = len(critical_tokens) - len(missing)
        return covered / len(critical_tokens), missing

    def _novel_token_ratio(self, original: str, optimized: str) -> float:
        """计算优化回答中新增 token 比例，抑制无关扩写。"""
        original_tokens = self._extract_overlap_tokens(original)
        optimized_tokens = self._extract_overlap_tokens(optimized)

        if not optimized_tokens:
            return 0.0

        # 过滤掉常见礼貌词，避免语气优化被误判为事实新增。
        ignore_tokens = {
            '您好', '感谢', '继续', '咨询', '欢迎', '问题', '处理',
            '如有', '其他', '请您', '可以', '建议', '平台', '页面',
        }
        optimized_core = {t for t in optimized_tokens if t not in ignore_tokens}
        original_core = {t for t in original_tokens if t not in ignore_tokens}

        if not optimized_core:
            return 0.0

        novel_tokens = optimized_core - original_core
        return len(novel_tokens) / len(optimized_core)

    def _has_rule_context(self, text: str) -> bool:
        """判断文本是否真实在询问/回答规则玩法。"""
        source = text or ''
        rule_terms = [
            '规则', '玩法', '教程', '新手', '计分', '道具', '闯关',
            '怎么玩', '如何玩', '玩法说明', '规则说明'
        ]
        return any(term in source for term in rule_terms)

    def _has_unrelated_topic_injection(self, sample: LearningSample, optimized: str) -> Tuple[bool, List[str]]:
        """识别与原问答无关的主题注入（如硬插游戏规则说明）。"""
        source_text = f"{sample.question or ''} {sample.answer or ''}"
        target = optimized or ''
        strong_topic_terms = [
            '游戏规则', '基础玩法', '计分规则', '特殊道具', '新手教程',
            '玩法说明', '规则说明', '闯关技巧'
        ]
        weak_topic_terms = ['教程', '玩法']

        # 当原问答本就围绕玩法规则时，不判定为无关注入。
        if self._has_rule_context(source_text):
            return False, []

        injected_strong = [term for term in strong_topic_terms if term in target and term not in source_text]
        injected_weak = [term for term in weak_topic_terms if term in target and term not in source_text]
        injected_terms = injected_strong + injected_weak

        # 强特征命中一个即可判定，弱特征需至少两个，避免误杀普通表达。
        has_injection = len(injected_strong) >= 1 or len(injected_weak) >= 2
        return has_injection, injected_terms

    def _apply_to_knowledge_base(
        self,
        sample: LearningSample,
        result: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """
        应用到知识库
        :param sample: 样本
        :param result: 优化结果
        :return: {knowledge, snapshot}
        """
        try:
            keywords = LearningSample._extract_keywords(sample.question)

            # 检查是否已存在
            existing = KnowledgeBase.query.filter_by(
                tenant_id=self.tenant_id,
                content=sample.question
            ).first()

            if existing:
                snapshot = {
                    'mode': 'update',
                    'knowledge_id': existing.id,
                    'previous_title': existing.title,
                    'previous_content': existing.content,
                    'previous_response': existing.response,
                    'previous_keywords': existing.keywords,
                    'previous_is_active': existing.is_active,
                    'new_response': result['optimized'],
                }
                # 创建新版本
                existing.title = sample.question
                existing.content = sample.question
                existing.response = result['optimized']
                existing.keywords = keywords
                existing.updated_at = datetime.utcnow()
                kb = existing
            else:
                snapshot = {
                    'mode': 'create',
                    'knowledge_id': None,
                    'new_response': result['optimized'],
                }
                # 创建新知识
                kb = KnowledgeBase(
                    tenant_id=self.tenant_id,
                    category=sample.intent or 'general',
                    keywords=keywords,
                    title=sample.question,
                    content=sample.question,
                    response=result['optimized'],
                    is_active=True
                )
                db.session.add(kb)

            db.session.commit()
            snapshot['knowledge_id'] = kb.id
            self.logger.info(f"Applied optimization to knowledge base: {kb.id}")

            return {
                'knowledge': kb,
                'snapshot': snapshot,
            }

        except Exception as e:
            self.logger.error(f"Failed to apply to knowledge base: {e}", exc_info=True)
            db.session.rollback()
            return None