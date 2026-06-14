import { describe, expect, it } from "vitest";
import { ApiError, parseErrorResponse } from "../errors";

describe("ApiError", () => {
  it("captures status, errorCode, message, and details", () => {
    const err = new ApiError({
      status: 404,
      errorCode: "ENTITY_NOT_FOUND",
      message: "Entity ent_abc not found",
      details: { entity_id: "ent_abc" },
      requestId: "req_123",
    });

    expect(err).toBeInstanceOf(Error);
    expect(err.status).toBe(404);
    expect(err.errorCode).toBe("ENTITY_NOT_FOUND");
    expect(err.message).toBe("Entity ent_abc not found");
    expect(err.details).toEqual({ entity_id: "ent_abc" });
    expect(err.requestId).toBe("req_123");
    expect(err.name).toBe("ApiError");
  });

  it("is preserved across .toString()", () => {
    const err = new ApiError({
      status: 502,
      errorCode: "LLM_PROVIDER_DOWN",
      message: "GLM gateway unreachable",
    });
    expect(err.toString()).toContain("LLM_PROVIDER_DOWN");
    expect(err.toString()).toContain("GLM gateway unreachable");
  });
});

describe("parseErrorResponse", () => {
  it("parses valid ErrorResponse envelope", () => {
    const body = {
      error_code: "VALIDATION_ERROR",
      message: "Invalid actor_type",
      details: { field: "actor_type" },
      request_id: "req_xyz",
    };
    const parsed = parseErrorResponse(body, 422);
    expect(parsed.status).toBe(422);
    expect(parsed.errorCode).toBe("VALIDATION_ERROR");
    expect(parsed.message).toBe("Invalid actor_type");
    expect(parsed.details).toEqual({ field: "actor_type" });
    expect(parsed.requestId).toBe("req_xyz");
  });

  it("falls back to UNKNOWN_ERROR when envelope is malformed", () => {
    const parsed = parseErrorResponse({ unexpected: "shape" }, 500);
    expect(parsed.errorCode).toBe("UNKNOWN_ERROR");
    expect(parsed.status).toBe(500);
    expect(parsed.message).toContain("Unrecognized error response");
  });

  it("falls back when body is null/undefined", () => {
    const parsed = parseErrorResponse(null, 500);
    expect(parsed.errorCode).toBe("UNKNOWN_ERROR");
    expect(parsed.status).toBe(500);
  });
});
