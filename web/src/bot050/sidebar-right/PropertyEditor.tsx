import { useEffect, useMemo, useState } from "react";
import { X } from "lucide-react";
import { useStore } from "zustand";
import { ACTOR_LABEL_CN, EDGE_LABEL_CN } from "../canvas/visuals";
import { SEVERITY_VISUAL, STATUS_LABEL, severityVisualFor } from "../canvas/issueVisuals";
import { CitationButton } from "../citations";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { IssueStatus, Severity } from "../store";
import { mergeIssueSolutions } from "./issueSolutions";

// Mirrors the backend `_ActorTypeLit` literal used by the agent tools.
// NodeKind refactor: `instrument` and `platform` are no longer offered as
// actor_type values — those nodes live on the kind axis (entity.node_kind)
// and carry actor_type='other' on the wire.
const ACTOR_TYPE_OPTIONS = [
  "government",
  "payer",
  "provider",
  "supplier",
  "patient",
  "intermediary",
  "association",
  "charity",
  "media",
  "other",
] as const;

const INTERACTION_TYPE_OPTIONS = [
  "money_flow",
  "information_flow",
  "service_flow",
  "policy_flow",
  "contractual",
  "other",
] as const;

const SEVERITY_OPTIONS: Severity[] = ["critical", "high", "medium", "low"];
const STATUS_OPTIONS: IssueStatus[] = ["open", "in_progress", "resolved"];

type InteractionType = (typeof INTERACTION_TYPE_OPTIONS)[number];

