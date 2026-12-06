import { useLanguage } from "../i18n";
import { checkoutAttempted, selectOrder, useWallet } from "../store";
import { formatMinor } from "../money";
import { DecisionPill, RoutePill, StatePill } from "../components/Badge";
import { IconAudit } from "../components/Icons";
import type { Order } from "../types";
import { bankDemo } from "../bank";

export function AuditView({ onOpenTimeline }: { onOpenTimeline: () => void }) {
  const { t } = useLanguage();
  const orders = useWallet((s) => s.orders);
  const paymentCalls = orders.filter(checkoutAttempted).length;
  const blocked = orders.filter(
    (o) => o.state === "rejected_by_customer" || o.state === "blocked"
  );

  return (
    <section className="card p-5 sm:p-6 md:p-7">
      <div className="flex items-start gap-3">
        <div className="w-11 h-11 rounded-2xl bg-tbc-100 text-tbc-500 flex items-center justify-center shrink-0">
          <IconAudit width={20} height={20} />
        </div>
        <div className="min-w-0">
          <div className="label">{t("bankAudit")}</div>
          <h2 className="mt-1 text-lg sm:text-xl font-extrabold text-tbc-500">
            {t("reviewerSummary")}
          </h2>
        </div>
      </div>

      <div className="mt-5 grid grid-cols-2 sm:flex sm:flex-wrap gap-2.5">
        <Stat
          label={t("checkoutAttempts")}
          value={paymentCalls.toString()}
          tone={paymentCalls === 0 ? "ok" : "accent"}
        />
        <Stat label={t("blocked")} value={blocked.length.toString()} />
      </div>

      {/* Mobile: card list */}
      <ul className="mt-5 sm:hidden space-y-2.5">
        {orders.map((o) => (
          <OrderRowCard key={o.order_id} order={o} onOpenTimeline={onOpenTimeline} />
        ))}
      </ul>

      {/* Desktop: table */}
      <div className="hidden sm:block mt-6 overflow-x-auto scroll-pane rounded-xl border border-tbc-100">
        <table className="min-w-full text-sm">
          <thead className="bg-tbc-50 text-tbc-400">
            <tr>
              <Th>{t("order")}</Th>
              <Th>{t("merchant")}</Th>
              <Th>{t("total")}</Th>
              <Th>{t("route")}</Th>
              <Th>{t("decision")}</Th>
              <Th>{t("state")}</Th>
              <Th>{t("receipt")}</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-tbc-100 bg-white">
            {orders.map((o) => (
              <tr key={o.order_id} className="hover:bg-tbc-50/70">
                <Td>
                  <OrderLink order={o} onOpenTimeline={onOpenTimeline} />
                  <div className="mt-1 text-xs">{o.intent.items.map(item => item.name).join(", ")}</div>
                </Td>
                <Td>{o.intent.merchant_id}</Td>
                <Td className="tabular font-extrabold whitespace-nowrap">
                  {formatMinor(o.intent.total_minor)}
                </Td>
                <Td>
                  <RoutePill route={o.intent.route} offline={!bankDemo} />
                </Td>
                <Td>
                  <DecisionPill outcome={o.decision?.outcome} />
                  {o.decision?.reason_codes.length ? (
                    <div className="mono mt-1">{o.decision.reason_codes.join(", ")}</div>
                  ) : null}
                </Td>
                <Td>
                  <StatePill state={o.state} example={o.example} />
                </Td>
                <Td mono>{o.receipt?.provider_reference ?? "—"}</Td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="mt-4 text-sm text-tbc-400 leading-relaxed font-medium">
        {t("auditDescription")}
      </p>
    </section>
  );
}

function OrderRowCard({ order, onOpenTimeline }: { order: Order; onOpenTimeline: () => void }) {
  const { t } = useLanguage();
  return (
    <li className="rounded-xl border border-tbc-100 bg-tbc-50/60 p-3">
      <div className="flex items-center justify-between gap-2">
        <OrderLink order={order} onOpenTimeline={onOpenTimeline} />
        <StatePill state={order.state} example={order.example} />
      </div>
      <div className="mt-1 text-xs">{order.intent.items.map(item => item.name).join(", ")}</div>
      <div className="mt-1.5 flex items-center justify-between gap-2">
        <span className="text-sm text-tbc-500 font-bold truncate">
          {order.intent.merchant_id}
        </span>
        <span className="text-base text-tbc-500 tabular font-extrabold whitespace-nowrap">
          {formatMinor(order.intent.total_minor)}
        </span>
      </div>
      <div className="mt-2 flex items-center justify-between gap-2 flex-wrap">
        <RoutePill route={order.intent.route} offline={!bankDemo} />
        <DecisionPill outcome={order.decision?.outcome} />
      </div>
      {order.decision?.reason_codes.length ? (
        <div className="mono mt-1 break-words">{order.decision.reason_codes.join(", ")}</div>
      ) : null}
      <div className="mt-2 flex items-center justify-between gap-2">
        <span className="label">{t("receipt")}</span>
        <span className="mono !text-tbc-500 truncate">
          {order.receipt?.provider_reference ?? "—"}
        </span>
      </div>
    </li>
  );
}

function OrderLink({ order, onOpenTimeline }: { order: Order; onOpenTimeline: () => void }) {
  return (
    <button type="button" className="mono min-w-0 max-w-full truncate text-left underline"
      title={order.order_id}
      onClick={() => { selectOrder(order.order_id); onOpenTimeline(); }}>
      {order.order_id}
    </button>
  );
}

function Th({ children }: { children: React.ReactNode }) {
  return (
    <th className="label text-left px-4 py-3 !text-tbc-400">{children}</th>
  );
}

function Td({
  children,
  mono,
  className,
}: {
  children: React.ReactNode;
  mono?: boolean;
  className?: string;
}) {
  return (
    <td
      className={`px-4 py-3 align-middle text-tbc-500 font-semibold ${
        mono ? "font-mono tabular text-sm" : ""
      } ${className ?? ""}`}
    >
      {children}
    </td>
  );
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "ok" | "accent";
}) {
  const toneClass =
    tone === "ok"
      ? "text-emerald-700"
      : tone === "accent"
      ? "text-tbc-500"
      : "text-tbc-500";
  const bgClass =
    tone === "ok" ? "bg-emerald-50 border-emerald-200" : "bg-tbc-50 border-tbc-100";
  return (
    <div
      className={`rounded-xl border px-4 py-3 sm:min-w-[128px] min-w-0 ${bgClass}`}
    >
      <div className="text-[10px] font-bold uppercase tracking-wider text-tbc-400 leading-tight">
        {label}
      </div>
      <div className={`mt-1 text-2xl font-extrabold tabular ${toneClass}`}>
        {value}
      </div>
    </div>
  );
}
