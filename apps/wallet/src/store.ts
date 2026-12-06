import { useSyncExternalStore } from "react";
import type { AuditEntry, Mandate, Order, OrderState } from "./types";
import { mandate as initialMandate, sampleOrders, requests } from "./fixtures";
import { bank, bankDemo, bankStates, demoGrant, sandboxCheckoutUrl, type BankDecision, type MandateGrant } from "./bank";
import { paymentsApi } from "./payments";
import { shopWithAgent } from "./agent";

interface WalletState {
  mandate: Mandate & Partial<Pick<MandateGrant, "daily_order_limit" | "daily_spend_limit_minor" | "allowed_routes">>;
  orders: Order[];
  requests: typeof requests;
  selectedOrderId: string;
  grantSaved?: boolean;
}

const listeners = new Set<() => void>();

const sessionKey = "gaia-wallet-bank-demo-v1";
const replay: WalletState = {
  mandate: initialMandate,
  orders: sampleOrders,
  requests,
  selectedOrderId: sampleOrders[1]?.order_id ?? sampleOrders[0].order_id,
};

function withDemoOrders(saved: WalletState): WalletState {
  if (saved.orders.length) return saved;
  return {
    ...saved,
    orders: sampleOrders.map(order => ({ ...order, example: true })),
    requests: [...saved.requests, ...requests.filter(request =>
      !saved.requests.some(existing => existing.request_id === request.request_id))],
    selectedOrderId: replay.selectedOrderId,
  };
}

function initialState(): WalletState {
  if (!bankDemo) return replay;
  try {
    const saved = sessionStorage.getItem(sessionKey);
    if (saved) return withDemoOrders(JSON.parse(saved) as WalletState);
  } catch {
    // The demo can still be used without restoring a past session.
  }
  return withDemoOrders({
    mandate: { ...demoGrant, mandate_id: `mandate-${crypto.randomUUID()}` },
    requests: [],
    orders: [],
    selectedOrderId: "",
  });
}

let state = initialState();

function emit() {
  for (const l of listeners) l();
}

function set(next: WalletState) {
  state = next;
  if (bankDemo) {
    try {
      sessionStorage.setItem(sessionKey, JSON.stringify(next));
    } catch {
      // Checkout requires session storage to recover the order on return.
    }
  }
  emit();
}

export function subscribe(l: () => void) {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
}

export function getState(): WalletState {
  return state;
}

export function useWallet<T>(selector: (s: WalletState) => T): T {
  return useSyncExternalStore(subscribe, () => selector(getState()), () =>
    selector(getState())
  );
}

// ---- actions ----

function updateOrder(order_id: string, mutate: (o: Order) => Order) {
  set({
    ...state,
    orders: state.orders.map((o) => (o.order_id === order_id ? mutate(o) : o)),
  });
}

function stamp(actor: AuditEntry["actor"], event: string, detail: string, detailKa: string): AuditEntry {
  return { at: new Date().toISOString(), actor, event, detail, detailKa };
}

export function selectOrder(order_id: string) {
  set({ ...state, selectedOrderId: order_id });
}

export function registerLadderMandate(grant: MandateGrant) {
  set({ ...state, mandate: grant, grantSaved: true });
}

export function registerLadderOrder(grant: MandateGrant, intent: Order["intent"], decision: BankDecision) {
  if (state.orders.some(order => order.order_id === intent.order_id)) return;
  const request_id = `request-${intent.order_id}`;
  const request = { request_id, text_en: `Buy exactly ${intent.items[0].name}, delivered tomorrow`,
    text_ka: intent.items[0].name, cap_minor: grant.max_order_minor, currency: "GEL" as const,
    created_at: new Date().toISOString() };
  const order: Order = { order_id: intent.order_id, request_id, mandate: grant, intent,
    state: "authorized", audit: [stamp("customer", "request_created", request.text_en, request.text_ka)] };
  set({ ...state, orders: [...state.orders, order], requests: [...state.requests, request], selectedOrderId: intent.order_id });
  applyBankDecision(intent.order_id, decision);
}

export function canReview(order: Order, mandate: Mandate) {
  return !order.example && order.state === "awaiting_review" && order.decision?.outcome === "review" &&
    isCurrentMandate(order, mandate);
}

export function canCheckout(order: Order, mandate: Mandate) {
  return !order.example && (order.state === "authorized" || (!bankDemo && order.state === "offline_test_authorized")) && order.decision?.outcome !== "block" &&
    isCurrentMandate(order, mandate) &&
    (!order.bank || (!!order.bank.authorizationExpiresAt &&
      Date.parse(order.bank.authorizationExpiresAt) > Date.now()));
}

