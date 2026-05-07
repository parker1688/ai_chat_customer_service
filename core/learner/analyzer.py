# -*- coding: utf-8 -*-
"""
样本分析器 - 运营级别
包含：多维度统计分析、趋势分析、根因分析、报告生成
"""
import logging
from collections import Counter
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

from sqlalchemy import func, and_

from extensions import db
from models.learning_sample import LearningSample
from core.monitor import metrics_collector

logger = logging.getLogger(__name__)


class SampleAnalyzer:
    """样本分析器 - 运营级别"""

    def __init__(self, tenant_id: int):
        self.tenant_id = tenant_id
        self.logger = logging.getLogger(f"{__name__}.tenant_{tenant_id}")

    def analyze_samples(self, samples: List[LearningSample]) -> Dict[str, Any]:
        """
        综合分析样本
        :param samples: 样本列表
        :return: 分析结果字典
        """
        if not samples:
            return {}

        try:
            # 基础统计
            total = len(samples)
            ratings = [s.user_rating for s in samples if s.user_rating]
            avg_rating = sum(ratings) / len(ratings) if ratings else 0

            # 问题分布
            issues_counter = Counter()
            for sample in samples:
                for issue in (sample.issues or []):
                    issues_counter[issue] += 1

            # 场景统计
            scene_stats = {}
            for sample in samples:
                intent = sample.intent or 'unknown'
                if intent not in scene_stats:
                    scene_stats[intent] = {
                        'count': 0,
                        'total_rating': 0,
                        'issues': Counter()
                    }

                stats = scene_stats[intent]
                stats['count'] += 1
                if sample.user_rating:
                    stats['total_rating'] += sample.user_rating

                for issue in (sample.issues or []):
                    stats['issues'][issue] += 1

            # 计算场景平均分
            for intent, stats in scene_stats.items():
                if stats['count'] > 0:
                    stats['avg_rating'] = round(stats['total_rating'] / stats['count'], 2)
                    stats['issues'] = dict(stats['issues'])
                del stats['total_rating']

            # 来源统计
            source_stats = Counter(s.source for s in samples if s.source)

            # 质量分布
            quality_dist = {
                'high': sum(1 for s in samples if s.user_rating and s.user_rating >= 4),
                'medium': sum(1 for s in samples if s.user_rating and 3 <= s.user_rating < 4),
                'low': sum(1 for s in samples if s.user_rating and s.user_rating < 3),
                'unrated': sum(1 for s in samples if not s.user_rating)
            }

            result = {
                'total': total,
                'avg_rating': round(avg_rating, 2),
                'issues_distribution': dict(issues_counter),
                'scene_stats': scene_stats,
                'source_distribution': dict(source_stats),
                'quality_distribution': quality_dist
            }

            self.logger.info(f"Analyzed {total} samples, avg_rating={avg_rating:.2f}")
            return result

        except Exception as e:
            self.logger.error(f"Failed to analyze samples: {e}", exc_info=True)
            return {}

    def analyze_trends(
        self,
        days: int = 30,
        interval: str = 'day'
    ) -> List[Dict[str, Any]]:
        """
        分析趋势数据
        :param days: 回溯天数
        :param interval: 时间间隔 (day, week, month)
        :return: 趋势数据列表
        """
        try:
            start_date = datetime.utcnow() - timedelta(days=days)

            dialect_name = db.engine.dialect.name

            # 不同数据库的时间分桶函数不一致，按方言选择实现。
            if dialect_name == 'postgresql':
                if interval == 'day':
                    date_bucket = func.date_trunc('day', LearningSample.created_at)
                elif interval == 'week':
                    date_bucket = func.date_trunc('week', LearningSample.created_at)
                else:
                    date_bucket = func.date_trunc('month', LearningSample.created_at)
            elif dialect_name in ('mysql', 'mariadb'):
                if interval == 'day':
                    date_bucket = func.date_format(LearningSample.created_at, '%Y-%m-%d')
                elif interval == 'week':
                    date_bucket = func.date_format(LearningSample.created_at, '%x-%v')
                else:
                    date_bucket = func.date_format(LearningSample.created_at, '%Y-%m-01')
            elif dialect_name == 'sqlite':
                if interval == 'day':
                    date_bucket = func.strftime('%Y-%m-%d', LearningSample.created_at)
                elif interval == 'week':
                    date_bucket = func.strftime('%Y-%W', LearningSample.created_at)
                else:
                    date_bucket = func.strftime('%Y-%m-01', LearningSample.created_at)
            else:
                date_bucket = func.date(LearningSample.created_at)

            results = db.session.query(
                date_bucket.label('date'),
                func.count(LearningSample.id).label('count'),
                func.avg(LearningSample.user_rating).label('avg_rating'),
                func.count(LearningSample.optimized_answer).label('optimized_count')
            ).filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= start_date
            ).group_by(
                date_bucket
            ).order_by(
                date_bucket
            ).all()

            trends = []
            for r in results:
                bucket = r.date
                if hasattr(bucket, 'isoformat'):
                    date_value = bucket.isoformat()
                else:
                    date_value = str(bucket) if bucket is not None else None
                trends.append({
                    'date': date_value,
                    'samples': r.count,
                    'avg_rating': round(r.avg_rating, 2) if r.avg_rating else 0,
                    'optimized': r.optimized_count
                })

            return trends

        except Exception as e:
            self.logger.error(f"Failed to analyze trends: {e}", exc_info=True)
            return []

    def identify_root_causes(
        self,
        samples: List[LearningSample]
    ) -> Dict[str, Any]:
        """
        识别根因
        :param samples: 低分样本列表
        :return: 根因分析结果
        """
        if not samples:
            return {}

        try:
            # 只分析低分样本
            low_score_samples = [s for s in samples if s.user_rating and s.user_rating < 4]

            # 按意图分组
            intent_groups = {}
            for sample in low_score_samples:
                intent = sample.intent or 'unknown'
                if intent not in intent_groups:
                    intent_groups[intent] = []
                intent_groups[intent].append(sample)

            root_causes = {}
            for intent, group in intent_groups.items():
                # 分析该意图下的主要问题
                issues_counter = Counter()
                for sample in group:
                    for issue in (sample.issues or []):
                        issues_counter[issue] += 1

                if issues_counter:
                    main_issues = issues_counter.most_common(3)
                    root_causes[intent] = {
                        'sample_count': len(group),
                        'avg_rating': sum(s.user_rating for s in group) / len(group),
                        'main_issues': [{'issue': i, 'count': c} for i, c in main_issues],
                        'suggestion': self._generate_suggestion(intent, main_issues)
                    }

            # 整体分析
            all_issues = Counter()
            for sample in low_score_samples:
                for issue in (sample.issues or []):
                    all_issues[issue] += 1

            return {
                'total_low_score': len(low_score_samples),
                'by_intent': root_causes,
                'global_issues': dict(all_issues.most_common(5)),
                'analysis_time': datetime.utcnow().isoformat()
            }

        except Exception as e:
            self.logger.error(f"Failed to identify root causes: {e}", exc_info=True)
            return {}

    def _generate_suggestion(self, intent: str, issues: List) -> str:
        """
        生成优化建议
        :param intent: 意图
        :param issues: 问题列表
        :return: 建议文本
        """
        suggestions = {
            'recharge': '充值类问题需要提供具体渠道、时间、限额等信息，避免简单回复。',
            'withdraw': '提现类问题需说明时间、手续费、审核流程等，给予用户明确预期。',
            'activity': '活动类问题应提供规则、奖励、参与方式等完整信息。',
            'game_rule': '游戏规则问题需要详细说明玩法、技巧、注意事项等。',
            'account': '账号问题需提供安全建议、验证流程、联系方式等。'
        }

        base = suggestions.get(intent, '建议提供更详细、专业的回答，避免否定词过多。')

        # 根据具体问题补充建议
        issue_suggestions = []
        for issue, count in issues[:2]:
            if issue == 'too_short':
                issue_suggestions.append('增加详细说明')
            elif issue == 'too_many_negatives':
                issue_suggestions.append('改为正向引导')
            elif issue == 'irrelevant':
                issue_suggestions.append('提高回答相关性')
            elif issue == 'missing_info':
                issue_suggestions.append('补充缺失信息')

        if issue_suggestions:
            base += f' 建议：{"、".join(issue_suggestions)}。'

        return base

    def generate_report(
        self,
        days: int = 7,
        include_trends: bool = True
    ) -> Dict[str, Any]:
        """
        生成分析报告
        :param days: 分析天数
        :param include_trends: 是否包含趋势数据
        :return: 报告字典
        """
        try:
            start_date = datetime.utcnow() - timedelta(days=days)

            # 获取周期内样本
            samples = LearningSample.query.filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= start_date
            ).all()

            # 基础分析
            analysis = self.analyze_samples(samples)

            # 根因分析
            root_causes = self.identify_root_causes(samples)

            # 趋势分析
            trends = self.analyze_trends(days=days) if include_trends else []

            # 历史对比
            previous_start = start_date - timedelta(days=days)
            previous_samples = LearningSample.query.filter(
                LearningSample.tenant_id == self.tenant_id,
                LearningSample.created_at >= previous_start,
                LearningSample.created_at < start_date
            ).all()

            previous_avg = 0
            if previous_samples:
                ratings = [s.user_rating for s in previous_samples if s.user_rating]
                previous_avg = sum(ratings) / len(ratings) if ratings else 0

            current_avg = analysis.get('avg_rating', 0)
            improvement = current_avg - previous_avg

            report = {
                'tenant_id': self.tenant_id,
                'report_date': datetime.utcnow().isoformat(),
                'period': f'过去{days}天',
                'summary': {
                    'total_samples': analysis.get('total', 0),
                    'avg_rating': analysis.get('avg_rating', 0),
                    'previous_avg_rating': round(previous_avg, 2),
                    'improvement': round(improvement, 2),
                    'optimization_rate': analysis.get('quality_distribution', {}).get('high', 0) / max(analysis.get('total', 1), 1)
                },
                'quality_distribution': analysis.get('quality_distribution', {}),
                'issues_distribution': analysis.get('issues_distribution', {}),
                'scene_stats': analysis.get('scene_stats', {}),
                'root_causes': root_causes,
                'trends': trends
            }

            self.logger.info(f"Generated report for last {days} days")
            return report

        except Exception as e:
            self.logger.error(f"Failed to generate report: {e}", exc_info=True)
            return {}