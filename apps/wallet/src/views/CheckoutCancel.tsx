import { useLanguage, type MessageKey } from "../i18n";
import { paymentStatusLabel } from "../statusLabels";
import { useEffect, useState } from "react";
import { getPendingCheckoutOrder, refreshBankOrder, selectOrder, useWallet } from "../store";
import { bankDemo } from "../bank";
import { merchantDisplayName } from "../displayNames";
import { formatMinor } from "../money";
import { IconArrowLeft, IconCheck, IconReceipt, IconReview, IconX } from "../components/Icons";
import { RoutePill } from "../components/Badge";
import { navigate, useQuery } from "../router";
import { ApiError } from "../api";
import {
  paymentsApi,
  type OrderStatus,
  type StoredOrder,
} from "../payments";

type RemoteState =
  | { state: "idle" }
  | { state: "loading" }
  | { state: "ok"; data: StoredOrder }
  | { state: "error"; message: string };

const COPY: Record<OrderStatus, MessageKey> = {
  creating: "cancelCreating",
  awaiting_customer: "cancelAwaiting",
  pending: "cancelPending",
  paid: "cancelPaid",
  declined: "cancelDeclined",
  expired: "cancelExpired",
  refund_pending: "cancelRefundPending",
  refunded: "cancelRefunded",
};

