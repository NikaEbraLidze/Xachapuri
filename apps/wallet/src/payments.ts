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
  payment_provider?: string;
  provider?: string;
  mode?: string;
  enabled_payment_providers?: string[];
  autopay_enabled?: boolean;
  autopay_providers?: string[];
  missing?: string[];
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
  seller_tax_id?: string | null;
  seller_vat_registered?: boolean | null;
  currency: "GEL";
  line_items: PaymentLineItem[];
  delivery_minor: number;
  total_minor: number;
  route: "flitt" | "stripe" | "solana_devnet";
  authorization_id: string;
}

export interface StoredOrder {
  settlement?: { asset: string; mint: string; decimals: number; test_minor_units_per_gel_tetri: number };
  order: AuthorizedOrder;
  status: OrderStatus;
  provider_reference: string | null;
  checkout_url: string | null;
  updated_at: string;
}

export interface InvoiceEvidenceSubmission {
  invoice_number: string;
  seller_tax_id: string;
  seller_vat_registered: boolean | null;
  currency: "GEL";
  line_items: Array<{ sku: string; quantity: number; unit_amount_minor: number }>;
  delivery_minor: number;
  total_minor: number;
  vat_minor: number | null;
  document_pdf_base64: string;
}

export interface InvoiceEvidenceReport {
  order_id: string;
  invoice_number: string;
  revision: number;
  match_status: "matched" | "needs_review";
  checks: Array<{
    code: string;
    passed: boolean;
    expected: string | number | null;
    actual: string | number | null;
  }>;
  taxpayer: {
    status: "verified" | "not_configured" | "unavailable" | "mismatch";
    tax_id: string;
    taxpayer_name: string | null;
    vat_registered: boolean | null;
    vat_registration_date: string | null;
    checked_at: string | null;
  };
  vat_minor: number | null;
  document_sha256: string;
  document_retained: false;
  created_at: string;
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  { timeoutMs = 6000, base = BASE }: { timeoutMs?: number; base?: string } = {}
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${base}${path}`, {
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
  profile: (route?: string) => request<PaymentsProfile>("/v1/profile", {}, {base: route === "solana_devnet" ? (import.meta.env.VITE_SOLANA_BASE || "/sol") : BASE}),
  getOrder: (order_id: string, route?: string) =>
    request<StoredOrder>(`/v1/orders/${encodeURIComponent(order_id)}`, {}, {
      base: route === "solana_devnet" ? (import.meta.env.VITE_SOLANA_BASE || "/sol") : BASE,
      timeoutMs: route === "solana_devnet" ? 90000 : 6000,
    }),
  getInvoiceEvidence: (order_id: string, token: string) =>
    request<InvoiceEvidenceReport>(
      `/v1/orders/${encodeURIComponent(order_id)}/invoice-evidence`,
      { headers: { "X-GAIA-Invoice-Token": token } }
    ),
  submitInvoiceEvidence: (
    order_id: string,
    token: string,
    submission: InvoiceEvidenceSubmission
  ) =>
    request<InvoiceEvidenceReport>(
      `/v1/orders/${encodeURIComponent(order_id)}/invoice-evidence`,
      {
        method: "POST",
        headers: { "X-GAIA-Invoice-Token": token },
        body: JSON.stringify(submission),
      },
      { timeoutMs: 30_000 }
    ),
};
