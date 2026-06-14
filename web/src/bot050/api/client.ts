import { requestIdHeaders } from "@/lib/requestId";
import { ApiError, parseErrorResponse } from "./errors";
import type { components } from "../types/api";

/**
 * Parse a download filename out of a Content-Disposition header.
 * Prefers RFC 5987 ``filename*=UTF-8''<percent-encoded>`` (which
 * carries the original UTF-8 name, e.g. Chinese scene names) and
 * falls back to the plain ``filename="..."`` token. Returns a safe
 * default when neither is present so callers can always trigger a
 * download.
 */
export function parseContentDispositionFilename(header: string): string {
  // RFC 5987: filename*=UTF-8''<encoded>
  const star = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(header);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim());
    } catch {
      // fall through to the plain filename branch
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(header);
  if (plain) return plain[1].trim();
  return "download";
}

type Schema<K extends keyof components["schemas"]> = components["schemas"][K];

export interface ApiClientOptions {
  baseUrl: string;
  /** Optional global headers (e.g., for auth in future). */
  defaultHeaders?: Record<string, string>;
}

export interface ListEntitiesParams {
  sceneId?: string;
  compact?: boolean;
}

export interface ListRelationsParams {
  sceneId?: string;
}

export interface ListNarrativesParams {
  parentType: Schema<"ParentType">;
  parentId: string;
  sceneId?: string;
}

/** Evidence/fact row returned by GET /api/scenes/{scene_id}/facts. */
export interface EvidenceFactRead {
  id: string;
  scene_id: string;
  fact_type: string;
  subject_label: string;
  predicate: string | null;
  object_text: string;
  metric_key: string | null;
  value: number | null;
  value_text: string | null;
  unit: string | null;
  time_period: string | null;
  geography: string | null;
  material_type: string | null;
  confidence: string;
  description: string | null;
  source_doc_ids: string[];
  source_refs: string[];
  linked_entity_ids: string[];
  linked_relation_ids: string[];
  linked_issue_ids: string[];
  linked_solution_ids: string[];
  created_via: string;
  attributes: Record<string, unknown>;
  tags: string[];
  extra: Record<string, unknown>;
  citations: Schema<"Citation">[];
  schema_version: number;
  created_at: string;
  updated_at: string;
}

export interface ListEvidenceFactsParams {
  sceneId: string;
  factType?: string;
  metricKey?: string;
}

export interface ListEvidenceFactsResponse {
  items: EvidenceFactRead[];
  total: number;
}

export interface SceneGraphExport {
  scene: Schema<"SceneRead">;
  entities: Schema<"EntityRead">[];
  relations: Schema<"RelationRead">[];
  groups: Schema<"GroupRead">[];
}

type LiteEntityRow = [
  id: string,
  label: string,
  nodeKind: Schema<"EntityRead">["node_kind"],
  actorType: string,
  subEntityIds: string[],
  secondaryActorTypes: string[],
];

type LiteRelationRow = [
  id: string,
  srcId: string,
  dstId: string,
  label: string,
  interactionType: Schema<"RelationRead">["interaction_type"],
  direction: Schema<"RelationRead">["direction"],
  sceneIds: string[],
];

interface SceneGraphLiteResponse {
  scene: Schema<"SceneRead">;
  entities: LiteEntityRow[];
  relations: LiteRelationRow[];
  groups: Schema<"GroupRead">[];
}

const EMPTY_TIMESTAMP = "1970-01-01T00:00:00Z";

function liteEntityToRead(row: LiteEntityRow): Schema<"EntityRead"> {
  const [id, label, nodeKind, actorType, subEntityIds, secondaryActorTypes] = row;
  return {
    id,
    label,
    node_kind: nodeKind,
    actor_type: actorType,
    description_short: null,
    aliases: [],
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    sub_entity_ids: subEntityIds,
    secondary_actor_types: secondaryActorTypes,
    citations: [],
    schema_version: 1,
    created_at: EMPTY_TIMESTAMP,
    updated_at: EMPTY_TIMESTAMP,
  };
}

function liteRelationToRead(row: LiteRelationRow): Schema<"RelationRead"> {
  const [id, srcId, dstId, label, interactionType, direction, sceneIds] = row;
  return {
    id,
    src_id: srcId,
    dst_id: dstId,
    scene_ids: sceneIds,
    label,
    interaction_type: interactionType,
    direction,
    description_short: null,
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    schema_version: 1,
    created_at: EMPTY_TIMESTAMP,
    updated_at: EMPTY_TIMESTAMP,
  };
}

