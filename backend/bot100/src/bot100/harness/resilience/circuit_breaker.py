"""
BOT100 Harness — 熔断器

实现熔断器模式，防止级联故障:
- CLOSED: 正常状态，请求正常通过
- OPEN: 熔断状态，请求直接失败
- HALF_OPEN: 半开状态，允许少量请求试探

Usage:
    breaker = CircuitBreaker(failure_threshold=5, recovery_timeout=60)

    try:
        result = breaker.call(external_api, arg1, arg2)
    except CircuitOpenError:
        # 熔断器打开，使用降级策略
        result = fallback()
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import TypeVar

logger = logging.getLogger("BOT100_CircuitBreaker")

T = TypeVar('T')


class CircuitState(Enum):
    """熔断器状态"""
    CLOSED = "closed"        # 正常
    OPEN = "open"            # 熔断
    HALF_OPEN = "half_open"  # 半开（试探）


class CircuitOpenError(Exception):
    """熔断器打开错误"""
    def __init__(self, message: str, recovery_timeout: float = 0):
        super().__init__(message)
        self.recovery_timeout = recovery_timeout


@dataclass
class CircuitStats:
    """熔断器统计信息"""
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rejected_calls: int = 0
    last_failure_time: float = 0.0
    last_success_time: float = 0.0
    state_changes: int = 0


@dataclass
class CircuitBreaker:
    """
    熔断器

    Attributes:
        name: 熔断器名称
        failure_threshold: 失败次数阈值
        success_threshold: 半开状态成功次数阈值
        recovery_timeout: 恢复超时时间（秒）
        failure_rate_threshold: 失败率阈值（0-1）
        minimum_calls: 最小调用次数（用于计算失败率）
    """
    name: str = "default"
    failure_threshold: int = 5
    success_threshold: int = 3
    recovery_timeout: float = 60.0
    failure_rate_threshold: float = 0.5
    minimum_calls: int = 10

    # 内部状态
    _state: CircuitState = field(default=CircuitState.CLOSED, repr=False)
    _failure_count: int = field(default=0, repr=False)
    _success_count: int = field(default=0, repr=False)
    _last_failure_time: float = field(default=0.0, repr=False)
    _stats: CircuitStats = field(default_factory=CircuitStats, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def state(self) -> CircuitState:
        """获取当前状态"""
        with self._lock:
            return self._state

    @property
    def is_open(self) -> bool:
        """熔断器是否打开"""
        return self.state == CircuitState.OPEN

    @property
    def is_closed(self) -> bool:
        """熔断器是否关闭"""
        return self.state == CircuitState.CLOSED

    @property
    def stats(self) -> CircuitStats:
        """获取统计信息"""
        with self._lock:
            return CircuitStats(
                total_calls=self._stats.total_calls,
                successful_calls=self._stats.successful_calls,
                failed_calls=self._stats.failed_calls,
                rejected_calls=self._stats.rejected_calls,
                last_failure_time=self._stats.last_failure_time,
                last_success_time=self._stats.last_success_time,
                state_changes=self._stats.state_changes,
            )

    def call(self, func: Callable[..., T], *args, **kwargs) -> T:
        """
        通过熔断器调用函数

        Args:
            func: 要调用的函数
            *args: 位置参数
            **kwargs: 关键字参数

        Returns:
            函数返回值

        Raises:
            CircuitOpenError: 熔断器打开时
        """
        with self._lock:
            self._stats.total_calls += 1

            # 检查是否应该尝试恢复
            if self._state == CircuitState.OPEN:
                if self._should_attempt_recovery():
                    self._transition_to(CircuitState.HALF_OPEN)
                else:
                    self._stats.rejected_calls += 1
                    raise CircuitOpenError(
                        f"Circuit '{self.name}' is open",
                        recovery_timeout=self.recovery_timeout,
                    )

        # 执行调用
        try:
            result = func(*args, **kwargs)
            self._on_success()
            return result
        except Exception:
            self._on_failure()
            raise

    def _should_attempt_recovery(self) -> bool:
        """检查是否应该尝试恢复"""
        return (time.monotonic() - self._last_failure_time) >= self.recovery_timeout

    def _on_success(self) -> None:
        """成功回调"""
        with self._lock:
            self._stats.successful_calls += 1
            self._stats.last_success_time = time.monotonic()

            if self._state == CircuitState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self.success_threshold:
                    self._transition_to(CircuitState.CLOSED)
            elif self._state == CircuitState.CLOSED:
                self._failure_count = 0

    def _on_failure(self) -> None:
        """失败回调"""
        with self._lock:
            self._stats.failed_calls += 1
            self._stats.last_failure_time = time.monotonic()
            self._last_failure_time = time.monotonic()

            if self._state == CircuitState.HALF_OPEN:
                # 半开状态下失败，立即打开
                self._transition_to(CircuitState.OPEN)
            elif self._state == CircuitState.CLOSED:
                self._failure_count += 1

                # 检查是否应该打开
                if self._should_open():
                    self._transition_to(CircuitState.OPEN)

    def _should_open(self) -> bool:
        """检查是否应该打开熔断器"""
        # 基于失败次数
        if self._failure_count >= self.failure_threshold:
            return True

        # 基于失败率
        if self._stats.total_calls >= self.minimum_calls:
            failure_rate = self._stats.failed_calls / self._stats.total_calls
            if failure_rate >= self.failure_rate_threshold:
                return True

        return False

    def _transition_to(self, new_state: CircuitState) -> None:
        """状态转换"""
        old_state = self._state
        self._state = new_state
        self._stats.state_changes += 1

        # 重置计数器
        if new_state == CircuitState.CLOSED:
            self._failure_count = 0
            self._success_count = 0
        elif new_state == CircuitState.HALF_OPEN:
            self._success_count = 0

        logger.info(
            f"Circuit '{self.name}' transitioned: {old_state.value} -> {new_state.value}"
        )

    def force_open(self) -> None:
        """强制打开熔断器"""
        with self._lock:
            self._transition_to(CircuitState.OPEN)
            self._last_failure_time = time.monotonic()

    def force_close(self) -> None:
        """强制关闭熔断器"""
        with self._lock:
            self._transition_to(CircuitState.CLOSED)

    def reset(self) -> None:
        """重置熔断器"""
        with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._success_count = 0
            self._last_failure_time = 0.0
            self._stats = CircuitStats()


# ------------------------------------------------------------------
#  熔断器注册表
# ------------------------------------------------------------------

class CircuitBreakerRegistry:
    """
    熔断器注册表

    管理多个命名的熔断器实例。

    Usage:
        registry = CircuitBreakerRegistry()
        registry.register("api", CircuitBreaker(name="api"))
        registry.register("db", CircuitBreaker(name="db", failure_threshold=3))

        # 使用
        breaker = registry.get("api")
        result = breaker.call(external_api)
    """

    def __init__(self):
        self._breakers: dict[str, CircuitBreaker] = {}
        self._lock = threading.Lock()

    def register(self, name: str, breaker: CircuitBreaker) -> None:
        """注册熔断器"""
        with self._lock:
            breaker.name = name
            self._breakers[name] = breaker

    def get(self, name: str) -> CircuitBreaker | None:
        """获取熔断器"""
        return self._breakers.get(name)

    def get_or_create(
        self,
        name: str,
        **kwargs,
    ) -> CircuitBreaker:
        """获取或创建熔断器"""
        with self._lock:
            if name not in self._breakers:
                self._breakers[name] = CircuitBreaker(name=name, **kwargs)
            return self._breakers[name]

    def all_stats(self) -> dict[str, CircuitStats]:
        """获取所有熔断器统计信息"""
        return {name: breaker.stats for name, breaker in self._breakers.items()}

    def reset_all(self) -> None:
        """重置所有熔断器"""
        for breaker in self._breakers.values():
            breaker.reset()


# 全局注册表
_global_registry: CircuitBreakerRegistry | None = None


def get_circuit_breaker_registry() -> CircuitBreakerRegistry:
    """获取全局熔断器注册表"""
    global _global_registry
    if _global_registry is None:
        _global_registry = CircuitBreakerRegistry()
    return _global_registry
