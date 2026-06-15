"""
BOT100 Harness — 环境变量管理器

职责:
1. 分类管理环境变量（SECRETS / CONFIG / FEATURES）
2. 安全加载敏感信息
3. 配置验证与默认值
4. 环境隔离支持

使用:
    from bot100.utils.env_config import EnvConfig

    env = EnvConfig.load()
    api_key = env.secrets.get("SILICONFLOW_API_KEY")
    max_turns = env.config.get("LLM_MAX_TURNS", default=5)
"""
from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

logger = logging.getLogger("BOT100_EnvConfig")


class EnvCategory(Enum):
    """环境变量分类"""
    SECRETS = "secrets"      # 敏感信息（API密钥等）
    CONFIG = "config"        # 配置参数
    FEATURES = "features"    # 功能开关


@dataclass
class SecureString:
    """
    安全字符串容器

    防止敏感信息在日志、错误消息、调试输出中泄露。
    """
    _value: bytes
    _name: str

    def __init__(self, value: str, name: str = ""):
        self._value = value.encode('utf-8')
        self._name = name

    def __str__(self) -> str:
        return "***REDACTED***"

    def __repr__(self) -> str:
        return f"SecureString({self._name}=***)"

    def reveal(self) -> str:
        """揭示真实值（仅在需要时调用）"""
        return self._value.decode('utf-8')

    @property
    def is_empty(self) -> bool:
        return len(self._value) == 0 or self._value == b''

    def __eq__(self, other: object) -> bool:
        if isinstance(other, SecureString):
            return self._value == other._value
        if isinstance(other, str):
            return self._value == other.encode('utf-8')
        return False

    def __hash__(self) -> int:
        return hash(self._value)

    def __del__(self):
        """析构时清零内存"""
        if hasattr(self, '_value'):
            # 用零字节覆盖
            self._value = bytes(len(self._value))


@dataclass
class SecretStore:
    """
    敏感信息存储

    特性:
    - 存储后自动从 os.environ 清除
    - 访问需要显式调用 get()
    - 支持审计日志
    """
    _secrets: dict[str, SecureString] = field(default_factory=dict)
    _access_log: list[dict[str, Any]] = field(default_factory=list)

    def store(self, name: str, value: str) -> None:
        """存储敏感信息"""
        self._secrets[name] = SecureString(value, name)
        # 从 os.environ 清除
        if name in os.environ:
            del os.environ[name]
            logger.debug(f"Removed {name} from os.environ")

    def get(self, name: str) -> str | None:
        """获取敏感信息（记录访问）"""
        if name not in self._secrets:
            return None

        secret = self._secrets[name]

        # 记录访问（用于审计）
        self._access_log.append({
            "name": name,
            "timestamp": __import__("time").time(),
            "action": "get",
        })

        return secret.reveal()

    def get_secure(self, name: str) -> SecureString | None:
        """获取 SecureString 对象（不揭示值）"""
        return self._secrets.get(name)

    def has(self, name: str) -> bool:
        """检查是否存在"""
        return name in self._secrets

    def names(self) -> set[str]:
        """获取所有敏感信息名称"""
        return set(self._secrets.keys())

    def audit_log(self) -> list[dict[str, Any]]:
        """获取审计日志"""
        return list(self._access_log)


