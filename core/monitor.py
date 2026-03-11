# -*- coding: utf-8 -*-
"""
监控指标收集器 - 运营级别
"""
import time
import logging
from typing import Dict, Any, Optional
from datetime import datetime

try:
    from prometheus_client import Counter, Histogram, Gauge, generate_latest
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False

logger = logging.getLogger(__name__)


class MetricsCollector:
    """指标收集器 - 运营级别"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._initialized = True
        self.enabled = PROMETHEUS_AVAILABLE

        if self.enabled:
            self._init_prometheus_metrics()
        else:
            logger.warning("Prometheus not available, metrics will be logged only")

        self.logger = logging.getLogger(__name__)

    def _init_prometheus_metrics(self):
        """初始化Prometheus指标"""
        # 学习相关指标
        self.learning_samples = Counter(
            'learning_samples_total',
            'Total learning samples collected',
            ['tenant_id', 'source', 'rating_bucket']
        )

        self.learning_optimizations = Counter(
            'learning_optimizations_total',
            'Total optimizations applied',
            ['tenant_id', 'improvement_bucket']
        )

        self.learning_rounds = Counter(
            'learning_rounds_total',
            'Total learning rounds',
            ['tenant_id', 'status']
        )

        self.learning_processing_time = Histogram(
            'learning_processing_seconds',
            'Learning processing time',
            ['tenant_id'],
            buckets=[1, 5, 10, 30, 60, 120, 300, 600]
        )

        # 熔断器指标
        self.circuit_breaker_state = Gauge(
            'circuit_breaker_state',
            'Circuit breaker state (0=closed, 1=half_open, 2=open)',
            ['tenant_id', 'name']
        )

        self.circuit_breaker_failures = Counter(
            'circuit_breaker_failures_total',
            'Circuit breaker failures',
            ['tenant_id', 'name']
        )

        # AI调用指标
        self.ai_calls = Counter(
            'ai_calls_total',
            'AI calls',
            ['tenant_id', 'provider', 'status']
        )

        self.ai_latency = Histogram(
            'ai_call_latency_seconds',
            'AI call latency',
            ['tenant_id', 'provider'],
            buckets=[0.1, 0.5, 1, 2, 3, 5, 10, 30]
        )

        # 降级指标
        self.fallbacks = Counter(
            'fallbacks_total',
            'Fallback responses',
            ['tenant_id', 'level', 'reason']
        )

        # 异步任务指标
        self.async_tasks = Counter(
            'async_tasks_total',
            'Async tasks',
            ['task_name', 'status']
        )

        self.async_task_duration = Histogram(
            'async_task_duration_seconds',
            'Async task duration',
            ['task_name'],
            buckets=[1, 5, 10, 30, 60, 120, 300, 600, 1800, 3600]
        )

    def record_learning_sample(self, tenant_id: int, source: str, rating: float, issues: int):
        """
        记录学习样本
        :param tenant_id: 租户ID
        :param source: 来源
        :param rating: 评分
        :param issues: 问题数
        """
        if not tenant_id:
            return

        # 评分区间
        if rating is None:
            bucket = 'unrated'
        elif rating < 3:
            bucket = 'low'
        elif rating < 4:
            bucket = 'medium'
        else:
            bucket = 'high'

        log_data = {
            'event': 'learning_sample',
            'tenant_id': tenant_id,
            'source': source,
            'rating': rating,
            'rating_bucket': bucket,
            'issues': issues,
            'timestamp': datetime.utcnow().isoformat()
        }
        self.logger.info(f"Learning sample: {log_data}")

        if self.enabled:
            self.learning_samples.labels(
                tenant_id=str(tenant_id),
                source=source,
                rating_bucket=bucket
            ).inc()

    def record_optimization(self, tenant_id: int, improvement: float, quality: float, strategies: list):
        """
        记录优化
        :param tenant_id: 租户ID
        :param improvement: 提升分数
        :param quality: 质量分数
        :param strategies: 应用策略
        """
        # 提升区间
        if improvement < 0.1:
            bucket = 'low'
        elif improvement < 0.2:
            bucket = 'medium'
        else:
            bucket = 'high'

        log_data = {
            'event': 'optimization',
            'tenant_id': tenant_id,
            'improvement': improvement,
            'improvement_bucket': bucket,
            'quality': quality,
            'strategies': strategies,
            'timestamp': datetime.utcnow().isoformat()
        }
        self.logger.info(f"Optimization: {log_data}")

        if self.enabled:
            self.learning_optimizations.labels(
                tenant_id=str(tenant_id),
                improvement_bucket=bucket
            ).inc()

    def record_learning_round(
        self,
        tenant_id: int,
        round: int,
        samples: int,
        optimized: int,
        applied: int,
        processing_time: float
    ):
        """
        记录学习轮次
        :param tenant_id: 租户ID
        :param round: 轮次
        :param samples: 样本数
        :param optimized: 优化数
        :param applied: 应用数
        :param processing_time: 处理时间
        """
        log_data = {
            'event': 'learning_round',
            'tenant_id': tenant_id,
            'round': round,
            'samples': samples,
            'optimized': optimized,
            'applied': applied,
            'processing_time': processing_time,
            'timestamp': datetime.utcnow().isoformat()
        }
        self.logger.info(f"Learning round: {log_data}")

        if self.enabled:
            self.learning_rounds.labels(
                tenant_id=str(tenant_id),
                status='completed'
            ).inc()
            self.learning_processing_time.labels(
                tenant_id=str(tenant_id)
            ).observe(processing_time)

    def record_circuit_breaker(self, name: str, state: str, success: bool):
        """
        记录熔断器事件
        :param name: 熔断器名称
        :param state: 状态
        :param success: 是否成功
        """
        # 解析租户ID
        parts = name.split('_')
        tenant_id = parts[-1] if parts[-1].isdigit() else 'unknown'

        log_data = {
            'event': 'circuit_breaker',
            'name': name,
            'state': state,
            'success': success,
            'timestamp': datetime.utcnow().isoformat()
        }
        self.logger.info(f"Circuit breaker: {log_data}")

        if self.enabled:
            # 状态值映射
            state_map = {'closed': 0, 'half_open': 1, 'open': 2}
            self.circuit_breaker_state.labels(
                tenant_id=tenant_id,
                name=name
            ).set(state_map.get(state, 0))

            if not success:
                self.circuit_breaker_failures.labels(
                    tenant_id=tenant_id,
                    name=name
                ).inc()

    def record_ai_call(
        self,
        tenant_id: int,
        provider: str,
        success: bool,
        latency: float = None,
        error: str = None
    ):
        """
        记录AI调用
        :param tenant_id: 租户ID
        :param provider: 服务商
        :param success: 是否成功
        :param latency: 延迟(ms)
        :param error: 错误信息
        """
        status = 'success' if success else 'failed'

        log_data = {
            'event': 'ai_call',
            'tenant_id': tenant_id,
            'provider': provider,
            'status': status,
            'latency': latency,
            'error': error,
            'timestamp': datetime.utcnow().isoformat()
        }
        self.logger.info(f"AI call: {log_data}")

        if self.enabled:
            self.ai_calls.labels(
                tenant_id=str(tenant_id),
                provider=provider,
                status=status
            ).inc()

            if latency:
                self.ai_latency.labels(
                    tenant_id=str(tenant_id),
                    provider=provider
                ).observe(latency / 1000)  # 转换为秒

    def record_fallback(self, tenant_id: int, level: str, reason: str):
        """
        记录降级
        :param tenant_id: 租户ID
        :param level: 降级级别
        :param reason: 原因
        """
        log_data = {
            'event': 'fallback',
            'tenant_id': tenant_id,
            'level': level,
            'reason': reason,
            'timestamp': datetime.utcnow().isoformat()
        }
        self.logger.warning(f"Fallback: {log_data}")

        if self.enabled:
            self.fallbacks.labels(
                tenant_id=str(tenant_id),
                level=level,
                reason=reason
            ).inc()

    def record_async_task(
        self,
        task_name: str,
        tenant_id: Optional[int],
        success: bool,
        processing_time: float,
        error: str = None,
        metadata: Dict = None
    ):
        """
        记录异步任务
        :param task_name: 任务名称
        :param tenant_id: 租户ID
        :param success: 是否成功
        :param processing_time: 处理时间
        :param error: 错误信息
        :param metadata: 元数据
        """
        status = 'success' if success else 'failed'

        log_data = {
            'event': 'async_task',
            'task_name': task_name,
            'tenant_id': tenant_id,
            'status': status,
            'processing_time': processing_time,
            'error': error,
            'metadata': metadata,
            'timestamp': datetime.utcnow().isoformat()
        }
        self.logger.info(f"Async task: {log_data}")

        if self.enabled:
            self.async_tasks.labels(
                task_name=task_name,
                status=status
            ).inc()
            self.async_task_duration.labels(
                task_name=task_name
            ).observe(processing_time)


# 全局指标收集器
metrics_collector = MetricsCollector()