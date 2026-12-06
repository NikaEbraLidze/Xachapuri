import { useLanguage } from "../i18n";
import { useState } from "react";
import {
  applyLiveDecision,
  canReview,
  evaluateNewOrder,
  logRecheck,
  refreshBankOrder,
  reviewOrder,
  useWallet,
} from "../store";
import { diffMinor, formatMinor } from "../money";
import { DecisionPill, RoutePill } from "../components/Badge";
import { IconArrow, IconReview } from "../components/Icons";
import { api, ApiError } from "../api";
import { bankDemo } from "../bank";

export function ReviewPanel() {
  const { t } = useLanguage();
  const order = useWallet((s) =>
    s.orders.find((o) => o.order_id === s.selectedOrderId)
  );
  const activeMandate = useWallet(s => s.mandate);
  const [review, setReview] = useState<"idle" | "busy">("idle");
  const [reviewError, setReviewError] = useState<string>();
  const [recheck, setRecheck] = useState<
    | { state: "idle" }
    | { state: "loading" }
    | { state: "error"; message: string }
  >({ state: "idle" });

  if (!order) return null;

  const mandate = order.mandate;
  const over =
    order.state === "awaiting_review" &&
    order.intent.total_minor > mandate.max_order_minor;

  const prev = order.previous_intent;
  const change = prev
    ? diffMinor(prev.total_minor, order.intent.total_minor)
    : null;
  const reviewable = canReview(order, activeMandate);

  async function submitReview(action: "approve" | "reject") {
    if (!order || review === "busy") return;
    setReview("busy");
    setReviewError(undefined);
    try {
      await reviewOrder(order, action);
    } catch (error) {
      setReviewError(error instanceof Error ? error.message : String(error));
    } finally {
      setReview("idle");
    }
  }

  return (
    <section className="card p-6 md:p-7">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="flex items-start gap-3">
          <div className="w-11 h-11 rounded-2xl bg-solana-purple-100 text-solana-purple-700 flex items-center justify-center">
            <IconReview width={20} height={20} />
          </div>
          <div>
            <div className="label">{t("review")}</div>
            <h2 className="mt-1 text-xl font-extrabold text-tbc-500">
              {t("veriguardDecision")}
            </h2>
          </div>
        </div>
        <DecisionPill outcome={order.decision?.outcome} />
      </div>

      {order.decision && (
        <div className="mt-4 flex flex-wrap items-center gap-2 text-sm text-tbc-400">
          <span className="font-semibold">{t("decidedAt")}</span>
          <span className="mono !text-tbc-500">{order.decision.decided_at}</span>
          {order.decision.reason_codes.map((r) => (
            <span
              key={r}
              className="pill bg-solana-purple-50 text-solana-purple-700 ring-1 ring-solana-purple-300"
            >
              {r}
            </span>
          ))}
        </div>
      )}

      {order.agent_run && (
        <section className="mt-5 rounded-2xl border border-tbc-200 bg-tbc-50/70 p-4 sm:p-5" aria-label={t("agentResult")}>
          <div className="label">{t("agentResult")}</div>
          <p className="mt-2 text-sm font-medium leading-relaxed text-tbc-500" lang="ka">{order.agent_run.explanation_ka}</p>
          {order.agent_run.selected_offer && (
            <div className="mt-4 rounded-xl bg-white p-4 ring-1 ring-tbc-100">
              <div className="label">{t("selectedOffer")}</div>
              <div className="mt-1 font-bold text-tbc-500">{order.agent_run.selected_offer.name}</div>
              <div className="mt-1 text-sm text-tbc-400">{order.agent_run.selected_offer.merchant_name} · {order.agent_run.selected_offer.merchant_id}</div>
              <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-tbc-500">
                <span className="mono">{order.agent_run.selected_offer.sku}</span>
                <span className="font-bold">{formatMinor(order.agent_run.selected_offer.total_minor)}</span>
                <span>{order.agent_run.selected_offer.vat_registered ? t("vatRegistered") : "VAT not verified"}</span>
              </div>
            </div>
          )}
          <div className="mt-3 text-xs font-semibold text-tbc-400">
            {t("screeningSummary", {
              clean: order.agent_run.compared_offers.length,
              quarantined: order.agent_run.quarantined_offers.length,
              calls: order.agent_run.payment_calls_made,
            })} · {order.agent_run.metrics.mode}
          </div>
          {order.agent_run.quarantined_offers.length > 0 && (
            <details className="mt-3 text-sm">
              <summary className="cursor-pointer font-bold text-red-700">{t("quarantinedOffers")}</summary>
              <ul className="mt-2 space-y-2">
                {order.agent_run.quarantined_offers.map((offer) => (
                  <li key={`${offer.merchant_id}-${offer.sku}`} className="rounded-lg bg-red-50 p-3 text-red-800">
                    <span className="font-semibold">{offer.name}</span> · {offer.merchant_name} · {offer.screening.reasons.join(", ")}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}

      <div className="mt-4 flex items-center gap-2 flex-wrap">
        <button
          className="btn-ghost"
          disabled={recheck.state === "loading"}
          onClick={async () => {
            setRecheck({ state: "loading" });
            logRecheck(order.order_id);
            try {
              if (bankDemo) {
                if (order.bank) await refreshBankOrder(order.order_id, false);
                else await evaluateNewOrder(order);
              } else {
                const result = await api.evaluate({
                  mandate: order.mandate,
                  intent: order.intent,
                  now: new Date().toISOString(),
                });
                applyLiveDecision(order.order_id, {
                  outcome: result.outcome,
                  reasons: result.reasons,
                });
              }
              setRecheck({ state: "idle" });
            } catch (e) {
              const message =
                e instanceof ApiError
                  ? e.message
                  : (e as Error).message ?? t("unknownError");
              setRecheck({ state: "error", message });
            }
          }}
        >
          {recheck.state === "loading"
            ? t("rechecking")
            : t("recheck")}
        </button>
        {recheck.state === "error" && (
          <span
            className="pill bg-red-50 text-red-700 ring-1 ring-red-300"
            title={recheck.message}
          >
            <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
            {t("gatekeeperUnreachable")}
          </span>
        )}
      </div>

      {prev && change && (
        <div className="mt-6 rounded-2xl border-2 border-solana-purple-200 bg-solana-purple-50/70 p-5 md:p-6">
          <div className="flex items-center gap-2 text-base font-extrabold text-solana-purple-700">
            <span className="w-2 h-2 rounded-full bg-solana-purple shadow-[0_0_10px_rgba(153,69,255,0.9)]" />
            {t("quoteChanged")}
          </div>

          <div className="mt-5 grid gap-5 sm:grid-cols-[1fr_auto_1fr] items-center">
            <QuoteCol
              label={t("original")}
              total={prev.total_minor}
              delivery={prev.delivery_minor}
              route={prev.route}
            />
            <IconArrow
              width={20}
              height={20}
              className="text-solana-purple-600 justify-self-center hidden sm:block"
            />
            <QuoteCol
              label={t("revised")}
              total={order.intent.total_minor}
              delivery={order.intent.delivery_minor}
              route={order.intent.route}
              emphasis
            />
          </div>

          <div className="mt-5 flex items-center justify-between gap-3 flex-wrap rounded-xl bg-white/70 ring-1 ring-solana-purple-200 px-4 py-3">
            <div className="label !text-solana-purple-700">{t("difference")}</div>
            <div className="flex flex-wrap items-baseline gap-2.5">
              <span className="text-xl font-extrabold text-solana-purple-700 tabular whitespace-nowrap">
                +{formatMinor(change.delta)}
              </span>
              <span className="text-sm text-solana-purple-700/90 font-semibold whitespace-nowrap">
                {t("increase", { percent: change.percent.toFixed(1) })}
              </span>
            </div>
          </div>

          {over && (
            <div className="mt-5 text-sm text-solana-purple-800 leading-relaxed font-medium">
              {t("overCap")}{" "}
              <span className="font-extrabold">
                {formatMinor(mandate.max_order_minor)}
              </span>
              {t("overCapNote")}
            </div>
          )}
        </div>
      )}

      <div className="mt-6 flex items-center gap-2 flex-wrap">
        <button
          className="btn-primary btn-lg"
          disabled={!reviewable || review === "busy" || recheck.state === "loading"}
          onClick={() => void submitReview("approve")}
        >
          {t("approve")}
        </button>
        <button
          className="btn-danger btn-lg"
          disabled={!reviewable || review === "busy" || recheck.state === "loading"}
          onClick={() => void submitReview("reject")}
        >
          {t("reject")}
        </button>
      </div>

      {reviewError && <p role="alert" className="mt-3 text-sm text-red-700">{reviewError}</p>}
      {!reviewable && (
        <p className="mt-4 text-sm text-tbc-400 font-medium">
          {t("noPendingReview")}
        </p>
      )}
    </section>
  );
}

function QuoteCol({
  label,
  total,
  delivery,
  route,
  emphasis,
}: {
  label: string;
  total: number;
  delivery: number;
  route: "flitt" | "stripe" | "solana_devnet";
  emphasis?: boolean;
}) {
  const { t } = useLanguage();
  return (
    <div>
      <div className="label !text-solana-purple-700">{label}</div>
      <div
        className={`mt-1 ${
          emphasis ? "text-2xl font-extrabold" : "text-lg font-bold"
        } text-tbc-500 tabular tracking-tight whitespace-nowrap`}
      >
        {formatMinor(total)}
      </div>
      <div className="text-sm text-tbc-400 font-medium whitespace-nowrap">
        {t("delivery")}{" "}{formatMinor(delivery)}
      </div>
      <div className="mt-2">
        <RoutePill route={route} />
      </div>
    </div>
  );
}
