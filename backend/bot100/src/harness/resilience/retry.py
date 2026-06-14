"""
BOT100 Harness — 重试机制

提供灵活的重试策略，支持:
- 指数退避
- 抖动 (Jitter)
- 自定义重试条件
- 同步/异步支持
"""
from __future__ import annotations

import asyncio
import functools
import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import TypeVar

logger = logging.getLogger("BOT100_Retry")

T = TypeVar('T')


class RetryResult(Enum):
    """重试结果"""
    SUCCESS = "success"
    RETRY = "retry"
    FAIL = "fail"


@dataclass
class RetryPolicy:
    """
    重试策略配置

    Attributes:
        max_attempts: 最大尝试次数
        base_delay: 基础延迟（秒）
        max_delay: 最大延迟（秒）
        exponential_base: 指数基数
        jitter: 是否添加抖动
        retryable_exceptions: 可重试的异常类型
        retryable_status_codes: 可重试的 HTTP 状态码
    """
    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    jitter: bool = True
    retryable_exceptions: tuple[type[Exception], ...] = (
        ConnectionError,
        TimeoutError,
        asyncio.TimeoutError,
    )
    retryable_status_codes: tuple[int, ...] = (
        408,  # Request Timeout
        429,  # Too Many Requests
        500,  # Internal Server Error
        502,  # Bad Gateway
        503,  # Service Unavailable
        504,  # Gateway Timeout
    )

    def calculate_delay(self, attempt: int) -> float:
        """
        计算第 N 次重试的延迟时间

        使用指数退避 + 可选抖动
        """
        delay = self.base_delay * (self.exponential_base ** attempt)
        delay = min(delay, self.max_delay)

        if self.jitter:
            # 添加 0-25% 的随机抖动
            jitter_amount = delay * random.uniform(0, 0.25)
            delay += jitter_amount

        return delay

    def should_retry(self, exception: Exception) -> bool:
        """判断异常是否应该重试"""
        # 检查异常类型
        if isinstance(exception, self.retryable_exceptions):
            return True

        # 检查 HTTP 状态码（如果有）
        if hasattr(exception, 'response'):
            status_code = getattr(exception.response, 'status_code', None)
            if status_code in self.retryable_status_codes:
                return True

        # 检查自定义属性
        if hasattr(exception, 'should_retry'):
            return bool(exception.should_retry)

        return False

    def on_retry(
        self,
        attempt: int,
        exception: Exception,
        delay: float,
    ) -> None:
        """重试回调（可覆盖用于日志/监控）"""
        logger.warning(
            f"Retry {attempt}/{self.max_attempts} after {delay:.2f}s: {exception}"
        )


def with_retry(
    policy: RetryPolicy | None = None,
    on_retry: Callable[[int, Exception, float], None] | None = None,
):
    """
    重试装饰器（同步）

    Usage:
        @with_retry(RetryPolicy(max_attempts=5))
        def fetch_data():
            ...

        @with_retry()  # 使用默认策略
        def fetch_data():
            ...
    """
    if policy is None:
        policy = RetryPolicy()

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> T:
            last_exception: Exception | None = None

            for attempt in range(policy.max_attempts):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e

                    if not policy.should_retry(e):
                        logger.debug(f"Non-retryable exception: {e}")
                        raise

                    if attempt == policy.max_attempts - 1:
                        logger.error(
                            f"All {policy.max_attempts} attempts failed for {func.__name__}"
                        )
                        raise

                    delay = policy.calculate_delay(attempt)

                    if on_retry:
                        on_retry(attempt, e, delay)
                    else:
                        policy.on_retry(attempt, e, delay)

                    time.sleep(delay)

            # 不应该到达这里
            raise last_exception or RuntimeError("Retry failed without exception")

        return wrapper
    return decorator


def with_retry_async(
    policy: RetryPolicy | None = None,
    on_retry: Callable[[int, Exception, float], None] | None = None,
):
    """
    重试装饰器（异步）

    Usage:
        @with_retry_async(RetryPolicy(max_attempts=5))
        async def fetch_data():
            ...
    """
    if policy is None:
        policy = RetryPolicy()

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            last_exception: Exception | None = None

            for attempt in range(policy.max_attempts):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    last_exception = e

                    if not policy.should_retry(e):
                        logger.debug(f"Non-retryable exception: {e}")
                        raise

                    if attempt == policy.max_attempts - 1:
                        logger.error(
                            f"All {policy.max_attempts} attempts failed for {func.__name__}"
                        )
                        raise

                    delay = policy.calculate_delay(attempt)

                    if on_retry:
                        on_retry(attempt, e, delay)
                    else:
                        policy.on_retry(attempt, e, delay)

                    await asyncio.sleep(delay)

            raise last_exception or RuntimeError("Retry failed without exception")

        return wrapper
    return decorator


# ------------------------------------------------------------------
#  便捷函数
# ------------------------------------------------------------------

def retry_call(
    func: Callable[..., T],
    args: tuple = (),
    kwargs: dict | None = None,
    policy: RetryPolicy | None = None,
) -> T:
    """
    带重试的函数调用

    Usage:
        result = retry_call(
            requests.get,
            args=("https://api.example.com",),
            kwargs={"timeout": 10},
            policy=RetryPolicy(max_attempts=5),
        )
    """
    if policy is None:
        policy = RetryPolicy()
    if kwargs is None:
        kwargs = {}

    @with_retry(policy)
    def _call():
        return func(*args, **kwargs)

    return _call()


async def retry_call_async(
    func: Callable[..., T],
    args: tuple = (),
    kwargs: dict | None = None,
    policy: RetryPolicy | None = None,
) -> T:
    """带重试的异步函数调用"""
    if policy is None:
        policy = RetryPolicy()
    if kwargs is None:
        kwargs = {}

    @with_retry_async(policy)
    async def _call():
        return await func(*args, **kwargs)

    return await _call()
