import type { AttachmentRead } from "./api";
import type { AgentMessageRead } from "./types";

// User uploaded a file but typed nothing -> fill in this default. The
// wording leans on the upsert_issue / upsert_solution write tools so
// interview transcripts land as Q&A in the issue/solution table.
//
// The "先调 query_graph" instruction is load-bearing: without it the
// agent extracts at the file's literal naming granularity instead of the
// scene's existing role-level granularity. Always read before write.
const DEFAULT_EXTRACTION_PROMPT =
  "请先调 get_graph_snapshot 或 query_graph 看本场景已有实体、关系、issue、solution 和分类颗粒度,然后按 **同等颗粒度** 抽取实体、关系、角色分组,以及访谈中涉及的问题与回复(以 issue+solution 形式落库),全部补充进当前场景。政策工具/机制/目录/清单/集采/支付标准等无能动性对象用 add_artifact(node_kind=\"instrument\"),平台/系统用 node_kind=\"platform\"。每个 issue 必须设置 attributes.policy_tools,并带 source_doc_ids 与 citations；每个 solution 必须用 add_solution 落库并带 source_doc_ids 与 citations。具体公司名(如礼来/辉瑞/恒瑞)应该归类到大颗粒度的角色类型(如\"大型跨国药企\"/\"国产创新药企业\"),公司名作为该实体的 aliases,不要为每家公司单独建实体——除非用户明确要求保留公司粒度。";

const RECOVERABLE_ASSISTANT_MARKER = "[可继续生成]";

export function composeTurnText(
  text: string,
  attachments: AttachmentRead[],
): string {
  const trimmed = text.trim();
  const body = trimmed || (attachments.length > 0 ? DEFAULT_EXTRACTION_PROMPT : "");
  if (attachments.length === 0) return body;
  const lines = attachments.map(
    (a) => `- ${a.filename} (id=${a.id}, ${formatBytes(a.size_bytes)})`,
  );
  return `${body}\n\n[已附加文件 (${attachments.length}):\n${lines.join("\n")}]`;
}

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function isRecoverableAssistantMessage(message: AgentMessageRead): boolean {
  if (message.role !== "assistant") return false;
  return message.content.some(
    (block) =>
      block.type === "text" &&
      typeof block.text === "string" &&
      block.text.includes(RECOVERABLE_ASSISTANT_MARKER),
  );
}

export function selectVisibleToolCalls<T>(
  toolCalls: ReadonlyArray<T>,
  max: number,
): { visible: T[]; hiddenCount: number } {
  if (toolCalls.length <= max) {
    return { visible: [...toolCalls], hiddenCount: 0 };
  }
  return {
    visible: toolCalls.slice(toolCalls.length - max),
    hiddenCount: toolCalls.length - max,
  };
}
