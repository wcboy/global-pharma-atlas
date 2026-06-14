import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, parseContentDispositionFilename } from "../client";
import { ApiError } from "../errors";

const mockFetch = vi.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

afterEach(() => {
  mockFetch.mockReset();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("ApiClient", () => {
  describe("happy path", () => {
    it("getHealth returns parsed JSON", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ status: "ok" }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.getHealth();

      expect(result).toEqual({ status: "ok" });
      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/health",
        expect.objectContaining({ method: "GET" }),
      );
    });

    it("listScenes constructs the right URL", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ items: [{ id: "sc_1" }], total: 1 }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.listScenes();

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/scenes",
        expect.objectContaining({ method: "GET" }),
      );
      expect(result).toEqual([{ id: "sc_1" }]);
    });

    it("createScene posts JSON body", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ id: "sc_1", name: "test" }, 201));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await client.createScene({ name: "test", description: "" });

      const [, init] = mockFetch.mock.calls[0];
      expect(init.method).toBe("POST");
      expect(init.headers).toMatchObject({ "content-type": "application/json" });
      expect(JSON.parse(init.body as string)).toEqual({ name: "test", description: "" });
    });

    it("getSceneGraph reads the JSON scene export endpoint", async () => {
      mockFetch.mockResolvedValueOnce(
        jsonResponse({ scene: { id: "sc_1" }, entities: [], relations: [], groups: [] }),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.getSceneGraph("sc_1");

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/scenes/sc_1/export?format=json",
        expect.objectContaining({ method: "GET" }),
      );
      expect(result).toEqual({ scene: { id: "sc_1" }, entities: [], relations: [], groups: [] });
    });

    it("getSceneGraph can request compact graph rows", async () => {
      mockFetch.mockResolvedValueOnce(
        jsonResponse({ scene: { id: "sc_1" }, entities: [], relations: [], groups: [] }),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await client.getSceneGraph("sc_1", { compact: true });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/scenes/sc_1/export?format=json&compact=true",
        expect.objectContaining({ method: "GET" }),
      );
    });

    it("getSceneGraphLite expands array rows into graph DTOs", async () => {
      mockFetch.mockResolvedValueOnce(
        jsonResponse({
          scene: { id: "sc_1" },
          entities: [["ent_1", "Entity", "actor", "government", ["child_1"], ["payer"]]],
          relations: [["rel_1", "ent_1", "ent_2", "Pays", "money_flow", "directed", ["sc_1"]]],
          groups: [],
        }),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.getSceneGraphLite("sc_1");

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/scenes/sc_1/graph-lite",
        expect.objectContaining({ method: "GET" }),
      );
      expect(result.entities[0]).toMatchObject({
        id: "ent_1",
        label: "Entity",
        actor_type: "government",
        citations: [],
        sub_entity_ids: ["child_1"],
        secondary_actor_types: ["payer"],
      });
      expect(result.relations[0]).toMatchObject({
        id: "rel_1",
        src_id: "ent_1",
        dst_id: "ent_2",
        label: "Pays",
        scene_ids: ["sc_1"],
        citations: [],
      });
    });

    it("getEntity interpolates path params", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ id: "ent_x" }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await client.getEntity("ent_x");

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/entities/ent_x",
        expect.anything(),
      );
    });

    it("listEntities passes scene_id query string", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ items: [{ id: "ent_1" }], total: 1 }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.listEntities({ sceneId: "sc_1" });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/entities?scene_id=sc_1",
        expect.anything(),
      );
      expect(result).toEqual([{ id: "ent_1" }]);
    });

    it("listEntities can request compact rows", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ items: [{ id: "ent_1" }], total: 1 }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await client.listEntities({ sceneId: "sc_1", compact: true });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/entities?scene_id=sc_1&compact=true",
        expect.anything(),
      );
    });

    it("listRelations unwraps list response items", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ items: [{ id: "rel_1" }], total: 1 }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.listRelations({ sceneId: "sc_1" });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/relations?scene_id=sc_1",
        expect.anything(),
      );
      expect(result).toEqual([{ id: "rel_1" }]);
    });

    it("listGroups unwraps list response items", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ items: [{ id: "grp_1" }], total: 1 }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.listGroups({ sceneId: "sc_1" });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/groups?scene_id=sc_1",
        expect.anything(),
      );
      expect(result).toEqual([{ id: "grp_1" }]);
    });

    it("listNarratives passes parent and scene query string", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ items: [], total: 0 }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await client.listNarratives({
        parentType: "entity",
        parentId: "ent_1",
        sceneId: "sc_1",
      });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/narratives?parent_type=entity&parent_id=ent_1&scene_id=sc_1",
        expect.anything(),
      );
    });

    it("listEvidenceFacts fetches the active scene facts", async () => {
      mockFetch.mockResolvedValueOnce(
        jsonResponse({
          items: [{ id: "fact_1", scene_id: "sc_1", fact_type: "metric_observation" }],
          total: 1,
        }),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.listEvidenceFacts({ sceneId: "sc_1" });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/scenes/sc_1/facts",
        expect.objectContaining({ method: "GET" }),
      );
      expect(result.total).toBe(1);
      expect(result.items[0].id).toBe("fact_1");
    });

    it("listEvidenceFacts preserves backend filters", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ items: [], total: 0 }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await client.listEvidenceFacts({
        sceneId: "scene with space",
        factType: "metric_observation",
        metricKey: "赔付率",
      });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/scenes/scene%20with%20space/facts?fact_type=metric_observation&metric_key=%E8%B5%94%E4%BB%98%E7%8E%87",
        expect.anything(),
      );
    });

  });

  describe("error handling", () => {
    it("throws ApiError on 4xx with envelope", async () => {
      mockFetch.mockResolvedValueOnce(
        jsonResponse(
          {
            error_code: "ENTITY_NOT_FOUND",
            message: "ent_x not found",
            details: { entity_id: "ent_x" },
            request_id: "req_abc",
          },
          404,
        ),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await expect(client.getEntity("ent_x")).rejects.toMatchObject({
        name: "ApiError",
        status: 404,
        errorCode: "ENTITY_NOT_FOUND",
        message: "ent_x not found",
      });
    });

    it("throws ApiError on 5xx", async () => {
      mockFetch.mockResolvedValueOnce(
        jsonResponse({ error_code: "LLM_PROVIDER_DOWN", message: "down" }, 502),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await expect(client.getHealth()).rejects.toBeInstanceOf(ApiError);
    });

    it("throws ApiError with UNKNOWN_ERROR on network failure", async () => {
      mockFetch.mockRejectedValueOnce(new TypeError("Network request failed"));
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await expect(client.getHealth()).rejects.toMatchObject({
        name: "ApiError",
        errorCode: "NETWORK_ERROR",
      });
    });

    it("throws ApiError with UNKNOWN_ERROR when body isn't JSON", async () => {
      mockFetch.mockResolvedValueOnce(
        new Response("<html>503</html>", {
          status: 503,
          headers: { "content-type": "text/html" },
        }),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      await expect(client.getHealth()).rejects.toMatchObject({
        name: "ApiError",
        status: 503,
        errorCode: "UNKNOWN_ERROR",
      });
    });
  });

  describe("exportIssues", () => {
    function blobResponse(body: string, headers: Record<string, string>): Response {
      return new Response(body, { status: 200, headers });
    }

    it("returns blob + filename parsed from RFC 5987 header", async () => {
      mockFetch.mockResolvedValueOnce(
        blobResponse("PK...", {
          "content-type":
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          "content-disposition":
            "attachment; filename=\"issues-fallback.docx\"; filename*=UTF-8''%E5%9C%BA%E6%99%AF.docx",
        }),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.exportIssues({ sceneId: "sc_1", format: "docx" });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/issues/export?scene_id=sc_1&format=docx",
        expect.objectContaining({ method: "GET" }),
      );
      expect(result.filename).toBe("场景.docx");
      expect(await result.blob.text()).toBe("PK...");
    });

    it("encodes issue_ids as comma-joined query param", async () => {
      mockFetch.mockResolvedValueOnce(
        blobResponse("a,b", {
          "content-type": "text/csv",
          "content-disposition": 'attachment; filename="x.csv"',
        }),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });
      await client.exportIssues({
        sceneId: "sc_1",
        format: "csv",
        issueIds: ["iss_a", "iss_b"],
      });
      const url = mockFetch.mock.calls[0][0] as string;
      // URLSearchParams percent-encodes the comma → %2C
      expect(url).toContain("issue_ids=iss_a%2Ciss_b");
    });

    it("translates 503 envelope into typed ApiError", async () => {
      mockFetch.mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error_code: "SOFFICE_UNAVAILABLE",
            message: "LibreOffice binary not found",
            details: {},
            request_id: "rid",
          }),
          { status: 503, headers: { "content-type": "application/json" } },
        ),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });
      await expect(
        client.exportIssues({ sceneId: "sc_1", format: "pdf" }),
      ).rejects.toMatchObject({
        name: "ApiError",
        status: 503,
        errorCode: "SOFFICE_UNAVAILABLE",
      });
    });
  });

  describe("exportSceneSnapshotHtml", () => {
    function blobResponse(body: string, headers: Record<string, string>): Response {
      return new Response(body, { status: 200, headers });
    }

    it("downloads scene snapshot html with selected layout", async () => {
      mockFetch.mockResolvedValueOnce(
        blobResponse("<!doctype html>", {
          "content-type": "text/html; charset=utf-8",
          "content-disposition":
            "attachment; filename=\"scene.html\"; filename*=UTF-8''%E5%9C%BA%E6%99%AF.html",
        }),
      );
      const client = new ApiClient({ baseUrl: "http://localhost:8050" });

      const result = await client.exportSceneSnapshotHtml({
        sceneId: "sc_1",
        layout: "detailed",
      });

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/scenes/sc_1/export?format=html&layout=detailed",
        expect.objectContaining({ method: "GET" }),
      );
      expect(result.filename).toBe("场景.html");
      expect(await result.blob.text()).toBe("<!doctype html>");
    });
  });

  describe("parseContentDispositionFilename", () => {
    it("prefers RFC 5987 filename* over plain filename", () => {
      expect(
        parseContentDispositionFilename(
          "attachment; filename=\"a.txt\"; filename*=UTF-8''%E4%B8%AD%E6%96%87.txt",
        ),
      ).toBe("中文.txt");
    });

    it("falls back to plain filename token", () => {
      expect(parseContentDispositionFilename('attachment; filename="plain.csv"')).toBe(
        "plain.csv",
      );
    });

    it("returns 'download' when neither token is present", () => {
      expect(parseContentDispositionFilename("attachment")).toBe("download");
    });
  });

  describe("baseUrl handling", () => {
    it("strips trailing slash from baseUrl", async () => {
      mockFetch.mockResolvedValueOnce(jsonResponse({ status: "ok" }));
      const client = new ApiClient({ baseUrl: "http://localhost:8050/" });

      await client.getHealth();

      expect(mockFetch).toHaveBeenCalledWith(
        "http://localhost:8050/api/health",
        expect.anything(),
      );
    });
  });
});
