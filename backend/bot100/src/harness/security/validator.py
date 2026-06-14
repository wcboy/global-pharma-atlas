"""
BOT100 Harness — 输入验证

提供全面的输入验证:
- URL 验证
- JSON Schema 验证
- 文件路径验证
- 命令注入检测
- XSS 检测

Usage:
    validator = InputValidator()

    # URL 验证
    url = validator.validate_url(user_input)

    # JSON Schema 验证
    validator.validate_schema(data, schema)

    # 命令注入检测
    safe = validator.sanitize_command(user_input)
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger("BOT100_Validator")


class ValidationError(Exception):
    """验证错误"""
    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.field = field


@dataclass
class ValidationResult:
    """验证结果"""
    valid: bool
    value: Any
    errors: list[str] = field(default_factory=list)

    @property
    def error_message(self) -> str:
        return "; ".join(self.errors)


@dataclass
class InputValidator:
    """
    输入验证器

    提供:
    - URL 验证
    - 文件路径验证
    - 命令注入检测
    - XSS 检测
    - JSON Schema 验证
    """

    # 允许的 URL 协议
    allowed_schemes: set[str] = field(default_factory=lambda: {"http", "https"})

    # 允许的文件扩展名
    allowed_extensions: set[str] = field(default_factory=lambda: {
        ".txt", ".md", ".json", ".csv", ".pdf", ".html", ".xml",
        ".py", ".js", ".ts", ".yaml", ".yml",
    })

    # 危险命令模式
    dangerous_patterns: list[str] = field(default_factory=lambda: [
        r";\s*rm\s",
        r";\s*del\s",
        r"\|\s*rm\s",
        r"\|\s*del\s",
        r">\s*/dev/null",
        r"sudo\s",
        r"chmod\s",
        r"chown\s",
        r"eval\s*\(",
        r"exec\s*\(",
        r"subprocess",
        r"os\.system",
        r"__import__",
    ])

    # XSS 危险模式
    xss_patterns: list[str] = field(default_factory=lambda: [
        r"<script[^>]*>",
        r"javascript:",
        r"on\w+\s*=",
        r"<iframe[^>]*>",
        r"<object[^>]*>",
        r"<embed[^>]*>",
    ])

    # 最大输入长度
    max_input_length: int = 10000

    def validate_url(
        self,
        url: str,
        allow_private: bool = False,
    ) -> str:
        """
        验证 URL

        Args:
            url: URL 字符串
            allow_private: 是否允许私有 IP

        Returns:
            验证后的 URL

        Raises:
            ValidationError: URL 无效
        """
        if not url:
            raise ValidationError("URL cannot be empty", field="url")

        if len(url) > self.max_input_length:
            raise ValidationError(
                f"URL too long (max {self.max_input_length})",
                field="url",
            )

        try:
            parsed = urlparse(url)
        except Exception as e:
            raise ValidationError(f"Invalid URL format: {e}", field="url")

        # 检查协议
        if parsed.scheme.lower() not in self.allowed_schemes:
            raise ValidationError(
                f"Invalid URL scheme: {parsed.scheme}. "
                f"Allowed: {self.allowed_schemes}",
                field="url",
            )

        # 检查主机
        if not parsed.netloc:
            raise ValidationError("URL missing host", field="url")

        # 检查私有 IP
        if not allow_private:
            self._check_private_ip(parsed.netloc)

        return url

    def _check_private_ip(self, host: str) -> None:
        """检查是否为私有 IP"""
        private_patterns = [
            r"^localhost$",
            r"^127\.",
            r"^10\.",
            r"^172\.(1[6-9]|2[0-9]|3[0-1])\.",
            r"^192\.168\.",
            r"^0\.0\.0\.0$",
            r"^\[::1\]$",
            r"^\[fc",
        ]

        for pattern in private_patterns:
            if re.match(pattern, host, re.IGNORECASE):
                raise ValidationError(
                    f"Private IP addresses not allowed: {host}",
                    field="url",
                )

    def validate_file_path(
        self,
        path: str,
        base_dir: str | None = None,
        must_exist: bool = True,
    ) -> Path:
        """
        验证文件路径

        Args:
            path: 文件路径
            base_dir: 基础目录（路径必须在此目录下）
            must_exist: 文件必须存在

        Returns:
            验证后的 Path 对象
        """
        if not path:
            raise ValidationError("Path cannot be empty", field="path")

        # 检查路径遍历攻击
        if ".." in path or path.startswith("/"):
            raise ValidationError(
                f"Path traversal detected: {path}",
                field="path",
            )

        p = Path(path)

        # 检查扩展名
        if p.suffix.lower() not in self.allowed_extensions:
            logger.warning(f"Unusual file extension: {p.suffix}")

        # 检查基础目录
        if base_dir:
            base = Path(base_dir).resolve()
            try:
                resolved = p.resolve()
                if not str(resolved).startswith(str(base)):
                    raise ValidationError(
                        f"Path outside base directory: {path}",
                        field="path",
                    )
            except Exception as e:
                raise ValidationError(f"Invalid path: {e}", field="path")

        # 检查存在性
        if must_exist and not p.exists():
            raise ValidationError(f"File not found: {path}", field="path")

        return p

    def sanitize_command(self, command: str) -> str:
        """
        清理命令字符串

        检测并移除潜在的命令注入。

        Args:
            command: 命令字符串

        Returns:
            清理后的命令
        """
        if not command:
            return command

        # 检查危险模式
        for pattern in self.dangerous_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                raise ValidationError(
                    "Potentially dangerous command detected",
                    field="command",
                )

        # 移除危险字符
        sanitized = command
        dangerous_chars = [";", "|", "&", "`", "$", "(", ")", "{", "}", "<", ">"]
        for char in dangerous_chars:
            sanitized = sanitized.replace(char, "")

        if sanitized != command:
            logger.warning(f"Command sanitized: {command} -> {sanitized}")

        return sanitized

    def sanitize_html(self, html: str) -> str:
        """
        清理 HTML 字符串

        检测并移除潜在的 XSS 攻击。

        Args:
            html: HTML 字符串

        Returns:
            清理后的 HTML
        """
        if not html:
            return html

        # 检查 XSS 模式
        for pattern in self.xss_patterns:
            if re.search(pattern, html, re.IGNORECASE):
                raise ValidationError(
                    "Potentially malicious HTML detected",
                    field="html",
                )

        # 移除危险标签
        sanitized = html
        dangerous_tags = ["<script", "</script>", "<iframe", "</iframe>"]
        for tag in dangerous_tags:
            sanitized = sanitized.replace(tag, "")

        # 移除事件处理器
        sanitized = re.sub(r'\s+on\w+\s*=\s*["\'][^"\']*["\']', "", sanitized)

        return sanitized

    def validate_json(
        self,
        data: str,
        max_size: int = 1024 * 1024,  # 1MB
    ) -> Any:
        """
        验证并解析 JSON

        Args:
            data: JSON 字符串
            max_size: 最大大小（字节）

        Returns:
            解析后的数据
        """
        if len(data) > max_size:
            raise ValidationError(
                f"JSON too large (max {max_size} bytes)",
                field="json",
            )

        try:
            return json.loads(data)
        except json.JSONDecodeError as e:
            raise ValidationError(f"Invalid JSON: {e}", field="json")

    def validate_dict(
        self,
        data: dict[str, Any],
        required_keys: set[str] | None = None,
        allowed_keys: set[str] | None = None,
    ) -> dict[str, Any]:
        """
        验证字典

        Args:
            data: 字典数据
            required_keys: 必需的键
            allowed_keys: 允许的键

        Returns:
            验证后的字典
        """
        if required_keys:
            missing = required_keys - set(data.keys())
            if missing:
                raise ValidationError(
                    f"Missing required keys: {missing}",
                    field="dict",
                )

        if allowed_keys:
            extra = set(data.keys()) - allowed_keys
            if extra:
                logger.warning(f"Extra keys will be ignored: {extra}")
                data = {k: v for k, v in data.items() if k in allowed_keys}

        return data


# ------------------------------------------------------------------
#  JSON Schema 验证器
# ------------------------------------------------------------------

class SchemaValidator:
    """
    JSON Schema 验证器

    使用 jsonschema 库进行验证（如果可用）。
    """

    def __init__(self):
        self._validator = None
        try:
            import jsonschema
            self._validator = jsonschema
        except ImportError:
            logger.warning("jsonschema not installed, schema validation disabled")

    def validate(
        self,
        data: Any,
        schema: dict[str, Any],
    ) -> ValidationResult:
        """
        验证数据是否符合 Schema

        Args:
            data: 要验证的数据
            schema: JSON Schema

        Returns:
            ValidationResult
        """
        if self._validator is None:
            logger.warning("Schema validation skipped (jsonschema not installed)")
            return ValidationResult(valid=True, value=data)

        try:
            self._validator.validate(data, schema)
            return ValidationResult(valid=True, value=data)
        except self._validator.ValidationError as e:
            return ValidationResult(
                valid=False,
                value=data,
                errors=[str(e)],
            )
        except self._validator.SchemaError as e:
            return ValidationResult(
                valid=False,
                value=data,
                errors=[f"Invalid schema: {e}"],
            )

    def is_valid(self, data: Any, schema: dict[str, Any]) -> bool:
        """检查数据是否有效"""
        result = self.validate(data, schema)
        return result.valid


# ------------------------------------------------------------------
#  便捷函数
# ------------------------------------------------------------------

def validate_url(url: str, **kwargs) -> str:
    """验证 URL"""
    return InputValidator().validate_url(url, **kwargs)


def sanitize_command(command: str) -> str:
    """清理命令"""
    return InputValidator().sanitize_command(command)


def sanitize_html(html: str) -> str:
    """清理 HTML"""
    return InputValidator().sanitize_html(html)