export function CheckoutCancel() {
  const { language, t } = useLanguage();
  const query = useQuery();
  const orders = useWallet((s) => s.orders);

  const orderId = query.get("order_id") ?? getPendingCheckoutOrder();
  const reason = query.get("reason");
  const providerParam = query.get("provider");
  const localOrder = orderId
    ? orders.find((o) => o.order_id === orderId)
    : undefined;

  const [remote, setRemote] = useState<RemoteState>({ state: "idle" });
  const [refreshVersion, setRefreshVersion] = useState(0);

  useEffect(() => {
    if (!orderId || !bankDemo) return;
    let cancelled = false;
    setRemote({ state: "loading" });
    paymentsApi
      .getOrder(orderId, localOrder?.intent.route ?? providerParam ?? undefined)
      .then((data) => {
        if (!cancelled) setRemote({ state: "ok", data });
        if (bankDemo) void refreshBankOrder(orderId).catch(() => undefined);
      })
      .catch((e) => {
        if (!cancelled) {
          const message =
            e instanceof ApiError ? e.message : (e as Error).message;
          setRemote({ state: "error", message });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [orderId, refreshVersion, localOrder?.intent.route, providerParam]);

  const reconciled = remote.state === "ok" ? remote.data : undefined;

  function backToWallet() {
    if (localOrder) selectOrder(localOrder.order_id);
    navigate(localOrder ? "/?tab=timeline" : "/");
  }

  function reviewOrder() {
    if (localOrder) selectOrder(localOrder.order_id);
    navigate("/?tab=review");
  }

  const headline: Partial<Record<OrderStatus, MessageKey>> = {
    paid: "statusPaid",
    declined: "statusDeclined",
    expired: "statusExpired",
    refund_pending: "statusRefundPending",
    refunded: "statusRefunded",
    pending: "statusPending",
    awaiting_customer: "providerCheckoutOpen",
    creating: "statusCreating",
  };
  const confirmedPaid = reconciled?.status === "paid";
  const finalFailure = reconciled?.status === "declined" || reconciled?.status === "expired";
  const StatusIcon = confirmedPaid ? IconCheck : finalFailure ? IconX : IconReceipt;

  return (
    <main className="flex-1 w-full max-w-2xl mx-auto px-4 sm:px-6 py-10">
      <section className="card p-7 sm:p-9 relative overflow-hidden">
        <div className="absolute -top-20 -right-20 w-56 h-56 rounded-full bg-solana-purple-100 blur-3xl opacity-80" />

        <div className="relative flex flex-col items-center text-center">
          <div
            className={`w-20 h-20 rounded-full text-white flex items-center justify-center ring-8 ${confirmedPaid
              ? "bg-emerald-500 ring-emerald-50"
              : "bg-solana-purple ring-solana-purple-50"}`}
            aria-hidden
          >
            <StatusIcon width={34} height={34} />
          </div>

          <div className="mt-6 label !text-solana-purple-700">
            {t(remote.state === "loading" ? "checkingPaymentService" : "checkoutReturned")}
          </div>
          <h1 className="mt-2 text-2xl sm:text-3xl font-extrabold text-tbc-500 tracking-tight">
            {t((reconciled && headline[reconciled.status]) ?? "unverifiedCheckout")}
          </h1>

          {localOrder && (
            <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
              <div className="text-xl sm:text-2xl font-extrabold text-tbc-500 tabular tracking-tight whitespace-nowrap">
                {formatMinor(localOrder.intent.total_minor)}
              </div>
              <RoutePill route={localOrder.intent.route} offline={!bankDemo} />
            </div>
          )}

          <p className="mt-4 text-base text-tbc-400 font-medium max-w-md">
            {t("canceledDescription")}
          </p>
        </div>

        <dl className="relative mt-8 grid gap-3 sm:grid-cols-2">
          {orderId && <Field label={t("orderId")} value={orderId} mono />}
          {(reconciled?.order.line_items[0]?.name ??
            localOrder?.intent.items[0]?.name) && (
            <Field
              label={t("item")}
              value={
                (reconciled?.order.line_items[0]?.name ??
                  localOrder?.intent.items[0]?.name) as string
              }
            />
          )}
          {(reconciled?.order.merchant_id ?? localOrder?.agent_run?.selected_offer?.merchant_name ?? localOrder?.intent.merchant_id) && (
            <Field
              label={t("merchant")}
              value={
                (localOrder?.agent_run?.selected_offer?.merchant_name ??
                  merchantDisplayName(reconciled?.order.merchant_id ?? localOrder?.intent.merchant_id ?? "")) as string
              }
            />
          )}
          {reconciled && (
            <Field
              label={t("reconciledStatus")}
              value={paymentStatusLabel(reconciled.status, language)}
            />
          )}
          {reconciled?.provider_reference && (
            <Field
              label={t("providerReference")}
              value={reconciled.provider_reference}
              mono
            />
          )}
          {reason && (
            <Field label={t("reason")} value={reason === "user_abort" && language === "ka" ? t("userAbort") : reason} />
          )}

          {reconciled && (
            <div className="sm:col-span-2 rounded-xl bg-solana-purple-50 border border-solana-purple-200 px-4 py-3 text-sm text-solana-purple-700 font-semibold">
              {t(COPY[reconciled.status])}
            </div>
          )}
          {reconciled?.checkout_url &&
            ["awaiting_customer", "pending", "creating"].includes(
              reconciled.status
            ) && (
              <div className="sm:col-span-2 rounded-xl bg-tbc-50 border border-tbc-100 px-4 py-3">
                <div className="label">{t("resumeCheckout")}</div>
                <a
                  href={reconciled.checkout_url}
                  className="mt-1 inline-block text-sm text-tbc-500 font-semibold underline break-all"
                >
                  {t("resumeCheckout")}
                </a>
              </div>
            )}
          {remote.state === "error" && (
            <div className="sm:col-span-2 rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-xs text-red-700 font-semibold break-all">
              {remote.message}
            </div>
          )}
          {!orderId && !reason && (
            <div className="sm:col-span-2 rounded-xl bg-tbc-50 border border-tbc-100 px-4 py-3 text-sm text-tbc-400 font-medium">
              {t("missingCallbackOrder")}{" "}<span className="mono">?order_id=…</span>.
            </div>
          )}
        </dl>

        <div className="relative mt-8 flex items-center justify-center gap-3 flex-wrap">
          {bankDemo && orderId && (
            <button className="btn-ghost btn-lg" disabled={remote.state === "loading"}
              onClick={() => setRefreshVersion(version => version + 1)}>
              {t(remote.state === "loading" ? "refreshing" : "refreshPayments")}
            </button>
          )}
          <button className="btn-primary btn-lg" onClick={reviewOrder}>
            <IconReview width={16} height={16} />
            {t("reviewOrder")}
          </button>
          <button className="btn-ghost btn-lg" onClick={backToWallet}>
            <IconArrowLeft width={16} height={16} />
            {t("backToWallet")}
          </button>
        </div>
      </section>
    </main>
  );
}

function Field({
  label,
  value,
  mono,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="rounded-xl bg-tbc-50 border border-tbc-100 px-4 py-3">
      <dt className="label">{label}</dt>
      <dd
        className={`mt-1.5 text-base text-tbc-500 font-bold break-all ${
          mono ? "font-mono tabular !text-sm" : ""
        }`}
      >
        {value}
      </dd>
    </div>
  );
}
