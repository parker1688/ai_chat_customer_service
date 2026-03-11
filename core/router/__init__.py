# -*- coding: utf-8 -*-
"""
智能路由核心模块
"""
from core.router.circuit_breaker import CircuitBreaker
from core.router.fallback import FallbackHandler

__all__ = ['CircuitBreaker', 'FallbackHandler']