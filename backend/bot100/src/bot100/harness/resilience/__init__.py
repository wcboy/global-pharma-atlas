"""
BOT100 Harness — 鲁棒性模块

提供:
- 重试机制 (retry.py)
- 熔断器 (circuit_breaker.py)
- 健康检查 (health_check.py)
- 降级策略 (fallback.py)

使用:
    from bot100.harness.resilience import RetryPolicy, with_retry
    from bot100.harness.resilience import CircuitBreaker, CircuitState
    from bot100.harness.resilience import HealthCheck, HealthStatus
"""
from .circuit_breaker import CircuitBreaker, CircuitOpenError, CircuitState
from .fallback import FallbackChain, FallbackStrategy
from .health_check import HealthCheck, HealthChecker, HealthStatus
from .retry import RetryPolicy, RetryResult, with_retry, with_retry_async

__all__ = [
    # Retry
    "RetryPolicy",
    "RetryResult",
    "with_retry",
    "with_retry_async",
    # Circuit Breaker
    "CircuitBreaker",
    "CircuitState",
    "CircuitOpenError",
    # Health Check
    "HealthCheck",
    "HealthStatus",
    "HealthChecker",
    # Fallback
    "FallbackStrategy",
    "FallbackChain",
]