export function PropertyEditor() {
  const store = usePolicyGraphStore();
  const selection = useStore(store, (state) => state.selection);
  const entity = useStore(store, (state) =>
    selection.type === "entity" && selection.id ? state.entities.get(selection.id) : undefined,
  );
  const relation = useStore(store, (state) =>
    selection.type === "relation" && selection.id ? state.relations.get(selection.id) : undefined,
  );
  const group = useStore(store, (state) =>
    selection.type === "group" && selection.id ? state.groups.get(selection.id) : undefined,
  );
  const issue = useStore(store, (state) =>
    selection.type === "issue" && selection.id ? state.issues.get(selection.id) : undefined,
  );
  const draftSolutionById = useStore(store, (state) => state.draftSolutionById);
  const tombstonedSolutionIds = useStore(store, (state) => state.tombstonedSolutionIds);
  const replacedSolutionIds = useStore(store, (state) => state.replacedSolutionIds);
  const draftSolutionIds = useStore(store, (state) => state.draftSolutionIds);
  const allEntities = useStore(store, (state) => state.entities);
  const allRelations = useStore(store, (state) => state.relations);
  const documents = useStore(store, (state) => state.documents);
  const expandedParentIds = useStore(store, (state) => state.expandedParentIds);
  const selected = entity ?? relation ?? group ?? issue;

  const [label, setLabel] = useState("");
  const [description, setDescription] = useState("");
  const [direction, setDirection] = useState<"directed" | "undirected">("directed");
  const [actorType, setActorType] = useState<string>("other");
  const [interactionType, setInteractionType] = useState<InteractionType>("other");
  const [severity, setSeverity] = useState<Severity>("medium");
  const [issueStatus, setIssueStatus] = useState<IssueStatus>("open");
  const [resolutionNotes, setResolutionNotes] = useState("");
  const [anchorEntityToAdd, setAnchorEntityToAdd] = useState<string>("");
  const [anchorRelationToAdd, setAnchorRelationToAdd] = useState<string>("");

  useEffect(() => {
    let cancelled = false;
    queueMicrotask(() => {
      if (cancelled) return;
      if (!selected) {
        setLabel("");
        setDescription("");
        setDirection("directed");
        setActorType("other");
        setInteractionType("other");
        setSeverity("medium");
        setIssueStatus("open");
        setResolutionNotes("");
        return;
      }

      setLabel(selected.label);
      if (entity || relation) {
        setDescription((selected as typeof entity | typeof relation)?.description_short ?? "");
      } else if (group) {
        setDescription(group.description ?? "");
      } else if (issue) {
        setDescription(issue.description ?? "");
      }
      if (relation) {
        setDirection(relation.direction);
        setInteractionType(relation.interaction_type as InteractionType);
      }
      if (entity) {
        setActorType(entity.actor_type);
      }
      if (issue) {
        setSeverity(issue.severity);
        setIssueStatus(issue.status);
        setResolutionNotes(issue.resolution_notes ?? "");
      }
    });
    return () => {
      cancelled = true;
    };
  }, [entity, group, relation, issue, selected]);

  const availableEntitiesToAnchor = useMemo(() => {
    if (!issue) return [];
    const anchored = new Set(issue.anchored_entity_ids);
    return Array.from(allEntities.values()).filter((e) => !anchored.has(e.id));
  }, [issue, allEntities]);
  const availableRelationsToAnchor = useMemo(() => {
    if (!issue) return [];
    const anchored = new Set(issue.anchored_relation_ids);
    return Array.from(allRelations.values()).filter((r) => !anchored.has(r.id));
  }, [issue, allRelations]);

  // Slice K.3 — sub-entity nesting surface. For a parent: list children
  // with click-to-select + unlink controls. For a child: a "属于" hint
  // pointing back at the parent (computed via reverse-scan since the
  // backend only stores the forward parent→children pointer).
  const childEntities = useMemo(() => {
    if (!entity) return [] as { id: string; label: string }[];
    return (entity.sub_entity_ids ?? [])
      .map((cid) => allEntities.get(cid))
      .filter((e): e is NonNullable<typeof e> => Boolean(e))
      .map((e) => ({ id: e.id, label: e.label }));
  }, [entity, allEntities]);

  const parentOfSelected = useMemo(() => {
    if (!entity) return null;
    for (const candidate of allEntities.values()) {
      if (candidate.id === entity.id) continue;
      if (candidate.sub_entity_ids?.includes(entity.id)) {
        return candidate;
      }
    }
    return null;
  }, [entity, allEntities]);

  const mergedIssueSolutions = useMemo(() => {
    if (!issue) return [];
    return mergeIssueSolutions(issue, draftSolutionById, tombstonedSolutionIds, replacedSolutionIds);
  }, [issue, draftSolutionById, tombstonedSolutionIds, replacedSolutionIds]);

  if (!selection.type || !selection.id) {
    return <p className="text-xs opacity-50">No editable selection.</p>;
  }

  if (!selected) {
    return <p className="text-xs opacity-50">Selected item is no longer editable.</p>;
  }

  async function saveLabel() {
    if (!selection.id || !selection.type || label === selected?.label) return;
    if (selection.type === "entity") {
      await store.getState().updateEntity(selection.id, { label });
    } else if (selection.type === "relation") {
      await store.getState().updateRelation(selection.id, { label });
    } else if (selection.type === "group") {
      await store.getState().updateGroup(selection.id, { label });
    } else if (selection.type === "issue") {
      await store.getState().updateIssue(selection.id, { label });
    }
  }

  async function saveDescription() {
    if (!selection.id || !selection.type) return;
    if (selection.type === "entity") {
      await store.getState().updateEntity(selection.id, { description_short: description });
    } else if (selection.type === "relation") {
      await store.getState().updateRelation(selection.id, { description_short: description });
    } else if (selection.type === "group") {
      await store.getState().updateGroup(selection.id, { description });
    } else if (selection.type === "issue") {
      await store.getState().updateIssue(selection.id, { description });
    }
  }

  async function saveDirection() {
    if (selection.type !== "relation" || !selection.id) return;
    await store.getState().updateRelation(selection.id, { direction });
  }

  async function saveActorType() {
    if (selection.type !== "entity" || !selection.id || actorType === entity?.actor_type) return;
    await store.getState().updateEntity(selection.id, { actor_type: actorType });
  }

  async function saveInteractionType() {
    if (
      selection.type !== "relation" ||
      !selection.id ||
      interactionType === relation?.interaction_type
    )
      return;
    await store.getState().updateRelation(selection.id, { interaction_type: interactionType });
  }

  async function saveSeverity(next: Severity) {
    if (selection.type !== "issue" || !selection.id) return;
    setSeverity(next);
    await store.getState().updateIssue(selection.id, { severity: next });
  }

  async function saveStatus(next: IssueStatus) {
    if (selection.type !== "issue" || !selection.id) return;
    setIssueStatus(next);
    await store.getState().updateIssue(selection.id, { status: next });
  }

  async function saveResolutionNotes() {
    if (selection.type !== "issue" || !selection.id) return;
    if (resolutionNotes === (issue?.resolution_notes ?? "")) return;
    await store.getState().updateIssue(selection.id, { resolution_notes: resolutionNotes });
  }

  async function addEntityAnchor() {
    if (!issue || !anchorEntityToAdd) return;
    const next = [...issue.anchored_entity_ids, anchorEntityToAdd];
    setAnchorEntityToAdd("");
    await store.getState().updateIssue(issue.id, { anchored_entity_ids: next });
  }

  async function removeEntityAnchor(entityId: string) {
    if (!issue) return;
    const next = issue.anchored_entity_ids.filter((id) => id !== entityId);
    await store.getState().updateIssue(issue.id, { anchored_entity_ids: next });
  }

  async function addRelationAnchor() {
    if (!issue || !anchorRelationToAdd) return;
    const next = [...issue.anchored_relation_ids, anchorRelationToAdd];
    setAnchorRelationToAdd("");
    await store.getState().updateIssue(issue.id, { anchored_relation_ids: next });
  }

  async function removeRelationAnchor(relationId: string) {
    if (!issue) return;
    const next = issue.anchored_relation_ids.filter((id) => id !== relationId);
    await store.getState().updateIssue(issue.id, { anchored_relation_ids: next });
  }

  // Cite-2: surface source-anchored citations on the row that's being
  // edited. Only entities/relations/issues carry them today; groups
  // don't (no agent path attaches citations to a group).
  const citationCarrier = entity ?? relation ?? issue;
  const citations = citationCarrier?.citations ?? [];

  const isExpanded = entity ? expandedParentIds.has(entity.id) : false;

  async function unlinkChild(childId: string) {
    if (!entity) return;
    const next = (entity.sub_entity_ids ?? []).filter((id) => id !== childId);
    await store.getState().updateEntity(entity.id, { sub_entity_ids: next });
  }

  return (
    <div className="flex flex-col gap-3 text-sm">
      {citations.length > 0 ? (
        <div className="flex items-center justify-between rounded-md border border-sky-100 bg-sky-50/60 px-2 py-1 dark:border-sky-900 dark:bg-sky-950/30">
          <span className="text-xs font-medium text-sky-800 dark:text-sky-300">
            原文引用
          </span>
          <CitationButton
            citations={citations}
            ariaLabelPrefix={citationCarrier?.label ?? ""}
          />
        </div>
      ) : null}
      <label className="flex flex-col gap-1">
        <span className="text-xs font-medium opacity-70">Label</span>
        <input
          className="rounded-md border border-black/10 bg-white px-2 py-1 dark:border-white/10 dark:bg-black/20"
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          onBlur={() => {
            void saveLabel();
          }}
        />
      </label>
      <label className="flex flex-col gap-1">
        <span className="text-xs font-medium opacity-70">Description</span>
        <textarea
          className="min-h-16 rounded-md border border-black/10 bg-white px-2 py-1 dark:border-white/10 dark:bg-black/20"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          onBlur={() => {
            void saveDescription();
          }}
        />
      </label>
      {entity && parentOfSelected ? (
        <div className="rounded-md border border-amber-100 bg-amber-50/60 px-2 py-1 text-xs dark:border-amber-900 dark:bg-amber-950/30">
          <span className="opacity-70">属于父实体：</span>
          <button
            type="button"
            className="ml-1 font-medium text-amber-800 underline-offset-2 hover:underline dark:text-amber-200"
            onClick={() => {
              store.getState().setSelection({ type: "entity", id: parentOfSelected.id });
            }}
          >
            {parentOfSelected.label}
          </button>
        </div>
      ) : null}
      {entity && childEntities.length > 0 ? (
        <div className="flex flex-col gap-1">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium opacity-70">
              子实体 ({childEntities.length})
            </span>
            <button
              type="button"
              className="rounded px-1.5 py-0.5 text-[11px] text-sky-700 hover:bg-sky-50 dark:text-sky-300 dark:hover:bg-sky-950/40"
              onClick={() => {
                store.getState().toggleParentExpanded(entity.id);
              }}
            >
              {isExpanded ? "在画布上折叠" : "在画布上展开"}
            </button>
          </div>
          <div className="flex flex-wrap gap-1">
            {childEntities.map((child) => (
              <span
                key={child.id}
                className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs dark:bg-slate-800"
              >
                <button
                  type="button"
                  aria-label={`选择 ${child.label}`}
                  className="hover:underline"
                  onClick={() => {
                    store.getState().setSelection({ type: "entity", id: child.id });
                  }}
                >
                  {child.label}
                </button>
                <button
                  type="button"
                  aria-label={`解除关联 ${child.label}`}
                  title="解除子实体关联（不会删除子实体本身）"
                  className="text-slate-400 hover:text-red-600"
                  onClick={() => {
                    void unlinkChild(child.id);
                  }}
                >
                  <X className="h-3 w-3" aria-hidden />
                </button>
              </span>
            ))}
          </div>
          <p className="text-[11px] text-slate-400">
            折叠时：子实体的关系会继承显示在「{entity.label}」上；展开时：子实体作为独立节点出现，并用虚线连接到父节点。
          </p>
        </div>
      ) : null}
      {entity ? (
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium opacity-70">Node kind</span>
          <span className="rounded-md border border-black/10 bg-slate-100 px-2 py-1 text-xs dark:border-white/10 dark:bg-slate-800">
            {entity.node_kind === "instrument"
              ? "政策工具 (instrument)"
              : entity.node_kind === "platform"
              ? "数字平台 (platform)"
              : "主体 (actor)"}
          </span>
          <span className="text-[11px] text-slate-400">
            节点轴在创建时确定，不能在此修改。要重新分类，请删除并通过 upsert_entity / upsert_artifact 重建。
          </span>
        </div>
      ) : null}
      {entity && (entity.node_kind ?? "actor") === "actor" ? (
        <label className="flex flex-col gap-1">
          <span className="text-xs font-medium opacity-70">Actor type</span>
          <select
            className="rounded-md border border-black/10 bg-white px-2 py-1 dark:border-white/10 dark:bg-black/20"
            value={actorType}
            onChange={(event) => setActorType(event.target.value)}
            onBlur={() => {
              void saveActorType();
            }}
          >
            {ACTOR_TYPE_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {ACTOR_LABEL_CN[opt] ?? opt} ({opt})
              </option>
            ))}
          </select>
        </label>
      ) : null}
      {entity && (entity.node_kind ?? "actor") === "actor" ? (
        <SecondaryActorTypesEditor entity={entity} />
      ) : null}
      {relation ? (
        <>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-medium opacity-70">Interaction type</span>
            <select
              className="rounded-md border border-black/10 bg-white px-2 py-1 dark:border-white/10 dark:bg-black/20"
              value={interactionType}
              onChange={(event) => setInteractionType(event.target.value as InteractionType)}
              onBlur={() => {
                void saveInteractionType();
              }}
            >
              {INTERACTION_TYPE_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {EDGE_LABEL_CN[opt] ?? opt} ({opt})
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-medium opacity-70">Direction</span>
            <select
              className="rounded-md border border-black/10 bg-white px-2 py-1 dark:border-white/10 dark:bg-black/20"
              value={direction}
              onChange={(event) => setDirection(event.target.value as "directed" | "undirected")}
              onBlur={() => {
                void saveDirection();
              }}
            >
              <option value="directed">directed</option>
              <option value="undirected">undirected</option>
            </select>
          </label>
        </>
      ) : null}
      {issue ? (
        <>
          <div className="flex gap-2">
            <label className="flex flex-1 flex-col gap-1">
              <span className="text-xs font-medium opacity-70">紧急度</span>
              <select
                className="rounded-md border border-black/10 bg-white px-2 py-1 dark:border-white/10 dark:bg-black/20"
                value={severity}
                onChange={(event) => {
                  void saveSeverity(event.target.value as Severity);
                }}
                style={{
                  borderLeftColor: severityVisualFor(severity).color,
                  borderLeftWidth: 4,
                }}
              >
                {SEVERITY_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {SEVERITY_VISUAL[opt].label} ({opt})
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-1 flex-col gap-1">
              <span className="text-xs font-medium opacity-70">状态</span>
              <select
                className="rounded-md border border-black/10 bg-white px-2 py-1 dark:border-white/10 dark:bg-black/20"
                value={issueStatus}
                onChange={(event) => {
                  void saveStatus(event.target.value as IssueStatus);
                }}
              >
                {STATUS_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {STATUS_LABEL[opt]}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs font-medium opacity-70">解决思路</span>
            {mergedIssueSolutions.length > 0 ? (
              <ul className="mb-1 flex max-h-40 flex-col gap-1.5 overflow-y-auto rounded-md border border-emerald-100 bg-emerald-50/40 p-2 dark:border-emerald-900/50 dark:bg-emerald-950/20">
                {mergedIssueSolutions.map((sol) => {
                  const solCites = sol.citations ?? [];
                  return (
                    <li key={sol.id} className="text-xs">
                      <div className="flex flex-wrap items-baseline justify-between gap-1">
                        <span className="font-semibold text-emerald-900 dark:text-emerald-100">
                          {sol.label}
                        </span>
                        <span className="flex shrink-0 flex-wrap items-center gap-1">
                          {draftSolutionIds.has(sol.id) ? (
                            <span className="rounded bg-amber-200 px-1 py-0.5 text-[9px] font-medium text-amber-950 dark:bg-amber-900/60 dark:text-amber-100">
                              未提交
                            </span>
                          ) : null}
                          <span className="text-[10px] uppercase opacity-60">
                            {sol.status ?? "proposed"}
                          </span>
                        </span>
                      </div>
                      {sol.description ? (
                        <p className="mt-0.5 whitespace-pre-wrap text-slate-700 dark:text-slate-200">
                          {sol.description}
                        </p>
                      ) : null}
                      {solCites.length > 0 ? (
                        <div className="mt-1 flex justify-end">
                          <CitationButton
                            citations={solCites}
                            ariaLabelPrefix={`方案 ${sol.label}`}
                          />
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            ) : null}
            {mergedIssueSolutions.length > 0 ? (
              <span className="text-[10px] opacity-50">
                以下为 resolution_notes 文字备注（可与上方抽取方案并存）
              </span>
            ) : null}
            <textarea
              className="min-h-16 rounded-md border border-black/10 bg-white px-2 py-1 dark:border-white/10 dark:bg-black/20"
              placeholder="如：分步推广、部门职责文件化、财政补助..."
              value={resolutionNotes}
              onChange={(event) => setResolutionNotes(event.target.value)}
              onBlur={() => {
                void saveResolutionNotes();
              }}
            />
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs font-medium opacity-70">
              锚定实体 ({issue.anchored_entity_ids.length})
            </span>
            <div className="flex flex-wrap gap-1">
              {issue.anchored_entity_ids.map((eid) => {
                const ent = allEntities.get(eid);
                return (
                  <span
                    key={eid}
                    className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs dark:bg-slate-800"
                  >
                    {ent?.label ?? eid.slice(0, 8)}
                    <button
                      type="button"
                      aria-label={`移除锚定 ${ent?.label ?? eid}`}
                      className="text-slate-400 hover:text-red-600"
                      onClick={() => {
                        void removeEntityAnchor(eid);
                      }}
                    >
                      <X className="h-3 w-3" aria-hidden />
                    </button>
                  </span>
                );
              })}
            </div>
            {availableEntitiesToAnchor.length > 0 ? (
              <div className="flex gap-1">
                <select
                  className="flex-1 rounded-md border border-black/10 bg-white px-2 py-1 text-xs dark:border-white/10 dark:bg-black/20"
                  value={anchorEntityToAdd}
                  onChange={(event) => setAnchorEntityToAdd(event.target.value)}
                >
                  <option value="">+ 添加锚定实体...</option>
                  {availableEntitiesToAnchor.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.label}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="rounded-md bg-sky-600 px-2 py-1 text-xs text-white disabled:opacity-40"
                  disabled={!anchorEntityToAdd}
                  onClick={() => {
                    void addEntityAnchor();
                  }}
                >
                  添加
                </button>
              </div>
            ) : null}
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs font-medium opacity-70">
              锚定关系 ({issue.anchored_relation_ids.length})
            </span>
            <div className="flex flex-wrap gap-1">
              {issue.anchored_relation_ids.map((rid) => {
                const rel = allRelations.get(rid);
                return (
                  <span
                    key={rid}
                    className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs dark:bg-slate-800"
                  >
                    {rel?.label ?? rid.slice(0, 8)}
                    <button
                      type="button"
                      aria-label={`移除锚定 ${rel?.label ?? rid}`}
                      className="text-slate-400 hover:text-red-600"
                      onClick={() => {
                        void removeRelationAnchor(rid);
                      }}
                    >
                      <X className="h-3 w-3" aria-hidden />
                    </button>
                  </span>
                );
              })}
            </div>
            {availableRelationsToAnchor.length > 0 ? (
              <div className="flex gap-1">
                <select
                  className="flex-1 rounded-md border border-black/10 bg-white px-2 py-1 text-xs dark:border-white/10 dark:bg-black/20"
                  value={anchorRelationToAdd}
                  onChange={(event) => setAnchorRelationToAdd(event.target.value)}
                >
                  <option value="">+ 添加锚定关系...</option>
                  {availableRelationsToAnchor.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.label}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="rounded-md bg-sky-600 px-2 py-1 text-xs text-white disabled:opacity-40"
                  disabled={!anchorRelationToAdd}
                  onClick={() => {
                    void addRelationAnchor();
                  }}
                >
                  添加
                </button>
              </div>
            ) : null}
          </div>
          {issue.source_doc_ids.length > 0 ? (
            <div className="flex flex-col gap-0.5 text-[11px]">
              <span className="opacity-60">源文档：</span>
              <ul className="flex flex-col gap-0.5">
                {issue.source_doc_ids.map((docId) => {
                  const doc = documents.find((d) => d.id === docId);
                  return (
                    <li
                      key={docId}
                      className="truncate rounded bg-slate-100 px-1.5 py-0.5 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
                      title={doc?.filename ?? docId}
                    >
                      {doc?.filename ?? `文档 ${docId.slice(0, 8)}...`}
                    </li>
                  );
                })}
              </ul>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

// Slice N.3 — chip-toggle multi-select for supplemental actor kinds.
// Click a chip to add/remove. Cannot toggle the primary actor_type — it
// stays in the row above. Saves on every toggle (no commit button — the
// list is short and the optimistic store update is instant).
function SecondaryActorTypesEditor({
  entity,
}: {
  entity: { id: string; actor_type: string; secondary_actor_types?: string[] };
}) {
  const store = usePolicyGraphStore();
  const current = entity.secondary_actor_types ?? [];
  const options = ACTOR_TYPE_OPTIONS.filter((opt) => opt !== entity.actor_type);

  async function toggle(opt: string) {
    const next = current.includes(opt)
      ? current.filter((t) => t !== opt)
      : [...current, opt];
    await store
      .getState()
      .updateEntity(entity.id, { secondary_actor_types: next });
  }

  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs font-medium opacity-70">
        Secondary actor types
        <span className="ml-1 font-normal opacity-60">
          (副属性 · e.g. 患者组织 = association + patient)
        </span>
      </span>
      <div className="flex flex-wrap gap-1">
        {options.map((opt) => {
          const active = current.includes(opt);
          return (
            <button
              key={opt}
              type="button"
              onClick={() => void toggle(opt)}
              aria-pressed={active}
              title={active ? `移除副属性 ${opt}` : `加上副属性 ${opt}`}
              className={[
                "rounded-full border px-2 py-0.5 text-[11px] transition",
                active
                  ? "border-violet-500 bg-violet-500 text-white"
                  : "border-slate-300 bg-white text-slate-600 hover:border-violet-400 hover:bg-violet-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-violet-950/40",
              ].join(" ")}
            >
              {ACTOR_LABEL_CN[opt] ?? opt}
            </button>
          );
        })}
      </div>
      {current.length > 0 ? (
        <p className="text-[10px] opacity-60">
          画布上会以「+{current.map((c) => ACTOR_LABEL_CN[c] ?? c).join("/+ ")}」徽章显示。
        </p>
      ) : null}
    </div>
  );
}
