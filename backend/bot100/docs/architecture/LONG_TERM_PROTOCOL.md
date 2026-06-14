# BOT100 架构长期协议与代码层级规划

> **版本**: v1.0  
> **创建日期**: 2026-04-16  
> **维护者**: 中枢调度与环境诊断专员

---

## 一、代码存放层级协议

### 1.1 目录结构规范

```
BOT100/
├── .env                          # 环境变量（不提交）
├── .env.example                  # 环境变量模板（提交）
├── config/                       # 配置文件目录
│   ├── llm_config.json          # LLM 多提供商配置
│   ├── harness_config.json      # Harness 运行时配置
│   └── expert_config.json       # 专家模式配置
│
├── src/                          # 核心源码
│   ├── harness/                 # Harness 框架（鲁棒性核心）
│   │   ├── __init__.py
│   │   ├── runtime.py           # 运行时编排器
│   │   ├── executors.py         # 双执行器
│   │   ├── llm_provider.py      # 多提供商 LLM 客户端
│   │   ├── registry.py          # 工具注册表
│   │   ├── session_store.py     # 会话持久化
│   │   ├── models.py            # 数据模型
│   │   ├── security/            # 安全模块（新增）
│   │   │   ├── __init__.py
│   │   │   ├── secrets.py       # 敏感信息管理
│   │   │   ├── validator.py     # 输入验证
│   │   │   └── permissions.py   # 权限控制
│   │   ├── resilience/          # 鲁棒性模块（新增）
│   │   │   ├── __init__.py
│   │   │   ├── retry.py         # 重试机制
│   │   │   ├── circuit_breaker.py  # 熔断器
│   │   │   ├── health_check.py  # 健康检查
│   │   │   └── fallback.py      # 降级策略
│   │   └── tools/               # 工具实现
│   │
│   ├── expert/                  # 专家模式（新增）
│   │   ├── __init__.py
│   │   ├── learning_mode.py     # 学习模式
│   │   ├── application_mode.py  # 应用模式
│   │   ├── pattern_extractor.py # 模式提取器
│   │   ├── knowledge_base.py    # 知识库
│   │   └── validators/          # 专家验证器
│   │
│   ├── orchestrators/           # 编排器
│   │   ├── role_switch.py       # 角色切换
│   │   ├── batch.py             # 批量处理
│   │   └── supervisor.py        # 监督器
│   │
│   └── utils/                   # 工具函数
│       ├── env_config.py        # 环境变量管理（新增）
│       ├── logging.py           # 日志规范
│       └── types.py             # 类型定义
│
├── tests/                       # 测试目录
│   ├── unit/                    # 单元测试
│   ├── integration/             # 集成测试
│   └── archive/                 # 归档测试
│
├── data/                        # 数据目录
│   ├── sessions/                # 会话数据
│   ├── expert_knowledge/        # 专家知识库
│   └── projects/                # 项目数据
│
├── logs/                        # 日志目录
├── memory/                      # 记忆系统
├── projects/                    # 项目工作区
│
└── docs/                        # 文档
    ├── architecture/            # 架构文档
    ├── protocols/               # 协议文档
    └── expert_patterns/         # 专家模式文档
```

### 1.2 模块职责协议

| 模块 | 职责 | 依赖方向 |
|------|------|----------|
| `harness/` | 核心运行时、执行器、工具注册 | 无外部依赖 |
| `harness/security/` | 安全加固：密钥管理、验证、权限 | 依赖 `harness/` |
| `harness/resilience/` | 鲁棒性：重试、熔断、降级 | 依赖 `harness/` |
| `expert/` | 专家学习与应用模式 | 依赖 `harness/` |
| `orchestrators/` | 高级编排逻辑 | 依赖 `harness/`, `expert/` |
| `utils/` | 通用工具 | 无依赖 |

**依赖原则**:
- 单向依赖：低层模块不依赖高层模块
- 接口隔离：模块间通过接口通信，不直接引用实现
- 配置外置：所有配置从 `config/` 加载，不硬编码

---

## 二、环境变量独立协议

### 2.1 环境变量分类

```python
# src/utils/env_config.py 职责

class EnvConfig:
    """
    环境变量管理器
    
    分类:
    1. SECRETS: 敏感信息（API密钥）→ 加载后立即从os.environ清除
    2. CONFIG: 配置参数（超时、重试次数）→ 保留在os.environ
    3. FEATURES: 功能开关（启用/禁用某功能）→ 保留在os.environ
    """
    
    SECRETS = [
        "TG_BOT100_TOKEN",
        "SILICONFLOW_API_KEY",
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "MINIMAX_API_KEY",
        "OPENROUTER_API_KEY",
        "ZHIPU_API_KEY",
        "MODELARTS_API_KEY",
        "QIANFAN_API_KEY",
        "MINERU_TOKEN",
    ]
    
    CONFIG = [
        "ACTIVE_LLM_PROVIDER",
        "LLM_MAX_TURNS",
        "LLM_REQUEST_TIMEOUT",
    ]
    
    FEATURES = [
        "ENABLE_EXPERT_LEARNING_MODE",
        "ENABLE_EXPERT_APPLICATION_MODE",
        "ENABLE_RESILIENCE_CIRCUIT_BREAKER",
    ]
```

