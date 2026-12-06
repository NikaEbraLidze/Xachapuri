import type { AgentRun, Mandate, PaymentRoute } from "./types";

const BASE = (import.meta.env.VITE_AGENT_API_BASE || "/agent").replace(/\/$/, "");

export interface ShopWithAgentRequest {
  text_ka: string;
  mandate: Mandate;
  route: PaymentRoute;
  order_id: string;
  request_id: string;
  delivery_city?: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { accept: "application/json", "content-type": "application/json", ...(init?.headers ?? {}) },
    signal: AbortSignal.timeout(60_000),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : response.statusText;
    throw new Error(`Shopping agent ${response.status}: ${detail}`);
  }
  return response.json() as Promise<T>;
}

export async function shopWithAgent(payload: ShopWithAgentRequest): Promise<AgentRun> {
  try {
    return await request<AgentRun>("/v1/agent/shop", { method: "POST", body: JSON.stringify(payload) });
  } catch (error) {
    // A slow response can be lost after the agent has stored the completed run.
    // Recover it by the caller-supplied order ID so a retry does not duplicate shopping.
    try {
      return await request<AgentRun>(`/v1/agent/runs/${encodeURIComponent(payload.order_id)}`);
    } catch {
      throw error;
    }
  }
}
