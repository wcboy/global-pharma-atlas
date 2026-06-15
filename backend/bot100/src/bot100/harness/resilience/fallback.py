"""
BOT100 Harness — 降级策略

提供多种降级策略:
- 返回默认值
- 返回缓存值
- 调用备用服务
- 返回部分结果

Usage:
    fallback = FallbackStrategy(
        default_value={},
        cache_key="api_response",
        fallback_func=backup_api,
    )

    result = fallback.execute(primary_api, *args, **kwargs)
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

logger = logging.getLogger("BOT100_Fallback")

T = TypeVar('T')


@dataclass
class FallbackResult:
    """
    降级结果

    Attributes:
        value: 返回值
        source: 值来源 ("primary", "cache", "fallback", "default")
        success: 是否成功
        error: 错误信息（如果有）
    """
    value: Any
    source: str
    success: bool = True
    error: str | None = None


@dataclass
class FallbackStrategy:
    """
    降级策略

    按优先级尝试:
    1. 主函数
    2. 缓存值
    3. 降级函数
    4. 默认值

    Attributes:
        default_value: 默认返回值
        cache: 缓存字典
        cache_key: 缓存键
        cache_ttl: 缓存过期时间（秒）
        fallback_func: 降级函数
        fallback_args: 降级函数参数
        on_fallback: 降级回调
    """
    default_value: Any = None
    cache: dict[str, Any] | None = None
    cache_key: str | None = None
    cache_ttl: float = 300.0  # 5分钟
    fallback_func: Callable[..., T] | None = None
    fallback_args: tuple = ()
    fallback_kwargs: dict[str, Any] = field(default_factory=dict)
    on_fallback: Callable[[str, Exception], None] | None = None

    def execute(
        self,
        primary_func: Callable[..., T],
        *args,
        **kwargs,
    ) -> FallbackResult:
        """
        执行降级策略

        Args:
            primary_func: 主函数
            *args: 位置参数
            **kwargs: 关键字参数

        Returns:
            FallbackResult
        """
        # 1. 尝试主函数
        try:
            value = primary_func(*args, **kwargs)

            # 更新缓存
            if self.cache is not None and self.cache_key:
                self.cache[self.cache_key] = {
                    "value": value,
                    "timestamp": time.time(),
                }

            return FallbackResult(
                value=value,
                source="primary",
                success=True,
            )

        except Exception as e:
            logger.warning(f"Primary function failed: {e}")

            if self.on_fallback:
                self.on_fallback("primary", e)

        # 2. 尝试缓存
        if self.cache is not None and self.cache_key:
            cached = self.cache.get(self.cache_key)
            if cached:
                age = time.time() - cached.get("timestamp", 0)
                if age < self.cache_ttl:
                    logger.info(f"Using cached value (age: {age:.1f}s)")
                    return FallbackResult(
                        value=cached["value"],
                        source="cache",
                        success=True,
                    )

        # 3. 尝试降级函数
        if self.fallback_func is not None:
            try:
                value = self.fallback_func(
                    *self.fallback_args,
                    **self.fallback_kwargs,
                )
                logger.info("Fallback function succeeded")

                if self.on_fallback:
                    self.on_fallback("fallback", None)

                return FallbackResult(
                    value=value,
                    source="fallback",
                    success=True,
                )

            except Exception as e:
                logger.warning(f"Fallback function failed: {e}")

                if self.on_fallback:
                    self.on_fallback("fallback", e)

        # 4. 返回默认值
        logger.info("Using default value")
        return FallbackResult(
            value=self.default_value,
            source="default",
            success=False,
            error="All fallback strategies exhausted",
        )


class FallbackChain:
    """
    降级链

    按顺序尝试多个降级策略。

    Usage:
        chain = FallbackChain()
        chain.add(primary_api)
        chain.add(backup_api)
        chain.add(cached_api)

        result = chain.execute(*args, **kwargs)
    """

    def __init__(self):
        self._strategies: list[Callable] = []
        self._names: list[str] = []
        self._on_fallback: Callable[[str, Exception], None] | None = None

    def add(
        self,
        func: Callable[..., T],
        name: str | None = None,
    ) -> FallbackChain:
        """
        添加降级策略

        Args:
            func: 函数
            name: 名称（用于日志）

        Returns:
            self（支持链式调用）
        """
        self._strategies.append(func)
        self._names.append(name or func.__name__)
        return self

    def on_fallback(
        self,
        callback: Callable[[str, Exception], None],
    ) -> FallbackChain:
        """设置降级回调"""
        self._on_fallback = callback
        return self

    def execute(
        self,
        *args,
        **kwargs,
    ) -> FallbackResult:
        """
        执行降级链

        按顺序尝试每个策略，直到成功或全部失败。
        """
        last_error: Exception | None = None

        for i, (func, name) in enumerate(zip(self._strategies, self._names, strict=False)):
            try:
                value = func(*args, **kwargs)
                source = "primary" if i == 0 else f"fallback_{i}"

                logger.info(f"Fallback chain succeeded at step {i+1}: {name}")

                return FallbackResult(
                    value=value,
                    source=source,
                    success=True,
                )

            except Exception as e:
                last_error = e
                logger.warning(f"Fallback chain step {i+1} ({name}) failed: {e}")

                if self._on_fallback:
                    self._on_fallback(name, e)

        # 全部失败
        logger.error("Fallback chain exhausted")
        return FallbackResult(
            value=None,
            source="exhausted",
            success=False,
            error=str(last_error) if last_error else "All strategies failed",
        )


# ------------------------------------------------------------------
#  常用降级策略工厂
# ------------------------------------------------------------------

def cached_response(
    cache: dict[str, Any],
    cache_key: str,
    ttl: float = 300.0,
) -> FallbackStrategy:
    """
    创建缓存降级策略

    Usage:
        cache = {}
        strategy = cached_response(cache, "api_response", ttl=60)
        result = strategy.execute(api_call, arg1, arg2)
    """
    return FallbackStrategy(
        cache=cache,
        cache_key=cache_key,
        cache_ttl=ttl,
    )


def default_value(value: Any) -> FallbackStrategy:
    """
    创建默认值降级策略

    Usage:
        strategy = default_value({"status": "unknown"})
        result = strategy.execute(risky_operation)
    """
    return FallbackStrategy(default_value=value)


def with_backup(
    primary: Callable[..., T],
    backup: Callable[..., T],
) -> FallbackChain:
    """
    创建主备降级链

    Usage:
        chain = with_backup(primary_api, backup_api)
        result = chain.execute(arg1, arg2)
    """
    return FallbackChain().add(primary, "primary").add(backup, "backup")