### 2.2 安全加载协议

```python
# 1. 启动时加载
env = EnvConfig.load()
# 2. 敏感信息存入内存安全容器
secrets = env.secrets  # 返回 SecureString 容器
# 3. 原始 os.environ 中的密钥被清除
assert "SILICONFLOW_API_KEY" not in os.environ
# 4. 使用时通过安全接口访问
api_key = secrets.get("SILICONFLOW_API_KEY")
```

---

## 三、鲁棒性加固协议

### 3.1 重试机制

```python
# src/harness/resilience/retry.py

@dataclass
class RetryPolicy:
    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    jitter: bool = True
    
    def should_retry(self, exception: Exception) -> bool:
        """判断是否应该重试"""
        # 网络错误、超时、5xx 错误 → 重试
        # 4xx 错误、验证错误 → 不重试
        ...

def with_retry(policy: RetryPolicy):
    """重试装饰器"""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            for attempt in range(policy.max_attempts):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    if not policy.should_retry(e):
                        raise
                    if attempt == policy.max_attempts - 1:
                        raise
                    delay = policy.calculate_delay(attempt)
                    await asyncio.sleep(delay)
        return wrapper
    return decorator
```

### 3.2 熔断器

```python
# src/harness/resilience/circuit_breaker.py

class CircuitState(Enum):
    CLOSED = "closed"      # 正常
    OPEN = "open"          # 熔断
    HALF_OPEN = "half_open"  # 半开（试探）

@dataclass
class CircuitBreaker:
    failure_threshold: int = 5
    recovery_timeout: float = 60.0
    state: CircuitState = CircuitState.CLOSED
    failure_count: int = 0
    last_failure_time: float = 0.0
    
    def call(self, func, *args, **kwargs):
        if self.state == CircuitState.OPEN:
            if time.monotonic() - self.last_failure_time > self.recovery_timeout:
                self.state = CircuitState.HALF_OPEN
            else:
                raise CircuitOpenError(f"Circuit is open")
        
        try:
            result = func(*args, **kwargs)
            self.on_success()
            return result
        except Exception as e:
            self.on_failure()
            raise
```

### 3.3 健康检查

```python
# src/harness/resilience/health_check.py

class HealthCheck:
    """定期健康检查"""
    
    checks: Dict[str, Callable] = {
        "llm_provider": self._check_llm,
        "database": self._check_db,
        "memory": self._check_memory,
    }
    
    async def run_checks(self) -> Dict[str, HealthStatus]:
        results = {}
        for name, check in self.checks.items():
            try:
                results[name] = await check()
            except Exception as e:
                results[name] = HealthStatus(
                    healthy=False,
                    error=str(e),
                    timestamp=time.time(),
                )
        return results
```

---

## 四、安全加固协议

### 4.1 敏感信息保护

```python
# src/harness/security/secrets.py

class SecureString:
    """安全字符串容器"""
    
    def __init__(self, value: str):
        self._encoded = value.encode('utf-8')
        # 可选：使用 keyring 存储
    
    def __str__(self) -> str:
        return "***REDACTED***"
    
    def __repr__(self) -> str:
        return "SecureString(***)"
    
    def reveal(self) -> str:
        """仅在需要时揭示"""
        return self._encoded.decode('utf-8')
    
    def __del__(self):
        # 清零内存
        if hasattr(self, '_encoded'):
            self._encoded = bytes(len(self._encoded))
```

### 4.2 输入验证

```python
# src/harness/security/validator.py

class InputValidator:
    """输入验证器"""
    
    @staticmethod
    def validate_url(url: str) -> str:
        """验证 URL 格式"""
        if not url:
            raise ValidationError("URL cannot be empty")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise ValidationError(f"Invalid URL scheme: {parsed.scheme}")
        return url
    
    @staticmethod
    def validate_json_schema(data: dict, schema: dict) -> bool:
        """验证 JSON Schema"""
        try:
            jsonschema.validate(data, schema)
            return True
        except jsonschema.ValidationError as e:
            raise ValidationError(f"Schema validation failed: {e}")
```

### 4.3 权限控制

```python
# src/harness/security/permissions.py

class PermissionLevel(Enum):
    AUTO = "auto"          # 自动执行
    NOTIFY = "notify"      # 执行并通知
    APPROVE = "approve"    # 需要批准

class PermissionGate:
    """权限门控"""
    
    def check(self, tool_name: str, context: Dict) -> PermissionLevel:
        """检查工具权限级别"""
        ...
    
    def require(self, required: PermissionLevel, actual: PermissionLevel):
        """验证权限是否满足"""
        order = [PermissionLevel.AUTO, PermissionLevel.NOTIFY, PermissionLevel.APPROVE]
        if order.index(actual) < order.index(required):
            raise PermissionDeniedError(
                f"Required {required.value}, got {actual.value}"
            )
```

---

## 五、专家学习模式协议

### 5.1 学习模式架构

