import { useSyncExternalStore } from "react";
import type { AuditEntry, Mandate, Order, OrderState } from "./types";
import { mandate as initialMandate, sampleOrders, requests } from "./fixtures";

interface WalletState {
  mandate: Mandate;
  orders: Order[];
  requests: typeof requests;
  selectedOrderId: string;
}

const listeners = new Set<() => void>();

let state: WalletState = {
  mandate: initialMandate,
  orders: sampleOrders,
  requests,
  selectedOrderId: sampleOrders[1]?.order_id ?? sampleOrders[0].order_id,
};

function emit() {
  for (const l of listeners) l();
}

function set(next: WalletState) {
  state = next;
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

function stamp(actor: AuditEntry["actor"], event: string, detail?: string): AuditEntry {
  return { at: new Date().toISOString(), actor, event, detail };
}

export function selectOrder(order_id: string) {
  set({ ...state, selectedOrderId: order_id });
}

export function approveReview(order_id: string) {
  updateOrder(order_id, (o) => ({
    ...o,
    state: "authorized" as OrderState,
    audit: [
      ...o.audit,
      stamp("customer", "review_approved", "Customer signed revised terms"),
      stamp("payment", "payment_authorized", "New authorization bound"),
    ],
  }));
}

export function rejectReview(order_id: string) {
  updateOrder(order_id, (o) => ({
    ...o,
    state: "rejected_by_customer" as OrderState,
    audit: [
      ...o.audit,
      stamp("customer", "review_rejected", "Revised quote rejected · zero payment calls"),
    ],
  }));
}

export function completePayment(order_id: string) {
  updateOrder(order_id, (o) => ({
    ...o,
    state: "paid" as OrderState,
    receipt: {
      order_id: o.order_id,
      route: o.intent.route,
      provider_reference: `FLITT-SBX-${o.order_id.slice(-4).toUpperCase()}`,
      amount_minor: o.intent.total_minor,
      currency: o.intent.currency,
      status: "paid",
      recorded_at: new Date().toISOString(),
    },
    audit: [
      ...o.audit,
      stamp("payment", "payment_completed", "Flitt sandbox receipt recorded"),
    ],
  }));
}

export function initiateRefund(order_id: string) {
  updateOrder(order_id, (o) => ({
    ...o,
    state: "refund_initiated" as OrderState,
    audit: [
      ...o.audit,
      stamp("customer", "refund_requested", "Refund requested via original route"),
    ],
  }));
}

export function revokeMandate() {
  set({
    ...state,
    mandate: { ...state.mandate, revoked_at: new Date().toISOString() },
    orders: state.orders.map((o) => ({
      ...o,
      audit:
        o.state === "paid" || o.state === "refunded"
          ? o.audit
          : [...o.audit, stamp("customer", "mandate_revoked", "Mandate revoked by customer")],
    })),
  });
}

export function restoreMandate() {
  set({ ...state, mandate: { ...state.mandate, revoked_at: null } });
}

export function applyLiveDecision(
  order_id: string,
  decision: { outcome: "allow" | "review" | "block"; reasons: string[] }
) {
  updateOrder(order_id, (o) => ({
    ...o,
    decision: {
      outcome: decision.outcome,
      reason_codes: decision.reasons,
      decided_at: new Date().toISOString(),
    },
    audit: [
      ...o.audit,
      stamp(
        "veriguard",
        `live_decision_${decision.outcome}`,
        decision.reasons.length
          ? decision.reasons.join(", ")
          : "no reason codes"
      ),
    ],
  }));
}
