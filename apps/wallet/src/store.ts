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

function stamp(actor: AuditEntry["actor"], event: string, detail: string, detailKa: string): AuditEntry {
  return { at: new Date().toISOString(), actor, event, detail, detailKa };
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
      stamp("customer", "review_approved", "Customer signed revised terms", "მომხმარებელმა ხელი მოაწერა განახლებულ პირობებს"),
      stamp("payment", "payment_authorized", "New authorization bound", "შეთავაზებას მიება ახალი ავტორიზაცია"),
    ],
  }));
}

export function rejectReview(order_id: string) {
  updateOrder(order_id, (o) => ({
    ...o,
    state: "rejected_by_customer" as OrderState,
    audit: [
      ...o.audit,
      stamp("customer", "review_rejected", "Revised quote rejected · zero payment calls", "განახლებული შეთავაზება უარყოფილია · გადახდის მოთხოვნა არ გაიგზავნა"),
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
      stamp("payment", "payment_completed", "Flitt sandbox receipt recorded", "დაფიქსირდა Flitt-ის სატესტო ქვითარი"),
    ],
  }));
}

export function cancelCheckout(order_id: string, reason = "user_abort") {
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
      stamp("customer", "recheck_requested", "Re-check with VeriGuard", "ხელახლა შემოწმება VeriGuard-ით"),
    ],
  }));
}

export function initiateRefund(order_id: string) {
  updateOrder(order_id, (o) => ({
    ...o,
    state: "refund_initiated" as OrderState,
    audit: [
      ...o.audit,
      stamp("customer", "refund_requested", "Refund requested via original route", "თანხის დაბრუნება მოთხოვნილია თავდაპირველი გადახდის არხით"),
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
          : [...o.audit, stamp("customer", "mandate_revoked", "Mandate revoked by customer", "მომხმარებელმა მანდატი გააუქმა")],
    })),
  });
}

export function restoreMandate() {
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
          : "no reason codes",
        decision.reasons.length
          ? decision.reasons.join(", ")
          : "მიზეზის კოდები არ არის"
      ),
    ],
  }));
}
