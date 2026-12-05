// Thin typed client for Rohan's payment service.
// In dev, Vite proxies /pay/* to http://127.0.0.1:8010/*.
// Set VITE_PAYMENTS_BASE to override for a built deploy.
//
// Shapes mirror services/payments/models.py. Keep aligned.

import { ApiError } from "./api";

const BASE =
  (import.meta.env.VITE_PAYMENTS_BASE as string | undefined)?.replace(/\/$/, "") ??
  "/pay";

export interface PaymentsHealth {
  status: string;
  service: string;
}

export interface PaymentsProfile {
  // The service doesn't document /v1/profile fields separately, so keep
  // the shape loose; it mirrors the gatekeeper profile in practice.
  [key: string]: string;
}

export type OrderStatus =
  | "creating"
  | "awaiting_customer"
  | "pending"
  | "paid"
  | "declined"
  | "expired"
  | "refund_pending"
  | "refunded";

export interface PaymentLineItem {
  sku: string;
  name: string;
  quantity: number;
  unit_amount_minor: number;
}

export interface AuthorizedOrder {
  order_id: string;
  quote_id: string;
  merchant_id: string;
  currency: "GEL";
  line_items: PaymentLineItem[];
  delivery_minor: number;
  total_minor: number;
  route: "flitt" | "stripe";
  authorization_id: string;
}

export interface StoredOrder {
  order: AuthorizedOrder;
  status: OrderStatus;
  provider_reference: string | null;
  checkout_url: string | null;
  updated_at: string;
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

export const paymentsApi = {
  health: () => request<PaymentsHealth>("/health"),
  profile: () => request<PaymentsProfile>("/v1/profile"),
  getOrder: (order_id: string) =>
    request<StoredOrder>(`/v1/orders/${encodeURIComponent(order_id)}`),
};