function isCurrentMandate(order: Order, mandate: Mandate) {
  return !mandate.revoked_at && order.mandate.mandate_id === mandate.mandate_id &&
    order.mandate.version === mandate.version && Date.parse(mandate.expires_at) > Date.now();
}

export type MandateEdits = Pick<Mandate, "max_order_minor" | "allowed_merchants" | "allowed_skus" | "expires_at"> &
  Pick<MandateGrant, "daily_order_limit" | "daily_spend_limit_minor">;

export async function saveMandate(edits: MandateEdits) {
  const before = state.mandate;
  const replacement = Boolean(before.revoked_at && bankDemo);
  const grant: MandateGrant = {
    ...demoGrant,
    ...edits,
    allowed_routes: bankDemo ? [await bank.route()] : demoGrant.allowed_routes,
    mandate_id: replacement ? `mandate-${crypto.randomUUID()}` : before.mandate_id,
    version: replacement || (bankDemo && !state.grantSaved) ? 1 : before.version + 1,
  };
  const saved = bankDemo ? (await bank.saveMandate(grant)).mandate : grant;
  set({
    ...state,
    grantSaved: true,
    mandate: saved,
    orders: retireOpenOrders(before, "superseded"),
  });
}

function retireOpenOrders(mandate: Mandate, next: "revoked" | "superseded"): Order[] {
  return state.orders.map((order) =>
    order.mandate.mandate_id === mandate.mandate_id &&
    ["quoted", "awaiting_review", "authorized", "offline_test_authorized"].includes(order.state)
      ? {
          ...order,
          state: next,
          audit: [...order.audit, next === "revoked"
            ? stamp("customer", "mandate_revoked", "Mandate revoked by customer", "მომხმარებელმა მანდატი გააუქმა")
            : stamp("customer", "mandate_updated", "A new mandate version superseded this order", "მანდატის ახალმა ვერსიამ ეს შეკვეთა ჩაანაცვლა")],
        }
      : order
  );
}

export async function submitRequest(text: string, revised: boolean): Promise<{ orderId: string; decisionError?: string }> {
  const mandate = state.mandate;
  if (mandate.revoked_at || Date.parse(mandate.expires_at) <= Date.now() ||
      (bankDemo && !state.grantSaved)) throw new Error("An active saved mandate is required.");
  const route = bankDemo ? await bank.route() : "flitt";
  const id = crypto.randomUUID();
  const now = new Date().toISOString();
  const request = {
    request_id: `req-${id}`, text, text_en: "", text_ka: "",
    cap_minor: mandate.max_order_minor, currency: mandate.currency, created_at: now,
  };
  if (bankDemo) {
    const orderId = `order-${id}`;
    const agentRun = await shopWithAgent({
      text_ka: text,
      mandate: toAgentMandate(mandate),
      route,
      order_id: orderId,
      request_id: request.request_id,
      delivery_city: "Tbilisi",
    });
    if (!agentRun.intent) {
      throw new Error(agentRun.explanation_ka || "The shopping agent could not produce a safe quote.");
    }
    const order: Order = {
      order_id: agentRun.order_id,
      request_id: agentRun.request_id,
      mandate,
      intent: agentRun.intent,
      previous_intent: agentRun.previous_intent ?? undefined,
      state: "quoted",
      agent_run: agentRun,
      audit: agentRun.audit.map((entry) => ({ ...entry })),
    };
    set({ ...state, requests: [...state.requests, request], orders: [...state.orders, order], selectedOrderId: order.order_id });
    try {
      await evaluateNewOrder(order);
      return { orderId: order.order_id };
    } catch (error) {
      return {
        orderId: order.order_id,
        decisionError: error instanceof Error ? error.message : String(error),
      };
    }
  }
  const original = {
    ...sampleOrders[0].intent,
    order_id: `order-${id}`,
    mandate_id: mandate.mandate_id,
    mandate_version: mandate.version,
    agent_id: demoGrant.agent_id,
    quote_id: `quote-${id}`,
    quote_expires_at: new Date(Date.now() + 15 * 60000).toISOString(),
    route,
  };
  const intent = revised
    ? { ...original, quote_id: `${original.quote_id}-revised`, delivery_minor: 3000, total_minor: 16000 }
    : original;
  const order: Order = {
    order_id: intent.order_id,
    request_id: request.request_id,
    mandate,
    intent,
    previous_intent: revised ? original : undefined,
    state: "quoted",
    audit: [
      stamp("customer", "request_created", text, text),
      stamp("system", revised ? "quote_changed" : "quote_received", "Quote from the test catalog", "შეთავაზება სატესტო კატალოგიდან"),
    ],
  };
  set({ ...state, requests: [...state.requests, request], orders: [...state.orders, order], selectedOrderId: order.order_id });
  try {
    await evaluateNewOrder(order);
    return { orderId: order.order_id };
  } catch (error) {
    // The decision call may have succeeded remotely even if its response was lost.
    // Keep this order ID so the UI can retry idempotently instead of creating another.
    return {
      orderId: order.order_id,
      decisionError: error instanceof Error ? error.message : String(error),
    };
  }
}