/**
 * Thin wrapper over fetch. Public methods mirror backend route groups
 * (scenes / entities / relations / groups / narratives / documents /
 * ingestion / actor-types / health / config). Each method narrows the
 * generated openapi-typescript paths to a typed response.
 *
 * Errors: every non-2xx response is normalized to ApiError. Network
 * failures are caught and re-thrown as ApiError("NETWORK_ERROR", ...).
 */
export class ApiClient {
  private readonly baseUrl: string;
  private readonly defaultHeaders: Record<string, string>;

  constructor(opts: ApiClientOptions) {
    this.baseUrl = opts.baseUrl.replace(/\/+$/, "");
    this.defaultHeaders = opts.defaultHeaders ?? {};
  }

  // --- Health & Config ---
  // Health endpoint returns an inline object in the OpenAPI spec (no named schema),
  // so we type it as Record<string, unknown>.
  async getHealth(): Promise<Record<string, unknown>> {
    return this.request("GET", "/api/health");
  }

  async getConfig(): Promise<Schema<"ConfigRead">> {
    return this.request("GET", "/api/config");
  }

  // --- Scenes ---
  async listScenes(): Promise<Schema<"SceneWithCounts">[]> {
    const response = await this.request<Schema<"ListResponse_SceneWithCounts_">>(
      "GET",
      "/api/scenes",
    );
    return response.items;
  }

  async getScene(sceneId: string): Promise<Schema<"SceneRead">> {
    return this.request("GET", `/api/scenes/${encodeURIComponent(sceneId)}`);
  }

  async createScene(body: Schema<"SceneCreate">): Promise<Schema<"SceneRead">> {
    return this.request("POST", "/api/scenes", body);
  }

  async updateScene(sceneId: string, body: Schema<"SceneUpdate">): Promise<Schema<"SceneRead">> {
    return this.request("PATCH", `/api/scenes/${encodeURIComponent(sceneId)}`, body);
  }

  async deleteScene(sceneId: string): Promise<void> {
    await this.request("DELETE", `/api/scenes/${encodeURIComponent(sceneId)}`);
  }

  async getSceneGraph(
    sceneId: string,
    opts: { compact?: boolean } = {},
  ): Promise<SceneGraphExport> {
    const qs = new URLSearchParams({ format: "json" });
    if (opts.compact) qs.set("compact", "true");
    return this.request(
      "GET",
      `/api/scenes/${encodeURIComponent(sceneId)}/export?${qs.toString()}`,
    );
  }

  async getSceneGraphLite(sceneId: string): Promise<SceneGraphExport> {
    const response = await this.request<SceneGraphLiteResponse>(
      "GET",
      `/api/scenes/${encodeURIComponent(sceneId)}/graph-lite`,
    );
    return {
      scene: response.scene,
      entities: response.entities.map(liteEntityToRead),
      relations: response.relations.map(liteRelationToRead),
      groups: response.groups,
    };
  }

  // --- Entities ---
  async listEntities(params?: ListEntitiesParams): Promise<Schema<"EntityRead">[]> {
    const query = new URLSearchParams();
    if (params?.sceneId) query.set("scene_id", params.sceneId);
    if (params?.compact) query.set("compact", "true");
    const qs = query.toString();
    const response = await this.request<Schema<"ListResponse_EntityRead_">>(
      "GET",
      `/api/entities${qs ? `?${qs}` : ""}`,
    );
    return response.items;
  }

  async getEntity(entityId: string): Promise<Schema<"EntityReadDetail">> {
    return this.request("GET", `/api/entities/${encodeURIComponent(entityId)}`);
  }

  async createEntity(body: Schema<"EntityCreate">): Promise<Schema<"EntityRead">> {
    return this.request("POST", "/api/entities", body);
  }

  async updateEntity(entityId: string, body: Schema<"EntityUpdate">): Promise<Schema<"EntityRead">> {
    return this.request("PATCH", `/api/entities/${encodeURIComponent(entityId)}`, body);
  }

  async deleteEntity(entityId: string): Promise<void> {
    await this.request("DELETE", `/api/entities/${encodeURIComponent(entityId)}`);
  }

  // --- Relations ---
  async listRelations(params?: ListRelationsParams): Promise<Schema<"RelationRead">[]> {
    const qs = params?.sceneId ? `?scene_id=${encodeURIComponent(params.sceneId)}` : "";
    const response = await this.request<Schema<"ListResponse_RelationRead_">>(
      "GET",
      `/api/relations${qs}`,
    );
    return response.items;
  }

  async createRelation(body: Schema<"RelationCreate">): Promise<Schema<"RelationRead">> {
    return this.request("POST", "/api/relations", body);
  }

  async updateRelation(
    relationId: string,
    body: Schema<"RelationUpdate">,
  ): Promise<Schema<"RelationRead">> {
    return this.request("PATCH", `/api/relations/${encodeURIComponent(relationId)}`, body);
  }

