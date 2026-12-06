import { useLanguage } from "../i18n";
import { auditActorLabel, auditEventLabel } from "../statusLabels";
import { useState } from "react";
import {
  applyPaymentStatus,
  cancelCheckout,
  canCheckout,
  completePayment,
  initiateRefund,
  refreshBankOrder,
  startBankCheckout,
  useWallet,
} from "../store";
import { formatMinor } from "../money";
import { RoutePill, StatePill } from "../components/Badge";
import { IconReceipt, IconTimeline, IconX } from "../components/Icons";
import type { AuditEntry } from "../types";
import { navigate } from "../router";
import { paymentsApi } from "../payments";
import { ApiError } from "../api";
import { bankDemo } from "../bank";

const ACTOR_DOT: Record<AuditEntry["actor"], string> = {
  customer: "bg-tbc-500 shadow-[0_0_10px_rgba(11,56,157,0.55)]",
  agent: "bg-tbc-300",
  veriguard: "bg-solana-purple shadow-[0_0_10px_rgba(153,69,255,0.55)]",
  payment: "bg-emerald-500 shadow-[0_0_10px_rgba(16,185,129,0.55)]",
  system: "bg-tbc-200",
};

const ACTOR_LABEL: Record<AuditEntry["actor"], string> = {
  customer: "text-tbc-500",
  agent: "text-tbc-400",
  veriguard: "text-solana-purple-700",
  payment: "text-emerald-700",
  system: "text-tbc-400",
};