```python
# src/expert/learning_mode.py

class ExpertLearningMode:
    """
    专家学习模式
    
    流程:
    1. 分析已完成项目的相关文件
    2. 提取实现步骤和模式
    3. 用原数据进行测试验证
    4. 固化为专家模式
    """
    
    def analyze_project(self, project_dir: str) -> ProjectAnalysis:
        """分析项目文件"""
        # 识别关键文件
        # 提取工作流
        # 识别数据模式
        ...
    
    def extract_patterns(self, analysis: ProjectAnalysis) -> List[Pattern]:
        """提取模式"""
        patterns = []
        for file in analysis.key_files:
            pattern = self.pattern_extractor.extract(file)
            patterns.append(pattern)
        return patterns
    
    def validate_with_original_data(
        self,
        patterns: List[Pattern],
        original_data: str,
    ) -> ValidationResult:
        """用原数据验证模式"""
        ...
    
    def solidify(
        self,
        patterns: List[Pattern],
        validation: ValidationResult,
        expert_name: str,
    ) -> ExpertMode:
        """固化为专家模式"""
        expert = ExpertMode(
            name=expert_name,
            patterns=patterns,
            created_at=datetime.now(),
            validation_score=validation.score,
        )
        self.knowledge_base.save(expert)
        return expert
```

### 5.2 应用模式架构

```python
# src/expert/application_mode.py

class ExpertApplicationMode:
    """
    专家应用模式
    
    流程:
    1. 加载已固化的专家模式
    2. 应用模式到新任务
    3. 监控执行质量
    4. 反馈优化
    """
    
    def load_expert(self, expert_name: str) -> ExpertMode:
        """加载专家模式"""
        return self.knowledge_base.load(expert_name)
    
    def apply(
        self,
        expert: ExpertMode,
        task: Task,
        context: Dict,
    ) -> ExecutionResult:
        """应用专家模式执行任务"""
        # 匹配模式
        # 执行工作流
        # 监控质量
        ...
    
    def feedback(
        self,
        result: ExecutionResult,
        user_feedback: Optional[str] = None,
    ) -> None:
        """反馈优化"""
        if result.quality_score < 0.7:
            # 触发学习模式优化
            self.learning_mode.optimize(expert, result)
```

---

## 六、日志规范协议

### 6.1 日志格式

```python
# src/utils/logging.py

LOG_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | "
    "{level: <8} | "
    "{name} | "
    "{function}:{line} | "
    "{message}"
)

# 敏感信息自动脱敏
SENSITIVE_PATTERNS = [
    r"api[_-]?key[=:]\s*\S+",
    r"token[=:]\s*\S+",
    r"secret[=:]\s*\S+",
    r"password[=:]\s*\S+",
]

def sanitize_log(message: str) -> str:
    """日志脱敏"""
    for pattern in SENSITIVE_PATTERNS:
        message = re.sub(pattern, "***REDACTED***", message, flags=re.IGNORECASE)
    return message
```

### 6.2 日志级别使用

| 级别 | 使用场景 |
|------|----------|
| DEBUG | 详细调试信息（开发环境） |
| INFO | 正常运行事件 |
| WARNING | 异常但可恢复的情况 |
| ERROR | 错误但不影响整体运行 |
| CRITICAL | 严重错误，需要立即处理 |

---

## 七、版本演进协议

### 7.1 版本号规则

```
MAJOR.MINOR.PATCH

MAJOR: 架构重大变更
MINOR: 新增功能，向后兼容
PATCH: Bug修复，向后兼容
```

### 7.2 变更日志

所有变更记录在 `CHANGELOG.md`，格式：

```markdown
## [版本号] - YYYY-MM-DD

### Added
- 新增功能

### Changed
- 变更内容

### Fixed
- 修复内容

### Security
- 安全相关变更
```

---

## 八、测试协议

### 8.1 测试覆盖率要求

| 模块 | 最低覆盖率 |
|------|------------|
| `harness/core` | 90% |
| `harness/security` | 95% |
| `harness/resilience` | 90% |
| `expert` | 80% |

### 8.2 测试类型

- **单元测试**: 每个函数/方法
- **集成测试**: 模块间交互
- **端到端测试**: 完整工作流
- **安全测试**: 渗透测试、注入测试

---

## 九、文档协议

### 9.1 文档结构

```
docs/
├── architecture/
│   ├── overview.md          # 架构概览
│   ├── harness.md           # Harness 设计
│   └── expert_mode.md       # 专家模式设计
│
├── protocols/
│   ├── security.md          # 安全协议
│   ├── resilience.md        # 鲁棒性协议
│   └── testing.md           # 测试协议
│
└── expert_patterns/
    ├── IEVBP.md             # IEVBP 专家模式
    └── ...                  # 其他专家模式
```

### 9.2 文档更新触发

- 架构变更 → 更新 `architecture/`
- 新增协议 → 更新 `protocols/`
- 新增专家模式 → 更新 `expert_patterns/`

---

**维护承诺**: 本协议由中枢调度与环境诊断专员维护，任何变更需经过评审并更新版本号。