function toAgentMandate(mandate: Mandate): Mandate {
  const { mandate_id, version, allowed_merchants, allowed_skus, max_order_minor, currency, expires_at } = mandate;
  return { mandate_id, version, allowed_merchants, allowed_skus, max_order_minor, currency, expires_at };
}

export async function retryPendingOrder(orderId: string) {
  const order = state.orders.find(candidate => candidate.order_id === orderId);
  if (!order) throw new Error("The saved order is no longer available.");
  if (bankDemo && order.bank) await refreshBankOrder(orderId, false);
  else await evaluateNewOrder(order);
}

export async function evaluateNewOrder(order: Order) {
  if (order.example) throw new Error("Built-in test examples cannot be submitted. Create a new shopping request.");
  if (bankDemo) {
    applyBankDecision(order.order_id, await bank.decide(order.intent));
    await refreshBankAudit(order.order_id);
    return;
  }
  const { mandate, intent } = order;
  const reasons = [
    ...(!mandate.allowed_merchants.includes(intent.merchant_id) ? ["merchant_not_allowed"] : []),
    ...(intent.items.some(item => !mandate.allowed_skus.includes(item.sku)) ? ["sku_not_allowed"] : []),
  ];
  const outcome = reasons.length ? "block" : intent.total_minor > mandate.max_order_minor ? "review" : "allow";
  applyLiveDecision(order.order_id, {
    outcome,
    reasons: outcome === "review" ? ["order_over_limit"] : reasons,
  });
  // This authorization exists only inside the offline test replay.
  if (outcome === "allow") updateOrder(order.order_id, o => ({ ...o, state: "offline_test_authorized" }));
}

function applyBankDecision(id: string, decision: BankDecision) {
  updateOrder(id, order => ({
    ...order,
    state: bankStates[decision.status],
    decision: { outcome: decision.outcome, reason_codes: decision.reasons, decided_at: decision.decided_at },
    bank: {
      quoteDigest: decision.quote_digest,
      checkoutUrl: sandboxCheckoutUrl(decision.checkout_url),
      authorizationExpiresAt: decision.authorization?.status === "issued"
        ? decision.authorization.expires_at : undefined,
    },
    receipt: order.receipt,
  }));
}

async function refreshBankAudit(id: string) {
  const events = await bank.audit(id);
  updateOrder(id, order => ({
    ...order,
    audit: [...order.audit.filter(entry => entry.source !== "veriguard"), ...events.map((event): AuditEntry => ({
      at: event.at,
      actor: event.type.startsWith("payment_") || event.type.startsWith("checkout_") ? "payment" : "veriguard",
      event: event.type,
      detail: Object.entries(event.data)
        .filter(([key]) => ["outcome", "reasons", "reason", "status", "provider_reference"].includes(key))
        .map(([key, value]) => `${key}: ${String(value)}`).join(" · "),
      source: "veriguard",
    }))].sort((a, b) => Date.parse(a.at) - Date.parse(b.at)),
  }));
}

export function getPendingCheckoutOrder() {
  try {
    return bankDemo ? sessionStorage.getItem("gaia-pending-checkout") ?? undefined : undefined;
  } catch {
    return undefined;
  }
}

export function checkoutAttempted(order: Order) {
  return order.bank
    ? order.audit.some(event => event.source === "veriguard" && event.event === "authorization_consumed")
    : bankDemo && Boolean(order.receipt);
}

export async function startBankCheckout(order: Order) {
  if (!order.bank || !canCheckout(order, state.mandate)) return;
  sessionStorage.setItem("gaia-pending-checkout", order.order_id);
  // Persist the selected order before leaving the site.
  sessionStorage.setItem(sessionKey, JSON.stringify(state));
  const result = await bank.checkout(order.order_id);
  const checkoutUrl = sandboxCheckoutUrl(result.checkout_url);
  if (!checkoutUrl) throw new Error("The sandbox returned an invalid checkout URL.");
  updateOrder(order.order_id, o => ({
    ...o,
    state: "payment_pending",
    bank: o.bank && { ...o.bank, checkoutUrl, authorizationExpiresAt: undefined },
  }));
  window.location.assign(checkoutUrl);
}

