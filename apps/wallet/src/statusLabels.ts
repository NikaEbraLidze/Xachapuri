import type { Language } from "./i18n";
import type { OrderStatus } from "./payments";
import type { AuditEntry, DecisionOutcome, OrderState } from "./types";

const orderStates: Record<OrderState, string> = {
  requested: "მოთხოვნილია",
  quoted: "შეთავაზება მიღებულია",
  awaiting_review: "განხილვის მოლოდინში",
  authorized: "ავტორიზებულია",
  offline_test_authorized: "ოფლაინ სატესტო ავტორიზაცია",
  paid: "გადახდილია",
  declined: "უარყოფილია",
  refund_initiated: "თანხის დაბრუნება დაწყებულია",
  refunded: "თანხა დაბრუნებულია",
  rejected_by_customer: "მომხმარებელმა უარყო",
  blocked: "დაბლოკილია",
  payment_pending: "გადახდა მუშავდება",
  offline_test_recorded: "ოფლაინ სატესტო ჩანაწერი",
  offline_test_refund_recorded: "ოფლაინ სატესტო დაბრუნება",
  revoked: "მანდატი გაუქმებულია",
  expired: "ვადა ამოიწურა",
  superseded: "ჩანაცვლებულია",
};

const paymentStatuses: Record<OrderStatus, string> = {
  creating: "მზადდება",
  awaiting_customer: "მომხმარებლის მოლოდინში",
  pending: "მუშავდება",
  paid: orderStates.paid,
  declined: orderStates.declined,
  expired: "ვადა ამოიწურა",
  refund_pending: "თანხის დაბრუნება მიმდინარეობს",
  refunded: orderStates.refunded,
};

const decisions: Record<DecisionOutcome, string> = {
  allow: "ნებადართულია",
  review: "საჭიროა განხილვა",
  block: "დაბლოკილია",
};

const actors: Record<AuditEntry["actor"], string> = {
  customer: "მომხმარებელი",
  agent: "აგენტი",
  veriguard: "VeriGuard",
  payment: "გადახდა",
  system: "სისტემა",
};

const events = new Map<string, string>([
  ["request_created", "მოთხოვნა შეიქმნა"],
  ["quote_received", "შეთავაზება მიღებულია"],
  ["intent_submitted", "შესყიდვის მოთხოვნა გაიგზავნა"],
  ["decision_allow", decisions.allow],
  ["decision_review", decisions.review],
  ["quote_changed", "შეთავაზება შეიცვალა"],
  ["payment_authorized", "გადახდა ავტორიზებულია"],
  ["review_approved", "განახლებული პირობები დამტკიცდა"],
  ["review_rejected", "განახლებული შეთავაზება უარყოფილია"],
  ["payment_completed", "გადახდა დასრულდა"],
  ["offline_test_recorded", "ოფლაინ სატესტო ჩანაწერი შეიქმნა"],
  ["offline_test_refund_recorded", "ოფლაინ სატესტო დაბრუნება დაფიქსირდა"],
  ["offline_test_authorized", "ოფლაინ სატესტო ავტორიზაციის მაგალითი"],
  ["offline_policy_evaluated", "ოფლაინ სატესტო პოლიტიკა შემოწმდა"],
  ["offline_recheck_requested", "ლოკალური სატესტო ხელახალი შემოწმება"],
  ["offline_decision_allow", "ლოკალური სატესტო გადაწყვეტილება · ნებადართულია"],
  ["offline_decision_review", "ლოკალური სატესტო გადაწყვეტილება · საჭიროა განხილვა"],
  ["offline_decision_block", "ლოკალური სატესტო გადაწყვეტილება · დაბლოკილია"],
  ["checkout_canceled", "გადახდა გაუქმდა"],
  ["recheck_requested", "ხელახალი შემოწმება მოთხოვნილია"],
  ["refund_requested", "თანხის დაბრუნება მოთხოვნილია"],
  ["mandate_revoked", "მანდატი გაუქმებულია"],
  ["mandate_updated", "მანდატი განახლდა"],
  ["decision", "VeriGuard-ის გადაწყვეტილება"],
  ["authorization_issued", "ავტორიზაცია გაიცა"],
  ["authorization_consumed", "ავტორიზაცია გამოყენებულია"],
  ["authorization_expired", "ავტორიზაციის ვადა ამოიწურა"],
  ["checkout_created", "გადახდის ბმული შეიქმნა"],
  ["checkout_recovered", "გადახდის ბმული აღდგა"],
  ["payment_outcome", "გადახდის შედეგი"],
  ...Object.entries(decisions).map(([outcome, label]): [string, string] => [
    `live_decision_${outcome}`, `VeriGuard-ის შემოწმება · ${label}`,
  ]),
  ...Object.entries(paymentStatuses).map(([status, label]): [string, string] => [
    `reconciled_${status}`, `გადამოწმებული სტატუსი · ${label}`,
  ]),
]);

export function orderStateLabel(state: OrderState, language: Language) {
  return language === "ka" ? orderStates[state] : state.replace(/_/g, " ");
}

export function paymentStatusLabel(status: OrderStatus, language: Language) {
  return language === "ka" ? paymentStatuses[status] : status.replace(/_/g, " ");
}

export function decisionLabel(outcome: DecisionOutcome, language: Language) {
  return language === "ka" ? decisions[outcome] : outcome;
}

export function auditActorLabel(actor: AuditEntry["actor"], language: Language) {
  return language === "ka" ? actors[actor] : actor;
}

export function auditEventLabel(event: string, language: Language) {
  return (language === "ka" ? events.get(event) : undefined) ?? event.replace(/_/g, " ");
}
