import { Disclosure } from "./Disclosure";
import { useLanguage } from "../i18n";
import { approveReview, canCheckout, canReview, completePayment, rejectReview, useWallet } from "../store";
import { bankDemo } from "../bank";
import { formatMinor } from "../money";
import { RoutePill, StatePill } from "./Badge";
import { IconReceipt, IconReview } from "./Icons";
import { merchantDisplayName } from "../displayNames";

export function HeroOrder() {
  const { language, t } = useLanguage();
  const order = useWallet((s) =>
    s.orders.find((o) => o.order_id === s.selectedOrderId)
  );
  const request = useWallet((s) => s.requests.find(r => r.request_id === order?.request_id));
  const mandate = useWallet(s => s.mandate);
  if (!order) return null;

  const awaitingReview = canReview(order, mandate);
  const canPay = canCheckout(order, mandate);

  return (
    <section
      className="relative rounded-3xl overflow-hidden text-white shadow-hero"
      style={{
        background:
          "linear-gradient(135deg, #0B389D 0%, #2F57AB 55%, #6581BF 115%)",
      }}
    >
      <div className="absolute inset-0 pointer-events-none bg-[radial-gradient(60%_60%_at_100%_0%,rgba(255,255,255,0.22),transparent_60%)]" />
      <div className="absolute inset-0 pointer-events-none bg-[radial-gradient(60%_60%_at_0%_100%,rgba(255,255,255,0.15),transparent_60%)]" />

      <div className="relative p-5 sm:p-6 flex flex-col gap-3">
        <div className="flex items-start justify-between gap-4 sm:gap-5 flex-wrap">
          <div className="min-w-0 max-w-full">
            <div className="text-[10px] sm:text-[11px] font-bold uppercase tracking-[0.18em] text-white/80">
              {t("currentOrder")}
            </div>
            <h2 className="mt-2 text-xl sm:text-2xl md:text-3xl font-extrabold tracking-tight">
              {order.intent.items[0]?.name}
            </h2>
          </div>
          <div className="max-w-full text-right shrink-0">
            <div className="text-[10px] sm:text-[11px] font-bold uppercase tracking-[0.18em] text-white/80">
              {t("total")}
            </div>
            <div className="mt-1 text-2xl sm:text-3xl md:text-4xl font-extrabold tabular tracking-tight whitespace-nowrap">
              {formatMinor(order.intent.total_minor)}
            </div>
            <div className="mt-2 flex justify-end gap-1.5 flex-wrap">
              <StatePill state={order.state} />
              <RoutePill route={order.intent.route} offline={!bankDemo} />
            </div>
          </div>
        </div>

        <Disclosure title={t("orderDetails")} className="border-t border-white/20 text-white">
          <div className="font-mono tabular text-xs text-white/80 mt-1.5 truncate">
            {order.order_id} · {t("quote")}{" "}{order.intent.quote_id}
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 md:grid-cols-3">
            <HeroField
              label={t("customerAsked")}
              value={request?.text ?? (language === "ka" ? request?.text_ka : request?.text_en) ?? "—"}
              sub={language === "en" && !request?.text ? request?.text_ka : undefined}
            />
            <HeroField
              label={t("merchant")}
              value={order.agent_run?.selected_offer?.merchant_name ?? merchantDisplayName(order.intent.merchant_id)}
              sub={order.intent.items[0]?.sku ? `SKU ${order.intent.items[0].sku}` : undefined}
            />
            <HeroField
              label={t("mandateCap")}
              value={formatMinor(order.mandate.max_order_minor)}
              sub={`v${order.mandate.version} · ${order.mandate.mandate_id}`}
            />
          </div>
        </Disclosure>

        {!bankDemo && <div className="flex items-center gap-2 flex-wrap pt-1">
          {awaitingReview && (
            <>
              <button
                className="btn btn-lg btn-white"
                onClick={() => approveReview(order.order_id)}
              >
                <IconReview width={16} height={16} />
                {t("approve")}
              </button>
              <button
                className="btn btn-lg btn-ghost-on-blue"
                onClick={() => rejectReview(order.order_id)}
              >
                {t("reject")}
              </button>
            </>
          )}
          {canPay && (
            <button
              className="btn btn-lg btn-white"
              onClick={() => completePayment(order.order_id)}
            >
              <IconReceipt width={16} height={16} />
              {t("simulateReceipt")}
            </button>
          )}
          {!awaitingReview && !canPay && (
            <span className="text-sm text-white/90 font-medium">
              {t("noAction")}
            </span>
          )}
        </div>}
      </div>
    </section>
  );
}

function HeroField({
  label,
  value,
  sub,
}: {
  label: string;
  value: string;
  sub?: string;
}) {
  return (
    <div className="rounded-2xl bg-white/12 border border-white/25 px-4 py-3 backdrop-blur-sm">
      <div className="text-[10px] font-bold uppercase tracking-[0.14em] text-white/80">
        {label}
      </div>
      <div className="mt-1 text-sm font-semibold text-white leading-snug">
        {value}
      </div>
      {sub && <div className="mt-0.5 text-xs text-white/80">{sub}</div>}
    </div>
  );
}
