import { useEffect, useState } from "react";
import { selectOrder, useWallet } from "../store";
import { formatMinor } from "../money";
import { IconArrowLeft, IconReview, IconX } from "../components/Icons";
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

const COPY: Partial<Record<OrderStatus, string>> = {
  creating: "The provider is still creating the checkout.",
  awaiting_customer: "You left the provider page. The checkout is still open.",
  pending: "The provider has not finalized the payment yet.",
  paid: "The provider actually settled the payment. Mark it paid on the Timeline.",
  declined: "The provider declined the payment.",
  expired: "The checkout window expired.",
  refund_pending: "A refund is in progress.",
  refunded: "The order was refunded.",
};

export function CheckoutCancel() {
  const query = useQuery();
  const orders = useWallet((s) => s.orders);

  const orderId = query.get("order_id") ?? undefined;
  const reason = query.get("reason");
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

  function backToWallet() {
    if (localOrder) selectOrder(localOrder.order_id);
    navigate("/");
  }

  function reviewOrder() {
    if (localOrder) selectOrder(localOrder.order_id);
    navigate("/");
  }

  return (
    <main className="flex-1 w-full max-w-2xl mx-auto px-4 sm:px-6 py-10">
      <section className="card p-7 sm:p-9 relative overflow-hidden">
        <div className="absolute -top-20 -right-20 w-56 h-56 rounded-full bg-solana-purple-100 blur-3xl opacity-80" />

        <div className="relative flex flex-col items-center text-center">
          <div
            className="w-20 h-20 rounded-full bg-solana-purple text-white flex items-center justify-center shadow-[0_12px_32px_-8px_rgba(153,69,255,0.55)] ring-8 ring-solana-purple-50"
            aria-hidden
          >
            <IconX width={34} height={34} />
          </div>

          <div className="mt-6 label !text-solana-purple-700">
            {remote.state === "loading" ? "checking payment service" : "checkout canceled"}
          </div>
          <h1 className="mt-2 text-2xl sm:text-3xl font-extrabold text-tbc-500 tracking-tight">
            No payment was taken
          </h1>

          {localOrder && (
            <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
              <div className="text-xl sm:text-2xl font-extrabold text-tbc-500 tabular tracking-tight whitespace-nowrap">
                {formatMinor(localOrder.intent.total_minor)}
              </div>
              <RoutePill route={localOrder.intent.route} />
            </div>
          )}

          <p className="mt-4 text-base text-tbc-400 font-medium max-w-md">
            You returned from the provider without finishing checkout. The
            browser redirect is not the authoritative answer — the real status
            is below.
          </p>
        </div>

        <dl className="relative mt-8 grid gap-3 sm:grid-cols-2">
          {orderId && <Field label="Order ID" value={orderId} mono />}
          {(reconciled?.order.line_items[0]?.name ??
            localOrder?.intent.items[0]?.name) && (
            <Field
              label="Item"
              value={
                (reconciled?.order.line_items[0]?.name ??
                  localOrder?.intent.items[0]?.name) as string
              }
            />
          )}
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
          {reconciled?.provider_reference && (
            <Field
              label="Provider reference"
              value={reconciled.provider_reference}
              mono
            />
          )}
          {reason && <Field label="Reason" value={reason} />}

          {reconciled && COPY[reconciled.status] && (
            <div className="sm:col-span-2 rounded-xl bg-solana-purple-50 border border-solana-purple-200 px-4 py-3 text-sm text-solana-purple-700 font-semibold">
              {COPY[reconciled.status]}
            </div>
          )}
          {reconciled?.checkout_url &&
            ["awaiting_customer", "pending", "creating"].includes(
              reconciled.status
            ) && (
              <div className="sm:col-span-2 rounded-xl bg-tbc-50 border border-tbc-100 px-4 py-3">
                <div className="label">Resume checkout</div>
                <a
                  href={reconciled.checkout_url}
                  className="mt-1 inline-block text-sm text-tbc-500 font-semibold underline break-all"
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
          {!orderId && !reason && (
            <div className="sm:col-span-2 rounded-xl bg-tbc-50 border border-tbc-100 px-4 py-3 text-sm text-tbc-400 font-medium">
              No order reference was supplied in the callback URL. The payment
              adapter should include <span className="mono">?order_id=…</span>.
            </div>
          )}
        </dl>

        <div className="relative mt-8 flex items-center justify-center gap-3 flex-wrap">
          <button className="btn-primary btn-lg" onClick={reviewOrder}>
            <IconReview width={16} height={16} />
            Review the order
          </button>
          <button className="btn-ghost btn-lg" onClick={backToWallet}>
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
