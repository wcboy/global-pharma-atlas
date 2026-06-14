"""
BOT100 Harness — 敏感信息管理

安全存储和管理敏感信息:
- 内存加密存储
- 访问审计
- 自动过期
- 环境变量清理

Usage:
    manager = SecretManager()

    # 存储敏感信息
    manager.set("API_KEY", "sk-xxx")

    # 获取敏感信息
    key = manager.get("API_KEY")

    # 安全使用
    with manager.use("API_KEY") as key:
        api.call(key)
"""
from __future__ import annotations

import builtins
import hashlib
import logging
import os
import secrets as crypto_secrets
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("BOT100_Secrets")


@dataclass
class SecureString:
    """
    安全字符串容器

    特性:
    - 内存中加密存储
    - 防止日志泄露
    - 支持比较操作
    - 析构时清零内存
    """
    _encrypted: bytes
    _key: bytes
    _name: str
    _hash: str

    def __init__(self, value: str, name: str = ""):
        self._name = name
        # 生成随机加密密钥
        self._key = crypto_secrets.token_bytes(32)
        # 加密存储
        self._encrypted = self._encrypt(value)
        # 计算哈希（用于比较）
        self._hash = hashlib.sha256(value.encode()).hexdigest()[:16]

    def _encrypt(self, value: str) -> bytes:
        """简单 XOR 加密（生产环境应使用更安全的方案）"""
        value_bytes = value.encode('utf-8')
        key_repeated = self._key * (len(value_bytes) // len(self._key) + 1)
        return bytes(a ^ b for a, b in zip(value_bytes, key_repeated, strict=False))

    def _decrypt(self) -> str:
        """解密"""
        key_repeated = self._key * (len(self._encrypted) // len(self._key) + 1)
        decrypted = bytes(a ^ b for a, b in zip(self._encrypted, key_repeated, strict=False))
        return decrypted.decode('utf-8')

    def __str__(self) -> str:
        return "***REDACTED***"

    def __repr__(self) -> str:
        return f"SecureString({self._name}=***)"

    def reveal(self) -> str:
        """揭示真实值"""
        return self._decrypt()

    @property
    def is_empty(self) -> bool:
        """是否为空"""
        return len(self._encrypted) == 0

    @property
    def hash(self) -> str:
        """获取哈希值（用于比较，不泄露内容）"""
        return self._hash

    def __eq__(self, other: object) -> bool:
        if isinstance(other, SecureString):
            return self._hash == other._hash
        if isinstance(other, str):
            other_hash = hashlib.sha256(other.encode()).hexdigest()[:16]
            return self._hash == other_hash
        return False

    def __hash__(self) -> int:
        return hash(self._hash)

    def __del__(self):
        """析构时清零内存"""
        if hasattr(self, '_encrypted'):
            self._encrypted = bytes(len(self._encrypted))
        if hasattr(self, '_key'):
            self._key = bytes(len(self._key))


@dataclass
class SecretAccess:
    """敏感信息访问记录"""
    name: str
    action: str  # "get", "set", "delete", "use"
    timestamp: float
    caller: str | None = None
    success: bool = True


@dataclass
class SecretManager:
    """
    敏感信息管理器

    特性:
    - 安全存储敏感信息
    - 访问审计日志
    - 自动从 os.environ 清理
    - 支持过期时间

    Usage:
        manager = SecretManager()
        manager.set("API_KEY", "sk-xxx", ttl=3600)

        key = manager.get("API_KEY")

        with manager.use("API_KEY") as key:
            api.call(key)
    """
    _secrets: dict[str, SecureString] = field(default_factory=dict)
    _access_log: list[SecretAccess] = field(default_factory=list)
    _expirations: dict[str, float] = field(default_factory=dict)
    _max_log_size: int = 1000

    def set(
        self,
        name: str,
        value: str,
        ttl: float | None = None,
        clear_env: bool = True,
    ) -> None:
        """
        存储敏感信息

        Args:
            name: 名称
            value: 值
            ttl: 过期时间（秒）
            clear_env: 是否从 os.environ 清除
        """
        self._secrets[name] = SecureString(value, name)

        if ttl is not None:
            self._expirations[name] = time.time() + ttl

        if clear_env and name in os.environ:
            del os.environ[name]
            logger.debug(f"Cleared {name} from os.environ")

        self._log_access(name, "set")

    def get(self, name: str) -> str | None:
        """
        获取敏感信息

        Args:
            name: 名称

        Returns:
            敏感信息值，不存在或已过期返回 None
        """
        # 检查过期
        if self._is_expired(name):
            self.delete(name)
            self._log_access(name, "get", success=False)
            return None

        secret = self._secrets.get(name)
        if secret is None:
            self._log_access(name, "get", success=False)
            return None

        self._log_access(name, "get")
        return secret.reveal()

    def get_secure(self, name: str) -> SecureString | None:
        """获取 SecureString 对象（不揭示值）"""
        if self._is_expired(name):
            self.delete(name)
            return None
        return self._secrets.get(name)

    def has(self, name: str) -> bool:
        """检查是否存在"""
        if self._is_expired(name):
            self.delete(name)
            return False
        return name in self._secrets

    def delete(self, name: str) -> bool:
        """删除敏感信息"""
        if name in self._secrets:
            del self._secrets[name]
            self._expirations.pop(name, None)
            self._log_access(name, "delete")
            return True
        return False

    @contextmanager
    def use(self, name: str) -> Generator[str | None, None, None]:
        """
        安全使用敏感信息

        Usage:
            with manager.use("API_KEY") as key:
                if key:
                    api.call(key)
        """
        value = self.get(name)
        self._log_access(name, "use")
        try:
            yield value
        finally:
            # 使用后不保留引用
            value = None

    def _is_expired(self, name: str) -> bool:
        """检查是否过期"""
        if name not in self._expirations:
            return False
        return time.time() > self._expirations[name]

    def _log_access(
        self,
        name: str,
        action: str,
        success: bool = True,
    ) -> None:
        """记录访问"""
        import traceback

        # 获取调用者信息
        caller = None
        for line in traceback.format_stack()[-4:-1]:
            if "secret" not in line.lower():
                caller = line.strip()
                break

        self._access_log.append(SecretAccess(
            name=name,
            action=action,
            timestamp=time.time(),
            caller=caller,
            success=success,
        ))

        # 限制日志大小
        if len(self._access_log) > self._max_log_size:
            self._access_log = self._access_log[-self._max_log_size:]

    def audit_log(self) -> list[dict[str, Any]]:
        """获取审计日志"""
        return [
            {
                "name": access.name,
                "action": access.action,
                "timestamp": access.timestamp,
                "caller": access.caller,
                "success": access.success,
            }
            for access in self._access_log
        ]

    def names(self) -> builtins.set[str]:
        """获取所有敏感信息名称"""
        return set(self._secrets.keys())

    def clear(self) -> None:
        """清除所有敏感信息"""
        self._secrets.clear()
        self._expirations.clear()
        self._access_log.clear()

    def load_from_env(
        self,
        names: list[str],
        clear_env: bool = True,
    ) -> int:
        """
        从环境变量加载敏感信息

        Args:
            names: 环境变量名称列表
            clear_env: 是否从 os.environ 清除

        Returns:
            成功加载数量
        """
        loaded = 0
        for name in names:
            value = os.environ.get(name, "")
            if value:
                self.set(name, value, clear_env=clear_env)
                loaded += 1
        return loaded


# ------------------------------------------------------------------
#  全局单例
# ------------------------------------------------------------------

_global_manager: SecretManager | None = None


def get_secret_manager() -> SecretManager:
    """获取全局敏感信息管理器"""
    global _global_manager
    if _global_manager is None:
        _global_manager = SecretManager()
    return _global_manager
