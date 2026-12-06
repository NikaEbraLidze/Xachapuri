// Mirrors contracts/purchase-intent.schema.json plus wallet-side state the
// UI needs for replay. The source of truth for cross-service shapes stays in
// contracts/ — keep this file aligned with it.

export type PaymentRoute = "flitt" | "stripe" | "solana_devnet";
export type Currency = "GEL";

export interface PurchaseItem {
  sku: string;
  name: string;
  quantity: number;
  unit_price_minor: number;
}

export interface PurchaseIntent {
  delivery_date?: string | null;
  deliver_by?: string | null;
  order_id: string;
  mandate_id: string;
  mandate_version: number;
  agent_id?: string;
  quote_id: string;
  quote_digest?: string;
  merchant_id: string;
  seller_tax_id?: string | null;
  seller_vat_registered?: boolean | null;
  route: PaymentRoute;
  currency: Currency;
  items: PurchaseItem[];
  delivery_minor: number;
  total_minor: number;
  quote_expires_at: string;
}

export interface Mandate {
  mandate_id: string;
  version: number;
  allowed_merchants: string[];
  allowed_skus: string[];
  max_order_minor: number;
  currency: Currency;
  expires_at: string;
  revoked_at?: string | null;
}

export type DecisionOutcome = "allow" | "review" | "block";

export interface Decision {
  outcome: DecisionOutcome;
  reason_codes: string[];
  decided_at: string;
}

export interface Receipt {
  order_id: string;
  route: PaymentRoute;
  provider_reference: string;
  amount_minor: number;
  currency: Currency;
  status: "paid" | "declined" | "refunded" | "test_recorded" | "test_refund_recorded";
  recorded_at: string;
}

// ---- Wallet-only replay state ----

export type OrderState =
  | "requested"
  | "quoted"
  | "awaiting_review"
  | "authorized"
  | "offline_test_authorized"
  | "paid"
  | "declined"
  | "refund_initiated"
  | "refunded"
  | "rejected_by_customer"
  | "blocked"
  | "payment_pending"
  | "offline_test_recorded"
  | "offline_test_refund_recorded"
  | "revoked"
  | "expired"
  | "superseded";

export interface ShoppingRequest {
  request_id: string;
  text_ka: string;
  text_en: string;
  cap_minor: number;
  currency: Currency;
  created_at: string;
  text?: string;
}

export interface AgentScreeningVerdict {
  allowed: boolean;
  risk_score: number;
  reasons: string[];
  screener: string;
  latency_ms: number;
}

export interface AgentOffer {
  merchant_id: string;
  merchant_name: string;
  vat_registered: boolean;
  sku: string;
  name: string;
  category: string;
  attributes: Record<string, unknown>;
  stock_qty: number;
  in_stock: boolean;
  unit_price_minor: number;
  delivery_minor: number;
  total_minor: number;
  currency: Currency;
  supported_routes: PaymentRoute[];
  source: string;
  screening: AgentScreeningVerdict;
}

export interface AgentRun {
  order_id: string;
  request_id: string;
  text_ka: string;
  explanation_ka: string;
  state: string;
  selected_offer: AgentOffer | null;
  compared_offers: AgentOffer[];
  quarantined_offers: Array<{
    merchant_id: string;
    merchant_name: string;
    sku: string;
    name: string;
    total_minor: number;
    currency: Currency;
    screening: AgentScreeningVerdict;
    payment_calls_made: 0;
  }>;
  intent: PurchaseIntent | null;
  previous_intent: PurchaseIntent | null;
  decision: Decision | null;
  audit: AuditEntry[];
  metrics: {
    model: string;
    mode: "gemini" | "deterministic";
    llm_calls: number;
    tool_calls: number;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    latency_ms: number;
    screening_latency_ms: number;
    quarantined_count: number;
    estimated_cost_per_order_usd: number;
    estimated_cost_per_1000_orders_usd: number;
  };
  payment_calls_made: 0;
}

export interface Order {
  /** Built-in display example; never submitted to sandbox services. */
  example?: boolean;
  order_id: string;
  request_id: string;
  mandate: Mandate;
  intent: PurchaseIntent;
  previous_intent?: PurchaseIntent;
  decision?: Decision;
  receipt?: Receipt;
  state: OrderState;
  audit: AuditEntry[];
  bank?: { quoteDigest: string; checkoutUrl?: string; authorizationExpiresAt?: string };
  agent_run?: AgentRun;
}

export interface AuditEntry {
  at: string;
  actor: "customer" | "agent" | "veriguard" | "payment" | "system";
  event: string;
  detail?: string;
  detailKa?: string;
  source?: "veriguard";
}