export async function refreshBankOrder(id: string, reconcile = true) {
  const decision = await (reconcile ? bank.reconcile(id) : bank.order(id));
  applyBankDecision(id, decision);
  if ((decision.status === "paid" || decision.status === "refunded") && decision.provider_reference) {
    const reference = decision.provider_reference;
    updateOrder(id, order => ({
      ...order,
      receipt: {
        order_id: id,
        amount_minor: decision.total_minor,
        currency: decision.currency,
        route: decision.route,
        provider_reference: reference,
        status: decision.status === "paid" ? "paid" : "refunded",
        recorded_at: order.receipt?.recorded_at ?? new Date().toISOString(),
      },
    }));
  }
  if (reconcile && decision.status === "paid") {
    const payment = await paymentsApi.getOrder(id, decision.route);
    if (payment.status === "refund_pending") {
      updateOrder(id, order => ({ ...order, state: "refund_initiated" }));
    }
  }
  await refreshBankAudit(id);
}

export function approveReview(order_id: string) {
  const order = state.orders.find(o => o.order_id === order_id);
  if (bankDemo || !order || !canReview(order, state.mandate)) return;
  updateOrder(order_id, (o) => ({
    ...o,
    state: "offline_test_authorized" as OrderState,
    audit: [
      ...o.audit,
      stamp("customer", "review_approved", "Customer signed revised terms", "მომხმარებელმა ხელი მოაწერა განახლებულ პირობებს"),
      stamp("system", "offline_test_authorized", "Offline test authorization bound; no provider authorization was requested", "მიება ოფლაინ სატესტო ავტორიზაცია; პროვაიდერს ავტორიზაცია არ უთხოვია"),
    ],
  }));
}

export function rejectReview(order_id: string) {
  const order = state.orders.find(o => o.order_id === order_id);
  if (bankDemo || !order || !canReview(order, state.mandate)) return;
  updateOrder(order_id, (o) => ({
    ...o,
    state: "rejected_by_customer" as OrderState,
    audit: [
      ...o.audit,
      stamp("customer", "review_rejected", "Revised quote rejected · zero payment calls", "განახლებული შეთავაზება უარყოფილია · გადახდის მოთხოვნა არ გაიგზავნა"),
    ],
  }));
}

export async function reviewOrder(order: Order, action: "approve" | "reject") {
  if (!canReview(order, state.mandate)) return;
  if (!bankDemo) {
    if (action === "approve") approveReview(order.order_id);
    else rejectReview(order.order_id);
    return;
  }
  if (!order.bank) return;
  applyBankDecision(order.order_id, await bank.review(order.order_id, action, order.bank.quoteDigest));
  await refreshBankAudit(order.order_id);
}

export function completePayment(order_id: string) {
  const order = state.orders.find(o => o.order_id === order_id);
  if (bankDemo || !order || !canCheckout(order, state.mandate)) return;
  updateOrder(order_id, (o) => ({
    ...o,
    state: "offline_test_recorded" as OrderState,
    receipt: {
      order_id: o.order_id,
      route: o.intent.route,
      provider_reference: `OFFLINE-TEST-${o.order_id.slice(-4).toUpperCase()}`,
      amount_minor: o.intent.total_minor,
      currency: o.intent.currency,
      status: "test_recorded",
      recorded_at: new Date().toISOString(),
    },
    audit: [
      ...o.audit,
      stamp("system", "offline_test_recorded", "Offline test receipt recorded; no provider call was made", "დაფიქსირდა ოფლაინ სატესტო ქვითარი; პროვაიდერთან მოთხოვნა არ გაგზავნილა"),
    ],
  }));
}

export function cancelCheckout(order_id: string, reason = "user_abort") {
  if (bankDemo) return;
  updateOrder(order_id, (o) => ({
    ...o,
    audit: [
      ...o.audit,
      stamp(
        "customer",
        "checkout_canceled",
        `Customer canceled checkout · reason=${reason} · zero payment calls`,
        `მომხმარებელმა გააუქმა გადახდა · მიზეზი=${reason} · გადახდის მოთხოვნა არ გაიგზავნა`
      ),
    ],
  }));
}