  async deleteRelation(relationId: string): Promise<void> {
    await this.request("DELETE", `/api/relations/${encodeURIComponent(relationId)}`);
  }

  // --- Groups ---
  async listGroups(params?: { sceneId?: string }): Promise<Schema<"GroupRead">[]> {
    const qs = params?.sceneId ? `?scene_id=${encodeURIComponent(params.sceneId)}` : "";
    const response = await this.request<Schema<"ListResponse_GroupRead_">>(
      "GET",
      `/api/groups${qs}`,
    );
    return response.items;
  }

  async createGroup(body: Schema<"GroupCreate">): Promise<Schema<"GroupRead">> {
    return this.request("POST", "/api/groups", body);
  }

  async updateGroup(groupId: string, body: Schema<"GroupUpdate">): Promise<Schema<"GroupRead">> {
    return this.request("PATCH", `/api/groups/${encodeURIComponent(groupId)}`, body);
  }

  async deleteGroup(groupId: string): Promise<void> {
    await this.request("DELETE", `/api/groups/${encodeURIComponent(groupId)}`);
  }

  // --- Issues ---
  async listIssues(params: { sceneId: string }): Promise<Schema<"IssueRead">[]> {
    const qs = `?scene_id=${encodeURIComponent(params.sceneId)}`;
    const response = await this.request<Schema<"ListResponse_IssueRead_">>(
      "GET",
      `/api/issues${qs}`,
    );
    return response.items;
  }

  async createIssue(body: Schema<"IssueCreate">): Promise<Schema<"IssueRead">> {
    return this.request("POST", "/api/issues", body);
  }

  async updateIssue(issueId: string, body: Schema<"IssueUpdate">): Promise<Schema<"IssueRead">> {
    return this.request("PATCH", `/api/issues/${encodeURIComponent(issueId)}`, body);
  }

  async deleteIssue(issueId: string): Promise<void> {
    await this.request("DELETE", `/api/issues/${encodeURIComponent(issueId)}`);
  }

  // --- Narratives ---
  async listNarratives(params: ListNarrativesParams): Promise<Schema<"NarrativeRead">[]> {
    const query = new URLSearchParams({
      parent_type: params.parentType,
      parent_id: params.parentId,
    });
    if (params.sceneId) {
      query.set("scene_id", params.sceneId);
    }

    const response = await this.request<Schema<"ListResponse_NarrativeRead_">>(
      "GET",
      `/api/narratives?${query.toString()}`,
    );
    return response.items;
  }

  // --- Revisions (audit log, Phase C Slice F) ---
  async listSceneRevisions(
    sceneId: string,
    limit = 100,
  ): Promise<Schema<"RevisionRead">[]> {
    const qs = new URLSearchParams({
      scene_id: sceneId,
      limit: String(limit),
    });
    const response = await this.request<Schema<"ListResponse_RevisionRead_">>(
      "GET",
      `/api/revisions?${qs.toString()}`,
    );
    return response.items;
  }

  async listRowRevisions(
    tableName: string,
    rowId: string,
  ): Promise<Schema<"RevisionRead">[]> {
    const qs = new URLSearchParams({ table_name: tableName, row_id: rowId });
    const response = await this.request<Schema<"ListResponse_RevisionRead_">>(
      "GET",
      `/api/revisions?${qs.toString()}`,
    );
    return response.items;
  }

  // --- Commits (unified revision timeline, Phase 1 of commit-style history) ---
  async listSceneCommits(
    sceneId: string,
    limit = 50,
  ): Promise<Schema<"CommitRead">[]> {
    const qs = new URLSearchParams({
      scene_id: sceneId,
      limit: String(limit),
    });
    const response = await this.request<Schema<"ListResponse_CommitRead_">>(
      "GET",
      `/api/commits?${qs.toString()}`,
    );
    return response.items;
  }

  // Phase 2B — reset-to-commit rollback. Reverse-applies every revision
  // landed in this scene after the target commit and writes a new
  // system_restore commit so the timeline accumulates forward.
  async restoreCommit(commitId: string): Promise<Schema<"CommitRestoreResponse">> {
    return this.request(
      "POST",
      `/api/commits/${encodeURIComponent(commitId)}/restore`,
    );
  }

  // --- Documents ---
  // The legacy ingestion entry points (DocumentIngest/SceneGenerator) were
  // retired with Phase C Slice E. listDocuments stays so PropertyEditor +
  // IssuesPanel can resolve historical source_ref filenames; new uploads
  // go through `chat/api.ts → uploadAttachment` (chat-driven).
  async listDocuments(params: { sceneId?: string } = {}): Promise<Schema<"DocumentRead">[]> {
    const qs = params.sceneId ? `?scene_id=${encodeURIComponent(params.sceneId)}` : "";
    const response = await this.request<Schema<"ListResponse_DocumentRead_">>(
      "GET",
      `/api/documents${qs}`,
    );
    return response.items;
  }

