"""
BOT100 Harness — 健康检查

提供系统健康状态监控:
- LLM 提供商健康检查
- 数据库连接检查
- 内存系统检查
- 自定义检查器

Usage:
    checker = HealthChecker()
    checker.register("llm", check_llm_health)
    checker.register("db", check_db_health)

    results = await checker.run_all()
    print(results["llm"].healthy)
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Union

logger = logging.getLogger("BOT100_HealthCheck")


class HealthStatus(Enum):
    """健康状态"""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class HealthCheckResult:
    """
    健康检查结果

    Attributes:
        name: 检查项名称
        status: 健康状态
        message: 描述信息
        latency_ms: 检查耗时（毫秒）
        timestamp: 检查时间
        details: 详细信息
        error: 错误信息（如果有）
    """
    name: str
    status: HealthStatus
    message: str = ""
    latency_ms: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    @property
    def healthy(self) -> bool:
        """是否健康"""
        return self.status == HealthStatus.HEALTHY

    @property
    def is_degraded(self) -> bool:
        """是否降级"""
        return self.status == HealthStatus.DEGRADED

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "name": self.name,
            "status": self.status.value,
            "message": self.message,
            "latency_ms": self.latency_ms,
            "timestamp": self.timestamp.isoformat(),
            "details": self.details,
            "error": self.error,
        }


# 检查器函数类型
HealthCheckerFunc = Callable[[], Union[HealthCheckResult, "asyncio.Future[HealthCheckResult]"]]


@dataclass
class HealthCheck:
    """
    健康检查配置

    Attributes:
        name: 检查项名称
        checker: 检查函数
        interval: 检查间隔（秒）
        timeout: 超时时间（秒）
        critical: 是否关键（影响整体健康状态）
    """
    name: str
    checker: HealthCheckerFunc
    interval: float = 60.0
    timeout: float = 10.0
    critical: bool = True


class HealthChecker:
    """
    健康检查器

    管理多个健康检查项，支持:
    - 同步/异步检查
    - 超时控制
    - 并行检查
    - 结果缓存

    Usage:
        checker = HealthChecker()

        # 注册检查器
        checker.register("llm", check_llm, interval=30, timeout=5)
        checker.register("db", check_db, critical=False)

        # 运行所有检查
        results = await checker.run_all()

        # 获取整体状态
        overall = checker.overall_status(results)
    """

    def __init__(self):
        self._checks: dict[str, HealthCheck] = {}
        self._cache: dict[str, HealthCheckResult] = {}
        self._cache_ttl: float = 10.0

    def register(
        self,
        name: str,
        checker: HealthCheckerFunc,
        interval: float = 60.0,
        timeout: float = 10.0,
        critical: bool = True,
    ) -> None:
        """
        注册健康检查

        Args:
            name: 检查项名称
            checker: 检查函数（同步或异步）
            interval: 检查间隔（秒）
            timeout: 超时时间（秒）
            critical: 是否关键
        """
        self._checks[name] = HealthCheck(
            name=name,
            checker=checker,
            interval=interval,
            timeout=timeout,
            critical=critical,
        )
        logger.debug(f"Registered health check: {name}")

    def unregister(self, name: str) -> None:
        """注销健康检查"""
        self._checks.pop(name, None)
        self._cache.pop(name, None)

    async def run(self, name: str) -> HealthCheckResult:
        """
        运行单个健康检查

        Args:
            name: 检查项名称

        Returns:
            健康检查结果
        """
        if name not in self._checks:
            return HealthCheckResult(
                name=name,
                status=HealthStatus.UNKNOWN,
                message=f"Health check '{name}' not found",
            )

        check = self._checks[name]
        start_time = time.monotonic()

        try:
            # 运行检查（支持同步和异步）
            if asyncio.iscoroutinefunction(check.checker):
                result = await asyncio.wait_for(
                    check.checker(),
                    timeout=check.timeout,
                )
            else:
                # 同步函数在线程池中运行
                loop = asyncio.get_event_loop()
                result = await asyncio.wait_for(
                    loop.run_in_executor(None, check.checker),
                    timeout=check.timeout,
                )

            latency_ms = (time.monotonic() - start_time) * 1000
            result.latency_ms = latency_ms
            result.name = name

            # 缓存结果
            self._cache[name] = result

            return result

        except TimeoutError:
            latency_ms = (time.monotonic() - start_time) * 1000
            return HealthCheckResult(
                name=name,
                status=HealthStatus.UNHEALTHY,
                message=f"Health check timed out after {check.timeout}s",
                latency_ms=latency_ms,
                error="TimeoutError",
            )

        except Exception as e:
            latency_ms = (time.monotonic() - start_time) * 1000
            logger.error(f"Health check '{name}' failed: {e}", exc_info=True)
            return HealthCheckResult(
                name=name,
                status=HealthStatus.UNHEALTHY,
                message=f"Health check raised exception: {e}",
                latency_ms=latency_ms,
                error=str(e),
            )

    async def run_all(
        self,
        parallel: bool = True,
        use_cache: bool = True,
    ) -> dict[str, HealthCheckResult]:
        """
        运行所有健康检查

        Args:
            parallel: 是否并行运行
            use_cache: 是否使用缓存

        Returns:
            检查名称 -> 结果
        """
        results: dict[str, HealthCheckResult] = {}

        # 检查缓存
        if use_cache:
            now = time.monotonic()
            for name, cached in list(self._cache.items()):
                if (now - cached.timestamp.timestamp()) < self._cache_ttl:
                    results[name] = cached

        # 运行未缓存的检查
        to_run = [name for name in self._checks if name not in results]

        if parallel:
            tasks = [self.run(name) for name in to_run]
            check_results = await asyncio.gather(*tasks, return_exceptions=True)

            for name, result in zip(to_run, check_results, strict=False):
                if isinstance(result, Exception):
                    results[name] = HealthCheckResult(
                        name=name,
                        status=HealthStatus.UNHEALTHY,
                        error=str(result),
                    )
                else:
                    results[name] = result
        else:
            for name in to_run:
                results[name] = await self.run(name)

        return results

    def overall_status(
        self,
        results: dict[str, HealthCheckResult],
    ) -> HealthStatus:
        """
        计算整体健康状态

        规则:
        - 所有关键检查健康 → HEALTHY
        - 有降级但无关键检查不健康 → DEGRADED
        - 有关键检查不健康 → UNHEALTHY
        """
        critical_results = [
            results[name]
            for name, check in self._checks.items()
            if check.critical and name in results
        ]

        if not critical_results:
            return HealthStatus.UNKNOWN

        # 检查是否有不健康的关键项
        if any(r.status == HealthStatus.UNHEALTHY for r in critical_results):
            return HealthStatus.UNHEALTHY

        # 检查是否有降级的关键项
        if any(r.status == HealthStatus.DEGRADED for r in critical_results):
            return HealthStatus.DEGRADED

        return HealthStatus.HEALTHY

    def get_cached(self, name: str) -> HealthCheckResult | None:
        """获取缓存的结果"""
        return self._cache.get(name)

    def clear_cache(self) -> None:
        """清除缓存"""
        self._cache.clear()


# ------------------------------------------------------------------
#  预定义检查器
# ------------------------------------------------------------------

def check_llm_provider(provider_registry) -> HealthCheckResult:
    """
    检查 LLM 提供商健康状态

    Args:
        provider_registry: LLMProviderRegistry 实例
    """
    start = time.monotonic()

    try:
        providers = provider_registry.list_providers()
        healthy_count = sum(1 for p in providers if p.get("healthy", False))
        total_count = len(providers)

        latency_ms = (time.monotonic() - start) * 1000

        if healthy_count == 0:
            return HealthCheckResult(
                name="llm_provider",
                status=HealthStatus.UNHEALTHY,
                message="No healthy LLM providers",
                latency_ms=latency_ms,
                details={"providers": providers},
            )

        if healthy_count < total_count:
            return HealthCheckResult(
                name="llm_provider",
                status=HealthStatus.DEGRADED,
                message=f"{healthy_count}/{total_count} providers healthy",
                latency_ms=latency_ms,
                details={"providers": providers},
            )

        return HealthCheckResult(
            name="llm_provider",
            status=HealthStatus.HEALTHY,
            message=f"All {total_count} providers healthy",
            latency_ms=latency_ms,
            details={"providers": providers},
        )

    except Exception as e:
        return HealthCheckResult(
            name="llm_provider",
            status=HealthStatus.UNHEALTHY,
            error=str(e),
        )


def check_database(db_path: str) -> HealthCheckResult:
    """
    检查数据库连接

    Args:
        db_path: 数据库路径
    """
    from pathlib import Path

    start = time.monotonic()

    try:
        path = Path(db_path)

        if not path.exists():
            return HealthCheckResult(
                name="database",
                status=HealthStatus.UNHEALTHY,
                message=f"Database not found: {db_path}",
            )

        # 检查文件大小
        size = path.stat().st_size
        latency_ms = (time.monotonic() - start) * 1000

        return HealthCheckResult(
            name="database",
            status=HealthStatus.HEALTHY,
            message=f"Database accessible ({size} bytes)",
            latency_ms=latency_ms,
            details={"path": db_path, "size": size},
        )

    except Exception as e:
        return HealthCheckResult(
            name="database",
            status=HealthStatus.UNHEALTHY,
            error=str(e),
        )


def check_memory_system(memory_dir: str) -> HealthCheckResult:
    """
    检查记忆系统

    Args:
        memory_dir: 记忆目录路径
    """
    from pathlib import Path

    start = time.monotonic()

    try:
        path = Path(memory_dir)

        if not path.exists():
            return HealthCheckResult(
                name="memory_system",
                status=HealthStatus.DEGRADED,
                message=f"Memory directory not found: {memory_dir}",
            )

        # 统计文件数量
        files = list(path.rglob("*"))
        file_count = len([f for f in files if f.is_file()])

        latency_ms = (time.monotonic() - start) * 1000

        return HealthCheckResult(
            name="memory_system",
            status=HealthStatus.HEALTHY,
            message=f"Memory system operational ({file_count} files)",
            latency_ms=latency_ms,
            details={"path": str(path), "file_count": file_count},
        )

    except Exception as e:
        return HealthCheckResult(
            name="memory_system",
            status=HealthStatus.UNHEALTHY,
            error=str(e),
        )
