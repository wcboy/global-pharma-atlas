import { AlertTriangle, Database, RefreshCw, Search } from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { useStore } from "zustand";
import type { EvidenceFactRead } from "../api";
import { CitationButton } from "../citations";
import { useApiClient } from "../context/apiContextValue";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { Entity, Issue, Relation } from "../store";
import {
  buildSolutionLabelMap,
  confidenceLabel,
  factTypeLabel,
  filterEvidenceFacts,
  materialTypeLabel,
  needsMetricNormalization,
  summarizeEvidenceFacts,
  topEntries,
} from "./evidenceFactsModel";

const TYPE_FILTERS = [
  "all",
  "mechanism_evidence",
  "metric_observation",
  "case_example",
  "source_note",
] as const;

const INITIAL_VISIBLE_COUNT = 80;

type LinkKind = "entity" | "relation" | "issue";

interface LinkChip {
  kind: LinkKind;
  id: string;
  label: string;
}

export function EvidenceFactsPanel() {
  const api = useApiClient();
  const store = usePolicyGraphStore();
  const activeSceneId = useStore(store, (state) => state.activeSceneId);
  const selection = useStore(store, (state) => state.selection);
  const entities = useStore(store, (state) => state.entities);
  const relations = useStore(store, (state) => state.relations);
  const issues = useStore(store, (state) => state.issues);

  const [factsState, setFactsState] = useState<{
    sceneId: string | null;
    items: EvidenceFactRead[];
    error: string | null;
  }>({ sceneId: null, items: [], error: null });
  const [reloadTick, setReloadTick] = useState(0);
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query);
  const [factType, setFactType] = useState("all");
  const [materialType, setMaterialType] = useState("all");
  const [reviewOnly, setReviewOnly] = useState(false);
  const [selectedOnly, setSelectedOnly] = useState(false);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    if (!activeSceneId) {
      return;
    }

    let cancelled = false;

    api
      .listEvidenceFacts({ sceneId: activeSceneId })
      .then((response) => {
        if (cancelled) return;
        setFactsState({ sceneId: activeSceneId, items: response.items, error: null });
        setShowAll(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setFactsState({
          sceneId: activeSceneId,
          items: [],
          error: err instanceof Error ? err.message : "facts 加载失败",
        });
      });

    return () => {
      cancelled = true;
    };
  }, [api, activeSceneId, reloadTick]);

  const facts = useMemo(
    () => (activeSceneId && factsState.sceneId === activeSceneId ? factsState.items : []),
    [activeSceneId, factsState],
  );
  const error = activeSceneId && factsState.sceneId === activeSceneId ? factsState.error : null;
  const loading = Boolean(activeSceneId && factsState.sceneId !== activeSceneId);

  const solutionLabels = useMemo(() => buildSolutionLabelMap(issues.values()), [issues]);

  const materialOptions = useMemo(() => {
    const values = new Set<string>();
    for (const fact of facts) values.add(fact.material_type || "unknown");
    return [...values].sort((a, b) => materialTypeLabel(a).localeCompare(materialTypeLabel(b)));
  }, [facts]);

  const summary = useMemo(() => summarizeEvidenceFacts(facts), [facts]);
  const filters = useMemo(
    () => ({
      query: deferredQuery,
      factType,
      materialType,
      reviewOnly,
      selectedOnly,
      selection,
    }),
    [deferredQuery, factType, materialType, reviewOnly, selectedOnly, selection],
  );
  const filteredFacts = useMemo(() => filterEvidenceFacts(facts, filters), [facts, filters]);
  const visibleFacts = showAll ? filteredFacts : filteredFacts.slice(0, INITIAL_VISIBLE_COUNT);

  if (!activeSceneId) {
    return <p className="text-xs leading-relaxed opacity-55">先选择一个 scene，再查看该 scene 的证据事实层。</p>;
  }

  return (
    <div className="space-y-3 text-xs">
      <div className="grid grid-cols-2 gap-2">
        <SummaryTile label="facts" value={summary.total} tone="slate" />
        <SummaryTile label="当前筛选" value={filteredFacts.length} tone="sky" />
        <SummaryTile label="指标待规范化" value={summary.metricReviewCount} tone="amber" />
        <SummaryTile label="原文引用" value={summary.citationCount} tone="emerald" />
      </div>

      <Distribution summary={summary} />

      <div className="space-y-2 rounded-md border border-black/10 bg-white/70 p-2 dark:border-white/10 dark:bg-zinc-900/60">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 opacity-45" />
          <input
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setShowAll(false);
            }}
            placeholder="搜索参保率、赔付率、专班机制..."
            className="w-full rounded-md border border-black/10 bg-white py-1.5 pl-7 pr-2 text-xs outline-none focus:border-sky-400 dark:border-white/10 dark:bg-zinc-950"
          />
        </div>

        <div className="flex flex-wrap gap-1">
          {TYPE_FILTERS.map((type) => (
            <button
              key={type}
              type="button"
              onClick={() => {
                setFactType(type);
                setShowAll(false);
              }}
              className={`rounded-md border px-2 py-1 text-[11px] transition ${
                factType === type
                  ? "border-sky-500 bg-sky-50 text-sky-800 dark:border-sky-400 dark:bg-sky-950 dark:text-sky-200"
                  : "border-black/10 bg-white text-zinc-600 hover:bg-zinc-100 dark:border-white/10 dark:bg-zinc-950 dark:text-zinc-300 dark:hover:bg-zinc-900"
              }`}
            >
              {type === "all" ? "全部" : factTypeLabel(type)}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-2">
          <select
            value={materialType}
            onChange={(event) => {
              setMaterialType(event.target.value);
              setShowAll(false);
            }}
            className="rounded-md border border-black/10 bg-white px-2 py-1.5 text-xs outline-none dark:border-white/10 dark:bg-zinc-950"
            aria-label="按材料来源筛选事实"
          >
            <option value="all">全部来源</option>
            {materialOptions.map((material) => (
              <option key={material} value={material}>
                {materialTypeLabel(material)}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-2 rounded-md border border-black/10 bg-white px-2 py-1.5 dark:border-white/10 dark:bg-zinc-950">
            <input
              type="checkbox"
              checked={reviewOnly}
              onChange={(event) => {
                setReviewOnly(event.target.checked);
                setShowAll(false);
              }}
            />
            <span>只看待规范化指标</span>
          </label>
          <label className="flex items-center gap-2 rounded-md border border-black/10 bg-white px-2 py-1.5 dark:border-white/10 dark:bg-zinc-950">
            <input
              type="checkbox"
              checked={selectedOnly}
              onChange={(event) => {
                setSelectedOnly(event.target.checked);
                setShowAll(false);
              }}
              disabled={!selection.type || selection.type === "group"}
            />
            <span>只看当前选中对象相关 facts</span>
          </label>
        </div>
      </div>

      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] opacity-60">
          {loading ? "加载中..." : `显示 ${visibleFacts.length}/${filteredFacts.length}`}
        </span>
        <button
          type="button"
          onClick={() => {
            setFactsState({ sceneId: null, items: [], error: null });
            setReloadTick((tick) => tick + 1);
          }}
          className="inline-flex items-center gap-1 rounded-md border border-black/10 bg-white px-2 py-1 text-[11px] hover:bg-zinc-100 dark:border-white/10 dark:bg-zinc-950 dark:hover:bg-zinc-900"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} aria-hidden />
          刷新
        </button>
      </div>

      {error ? (
        <div className="rounded-md border border-red-200 bg-red-50 p-2 text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200">
          {error}
        </div>
      ) : null}

      {!loading && filteredFacts.length === 0 ? (
        <div className="rounded-md border border-dashed border-black/15 p-3 text-center text-xs opacity-55 dark:border-white/15">
          没有匹配当前条件的 facts。
        </div>
      ) : null}

      <ul className="space-y-2">
        {visibleFacts.map((fact) => (
          <FactCard
            key={fact.id}
            fact={fact}
            entities={entities}
            relations={relations}
            issues={issues}
            solutionLabels={solutionLabels}
            onSelectLink={(kind, id) => {
              store.getState().setSelection({ type: kind, id });
              if (kind === "issue") store.getState().setPreviewIssueId(id);
            }}
          />
        ))}
      </ul>

      {!showAll && filteredFacts.length > INITIAL_VISIBLE_COUNT ? (
        <button
          type="button"
          onClick={() => setShowAll(true)}
          className="w-full rounded-md border border-black/10 bg-white px-2 py-2 text-xs font-medium hover:bg-zinc-100 dark:border-white/10 dark:bg-zinc-950 dark:hover:bg-zinc-900"
        >
          展开全部 {filteredFacts.length} 条
        </button>
      ) : null}
    </div>
  );
}

function SummaryTile({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone: "slate" | "sky" | "amber" | "emerald";
}) {
  const color =
    tone === "sky"
      ? "border-sky-200 bg-sky-50 text-sky-900 dark:border-sky-900/60 dark:bg-sky-950/40 dark:text-sky-100"
      : tone === "amber"
        ? "border-amber-200 bg-amber-50 text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-100"
        : tone === "emerald"
          ? "border-emerald-200 bg-emerald-50 text-emerald-950 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-100"
          : "border-zinc-200 bg-white text-zinc-900 dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-100";
  return (
    <div className={`rounded-md border p-2 ${color}`}>
      <div className="text-[10px] uppercase opacity-60">{label}</div>
      <div className="mt-0.5 text-lg font-semibold tabular-nums">{value}</div>
    </div>
  );
}

function Distribution({ summary }: { summary: ReturnType<typeof summarizeEvidenceFacts> }) {
  const typeRows = topEntries(summary.byType, 4);
  const materialRows = topEntries(summary.byMaterial, 5);
  const maxMaterial = Math.max(1, ...materialRows.map(([, count]) => count));

  return (
    <div className="rounded-md border border-black/10 bg-white/70 p-2 dark:border-white/10 dark:bg-zinc-900/60">
      <div className="mb-2 flex items-center gap-1.5 font-semibold">
        <Database className="h-3.5 w-3.5" aria-hidden />
        facts 覆盖
      </div>
      <div className="mb-2 grid grid-cols-2 gap-1">
        {typeRows.map(([type, count]) => (
          <div key={type} className="rounded border border-black/5 bg-zinc-50 px-2 py-1 dark:border-white/10 dark:bg-zinc-950">
            <div className="truncate text-[10px] opacity-60">{factTypeLabel(type)}</div>
            <div className="font-semibold tabular-nums">{count}</div>
          </div>
        ))}
      </div>
      <div className="space-y-1.5">
        {materialRows.map(([material, count]) => (
          <div key={material} className="grid grid-cols-[3.5rem_1fr_2.5rem] items-center gap-2">
            <span className="truncate opacity-65">{materialTypeLabel(material)}</span>
            <span className="h-2 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
              <span
                className="block h-full rounded-full bg-emerald-500"
                style={{ width: `${Math.max(4, Math.round((count / maxMaterial) * 100))}%` }}
              />
            </span>
            <span className="text-right tabular-nums opacity-70">{count}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function FactCard({
  fact,
  entities,
  relations,
  issues,
  solutionLabels,
  onSelectLink,
}: {
  fact: EvidenceFactRead;
  entities: Map<string, Entity>;
  relations: Map<string, Relation>;
  issues: Map<string, Issue>;
  solutionLabels: Map<string, string>;
  onSelectLink: (kind: LinkKind, id: string) => void;
}) {
  const links = linkedChips(fact, entities, relations, issues);
  const solutionLinks = fact.linked_solution_ids.map((id) => ({
    id,
    label: solutionLabels.get(id) ?? shortId(id),
  }));
  const review = needsMetricNormalization(fact);

  return (
    <li className="rounded-md border border-black/10 bg-white p-2.5 shadow-sm dark:border-white/10 dark:bg-zinc-950">
      <div className="mb-1 flex flex-wrap items-center gap-1">
        <Badge>{factTypeLabel(fact.fact_type)}</Badge>
        <Badge tone="material">{materialTypeLabel(fact.material_type)}</Badge>
        <Badge tone="confidence">{confidenceLabel(fact.confidence)}</Badge>
        {review ? (
          <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-900 dark:bg-amber-900/50 dark:text-amber-100">
            <AlertTriangle className="h-3 w-3" aria-hidden />
            待规范化
          </span>
        ) : null}
      </div>

      <div className="font-semibold leading-snug text-zinc-950 dark:text-zinc-50">
        {fact.subject_label}
        {fact.predicate ? <span className="font-normal opacity-65"> · {fact.predicate}</span> : null}
      </div>
      <p className="mt-1 whitespace-pre-wrap leading-relaxed text-zinc-700 dark:text-zinc-200">
        {fact.object_text}
      </p>

      {fact.value_text || fact.time_period || fact.geography ? (
        <div className="mt-2 flex flex-wrap gap-1 text-[10px] text-zinc-600 dark:text-zinc-300">
          {fact.value_text ? <MetaChip label="值" value={fact.value_text} /> : null}
          {fact.time_period ? <MetaChip label="时间" value={fact.time_period} /> : null}
          {fact.geography ? <MetaChip label="地区" value={fact.geography} /> : null}
        </div>
      ) : null}

      {links.length > 0 || solutionLinks.length > 0 ? (
        <div className="mt-2 border-t border-black/5 pt-2 dark:border-white/10">
          <div className="mb-1 text-[10px] font-semibold uppercase opacity-45">关联对象</div>
          <div className="flex flex-wrap gap-1">
            {links.map((link) => (
              <button
                key={`${link.kind}:${link.id}`}
                type="button"
                onClick={() => onSelectLink(link.kind, link.id)}
                className="rounded-md border border-sky-200 bg-sky-50 px-1.5 py-0.5 text-[10px] text-sky-800 hover:bg-sky-100 dark:border-sky-800 dark:bg-sky-950/50 dark:text-sky-200"
              >
                {linkKindLabel(link.kind)} · {link.label}
              </button>
            ))}
            {solutionLinks.map((solution) => (
              <span
                key={solution.id}
                className="rounded-md border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-[10px] text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-200"
              >
                方案 · {solution.label}
              </span>
            ))}
          </div>
        </div>
      ) : null}

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 flex-1 truncate text-[10px] opacity-55" title={fact.source_refs.join(" / ")}>
          {fact.source_refs.length > 0 ? fact.source_refs.join(" / ") : fact.id}
        </div>
        <CitationButton citations={fact.citations} ariaLabelPrefix={`事实 ${fact.subject_label}`} />
      </div>
    </li>
  );
}

function Badge({ children, tone = "type" }: { children: string; tone?: "type" | "material" | "confidence" }) {
  const cls =
    tone === "material"
      ? "border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200"
      : tone === "confidence"
        ? "border-violet-200 bg-violet-50 text-violet-900 dark:border-violet-800 dark:bg-violet-950/40 dark:text-violet-200"
        : "border-zinc-200 bg-zinc-50 text-zinc-700 dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-200";
  return <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${cls}`}>{children}</span>;
}

function MetaChip({ label, value }: { label: string; value: string }) {
  return (
    <span className="rounded bg-zinc-100 px-1.5 py-0.5 dark:bg-zinc-900">
      <span className="opacity-55">{label}: </span>
      <span className="font-medium">{value}</span>
    </span>
  );
}

function linkedChips(
  fact: EvidenceFactRead,
  entities: Map<string, Entity>,
  relations: Map<string, Relation>,
  issues: Map<string, Issue>,
): LinkChip[] {
  return [
    ...fact.linked_entity_ids.map((id) => ({
      kind: "entity" as const,
      id,
      label: entities.get(id)?.label ?? shortId(id),
    })),
    ...fact.linked_relation_ids.map((id) => ({
      kind: "relation" as const,
      id,
      label: relationLabel(relations.get(id), entities) ?? shortId(id),
    })),
    ...fact.linked_issue_ids.map((id) => ({
      kind: "issue" as const,
      id,
      label: issues.get(id)?.label ?? shortId(id),
    })),
  ];
}

function relationLabel(relation: Relation | undefined, entities: Map<string, Entity>): string | null {
  if (!relation) return null;
  const src = entities.get(relation.src_id)?.label ?? shortId(relation.src_id);
  const dst = entities.get(relation.dst_id)?.label ?? shortId(relation.dst_id);
  return `${relation.label}: ${src} -> ${dst}`;
}

function linkKindLabel(kind: LinkKind): string {
  if (kind === "entity") return "节点";
  if (kind === "relation") return "关系";
  return "问题";
}

function shortId(id: string): string {
  return id.length > 10 ? `${id.slice(0, 6)}...${id.slice(-4)}` : id;
}
