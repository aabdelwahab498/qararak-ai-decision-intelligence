/**
 * Centralized HTTP client for the future FastAPI backend.
 * Base URL comes from VITE_API_BASE_URL. No secrets are stored in the browser.
 * Failed requests are surfaced as ApiError — never replaced with mock data.
 */

export type ApiErrorKind =
  | "not_configured"
  | "network"
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "validation"
  | "server"
  | "unknown";

export class ApiError extends Error {
  kind: ApiErrorKind;
  status?: number | undefined;
  details?: unknown;
  constructor(kind: ApiErrorKind, message: string, status?: number, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.details = details;
  }
}

export function getApiBaseUrl(): string | null {
  const raw = import.meta.env["VITE_API_BASE_URL"] as string | undefined;
  if (!raw || !raw.trim()) return null;
  if (raw.trim() === "same-origin") return "";
  return raw.replace(/\/+$/, "");
}

export function isApiConfigured(): boolean {
  return getApiBaseUrl() !== null;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
}

export async function apiRequest<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const base = getApiBaseUrl();
  if (base === null) {
    throw new ApiError(
      "not_configured",
      "No backend is configured. Set VITE_API_BASE_URL to connect the FastAPI service.",
    );
  }

  let res: Response;
  try {
    res = await fetch(`${base}${path}`, {
      method: opts.method ?? "GET",
      headers: { Accept: "application/json", ...(opts.body ? { "Content-Type": "application/json" } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : null,
      credentials: "include",
      signal: opts.signal ?? null,
    });
  } catch {
    throw new ApiError("network", "The backend could not be reached. Check the connection and try again.");
  }

  if (res.ok) {
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  let details: unknown;
  try {
    details = await res.json();
  } catch {
    details = undefined;
  }
  const map: Record<number, [ApiErrorKind, string]> = {
    401: ["unauthorized", "You are not signed in or your session has expired."],
    403: ["forbidden", "You do not have permission to perform this action."],
    404: ["not_found", "The requested record was not found."],
    422: ["validation", "The backend rejected the submitted data."],
  };
  const [kind, message] =
    map[res.status] ?? (res.status >= 500 ? ["server", "The backend returned an error."] : ["unknown", `Unexpected response (${res.status}).`]);
  throw new ApiError(kind, message, res.status, details);
}
