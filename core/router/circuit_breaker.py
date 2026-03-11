# -*- coding: utf-8 -*-
"""
熔断器 - 运营级别
包含：多种熔断策略、半开测试、指标收集、自动恢复
"""
import time
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

from extensions import redis_client
from core.monitor import metrics_collector

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """熔断器 - 运营级别"""

    # 状态常量
    STATE_CLOSED = 'closed'      # 正常
    STATE_OPEN = 'open'          # 断开
    STATE_HALF_OPEN = 'half_open' # 半开

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        recovery_timeout: int = 60,
        half_open_requests: int = 3,
        success_threshold: int = 2,
        use_redis: bool = True
    ):
        """
        初始化熔断器
        :param name: 熔断器名称
        :param failure_threshold: 失败阈值（连续失败次数）
        :param recovery_timeout: 恢复超时（秒）
        :param half_open_requests: 半开状态允许的请求数
        :param success_threshold: 半开状态成功阈值（连续成功次数）
        :param use_redis: 是否使用Redis共享状态
        """
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_requests = half_open_requests
        self.success_threshold = success_threshold
        self.use_redis = use_redis

        # 本地状态（当Redis不可用时使用）
        self._failure_count = 0
        self._success_count = 0
        self._state = self.STATE_CLOSED
        self._last_failure_time = None
        self._half_open_successes = 0
        self._half_open_requests_count = 0

        self.logger = logging.getLogger(f"{__name__}.{name}")

    def _get_redis_key(self, suffix: str) -> str:
        """获取Redis键名"""
        return f"circuit_breaker:{self.name}:{suffix}"

    def _get_state(self) -> str:
        """获取当前状态"""
        if not self.use_redis:
            return self._state

        try:
            state = redis_client.get(self._get_redis_key('state'))
            return state.decode() if state else self.STATE_CLOSED
        except Exception as e:
            self.logger.warning(f"Failed to get state from Redis: {e}")
            return self._state

    def _set_state(self, state: str):
        """设置状态"""
        if self.use_redis:
            try:
                redis_client.set(
                    self._get_redis_key('state'),
                    state,
                    ex=self.recovery_timeout * 2
                )
            except Exception as e:
                self.logger.warning(f"Failed to set state in Redis: {e}")
        self._state = state

    def _get_failure_count(self) -> int:
        """获取失败计数"""
        if not self.use_redis:
            return self._failure_count

        try:
            count = redis_client.get(self._get_redis_key('failure_count'))
            return int(count) if count else 0
        except Exception:
            return self._failure_count

    def _set_failure_count(self, count: int):
        """设置失败计数"""
        if self.use_redis:
            try:
                redis_client.set(
                    self._get_redis_key('failure_count'),
                    count,
                    ex=self.recovery_timeout * 2
                )
            except Exception as e:
                self.logger.warning(f"Failed to set failure count in Redis: {e}")
        self._failure_count = count

    def _get_last_failure(self) -> Optional[float]:
        """获取最后失败时间"""
        if not self.use_redis:
            return self._last_failure_time

        try:
            last = redis_client.get(self._get_redis_key('last_failure'))
            return float(last) if last else None
        except Exception:
            return self._last_failure_time

    def _set_last_failure(self, timestamp: float):
        """设置最后失败时间"""
        if self.use_redis:
            try:
                redis_client.set(
                    self._get_redis_key('last_failure'),
                    timestamp,
                    ex=self.recovery_timeout * 2
                )
            except Exception as e:
                self.logger.warning(f"Failed to set last failure in Redis: {e}")
        self._last_failure_time = timestamp

    def allow_request(self) -> bool:
        """
        判断是否允许请求通过
        :return: True允许，False拒绝
        """
        state = self._get_state()

        if state == self.STATE_CLOSED:
            # 正常状态，允许所有请求
            return True

        if state == self.STATE_OPEN:
            # 断开状态，检查是否达到恢复时间
            last_failure = self._get_last_failure()
            if last_failure and (time.time() - last_failure) > self.recovery_timeout:
                # 达到恢复时间，切换到半开状态
                self._set_state(self.STATE_HALF_OPEN)
                self._half_open_requests_count = 0
                self._half_open_successes = 0
                self.logger.info(f"Circuit breaker {self.name} transitioned to HALF_OPEN")
                return True
            return False

        if state == self.STATE_HALF_OPEN:
            # 半开状态，限制请求数
            self._half_open_requests_count += 1
            return self._half_open_requests_count <= self.half_open_requests

        return True

    def record_success(self):
        """记录成功"""
        state = self._get_state()

        if state == self.STATE_HALF_OPEN:
            # 半开状态下成功
            self._half_open_successes += 1
            if self._half_open_successes >= self.success_threshold:
                # 达到成功阈值，关闭熔断器
                self._set_state(self.STATE_CLOSED)
                self._set_failure_count(0)
                self.logger.info(f"Circuit breaker {self.name} closed after {self._half_open_successes} successes")
        else:
            # 正常状态下成功，减少失败计数
            failure_count = self._get_failure_count()
            if failure_count > 0:
                self._set_failure_count(max(0, failure_count - 1))

        # 记录指标
        metrics_collector.record_circuit_breaker(
            name=self.name,
            state=state,
            success=True
        )

    def record_failure(self):
        """记录失败"""
        failure_count = self._get_failure_count() + 1
        state = self._get_state()

        if state == self.STATE_HALF_OPEN:
            # 半开状态下失败，立即打开
            self._set_state(self.STATE_OPEN)
            self._set_last_failure(time.time())
            self.logger.warning(f"Circuit breaker {self.name} opened after half-open failure")
        elif state == self.STATE_CLOSED:
            # 正常状态下失败
            self._set_failure_count(failure_count)
            if failure_count >= self.failure_threshold:
                # 达到失败阈值，打开熔断器
                self._set_state(self.STATE_OPEN)
                self._set_last_failure(time.time())
                self.logger.warning(
                    f"Circuit breaker {self.name} opened after {failure_count} failures"
                )

        # 记录指标
        metrics_collector.record_circuit_breaker(
            name=self.name,
            state=state,
            success=False
        )

    def get_status(self) -> Dict[str, Any]:
        """
        获取熔断器状态
        :return: 状态字典
        """
        state = self._get_state()
        failure_count = self._get_failure_count()
        last_failure = self._get_last_failure()

        return {
            'name': self.name,
            'state': state,
            'failure_count': failure_count,
            'failure_threshold': self.failure_threshold,
            'last_failure': datetime.fromtimestamp(last_failure).isoformat() if last_failure else None,
            'recovery_timeout': self.recovery_timeout,
            'half_open': {
                'requests_count': self._half_open_requests_count,
                'successes': self._half_open_successes,
                'success_threshold': self.success_threshold
            } if state == self.STATE_HALF_OPEN else None,
            'timestamp': datetime.utcnow().isoformat()
        }

    def reset(self):
        """重置熔断器"""
        self._set_state(self.STATE_CLOSED)
        self._set_failure_count(0)
        self._set_last_failure(None)
        self._half_open_requests_count = 0
        self._half_open_successes = 0
        self.logger.info(f"Circuit breaker {self.name} manually reset")


class CircuitBreakerRegistry:
    """熔断器注册表 - 管理多个熔断器"""

    _instance = None
    _breakers = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def get(
        self,
        name: str,
        **kwargs
    ) -> CircuitBreaker:
        """
        获取或创建熔断器
        :param name: 熔断器名称
        :param kwargs: 创建参数
        :return: CircuitBreaker对象
        """
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(name, **kwargs)
        return self._breakers[name]

    def get_all_status(self) -> Dict[str, Any]:
        """获取所有熔断器状态"""
        return {
            name: breaker.get_status()
            for name, breaker in self._breakers.items()
        }

    def reset_all(self):
        """重置所有熔断器"""
        for breaker in self._breakers.values():
            breaker.reset()


# 全局熔断器注册表
circuit_breaker_registry = CircuitBreakerRegistry()