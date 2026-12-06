import { useLanguage, type MessageKey } from "../i18n";
import { paymentStatusLabel } from "../statusLabels";
import { useEffect, useState } from "react";
import { getPendingCheckoutOrder, refreshBankOrder, selectOrder, useWallet } from "../store";
import { bankDemo } from "../bank";
import { merchantDisplayName } from "../displayNames";
import { formatMinor } from "../money";
import { IconArrowLeft, IconCheck, IconReceipt, IconX } from "../components/Icons";
import { RoutePill } from "../components/Badge";
import { InvoiceEvidencePanel } from "../components/InvoiceEvidencePanel";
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

const STATUS_COPY: Record<OrderStatus, { title: MessageKey; tone: "ok" | "wait" | "fail" }> = {
  creating: { title: "statusCreating", tone: "wait" },
  awaiting_customer: { title: "statusAwaiting", tone: "wait" },
  pending: { title: "statusPending", tone: "wait" },
  paid: { title: "statusPaid", tone: "ok" },
  declined: { title: "statusDeclined", tone: "fail" },
  expired: { title: "statusExpired", tone: "fail" },
  refund_pending: { title: "statusRefundPending", tone: "wait" },
  refunded: { title: "statusRefunded", tone: "wait" },
};

export function CheckoutSuccess() {
  const { language, t } = useLanguage();
  const query = useQuery();
  const orders = useWallet((s) => s.orders);

  const orderId = query.get("order_id") ?? getPendingCheckoutOrder();
  const providerParam = query.get("provider");
  const referenceParam = query.get("reference");
  const amountMinorParam = query.get("amount_minor");
  const queryInvoiceToken = query.get("invoice_token");
  const invoiceToken = queryInvoiceToken ?? (orderId
    ? window.sessionStorage.getItem(`gaia_invoice_token:${orderId}`)
    : null);

  const localOrder = orderId
    ? orders.find((o) => o.order_id === orderId)
    : undefined;

  const [remote, setRemote] = useState<RemoteState>({ state: "idle" });
  const [refreshVersion, setRefreshVersion] = useState(0);

  useEffect(() => {
    if (!queryInvoiceToken || !orderId) return;
    window.sessionStorage.setItem(`gaia_invoice_token:${orderId}`, queryInvoiceToken);
    const cleanUrl = new URL(window.location.href);
    cleanUrl.searchParams.delete("invoice_token");
    window.history.replaceState(window.history.state, "", cleanUrl);
  }, [orderId, queryInvoiceToken]);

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
  const copy = reconciled ? STATUS_COPY[reconciled.status] : undefined;

  const amountMinor =
    reconciled?.order.total_minor ??
    (amountMinorParam ? Number(amountMinorParam) : undefined) ??
    localOrder?.receipt?.amount_minor ??
    localOrder?.intent.total_minor;

  const route = (reconciled?.order.route ??
    localOrder?.intent.route ??
    (providerParam as "flitt" | "stripe" | "solana_devnet" | null) ??
    "flitt") as "flitt" | "stripe" | "solana_devnet";

  const reference =
    reconciled?.provider_reference ??
    referenceParam ??
    localOrder?.receipt?.provider_reference;

  function backToWallet() {
    if (localOrder) selectOrder(localOrder.order_id);
    navigate(localOrder ? "/?tab=timeline" : "/");
  }

  const simulated = !bankDemo && localOrder?.receipt;
  const tone = copy?.tone ?? "wait";
  const StatusIcon = tone === "ok" ? IconCheck : tone === "fail" ? IconX : IconReceipt;
  const iconBg =
    tone === "ok"
      ? "bg-emerald-500"
      : tone === "fail"
      ? "bg-red-500"
      : "bg-solana-purple";
  const iconRing =
    tone === "ok"
      ? "ring-emerald-50"
      : tone === "fail"
      ? "ring-red-50"
      : "ring-solana-purple-50";
  const iconShadow =
    tone === "ok"
      ? "shadow-[0_12px_32px_-8px_rgba(16,185,129,0.6)]"
      : tone === "fail"
      ? "shadow-[0_12px_32px_-8px_rgba(239,68,68,0.6)]"
      : "shadow-[0_12px_32px_-8px_rgba(153,69,255,0.6)]";
  const labelTone =
    tone === "ok"
      ? "!text-emerald-700"
      : tone === "fail"
      ? "!text-red-700"
      : "!text-solana-purple-700";

  return (
    <main className="flex-1 w-full max-w-2xl mx-auto px-4 sm:px-6 py-10">
      <section className="card p-7 sm:p-9 relative overflow-hidden">
        <div className="absolute -top-20 -right-20 w-56 h-56 rounded-full bg-emerald-100 blur-3xl opacity-80" />

        <div className="relative flex flex-col items-center text-center">
          <div
            className={`w-20 h-20 rounded-full text-white flex items-center justify-center ring-8 ${iconBg} ${iconRing} ${iconShadow}`}
            aria-hidden
          >
            <StatusIcon width={38} height={38} />
          </div>

          <div className={`mt-6 label ${labelTone}`}>
            {remote.state === "loading"
              ? t("checkingPaymentService")
              : t(copy?.title ?? (simulated ? "simulatedReceipt" : "unverifiedCheckout"))}
          </div>
          <h1 className="mt-2 text-2xl sm:text-3xl font-extrabold text-tbc-500 tracking-tight">
            {copy ? t(copy.title) : t(simulated ? "simulatedReceipt" : "unverifiedCheckout")}
          </h1>

          {amountMinor != null && (
            <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
              <div className="text-3xl sm:text-4xl font-extrabold text-tbc-500 tabular tracking-tight whitespace-nowrap">
                {formatMinor(amountMinor)}
              </div>
              <RoutePill route={route} offline={!bankDemo} />
            </div>
          )}

          <p className="mt-4 text-base text-tbc-400 font-medium max-w-md">
            {route === "solana_devnet" && <span className="block">Devnet test SPL tokens · GEL amount is a catalog equivalent.</span>}
            {remote.state === "ok"
              ? t("successVerified")
              : remote.state === "loading"
              ? t("successLoading")
              : simulated
              ? t("offlineReceiptHelp")
              : remote.state === "error"
              ? t("successUnreachable")
              : t("unverifiedCheckoutHelp")}
          </p>
        </div>

        <dl className="relative mt-8 grid gap-3 sm:grid-cols-2">
          {orderId && <Field label={t("orderId")} value={orderId} mono />}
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
          {reference && (
            <Field label={t("providerReference")} value={reference} mono />
          )}
          {reconciled?.updated_at && (
            <Field label={t("updatedAt")} value={reconciled.updated_at} mono />
          )}
          {reconciled?.checkout_url &&
            ["awaiting_customer", "pending", "creating"].includes(
              reconciled.status
            ) && (
              <div className="sm:col-span-2 rounded-xl bg-solana-purple-50 border border-solana-purple-200 px-4 py-3">
                <div className="label !text-solana-purple-700">
                  {t("providerCheckoutOpen")}
                </div>
                <a
                  href={reconciled.checkout_url}
                  className="mt-1 inline-block text-sm text-solana-purple-700 font-semibold underline break-all"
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
          {!orderId && !reference && (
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
          <button className="btn-primary btn-lg" onClick={backToWallet}>
            <IconArrowLeft width={16} height={16} />
            {t("backToWallet")}
          </button>
        </div>
      </section>
      {route !== "solana_devnet" && remote.state === "ok" && remote.data.status === "paid" && invoiceToken && (
        <InvoiceEvidencePanel order={remote.data} token={invoiceToken} />
      )}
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