@dataclass
class EnvConfig:
    """
    环境变量管理器

    分类:
    - SECRETS: 敏感信息，存储后从 os.environ 清除
    - CONFIG: 配置参数，保留在 os.environ
    - FEATURES: 功能开关，保留在 os.environ
    """

    # 敏感信息（API密钥等）
    SECRET_NAMES: set[str] = field(default_factory=lambda: {
        "TG_BOT100_TOKEN",
        "TG_BOT100_CHAT_ID",
        "FEISHU_WEBHOOK",
        "FEISHU_APP_ID",
        "FEISHU_APP_SECRET",
        "XHS_COOKIE",
        "SILICONFLOW_API_KEY",
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "MINIMAX_API_KEY",
        "MIMO_API_KEY",         # Xiaomi MiMo Token Plan (tp- prefixed key)
        "GLM_API_KEY",          # GLM-5.1 via svips.org Anthropic gateway (sk- prefixed)
        "OPENROUTER_API_KEY",
        "ZHIPU_API_KEY",
        "MODELARTS_API_KEY",
        "QIANFAN_API_KEY",
        "MINERU_TOKEN",
    })

    # 配置参数
    CONFIG_NAMES: set[str] = field(default_factory=lambda: {
        "ACTIVE_LLM_PROVIDER",
        "LLM_MAX_TURNS",
        "LLM_REQUEST_TIMEOUT",
        "BOT_ROOT",                 # legacy alias, retained for in-process callers
        "BOT100_HOME",              # canonical sandbox root post-merge to BOT003
        "BOT100_CHAT_SERVER_HOST",
        "BOT100_CHAT_SERVER_PORT",
        "BOT100_CHAT_CORS_ORIGINS",
        "DATA_DIR",
        "LOG_LEVEL",
    })

    # 功能开关
    FEATURE_NAMES: set[str] = field(default_factory=lambda: {
        "ENABLE_EXPERT_LEARNING_MODE",
        "ENABLE_EXPERT_APPLICATION_MODE",
        "ENABLE_RESILIENCE_CIRCUIT_BREAKER",
        "ENABLE_RESILIENCE_RETRY",
        "ENABLE_SECURITY_AUDIT",
        "ENABLE_TELEMETRY",
    })

    # 存储容器
    secrets: SecretStore = field(default_factory=SecretStore)
    config: dict[str, str] = field(default_factory=dict)
    features: dict[str, bool] = field(default_factory=dict)

    # 元信息
    _loaded: bool = False
    _env_file: str | None = None

    @classmethod
    def load(
        cls,
        env_file: str | None = None,
        override: bool = False,
        clear_os_environ: bool = True,
    ) -> EnvConfig:
        """
        加载环境变量

        Args:
            env_file: .env 文件路径（默认自动查找）
            override: 是否覆盖已存在的环境变量
            clear_os_environ: 是否从 os.environ 清除敏感信息

        Returns:
            EnvConfig 实例
        """
        instance = cls()

        # 1. 加载 .env 文件
        if env_file:
            instance._load_env_file(env_file, override)
        else:
            # 自动查找 .env
            instance._auto_load_env_file(override)

        # 2. 分类处理
        instance._categorize(clear_os_environ)

        instance._loaded = True
        logger.info(
            f"EnvConfig loaded: "
            f"{len(instance.secrets.names())} secrets, "
            f"{len(instance.config)} configs, "
            f"{len(instance.features)} features"
        )

        return instance

    def _load_env_file(self, env_file: str, override: bool) -> None:
        """加载指定的 .env 文件"""
        path = Path(env_file)
        if not path.exists():
            logger.warning(f"Env file not found: {env_file}")
            return

        self._env_file = str(path)

        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue

                if '=' not in line:
                    continue

                key, _, value = line.partition('=')
                key = key.strip()
                value = value.strip()

                # 移除引号
                if value.startswith('"') and value.endswith('"') or value.startswith("'") and value.endswith("'"):
                    value = value[1:-1]

                if override or key not in os.environ:
                    os.environ[key] = value

        logger.debug(f"Loaded env file: {env_file}")

    def _auto_load_env_file(self, override: bool) -> None:
        """自动查找并加载 .env 文件"""
        # 查找顺序: config/.env (new) -> 当前目录/.env -> BOT_ROOT/config/.env -> BOT_ROOT/.env -> ~
        search_paths = [
            Path.cwd() / "config" / ".env",  # New location (preferred)
            Path.cwd() / ".env",  # Legacy location
            Path(os.environ.get("BOT_ROOT", ".")) / "config" / ".env",  # BOT_ROOT config
            Path(os.environ.get("BOT_ROOT", ".")) / ".env",  # BOT_ROOT root
            Path.home() / ".bot100" / ".env",
        ]

        for path in search_paths:
            if path.exists():
                self._load_env_file(str(path), override)
                return

        logger.debug("No .env file found, using os.environ directly")

    def _categorize(self, clear_os_environ: bool) -> None:
        """分类处理环境变量"""
        # 处理敏感信息
        for name in self.SECRET_NAMES:
            value = os.environ.get(name, "")
            if value:
                self.secrets.store(name, value)
                if clear_os_environ and name in os.environ:
                    del os.environ[name]

        # 处理配置参数
        for name in self.CONFIG_NAMES:
            value = os.environ.get(name, "")
            if value:
                self.config[name] = value

        # 处理功能开关
        for name in self.FEATURE_NAMES:
            value = os.environ.get(name, "")
            self.features[name] = self._parse_bool(value)

    @staticmethod
    def _parse_bool(value: str) -> bool:
        """解析布尔值"""
        return value.lower() in ("true", "1", "yes", "on", "enabled")

    # ------------------------------------------------------------------
    #  便捷访问方法
    # ------------------------------------------------------------------

    def get_secret(self, name: str) -> str | None:
        """获取敏感信息"""
        return self.secrets.get(name)

    def get_config(
        self,
        name: str,
        default: str | None = None,
        parser: Callable[[str], Any] | None = None,
    ) -> Any:
        """
        获取配置参数

        Args:
            name: 配置名称
            default: 默认值
            parser: 解析函数（如 int, float）

        Returns:
            配置值（解析后）或默认值
        """
        value = self.config.get(name) or os.environ.get(name)

        if value is None:
            return default

        if parser:
            try:
                return parser(value)
            except (ValueError, TypeError) as e:
                logger.warning(f"Failed to parse {name}={value}: {e}")
                return default

        return value

    def is_feature_enabled(self, name: str) -> bool:
        """检查功能是否启用"""
        return self.features.get(name, False)

    def get_active_llm_provider(self) -> str:
        """获取当前活跃的 LLM 提供商"""
        return self.get_config("ACTIVE_LLM_PROVIDER", default="MODELARTS")

    def get_llm_max_turns(self) -> int:
        """获取 LLM 最大轮次"""
        return self.get_config("LLM_MAX_TURNS", default=5, parser=int)

    def get_llm_timeout(self) -> int:
        """获取 LLM 请求超时"""
        return self.get_config("LLM_REQUEST_TIMEOUT", default=120, parser=int)

    # ------------------------------------------------------------------
    #  导出与验证
    # ------------------------------------------------------------------

    def to_safe_dict(self) -> dict[str, Any]:
        """
        导出为安全字典（敏感信息脱敏）

        用于日志、调试输出。
        """
        return {
            "secrets": dict.fromkeys(self.secrets.names(), "***REDACTED***"),
            "config": dict(self.config),
            "features": dict(self.features),
            "meta": {
                "loaded": self._loaded,
                "env_file": self._env_file,
            },
        }

    def validate(self) -> list[str]:
        """
        验证配置完整性

        Returns:
            错误消息列表（空列表表示验证通过）
        """
        errors = []

        # 检查必需的配置
        if not self.get_active_llm_provider():
            errors.append("ACTIVE_LLM_PROVIDER is not set")

        # 检查是否有任何 API 密钥
        if not self.secrets.names():
            errors.append("No API keys configured")

        return errors

    def summary(self) -> str:
        """生成配置摘要"""
        return (
            f"EnvConfig Summary:\n"
            f"  Secrets: {len(self.secrets.names())} configured\n"
            f"  Config: {dict(self.config)}\n"
            f"  Features: {dict(self.features)}\n"
            f"  Active Provider: {self.get_active_llm_provider()}"
        )


