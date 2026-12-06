// Thin typed client for Beka's gatekeeper. In dev, Vite proxies /api/* to
// http://127.0.0.1:8000. In a built deploy, set VITE_API_BASE in .env.
//
// Request/response shapes mirror services/gatekeeper/models.py. Keep aligned.

import type { Mandate, PurchaseIntent } from "./types";

const BASE =
  (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") ??
  "/api";

export interface Health {
  status: string;
  service: string;
}

export interface Profile {
  enabled_payment_providers?: string[];
  mandate_backend: string;
  payment_provider: string;
  app_env: string;
}

export interface EvaluationResult {
  outcome: "allow" | "review" | "block";
  reasons: string[];
  order_id: string;
  quote_id: string;
  total_minor: number;
  currency: string;
  route: string;
  authorization_issued: false;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
    public readonly body?: unknown
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function request<T>(
  path: string,
  init: RequestInit = {},
  { timeoutMs = 4000 }: { timeoutMs?: number } = {}
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...(init.headers ?? {}),
      },
      signal: controller.signal,
    });
    const text = await res.text();
    const body = text ? (JSON.parse(text) as unknown) : undefined;
    if (!res.ok) {
      throw new ApiError(
        responseError(body) ?? `${init.method ?? "GET"} ${path} failed: ${res.status}`,
        res.status,
        body
      );
    }
    return body as T;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    if ((e as { name?: string }).name === "AbortError") {
      throw new ApiError(`${init.method ?? "GET"} ${path} timed out`);
    }
    throw new ApiError(
      `${init.method ?? "GET"} ${path} failed: ${(e as Error).message}`
    );
  } finally {
    clearTimeout(timer);
  }
}

function responseError(body: unknown): string | undefined {
  if (!body || typeof body !== "object" || !("detail" in body)) return;
  const detail = body.detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") {
    const reasons = "reasons" in detail && Array.isArray(detail.reasons) ? detail.reasons.join(", ") : "";
    return reasons ? `${detail.message} (${reasons})` : detail.message;
  }
}

export const api = {
  health: () => request<Health>("/health"),
  profile: () => request<Profile>("/v1/profile"),
  evaluate: (payload: { mandate: Mandate; intent: PurchaseIntent; now?: string }) =>
    request<EvaluationResult>("/v1/evaluations", {
      method: "POST",
      body: JSON.stringify({
        mandate: toMandatePayload(payload.mandate),
        intent: payload.intent,
        ...(payload.now ? { now: payload.now } : {}),
      }),
    }),
};

// Gatekeeper rejects unknown fields on Mandate (ConfigDict(extra="forbid")).
// The wallet mandate carries an optional revoked_at that the API doesn't know
// about, so strip it before sending.
function toMandatePayload(m: Mandate) {
  const { mandate_id, version, allowed_merchants, allowed_skus, max_order_minor, currency, expires_at } = m;
  return { mandate_id, version, allowed_merchants, allowed_skus, max_order_minor, currency, expires_at };
}
