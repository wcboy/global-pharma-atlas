/**
 * Mirrors backend `ErrorResponse` (api/schemas/common.py). The backend always
 * shapes 4xx/5xx as this envelope; ApiClient throws `ApiError` so callers
 * can branch on `errorCode` rather than parsing strings.
 */
export interface ApiErrorPayload {
  status: number;
  errorCode: string;
  message: string;
  details?: Record<string, unknown>;
  requestId?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly details?: Record<string, unknown>;
  readonly requestId?: string;

  constructor(payload: ApiErrorPayload) {
    super(payload.message);
    this.name = "ApiError";
    this.status = payload.status;
    this.errorCode = payload.errorCode;
    this.details = payload.details;
    this.requestId = payload.requestId;
  }

  override toString(): string {
    return `ApiError[${this.status}/${this.errorCode}] ${this.message}`;
  }
}

interface RawEnvelope {
  error_code?: unknown;
  message?: unknown;
  details?: unknown;
  request_id?: unknown;
}

export function parseErrorResponse(body: unknown, status: number): ApiErrorPayload {
  const env = (body && typeof body === "object" ? body : {}) as RawEnvelope;
  const errorCode = typeof env.error_code === "string" ? env.error_code : "";
  const message = typeof env.message === "string" ? env.message : "";

  if (!errorCode || !message) {
    return {
      status,
      errorCode: "UNKNOWN_ERROR",
      message: `Unrecognized error response (status=${status})`,
    };
  }

  return {
    status,
    errorCode,
    message,
    details:
      env.details && typeof env.details === "object"
        ? (env.details as Record<string, unknown>)
        : undefined,
    requestId: typeof env.request_id === "string" ? env.request_id : undefined,
  };
}
