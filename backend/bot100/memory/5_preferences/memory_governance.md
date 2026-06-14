# Memory Governance

BOT100 memory is for reusable operating knowledge, not transient chat state.

## 何时读

- 用户询问历史决策、之前的研究结论、旧项目状态、工具边界或偏好。
- 当前任务涉及 BOT100/BOT050/BOT003 既有能力，先读 `memory/INDEX.md`
  和相关子索引。

## 何时写

- 用户明确要求“记住”。
- 发现可复用的工具调用规则、失败模式、修复方式或长期偏好。
- 维护任务完成后，需要沉淀新的稳定操作协议。

## 不写

- 一次性中间状态。
- 可以从当前 git diff 或测试输出直接恢复的信息。
- 未验证的猜测。
- 密钥、token、cookie、私有凭据或完整敏感配置。

## 写入位置

- 错误复盘：`memory/learnings/ERRORS.md`
- 稳定经验：`memory/learnings/LEARNINGS.md`
- 高频偏好：`memory/5_preferences/self_improving.md`
- 工具治理：`memory/3_methods_tools/tool_hierarchy.md`