export function TimelineView() {
  const { language, t } = useLanguage();
  const order = useWallet((s) =>
    s.orders.find((o) => o.order_id === s.selectedOrderId)
  );
  const mandate = useWallet(s => s.mandate);
  const [refresh, setRefresh] = useState<
    | { state: "idle" }
    | { state: "loading" }
    | { state: "error"; message: string }
  >({ state: "idle" });

  if (!order) return null;

  const total = order.intent.total_minor;
  const canPay = canCheckout(order, mandate);
  const canRefund = bankDemo
    ? order.state === "paid" && order.intent.route !== "solana_devnet"
    : order.state === "offline_test_recorded";
  const canReconcile = bankDemo && Boolean(order.bank);

  async function reconcile() {
    if (!order) return;
    setRefresh({ state: "loading" });
    try {
      if (bankDemo) {
        await refreshBankOrder(order.order_id);
      } else {
        const stored = await paymentsApi.getOrder(order.order_id, order.intent.route);
        applyPaymentStatus(order.order_id, {
          status: stored.status,
          provider_reference: stored.provider_reference,
          updated_at: stored.updated_at,
        });
      }
      setRefresh({ state: "idle" });
    } catch (e) {
      const message =
        e instanceof ApiError ? e.message : (e as Error).message;
      setRefresh({ state: "error", message });
    }
  }

  async function checkout() {
    if (!order) return;
    setRefresh({ state: "loading" });
    try {
      await startBankCheckout(order);
    } catch (error) {
      await refreshBankOrder(order.order_id, false).catch(() => undefined);
      setRefresh({ state: "error", message: error instanceof Error ? error.message : String(error) });
    }
  }

  return (
    <section className="card p-6 md:p-7">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="flex items-start gap-3">
          <div className="w-11 h-11 rounded-2xl bg-tbc-100 text-tbc-500 flex items-center justify-center">
            <IconTimeline width={20} height={20} />
          </div>
          <div>
            <div className="label">{t("orderTimeline")}</div>
            <h2 className="mt-1 text-xl font-extrabold text-tbc-500">
              {order.intent.items[0]?.name}
            </h2>
            <div className="mono mt-1">
              {order.order_id} · {t("quote")}{" "}{order.intent.quote_id}
            </div>
          </div>
        </div>
        <div className="text-right shrink-0">
          <StatePill state={order.state} example={order.example} />
          <div className="mt-2 text-2xl font-extrabold text-tbc-500 tabular tracking-tight whitespace-nowrap">
            {formatMinor(total)}
          </div>
          <div className="mt-2 flex justify-end">
            <RoutePill route={order.intent.route} offline={!bankDemo} />
          </div>
        </div>
      </div>

      <div className="mt-6 flex items-center gap-2 flex-wrap">
        {bankDemo && canPay && (
          <button className="btn-primary" disabled={refresh.state === "loading"} onClick={() => void checkout()}>
            {t("openCheckout")}
          </button>
        )}
        {bankDemo && order.state === "payment_pending" && order.bank?.checkoutUrl && (
          <a className="btn-ghost" href={order.bank.checkoutUrl}>{t("resumeCheckout")}</a>
        )}
        {!bankDemo && <>
        <button
          className="btn-primary"
          disabled={!canPay}
          onClick={() => {
            completePayment(order.order_id);
            const params = new URLSearchParams({
              order_id: order.order_id,
              amount_minor: String(order.intent.total_minor),
              provider: order.intent.route,
            });
            navigate(`/checkout/success?${params.toString()}`);
          }}
        >
          <IconReceipt width={14} height={14} />
          {t("simulateReceipt")}
        </button>
        <button
          className="btn-ghost"
          disabled={!canPay}
          onClick={() => {
            cancelCheckout(order.order_id, "user_abort");
            const params = new URLSearchParams({
              order_id: order.order_id,
              reason: "user_abort",
            });
            navigate(`/checkout/cancel?${params.toString()}`);
          }}
        >
          <IconX width={14} height={14} />
          {t("cancelCheckout")}
        </button>
        <button
          className="btn-ghost"
          disabled={!canRefund}
          onClick={() => initiateRefund(order.order_id)}
        >
          {t(bankDemo ? "requestRefund" : "offlineRefund")}
        </button>
        </>}
        <button
          className="btn-ghost"
          disabled={!canReconcile || refresh.state === "loading"}
          title={
            canReconcile
              ? t("refreshOrderHint")
              : t(bankDemo ? "refreshSolanaHint" : "offlineReplayNoReconcile")
          }
          onClick={reconcile}
        >
          {refresh.state === "loading"
            ? t("refreshing")
            : t("refreshPayments")}
        </button>
        {refresh.state === "error" && (
          <span
            className="pill bg-red-50 text-red-700 ring-1 ring-red-300"
            title={refresh.message}
          >
            <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
            {t("orderUpdateFailed")}
          </span>
        )}
      </div>

      {bankDemo && canRefund && <p className="mt-3 text-sm text-tbc-400">{t("bankRefundHelp")}</p>}
      <ol className="mt-8 relative border-l-2 border-tbc-100 pl-6 sm:pl-8 space-y-6">
        {order.audit.map((entry, i) => {
          const detail =
            language === "ka" ? entry.detailKa ?? entry.detail : entry.detail;
          return (
            <li key={i} className="relative">
              <span
                className={`absolute -left-[33px] sm:-left-[41px] top-1.5 inline-block w-3.5 h-3.5 rounded-full ring-4 ring-white ${
                  ACTOR_DOT[entry.actor] ?? "bg-tbc-200"
                }`}
              />
              <div className="flex items-start justify-between gap-3 flex-wrap">
                <div className="text-base font-bold text-tbc-500">
                  {auditEventLabel(entry.event, language)}
                </div>
                <span className="mono">{entry.at}</span>
              </div>
              <div className="text-sm text-tbc-400 mt-0.5">
                <span className={`font-bold ${ACTOR_LABEL[entry.actor]}`}>
                  {auditActorLabel(entry.actor, language)}
                </span>
                {detail ? ` · ${detail}` : ""}
              </div>
            </li>
          );
        })}
      </ol>

      {order.receipt && (
        <div className={`mt-8 rounded-2xl border p-5 ${order.receipt.status.startsWith("test_") ? "border-tbc-200 bg-tbc-50" : "border-emerald-300 bg-emerald-50"}`}>
          <div className="flex items-center gap-2">
            <span className={`w-2 h-2 rounded-full ${order.receipt.status.startsWith("test_") ? "bg-tbc-400" : "bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.8)]"}`} />
            <div className={`label ${order.receipt.status.startsWith("test_") ? "!text-tbc-500" : "!text-emerald-700"}`}>{t(order.receipt.status === "test_refund_recorded" ? "offlineTestRefundRecord" : order.receipt.status === "test_recorded" ? "offlineTestRecord" : "receipt")}</div>
          </div>
          <div className={`mt-1.5 text-lg font-extrabold tabular whitespace-nowrap ${order.receipt.status.startsWith("test_") ? "text-tbc-500" : "text-emerald-800"}`}>
            {formatMinor(order.receipt.amount_minor, order.receipt.currency)}{" "}
            {t("via")}{" "}{order.receipt.status.startsWith("test_") ? t("offlineRoute") : order.receipt.route}
          </div>
          <div className={`mono mt-1 ${order.receipt.status.startsWith("test_") ? "!text-tbc-400" : "!text-emerald-700"}`}>
            {t("reference")}={order.receipt.provider_reference} · {t("recordedAt")}=
            {order.receipt.recorded_at}
          </div>
        </div>
      )}
    </section>
  );
}