  // --- Issue / Solution Export ---

  /**
   * Download issues + solutions for a scene as a binary file (docx /
   * pdf / csv). Returns the blob and the server-suggested filename
   * parsed from Content-Disposition (RFC 5987 ``filename*`` if
   * present, falling back to plain ``filename=``).
   *
   * Backend: GET /api/issues/export?scene_id=&format=&issue_ids=
   */
  async exportIssues(params: {
    sceneId: string;
    format: "docx" | "pdf" | "csv";
    issueIds?: string[];
  }): Promise<{ blob: Blob; filename: string }> {
    const qs = new URLSearchParams({
      scene_id: params.sceneId,
      format: params.format,
    });
    if (params.issueIds && params.issueIds.length > 0) {
      qs.set("issue_ids", params.issueIds.join(","));
    }
    return this.requestBlob(`/api/issues/export?${qs.toString()}`);
  }

  /**
   * Download a self-contained, static HTML scene snapshot for expert
   * review. The file contains scene entities, relations, groups,
   * issues, solutions, tags, and source names, but no live API calls.
   *
   * Backend: GET /api/scenes/{scene_id}/export?format=html&layout=
   */
  async exportSceneSnapshotHtml(params: {
    sceneId: string;
    layout: "brief" | "detailed";
  }): Promise<{ blob: Blob; filename: string }> {
    const qs = new URLSearchParams({
      format: "html",
      layout: params.layout,
    });
    return this.requestBlob(
      `/api/scenes/${encodeURIComponent(params.sceneId)}/export?${qs.toString()}`,
    );
  }

  // --- Evidence facts ---
  async listEvidenceFacts(
    params: ListEvidenceFactsParams,
  ): Promise<ListEvidenceFactsResponse> {
    const qs = new URLSearchParams();
    if (params.factType) qs.set("fact_type", params.factType);
    if (params.metricKey) qs.set("metric_key", params.metricKey);
    const query = qs.toString();
    const path = `/api/scenes/${encodeURIComponent(params.sceneId)}/facts${
      query ? `?${query}` : ""
    }`;
    return this.request<ListEvidenceFactsResponse>("GET", path);
  }

  // --- internal ---
  private async requestBlob(
    path: string,
  ): Promise<{ blob: Blob; filename: string }> {
    const url = `${this.baseUrl}${path}`;
    let response: Response;
    try {
      response = await fetch(url, {
        method: "GET",
        cache: "no-store",
        headers: { ...requestIdHeaders(), ...this.defaultHeaders },
      });
    } catch (cause) {
      throw new ApiError({
        status: 0,
        errorCode: "NETWORK_ERROR",
        message: cause instanceof Error ? cause.message : "Network request failed",
      });
    }

    if (!response.ok) {
      // Error responses are JSON envelopes even for binary endpoints.
      let parsed: unknown = null;
      try {
        parsed = await response.json();
      } catch {
        parsed = null;
      }
      throw new ApiError(parseErrorResponse(parsed, response.status));
    }

    const blob = await response.blob();
    const filename = parseContentDispositionFilename(
      response.headers.get("content-disposition") ?? "",
    );
    return { blob, filename };
  }

  private async request<T>(
    method: "GET" | "POST" | "PATCH" | "DELETE",
    path: string,
    body?: unknown,
  ): Promise<T> {
    const url = `${this.baseUrl}${path}`;
    const isFormData = body instanceof FormData;
    const init: RequestInit = {
      method,
      cache: "no-store",
      headers: {
        ...requestIdHeaders(),
        ...this.defaultHeaders,
        ...(body !== undefined && !isFormData ? { "content-type": "application/json" } : {}),
      },
      ...(body !== undefined ? { body: isFormData ? body : JSON.stringify(body) } : {}),
    };

    let response: Response;
    try {
      response = await fetch(url, init);
    } catch (cause) {
      throw new ApiError({
        status: 0,
        errorCode: "NETWORK_ERROR",
        message: cause instanceof Error ? cause.message : "Network request failed",
      });
    }

    if (response.status === 204) return undefined as T;

    const contentType = response.headers.get("content-type") ?? "";
    let parsed: unknown = null;
    if (contentType.includes("application/json")) {
      try {
        parsed = await response.json();
      } catch {
        parsed = null;
      }
    }

    if (!response.ok) {
      throw new ApiError(parseErrorResponse(parsed, response.status));
    }

    return parsed as T;
  }
}
