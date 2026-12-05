// Thin typed client for Ibrahim's Solana adapter.
// In dev, Vite proxies /sol/* to http://127.0.0.1:8005/*.
// Set VITE_SOLANA_BASE to override for a built deploy.
//
// Mirrors solana/adapter/models.py. Keep aligned.

import { ApiError } from "./api";

const BASE =
  (import.meta.env.VITE_SOLANA_BASE as string | undefined)?.replace(/\/$/, "") ??
  "/sol";

export interface SolanaHealth {
  status: string;
  service: string;
  rpc_url: string;
}

export interface SolanaMandateStatus {
  owner: string;
  executor: string;
  merchant: string;
  mint: string;
  vault: string;
  version: number;
  max_order_minor: number;
  daily_limit_minor: number;
  spent_today_minor: number;
  day_window: string;
  expires_at: string;
  revoked: boolean;
  revoked_at: string | null;
}

export interface SolanaReceiptVerification {
  signature: string;
  finalized: boolean;
  merchant: string;
  mint: string;
  expected_amount_minor: number;
  credited_amount_minor: number;
  verified: boolean;
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  { timeoutMs = 6000 }: { timeoutMs?: number } = {}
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
        `${init.method ?? "GET"} ${path} failed: ${res.status}`,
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

export const solanaApi = {
  health: () => request<SolanaHealth>("/health"),
  mandateStatus: (pda: string) =>
    request<SolanaMandateStatus>(
      `/v1/solana/mandates/${encodeURIComponent(pda)}`
    ),
  verifyReceipt: (
    signature: string,
    params: { merchant: string; mint: string; amount_minor: number }
  ) => {
    const q = new URLSearchParams({
      merchant: params.merchant,
      mint: params.mint,
      amount_minor: String(params.amount_minor),
    });
    return request<SolanaReceiptVerification>(
      `/v1/solana/receipts/${encodeURIComponent(signature)}/verify?${q}`
    );
  },
};