# ------------------------------------------------------------------
#  全局单例（延迟初始化）
# ------------------------------------------------------------------

_global_config: EnvConfig | None = None


def get_env() -> EnvConfig:
    """
    获取全局环境配置

    首次调用时自动加载。
    """
    global _global_config
    if _global_config is None:
        _global_config = EnvConfig.load()
    return _global_config


def reload_env(env_file: str | None = None) -> EnvConfig:
    """重新加载环境配置"""
    global _global_config
    _global_config = EnvConfig.load(env_file=env_file)
    return _global_config


# ------------------------------------------------------------------
#  BOT100_HOME — sandbox root resolution (post-merge to BOT003 backend)
# ------------------------------------------------------------------

_BOT100_HOME_CACHED: Path | None = None


def get_bot100_home(strict: bool = True) -> Path:
    """Resolve the canonical BOT100 filesystem-sandbox root.

    Priority:
      1. ``BOT100_HOME`` env var (canonical post-merge name)
      2. ``BOT_ROOT`` env var (legacy alias retained for in-process callers)
      3. ``Path(__file__).resolve().parent.parent.parent.parent`` — `src/bot100/utils/env_config.py`
         lives 4 levels below the BOT100 root, so this fallback is correct as long as
         the package is launched from inside `backend/bot100/`.

    All write-side tooling (tools_io.DataStorage, runtime_telemetry, mcp_server)
    must derive every absolute path from this single function. Anything resolved
    outside the returned root is, by definition, out-of-sandbox.
    """
    global _BOT100_HOME_CACHED
    if _BOT100_HOME_CACHED is not None:
        return _BOT100_HOME_CACHED

    raw = os.environ.get("BOT100_HOME") or os.environ.get("BOT_ROOT")
    if raw:
        path = Path(raw).expanduser().resolve()
    else:
        path = Path(__file__).resolve().parent.parent.parent.parent

    if strict:
        required = ["CLAUDE.md", "src", "config"]
        missing = [name for name in required if not (path / name).exists()]
        if missing:
            raise RuntimeError(
                f"BOT100_HOME={path} does not look like a valid BOT100 root "
                f"(missing: {missing}). Set BOT100_HOME explicitly or run from "
                f"the BOT100 directory."
            )

    _BOT100_HOME_CACHED = path
    return path


def assert_inside_sandbox(target: Path | str) -> Path:
    """Assert ``target`` resolves under BOT100_HOME and return the resolved path.

    Raises PermissionError if a write would escape the sandbox. Use at every
    write boundary outside of tools_io.DataStorage (which has its own guard).
    """
    home = get_bot100_home().resolve()
    resolved = Path(target).expanduser().resolve()
    try:
        resolved.relative_to(home)
    except ValueError as exc:
        raise PermissionError(
            f"Sandbox violation: {resolved} is outside BOT100_HOME={home}"
        ) from exc
    return resolved
