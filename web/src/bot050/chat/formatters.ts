import type { AgentCommitResponse } from "./types";

export function formatCodexPhase(phase: string, progress: number): string {
  const labels: Record<string, string> = {
    checking_codex_login: "检查 Codex 登录",
    preparing_codex: "准备 Codex 抽取",
    preparing_context: "准备附件上下文",
    extracting_nodes: "Codex 抽取节点",
    extracting_relations: "Codex 抽取关系",
    extracting_issues: "Codex 抽取问题",
    extracting_solutions: "Codex 抽取方案",
    running_codex: "运行本机 Codex",
    validating_output: "校验 Codex 输出",
    replaying_drafts: "写入图谱草稿",
  };
  // ChatPanel injects `<base>_failed` synthetic phases when a stage hits
  // a soft-fail boundary so the user sees which stage was skipped.
  if (phase.endsWith("_failed")) {
    const base = phase.slice(0, -"_failed".length);
    return `${labels[base] ?? base} 失败（已跳过）`;
  }
  return `${labels[phase] ?? phase} ${progress}%`;
}

export function formatAgentChangeSummary(summary: AgentCommitResponse): string {
  type CommitTableKey = "entities" | "relations" | "groups" | "issues" | "solutions";
  const rows: Array<[CommitTableKey, string]> = [
    ["entities", "实体"],
    ["relations", "关系"],
    ["groups", "分组"],
    ["issues", "问题"],
    ["solutions", "方案"],
  ];
  const parts = rows
    .map(([key, label]) => {
      const value = summary[key];
      const count = value.added + value.replaced + value.deleted;
      return count > 0 ? `${label} ${count}` : null;
    })
    .filter((part): part is string => Boolean(part));
  return parts.length > 0
    ? `${summary.total} 项变更（${parts.join("、")}）`
    : `${summary.total} 项变更`;
}
