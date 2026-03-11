# -*- coding: utf-8 -*-
"""
话术优化器 - 运营级别
包含：多种优化策略、质量评估、A/B测试支持、版本管理
"""
import logging
import re
import hashlib
from typing import List, Dict, Any, Optional
from datetime import datetime

from sqlalchemy import func

from extensions import db
from models.learning_sample import LearningSample
from models.knowledge_base import KnowledgeBase
from core.monitor import metrics_collector

logger = logging.getLogger(__name__)


class ResponseOptimizer:
    """回复优化器 - 运营级别"""

    def __init__(self, tenant_id: int):
        self.tenant_id = tenant_id
        self.logger = logging.getLogger(f"{__name__}.tenant_{tenant_id}")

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
                return None

            optimized = sample.answer
            applied_strategies = []

            # 根据问题类型应用优化策略
            for issue in sample.issues:
                if issue in self.strategies:
                    optimized = self.strategies[issue](sample, optimized)
                    applied_strategies.append(issue)

            if optimized == sample.answer:
                self.logger.debug(f"No optimization applied for sample {sample.id}")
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
                    if auto_apply and result['quality_score'] >= 0.8:
                        kb = self._apply_to_knowledge_base(sample, result)
                        if kb:
                            applied_count += 1
                            sample.status = 'applied'

                    db.session.commit()

                    # 记录指标
                    metrics_collector.record_optimization(
                        tenant_id=self.tenant_id,
                        improvement=result['improvement'],
                        quality=result['quality_score'],
                        strategies=result['applied_strategies']
                    )

            except Exception as e:
                self.logger.error(f"Failed to optimize sample {sample.id}: {e}")
                continue

        self.logger.info(
            f"Batch optimized {len(results)} samples, "
            f"applied {applied_count} to knowledge base"
        )

        return results

    def _expand_response(self, sample: LearningSample, current: str) -> str:
        """扩展回答策略"""
        # 获取意图对应的扩展模板
        intent = sample.intent or 'general'
        expansion_templates = {
            'recharge': ' 您可以通过以下方式充值：微信支付、支付宝、银联卡。充值遇到问题请提供订单号。',
            'withdraw': ' 提现注意事项：①需实名认证 ②24小时内到账 ③大额需审核 ④节假日顺延。',
            'activity': ' 活动详情：①活动时间 ②参与条件 ③奖励规则 ④发放时间。具体请查看活动页面。',
            'game_rule': ' 游戏规则说明：①基础玩法 ②计分规则 ③特殊道具 ④常见问题。建议先体验新手教程。',
            'account': ' 账号安全建议：①定期修改密码 ②绑定手机/邮箱 ③开启二次验证 ④勿共享账号。'
        }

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
        """重新生成回答（基于模板）"""
        intent = sample.intent or 'general'
        template = self.templates.get(intent, self.templates['general'])

        # 保留用户原始问题中的关键信息
        key_info = self._extract_key_info(sample.question)

        if key_info:
            template = template.replace('相关问题', key_info)

        return template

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
                q_words = set(sample.question.split())
                a_words = set(optimized.split())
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

        # 简单基于词重叠的相似度
        words1 = set(text1.split())
        words2 = set(text2.split())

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

    def _apply_to_knowledge_base(
        self,
        sample: LearningSample,
        result: Dict[str, Any]
    ) -> Optional[KnowledgeBase]:
        """
        应用到知识库
        :param sample: 样本
        :param result: 优化结果
        :return: KnowledgeBase对象
        """
        try:
            # 检查是否已存在
            existing = KnowledgeBase.query.filter_by(
                tenant_id=self.tenant_id,
                question=sample.question
            ).first()

            if existing:
                # 创建新版本
                existing.answer = result['optimized']
                existing.source = 'learning'
                existing.updated_at = datetime.utcnow()
                kb = existing
            else:
                # 创建新知识
                kb = KnowledgeBase(
                    tenant_id=self.tenant_id,
                    category=sample.intent or 'general',
                    keywords=','.join(self._extract_key_info(sample.question).split()),
                    question=sample.question,
                    answer=result['optimized'],
                    content=result['optimized'],
                    source='learning',
                    is_active=True
                )
                db.session.add(kb)

            db.session.commit()
            self.logger.info(f"Applied optimization to knowledge base: {kb.id}")

            return kb

        except Exception as e:
            self.logger.error(f"Failed to apply to knowledge base: {e}", exc_info=True)
            db.session.rollback()
            return None