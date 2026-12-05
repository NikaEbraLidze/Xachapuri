import { useEffect, useState } from "react";
import { selectOrder, useWallet } from "../store";
import { formatMinor } from "../money";
import { IconArrowLeft, IconCheck } from "../components/Icons";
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

const STATUS_COPY: Record<OrderStatus, { title: string; tone: "ok" | "wait" | "fail" }> = {
  creating: { title: "Checkout being created", tone: "wait" },
  awaiting_customer: { title: "Waiting for you at the provider", tone: "wait" },
  pending: { title: "Payment is still settling", tone: "wait" },
  paid: { title: "Payment confirmed", tone: "ok" },
  declined: { title: "Payment was declined", tone: "fail" },
  expired: { title: "Checkout expired", tone: "fail" },
  refund_pending: { title: "Refund in progress", tone: "wait" },
  refunded: { title: "Refunded", tone: "wait" },
};

export function CheckoutSuccess() {
  const query = useQuery();
  const orders = useWallet((s) => s.orders);

  const orderId = query.get("order_id") ?? undefined;
  const providerParam = query.get("provider");
  const referenceParam = query.get("reference");
  const amountMinorParam = query.get("amount_minor");

  const localOrder = orderId
    ? orders.find((o) => o.order_id === orderId)
    : undefined;

  const [remote, setRemote] = useState<RemoteState>({ state: "idle" });

  useEffect(() => {
    if (!orderId) return;
    let cancelled = false;
    setRemote({ state: "loading" });
    paymentsApi
      .getOrder(orderId)
      .then((data) => {
        if (!cancelled) setRemote({ state: "ok", data });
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
  }, [orderId]);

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

  const itemName =
    reconciled?.order.line_items[0]?.name ?? localOrder?.intent.items[0]?.name;

  function backToWallet() {
    if (localOrder) selectOrder(localOrder.order_id);
    navigate("/");
  }

  const tone = copy?.tone ?? "ok";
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
            <IconCheck width={38} height={38} />
          </div>

          <div className={`mt-6 label ${labelTone}`}>
            {remote.state === "loading"
              ? "checking payment service"
              : copy
              ? copy.title.toLowerCase()
              : "payment complete"}
          </div>
          <h1 className="mt-2 text-2xl sm:text-3xl font-extrabold text-tbc-500 tracking-tight">
            {copy?.title ?? (itemName ? `${itemName} paid` : "Payment complete")}
          </h1>

          {amountMinor != null && (
            <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
              <div className="text-3xl sm:text-4xl font-extrabold text-tbc-500 tabular tracking-tight whitespace-nowrap">
                {formatMinor(amountMinor)}
              </div>
              <RoutePill route={route} />
            </div>
          )}

          <p className="mt-4 text-base text-tbc-400 font-medium max-w-md">
            {remote.state === "ok"
              ? "This status comes directly from the payments service — not the browser redirect."
              : remote.state === "loading"
              ? "Querying the payments service for the authoritative status…"
              : remote.state === "error"
              ? "Could not reach the payments service. Showing redirect-only information below."
              : "The payment adapter has recorded a receipt against this order."}
          </p>
        </div>

        <dl className="relative mt-8 grid gap-3 sm:grid-cols-2">
          {orderId && <Field label="Order ID" value={orderId} mono />}
          {(reconciled?.order.merchant_id ?? localOrder?.intent.merchant_id) && (
            <Field
              label="Merchant"
              value={
                (reconciled?.order.merchant_id ??
                  localOrder?.intent.merchant_id) as string
              }
            />
          )}
          {reconciled && (
            <Field
              label="Reconciled status"
              value={reconciled.status.replace(/_/g, " ")}
            />
          )}
          {reference && (
            <Field label="Provider reference" value={reference} mono />
          )}
          {reconciled?.updated_at && (
            <Field label="Updated at" value={reconciled.updated_at} mono />
          )}
          {reconciled?.checkout_url &&
            ["awaiting_customer", "pending", "creating"].includes(
              reconciled.status
            ) && (
              <div className="sm:col-span-2 rounded-xl bg-solana-purple-50 border border-solana-purple-200 px-4 py-3">
                <div className="label !text-solana-purple-700">
                  Provider checkout still open
                </div>
                <a
                  href={reconciled.checkout_url}
                  className="mt-1 inline-block text-sm text-solana-purple-700 font-semibold underline break-all"
                >
                  {reconciled.checkout_url}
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
              No order reference was supplied in the callback URL. The payment
              adapter should include <span className="mono">?order_id=…</span>.
            </div>
          )}
        </dl>

        <div className="relative mt-8 flex items-center justify-center gap-3 flex-wrap">
          <button className="btn-primary btn-lg" onClick={backToWallet}>
            <IconArrowLeft width={16} height={16} />
            Back to wallet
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
