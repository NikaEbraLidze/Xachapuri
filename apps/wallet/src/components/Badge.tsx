import { useLanguage } from "../i18n";
import { decisionLabel, orderStateLabel } from "../statusLabels";
import type { DecisionOutcome, OrderState, PaymentRoute } from "../types";

export function DecisionPill({ outcome }: { outcome?: DecisionOutcome }) {
  const { language, t } = useLanguage();
  if (!outcome) {
    return (
      <span className="pill bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200">
        {t("noDecision")}
      </span>
    );
  }
  const map: Record<DecisionOutcome, string> = {
    allow: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300",
    review:
      "bg-solana-purple-50 text-solana-purple-700 ring-1 ring-solana-purple-300",
    block: "bg-red-50 text-red-700 ring-1 ring-red-300",
  };
  return <span className={`pill ${map[outcome]}`}>{decisionLabel(outcome, language)}</span>;
}

export function StatePill({ state, example = false }: { state: OrderState; example?: boolean }) {
  const { language, t } = useLanguage();
  const map: Record<OrderState, string> = {
    requested: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200",
    quoted: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200",
    awaiting_review:
      "bg-solana-purple-50 text-solana-purple-700 ring-1 ring-solana-purple-300",
    authorized: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-300",
    offline_test_authorized: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200",
    paid: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300",
    declined: "bg-red-50 text-red-700 ring-1 ring-red-300",
    refund_initiated:
      "bg-solana-purple-50 text-solana-purple-700 ring-1 ring-solana-purple-300",
    refunded:
      "bg-solana-purple-50 text-solana-purple-700 ring-1 ring-solana-purple-300",
    rejected_by_customer: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200",
    blocked: "bg-red-50 text-red-700 ring-1 ring-red-300",
    payment_pending: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200",
    offline_test_recorded: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200",
    offline_test_refund_recorded: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200",
    revoked: "bg-red-50 text-red-700 ring-1 ring-red-300",
    expired: "bg-red-50 text-red-700 ring-1 ring-red-300",
    superseded: "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200",
  };
  return <span className={`pill ${map[state]}`}>{example && `${t("exampleOrder")} · `}{orderStateLabel(state, language)}</span>;
}

export function RoutePill({ route, offline = false }: { route: PaymentRoute; offline?: boolean }) {
  const { t } = useLanguage();
  if (offline) {
    return <span className="pill bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200">{t("offlineRoute")}</span>;
  }
  if (route === "solana_devnet") {
    return (
      <span className="pill bg-solana-purple-100 text-solana-purple-700 ring-1 ring-solana-purple-400">
        <span
          aria-hidden
          className="inline-block w-1.5 h-1.5 rounded-full bg-solana-purple shadow-[0_0_6px_rgba(153,69,255,0.8)]"
        />
        {t("solanaRoute")}
      </span>
    );
  }
  if (route === "stripe") {
    return (
      <span className="pill bg-indigo-50 text-indigo-700 ring-1 ring-indigo-300">
        {t("stripeRoute")}
      </span>
    );
  }
  return (
    <span className="pill bg-tbc-100 text-tbc-500 ring-1 ring-tbc-300">
      {t("flittRoute")}
    </span>
  );
}
