# Channel API Services

External channel tools require approval because they publish or escalate outside
the BOT100 workspace.

| Tool | Channel | Permission |
| --- | --- | --- |
| `broadcast_findings` | Telegram, Feishu, XHS where configured | `approve` |
| `circuit_breaker_escalate` | configured notifier channels | `approve` |

Do not use these tools for drafts. Prepare the message content first, then ask
for explicit approval before publishing.
