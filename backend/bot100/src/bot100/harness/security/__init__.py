"""
BOT100 Harness — 安全模块

提供:
- 敏感信息管理 (secrets.py)
- 输入验证 (validator.py)
- 权限控制 (permissions.py)
- 安全审计 (audit.py)

使用:
    from bot100.harness.security import SecretManager, InputValidator, PermissionGate
"""
from .audit import AuditEvent, AuditLevel, SecurityAudit
from .permissions import PermissionDeniedError, PermissionGate, PermissionLevel
from .secrets import SecretManager, SecureString
from .validator import InputValidator, SchemaValidator, ValidationError

__all__ = [
    # Secrets
    "SecretManager",
    "SecureString",
    # Validator
    "InputValidator",
    "ValidationError",
    "SchemaValidator",
    # Permissions
    "PermissionGate",
    "PermissionLevel",
    "PermissionDeniedError",
    # Audit
    "SecurityAudit",
    "AuditEvent",
    "AuditLevel",
]
