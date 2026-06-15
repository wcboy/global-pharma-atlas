"""
BOT100 Harness — 权限控制

实现细粒度的权限控制:
- 工具权限级别
- 操作权限检查
- 动态权限调整

Usage:
    gate = PermissionGate()

    # 检查权限
    level = gate.get_permission("broadcast_findings")
    gate.require(PermissionLevel.APPROVE, level)

    # 执行时检查
    if gate.can_execute("scrape_policy", context):
        result = tool.execute()
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger("BOT100_Permissions")


class PermissionLevel(Enum):
    """
    权限级别

    级别递增:
    - AUTO: 自动执行，无需确认
    - NOTIFY: 执行并通知用户
    - APPROVE: 需要用户批准
    """
    AUTO = "auto"
    NOTIFY = "notify"
    APPROVE = "approve"

    @property
    def order(self) -> int:
        """获取顺序值（用于比较）"""
        return {"auto": 0, "notify": 1, "approve": 2}[self.value]

    def __lt__(self, other: PermissionLevel) -> bool:
        return self.order < other.order

    def __le__(self, other: PermissionLevel) -> bool:
        return self.order <= other.order

    def __gt__(self, other: PermissionLevel) -> bool:
        return self.order > other.order

    def __ge__(self, other: PermissionLevel) -> bool:
        return self.order >= other.order


class PermissionDeniedError(Exception):
    """权限拒绝错误"""
    def __init__(
        self,
        message: str,
        required: PermissionLevel,
        actual: PermissionLevel,
    ):
        super().__init__(message)
        self.required = required
        self.actual = actual


@dataclass
class Permission:
    """
    权限定义

    Attributes:
        level: 权限级别
        description: 描述
        conditions: 条件函数列表
    """
    level: PermissionLevel
    description: str = ""
    conditions: list[Callable[[dict], bool]] = field(default_factory=list)


@dataclass
class PermissionGate:
    """
    权限门控

    管理工具和操作的权限级别。

    Usage:
        gate = PermissionGate()

        # 注册权限
        gate.register("scrape_policy", PermissionLevel.NOTIFY)
        gate.register("broadcast_findings", PermissionLevel.APPROVE)

        # 检查权限
        if gate.can_execute("scrape_policy", context):
            ...

        # 要求权限
        gate.require("broadcast_findings", PermissionLevel.APPROVE)
    """

    # 默认权限配置
    _permissions: dict[str, Permission] = field(default_factory=lambda: {
        # 自动执行
        "read_file": Permission(PermissionLevel.AUTO, "Read file contents"),
        "self_check": Permission(PermissionLevel.AUTO, "Self diagnostic check"),
        "prospec_status": Permission(PermissionLevel.AUTO, "Check ProSpec status"),
        "prospec_resume": Permission(PermissionLevel.AUTO, "Resume ProSpec project"),
        "list_tools": Permission(PermissionLevel.AUTO, "List available tools"),

        # 通知执行
        "prospec_create": Permission(PermissionLevel.NOTIFY, "Create ProSpec project scaffold"),
        "scrape_policy": Permission(PermissionLevel.NOTIFY, "Scrape policy documents"),
        "scrape_web": Permission(PermissionLevel.NOTIFY, "Scrape web pages"),
        "parse_pdf": Permission(PermissionLevel.NOTIFY, "Parse PDF documents"),
        "run_its_analysis": Permission(PermissionLevel.NOTIFY, "Run ITS analysis"),

        # 需要批准
        "broadcast_findings": Permission(PermissionLevel.APPROVE, "Broadcast findings to channels"),
        "circuit_breaker_escalate": Permission(PermissionLevel.APPROVE, "Escalate circuit breaker"),
        "delete_data": Permission(PermissionLevel.APPROVE, "Delete data files"),
        "modify_config": Permission(PermissionLevel.APPROVE, "Modify configuration"),
    })

    # 用户批准回调
    _approval_callback: Callable[[str, str], bool] | None = None

    # 通知回调
    _notify_callback: Callable[[str, str], None] | None = None

    # 临时权限提升
    _elevated: set[str] = field(default_factory=set)

    def register(
        self,
        name: str,
        level: PermissionLevel,
        description: str = "",
        conditions: list[Callable[[dict], bool]] | None = None,
    ) -> None:
        """
        注册权限

        Args:
            name: 权限名称
            level: 权限级别
            description: 描述
            conditions: 条件函数列表
        """
        self._permissions[name] = Permission(
            level=level,
            description=description,
            conditions=conditions or [],
        )
        logger.debug(f"Registered permission: {name} -> {level.value}")

    def get_permission(self, name: str) -> Permission:
        """
        获取权限定义

        Args:
            name: 权限名称

        Returns:
            Permission 对象，未注册返回 AUTO
        """
        if name in self._permissions:
            return self._permissions[name]

        # 检查临时提升
        if name in self._elevated:
            return Permission(PermissionLevel.AUTO, "Temporarily elevated")

        # 默认 AUTO
        return Permission(PermissionLevel.AUTO, f"Default permission for {name}")

    def get_level(self, name: str) -> PermissionLevel:
        """获取权限级别"""
        return self.get_permission(name).level

    def require(
        self,
        name: str,
        required: PermissionLevel,
        context: dict | None = None,
    ) -> None:
        """
        要求权限

        Args:
            name: 权限名称
            required: 要求的权限级别
            context: 上下文（用于条件检查）

        Raises:
            PermissionDeniedError: 权限不足
        """
        permission = self.get_permission(name)
        actual = permission.level

        # 检查条件
        if context and permission.conditions:
            for condition in permission.conditions:
                if not condition(context):
                    raise PermissionDeniedError(
                        f"Permission condition not satisfied for {name}",
                        required=required,
                        actual=actual,
                    )

        # 检查级别
        if actual < required:
            raise PermissionDeniedError(
                f"Permission denied for {name}: required {required.value}, got {actual.value}",
                required=required,
                actual=actual,
            )

    def can_execute(
        self,
        name: str,
        context: dict | None = None,
        auto_approve: bool = False,
    ) -> bool:
        """
        检查是否可以执行

        Args:
            name: 权限名称
            context: 上下文
            auto_approve: 是否自动批准 APPROVE 级别

        Returns:
            是否可以执行
        """
        permission = self.get_permission(name)
        level = permission.level

        # AUTO 级别直接通过
        if level == PermissionLevel.AUTO:
            return True

        # NOTIFY 级别：通知后通过
        if level == PermissionLevel.NOTIFY:
            if self._notify_callback:
                self._notify_callback(name, permission.description)
            return True

        # APPROVE 级别：需要批准
        if level == PermissionLevel.APPROVE:
            if auto_approve:
                logger.warning(f"Auto-approving {name}")
                return True

            if self._approval_callback:
                return self._approval_callback(name, permission.description)

            # 无回调，拒绝
            return False

        return True

    def elevate(self, name: str) -> None:
        """
        临时提升权限

        Args:
            name: 权限名称
        """
        self._elevated.add(name)
        logger.info(f"Permission elevated: {name}")

    def revoke_elevation(self, name: str) -> None:
        """撤销临时权限提升"""
        self._elevated.discard(name)
        logger.info(f"Permission elevation revoked: {name}")

    def set_approval_callback(
        self,
        callback: Callable[[str, str], bool],
    ) -> None:
        """
        设置批准回调

        Args:
            callback: 回调函数 (name, description) -> approved
        """
        self._approval_callback = callback

    def set_notify_callback(
        self,
        callback: Callable[[str, str], None],
    ) -> None:
        """
        设置通知回调

        Args:
            callback: 回调函数 (name, description)
        """
        self._notify_callback = callback

    def list_permissions(self) -> dict[str, str]:
        """列出所有权限"""
        return {
            name: perm.level.value
            for name, perm in self._permissions.items()
        }


# ------------------------------------------------------------------
#  装饰器
# ------------------------------------------------------------------

def require_permission(
    name: str,
    level: PermissionLevel = PermissionLevel.AUTO,
):
    """
    权限装饰器

    Usage:
        @require_permission("broadcast_findings", PermissionLevel.APPROVE)
        def broadcast():
            ...
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            # 从 kwargs 获取 gate 或使用全局
            gate = kwargs.pop("permission_gate", None) or PermissionGate()

            if not gate.can_execute(name):
                raise PermissionDeniedError(
                    f"Permission denied for {name}",
                    required=level,
                    actual=gate.get_level(name),
                )

            return func(*args, **kwargs)
        return wrapper
    return decorator