export function logRecheck(order_id: string) {
  updateOrder(order_id, (o) => ({
    ...o,
    audit: [
      ...o.audit,
      bankDemo
        ? stamp("customer", "recheck_requested", "Re-check with VeriGuard", "ხელახლა შემოწმება VeriGuard-ით")
        : stamp("customer", "offline_recheck_requested", "Re-check the example policy locally; no VeriGuard request was sent", "მაგალითის პოლიტიკა ლოკალურად გადამოწმდა; VeriGuard-ს მოთხოვნა არ გაეგზავნა"),
    ],
  }));
}

export function initiateRefund(order_id: string) {
  if (bankDemo || state.orders.find(o => o.order_id === order_id)?.state !== "offline_test_recorded") return;
  updateOrder(order_id, (o) => ({
    ...o,
    state: "offline_test_refund_recorded" as OrderState,
    receipt: o.receipt && { ...o.receipt, status: "test_refund_recorded" },
    audit: [
      ...o.audit,
      stamp("system", "offline_test_refund_recorded", "Offline test refund recorded; no provider call was made", "დაფიქსირდა ოფლაინ სატესტო დაბრუნება; პროვაიდერთან მოთხოვნა არ გაგზავნილა"),
    ],
  }));
}

export async function revokeMandate() {
  const before = state.mandate;
  if (before.revoked_at || (bankDemo && !state.grantSaved)) return;
  const revokedAt = bankDemo
    ? (await bank.revokeMandate(before.mandate_id)).revoked_at
    : new Date().toISOString();
  set({
    ...state,
    mandate: { ...before, revoked_at: revokedAt },
    orders: retireOpenOrders(before, "revoked"),
  });
}

export function restoreMandate() {
  if (bankDemo) return;
  set({ ...state, mandate: { ...state.mandate, revoked_at: null } });
}

export function applyPaymentStatus(
  order_id: string,
  reconciled: {
    status:
      | "creating"
      | "awaiting_customer"
      | "pending"
      | "paid"
      | "declined"
      | "expired"
      | "refund_pending"
      | "refunded";
    provider_reference: string | null;
    updated_at: string;
  }
) {
  updateOrder(order_id, (o) => {
    const walletState: OrderState | null =
      reconciled.status === "paid"
        ? "paid"
        : reconciled.status === "declined"
        ? "declined"
        : reconciled.status === "expired"
        ? "declined"
        : reconciled.status === "refund_pending"
        ? "refund_initiated"
        : reconciled.status === "refunded"
        ? "refunded"
        : null;

    const nextReceipt =
      reconciled.status === "paid" && reconciled.provider_reference
        ? {
            order_id: o.order_id,
            route: o.intent.route,
            provider_reference: reconciled.provider_reference,
            amount_minor: o.intent.total_minor,
            currency: o.intent.currency,
            status: "paid" as const,
            recorded_at: reconciled.updated_at,
          }
        : o.receipt;

    return {
      ...o,
      state: walletState ?? o.state,
      receipt: nextReceipt,
      audit: [
        ...o.audit,
        stamp(
          "payment",
          `reconciled_${reconciled.status}`,
          reconciled.provider_reference
            ? `provider_ref=${reconciled.provider_reference}`
            : "no provider reference yet",
          reconciled.provider_reference
            ? `პროვაიდერის იდენტიფიკატორი=${reconciled.provider_reference}`
            : "პროვაიდერის იდენტიფიკატორი ჯერ არ არის"
        ),
      ],
    };
  });
}

export function applyLiveDecision(
  order_id: string,
  decision: { outcome: "allow" | "review" | "block"; reasons: string[] }
) {
  updateOrder(order_id, (o) => !["quoted", "awaiting_review", "authorized", "blocked"].includes(o.state) ? o : ({
    ...o,
    state: decision.outcome === "block" ? "blocked"
      : decision.outcome === "review" ? "awaiting_review" : o.state === "offline_test_authorized" ? "offline_test_authorized" : o.state === "authorized" ? "authorized" : "quoted",
    decision: {
      outcome: decision.outcome,
      reason_codes: decision.reasons,
      decided_at: new Date().toISOString(),
    },
    audit: [
      ...o.audit,
      stamp(
        bankDemo ? "veriguard" : "system",
        bankDemo ? `live_decision_${decision.outcome}` : `offline_decision_${decision.outcome}`,
        decision.reasons.length
          ? decision.reasons.join(", ")
          : "no reason codes",
        decision.reasons.length
          ? decision.reasons.join(", ")
          : "მიზეზის კოდები არ არის"
      ),
    ],
  }));
}
