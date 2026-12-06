import grantFixture from "../../../contracts/fixtures/mandate-demo.json";
import { api, request } from "./api";
import type { DecisionOutcome, Mandate, OrderState, PaymentRoute, PurchaseIntent } from "./types";

// The app runs the integrated sandbox flow by default. Set this to "0" only
// when you explicitly need the offline replay experience.
const configuredWalletMode = import.meta.env.VITE_WALLET_MODE?.trim().toLowerCase();
export const bankDemo = configuredWalletMode === "offline-replay"
  ? false
  : configuredWalletMode === "test"
    ? true
    : import.meta.env.VITE_WALLET_BANK_DEMO !== "0";

export interface MandateGrant extends Omit<Mandate, "revoked_at"> {
  principal_type: "customer" | "cfo";
  principal_id: string;
  agent_id: string;
  allowed_routes: PaymentRoute[];
  daily_order_limit: number;
  daily_spend_limit_minor: number | null;
}

interface MandateRecord {
  mandate: MandateGrant;
  revoked_at: string | null;
}

type BankStatus =
  | "blocked" | "review" | "rejected" | "authorized" | "authorization_expired"
  | "revoked" | "superseded" | "submitted" | "payment_pending"
  | "payment_rejected" | "paid" | "declined" | "expired" | "refunded";

export interface BankDecision {
  quote_digest: string;
  outcome: DecisionOutcome;
  reasons: string[];
  status: BankStatus;
  decided_at: string;
  authorization: { status: string; expires_at: string } | null;
  checkout_url: string | null;
  provider_reference: string | null;
  route: PaymentRoute;
  currency: "GEL";
  total_minor: number;
}

export interface BankAuditEvent {
  event_id: number;
  at: string;
  type: string;
  data: Record<string, unknown>;
}

export const bankStates: Record<BankStatus, OrderState> = {
  blocked: "blocked",
  review: "awaiting_review",
  rejected: "rejected_by_customer",
  authorized: "authorized",
  authorization_expired: "expired",
  revoked: "revoked",
  superseded: "superseded",
  submitted: "payment_pending",
  payment_pending: "payment_pending",
  payment_rejected: "declined",
  paid: "paid",
  declined: "declined",
  expired: "expired",
  refunded: "refunded",
};

export const demoGrant = grantFixture as MandateGrant;

export function sandboxCheckoutUrl(value: string | null): string | undefined {
  if (!value) return;
  const url = URL.parse(value);
  if (url && (url.protocol === "https:" ||
      (url.protocol === "http:" && ["127.0.0.1", "localhost"].includes(url.hostname)))) return url.href;
}

const orderPath = (id: string) => `/v1/orders/${encodeURIComponent(id)}`;
const mandatePath = (id: string) => `/v1/mandates/${encodeURIComponent(id)}`;
const post = <T,>(path: string, body?: object) =>
  request<T>(path, { method: "POST", body: body && JSON.stringify(body) }, { timeoutMs: 20000 });

export const bank = {
  async route(): Promise<"flitt" | "stripe"> {
    const profile = await api.profile();
    if (profile.mandate_backend !== "bank_managed" ||
        !["development", "test"].includes(profile.app_env) ||
        (profile.payment_provider !== "flitt" && profile.payment_provider !== "stripe")) {
      throw new Error("Expected a bank-managed Flitt or Stripe sandbox profile.");
    }
    return profile.payment_provider;
  },
  saveMandate: (grant: MandateGrant) => post<MandateRecord>("/v1/mandates", grant),
  revokeMandate: (id: string) => post<MandateRecord>(`${mandatePath(id)}/revoke`),
  decide: (intent: PurchaseIntent) => post<BankDecision>("/v1/decisions", intent),
  order: (id: string) => request<BankDecision>(orderPath(id)),
  review: (id: string, action: "approve" | "reject", digest: string) =>
    post<BankDecision>(`${orderPath(id)}/review`, {
      action, quote_digest: digest, reviewer_id: demoGrant.principal_id,
    }),
  checkout: (id: string) => post<{ checkout_url: string }>(`${orderPath(id)}/checkout`),
  reconcile: (id: string) => post<BankDecision>(`${orderPath(id)}/reconcile`),
  audit: (id: string) => request<BankAuditEvent[]>(`/v1/audit-events?order_id=${encodeURIComponent(id)}`),
};
