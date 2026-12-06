import cleanFixture from "../../../contracts/fixtures/ssd-clean-order.json";
import changedFixture from "../../../contracts/fixtures/ssd-changed-quote.json";
import type {
  AuditEntry,
  Mandate,
  Order,
  PurchaseIntent,
  ShoppingRequest,
} from "./types";

interface RawFixture {
  mandate: Omit<Mandate, "revoked_at">;
  intent: PurchaseIntent;
  now: string;
}

const clean = cleanFixture as RawFixture;
const changed = changedFixture as RawFixture;

export const NOW: string = clean.now;

export const requests: ShoppingRequest[] = [
  {
    request_id: "req-demo-001",
    text_ka: "ერთი 1 TB-იანი გარე SSD, მიტანით, არაუმეტეს 150 ლარისა.",
    text_en: "One 1 TB external SSD, with delivery, max 150 GEL.",
    cap_minor: 15000,
    currency: "GEL",
    created_at: "2026-12-05T11:58:12Z",
  },
];

export const mandate: Mandate = { ...clean.mandate, revoked_at: null };

function auditFor(order_id: string, base: AuditEntry[]): AuditEntry[] {
  return base.map((entry) => ({ ...entry, detail: entry.detail ?? order_id }));
}

export const sampleOrders: Order[] = [
  {
    order_id: clean.intent.order_id,
    request_id: "req-demo-001",
    mandate,
    intent: clean.intent,
    state: "offline_test_authorized",
    decision: {
      outcome: "allow",
      reason_codes: [],
      decided_at: "2026-12-05T11:59:03Z",
    },
    audit: auditFor(clean.intent.order_id, [
      {
        at: "2026-12-05T11:58:12Z",
        actor: "customer",
        event: "request_created",
        detail: "Customer asked for 1 TB SSD under 150 GEL",
        detailKa: "მომხმარებელმა მოითხოვა 1 TB-იანი SSD მაქსიმუმ 150 ლარად",
      },
      {
        at: "2026-12-05T11:58:40Z",
        actor: "agent",
        event: "quote_received",
        detail: "GeoTech Tbilisi · test supplier · 130.00 GEL + 5.00 GEL delivery",
        detailKa: "GeoTech Tbilisi · სატესტო მომწოდებელი · 130.00 GEL + 5.00 GEL მიწოდება",
      },
      {
        at: "2026-12-05T11:58:58Z",
        actor: "system",
        event: "offline_policy_evaluated",
        detail: "Example policy flow for offline replay; no VeriGuard request was sent",
        detailKa: "ოფლაინ გამეორების მაგალითი პოლიტიკა; VeriGuard-ს მოთხოვნა არ გაეგზავნა",
      },
      {
        at: "2026-12-05T11:59:03Z",
        actor: "system",
        event: "offline_decision_allow",
        detail: "Example allow result from the local replay policy",
        detailKa: "ლოკალური სატესტო პოლიტიკის ნებადართული მაგალითი",
      },
      {
        at: "2026-12-05T11:59:04Z",
        actor: "system",
        event: "offline_test_authorized",
        detail: "Example authorization for offline replay; no provider authorization was requested",
        detailKa: "ოფლაინ სატესტო ავტორიზაციის მაგალითი; პროვაიდერს ავტორიზაცია არ უთხოვია",
      },
    ]),
  },
  {
    order_id: changed.intent.order_id,
    request_id: "req-demo-001",
    mandate,
    intent: changed.intent,
    previous_intent: clean.intent,
    state: "awaiting_review",
    decision: {
      outcome: "review",
      reason_codes: ["order_over_limit"],
      decided_at: "2026-12-05T12:01:45Z",
    },
    audit: auditFor(changed.intent.order_id, [
      {
        at: "2026-12-05T11:58:12Z",
        actor: "customer",
        event: "request_created",
        detail: requests[0].text_en,
        detailKa: requests[0].text_ka,
      },
      {
        at: "2026-12-05T12:01:10Z",
        actor: "agent",
        event: "quote_changed",
        detail: "Delivery 5.00 GEL → 30.00 GEL",
        detailKa: "მიწოდება 5.00 GEL → 30.00 GEL",
      },
      {
        at: "2026-12-05T12:01:40Z",
        actor: "system",
        event: "offline_policy_evaluated",
        detail: "Example revised quote evaluated locally; no VeriGuard request was sent",
        detailKa: "განახლებული შეთავაზება ლოკალურად შემოწმდა; VeriGuard-ს მოთხოვნა არ გაეგზავნა",
      },
      {
        at: "2026-12-05T12:01:45Z",
        actor: "system",
        event: "offline_decision_review",
        detail: "Example review result · cap 150.00 GEL, revised total 160.00 GEL",
        detailKa: "სატესტო განხილვის მაგალითი · ლიმიტი 150.00 GEL, განახლებული ჯამი 160.00 GEL",
      },
    ]),
  },
];
