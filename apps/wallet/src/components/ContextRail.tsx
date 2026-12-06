import { useLanguage } from "../i18n";
import { useEffect, useState, type ReactNode } from "react";
import { checkoutAttempted, restoreMandate, revokeMandate, useWallet } from "../store";
import { formatMinor } from "../money";
import {
  IconChevronDown,
  IconMandate,
  IconReceipt,
  IconRequest,
  IconReview,
  IconRevoke,
  IconSearch,
  IconTimeline,
} from "./Icons";
import { useSolanaStatus } from "../useSolana";
import { usePaymentsStatus } from "../usePayments";
import { ApiError } from "../api";
import { solanaApi, type SolanaMandateStatus } from "../solana";
import { bankDemo } from "../bank";
import { merchantDisplayName } from "../displayNames";
import { RoutePill, StatePill } from "./Badge";

type RailTab = "customerRequest" | "timeline" | "review" | "mandate" | "audit" | "offerLadder";

export function ContextRail({ onNavigate }: { onNavigate: (tab: RailTab) => void }) {
  const { t } = useLanguage();
  const mandate = useWallet((s) => s.mandate);
  const orders = useWallet((s) => s.orders);
  const grantSaved = useWallet((s) => s.grantSaved);
  const revoked = !!mandate.revoked_at;

  const liveOrders = orders.filter((order) => !order.example);
  const paymentCalls = liveOrders.filter(checkoutAttempted).length;
  const awaitingReview = liveOrders.filter((o) => o.state === "awaiting_review").length;
  const authorized = liveOrders.filter(
    (o) => o.state === "authorized" || o.state === "offline_test_authorized"
  ).length;

  return (
    <div className="space-y-3">
      <ActiveOrderCard onNavigate={onNavigate} />

      <section className="card p-3">
        <div className="label px-1">{t("railJump")}</div>
        <div className="mt-2 grid grid-cols-2 gap-1.5">
          <JumpButton icon={<IconRequest width={14} height={14} />} label={t("tabCustomerRequest")} onClick={() => onNavigate("customerRequest")} />
          <JumpButton icon={<IconReview width={14} height={14} />} label={t("review")} onClick={() => onNavigate("review")} tone={awaitingReview ? "warn" : undefined} />
          <JumpButton icon={<IconTimeline width={14} height={14} />} label={t("timeline")} onClick={() => onNavigate("timeline")} />
          <JumpButton icon={<IconMandate width={14} height={14} />} label={t("mandate")} onClick={() => onNavigate("mandate")} />
        </div>
      </section>

      <RailSection id="mandate" title={t("mandate")} icon={<IconMandate width={15} height={15} />} defaultOpen badge={revoked ? t("revoked") : t(bankDemo && !grantSaved ? "unsaved" : "active")} badgeTone={revoked ? "danger" : "ok"}>
        <div className="pt-1">
          <div className="label">{t("maxPerOrder")}</div>
          <div className="mt-1 text-2xl font-extrabold text-tbc-500 tabular tracking-tight whitespace-nowrap">
            {formatMinor(mandate.max_order_minor, mandate.currency)}
          </div>
        </div>

        <dl className="mt-4 space-y-2.5 text-sm">
          <RowKV k={t("mandateId")} v={mandate.mandate_id} mono />
          <RowKV k={t("version")} v={`v${mandate.version}`} />
          <RowKV k={t("merchants")} v={mandate.allowed_merchants.map(merchantDisplayName).join(", ")} />
          <RowKV k={t("skus")} v={mandate.allowed_skus.join(", ")} mono />
          <RowKV k={t("expires")} v={mandate.expires_at} mono />
        </dl>

        {!bankDemo &&
          (revoked ? (
            <button className="btn-ghost mt-5 w-full justify-center" onClick={restoreMandate}>
              {t("restoreDemo")}
            </button>
          ) : (
            <button className="btn-danger mt-5 w-full justify-center" onClick={revokeMandate}>
              <IconRevoke width={15} height={15} />
              {t("revokeMandate")}
            </button>
          ))}
      </RailSection>

      <RailSection id="stats" title={t("liveStats")} defaultOpen>
        <div className="grid grid-cols-3 gap-2">
          <MiniStat label={t("checkoutAttempts")} value={paymentCalls} tone="accent" />
          <MiniStat label={t("toReview")} value={awaitingReview} tone={awaitingReview ? "warn" : undefined} />
          <MiniStat label={t(bankDemo ? "statsAuthorized" : "statsOfflineAuthorized")} value={authorized} />
        </div>
        <p className="mt-3 text-xs leading-relaxed text-tbc-400">
          {t(bankDemo ? "testServicesNote" : "replayNote")}
        </p>
      </RailSection>

      <PaymentsCard />

      <SolanaCard />
    </div>
  );
}

function ActiveOrderCard({ onNavigate }: { onNavigate: (tab: RailTab) => void }) {
  const { t } = useLanguage();
  const order = useWallet((s) => s.orders.find((o) => o.order_id === s.selectedOrderId));

  if (!order) {
    return (
      <section className="rounded-2xl border border-dashed border-tbc-200 bg-white px-4 py-4 shadow-sm">
        <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-tbc-300">
          {t("currentOrder")}
        </div>
        <p className="mt-2 text-sm font-semibold text-tbc-400">{t("noSelectedOrder")}</p>
        <button type="button" className="btn-ghost mt-3 w-full justify-center !py-2 !text-xs" onClick={() => onNavigate("audit")}>
          {t("audit")}
        </button>
      </section>
    );
  }

  const merchant =
    order.agent_run?.selected_offer?.merchant_name ??
    merchantDisplayName(order.intent.merchant_id);

  return (
    <section className="rounded-2xl border border-tbc-100 bg-gradient-to-br from-tbc-600 via-tbc-500 to-accent-500 text-white px-4 py-4 shadow-sm">
      <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-white/75">
        {t("currentOrder")}
      </div>
      <div className="mt-1 text-sm font-bold leading-snug">
        {order.intent.items[0]?.name}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <StatePill state={order.state} />
        <RoutePill route={order.intent.route} offline={!bankDemo} />
      </div>
      <div className="mt-2 text-xs text-white/85 truncate">{merchant}</div>
      <div className="mt-3 flex items-end justify-between gap-2">
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-white/70">
            {t("total")}
          </div>
          <div className="text-lg font-extrabold tabular tracking-tight">
            {formatMinor(order.intent.total_minor)}
          </div>
        </div>
      </div>
      <p className="mt-2 text-[11px] text-white/70">{t("railOrderHint")}</p>
      <div className="mt-3 grid grid-cols-2 gap-1.5">
        <button
          type="button"
          className="btn btn-white !rounded-full !py-2 !px-2 !text-xs"
          onClick={() => onNavigate("review")}
        >
          {t("openReview")}
        </button>
        <button
          type="button"
          className="btn btn-ghost-on-blue !rounded-full !py-2 !px-2 !text-xs"
          onClick={() => onNavigate("timeline")}
        >
          {t("openTimeline")}
        </button>
      </div>
    </section>
  );
}

function JumpButton({
  icon,
  label,
  onClick,
  tone,
}: {
  icon: ReactNode;
  label: string;
  onClick: () => void;
  tone?: "warn";
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-2 text-left text-xs font-semibold transition ${
        tone === "warn"
          ? "border-accent-200 bg-accent-50 text-accent-700 hover:bg-accent-100"
          : "border-tbc-100 bg-tbc-50 text-tbc-500 hover:border-accent-200 hover:bg-white"
      }`}
    >
      <span className="shrink-0 opacity-80">{icon}</span>
      <span className="truncate">{label}</span>
    </button>
  );
}

function RailSection({
  id,
  title,
  icon,
  badge,
  badgeTone,
  defaultOpen = true,
  children,
}: {
  id: string;
  title: string;
  icon?: ReactNode;
  badge?: string;
  badgeTone?: "ok" | "danger";
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const { t } = useLanguage();
  const storageKey = `gaia-rail-${id}`;
  const [open, setOpen] = useState(() => {
    try {
      const stored = localStorage.getItem(storageKey);
      if (stored === "0") return false;
      if (stored === "1") return true;
    } catch {
      // ignore
    }
    return defaultOpen;
  });

  useEffect(() => {
    try {
      localStorage.setItem(storageKey, open ? "1" : "0");
    } catch {
      // ignore
    }
  }, [open, storageKey]);

  return (
    <section className="card overflow-hidden">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={`rail-panel-${id}`}
        onClick={() => setOpen((value) => !value)}
        className="w-full flex items-center gap-2.5 px-4 py-3 text-left hover:bg-tbc-50/80 transition"
      >
        {icon && (
          <span className="w-8 h-8 rounded-xl bg-accent-50 text-accent-600 flex items-center justify-center shrink-0">
            {icon}
          </span>
        )}
        <span className="flex-1 min-w-0">
          <span className="label !normal-case !tracking-normal !text-tbc-500 !font-bold">{title}</span>
        </span>
        {badge && (
          <span
            className={`pill ${
              badgeTone === "danger"
                ? "bg-red-50 text-red-700 ring-1 ring-red-300"
                : "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300"
            }`}
          >
            {badge}
          </span>
        )}
        <IconChevronDown
          width={16}
          height={16}
          className={`text-tbc-300 shrink-0 transition-transform duration-150 ${open ? "rotate-180" : ""}`}
          aria-hidden
        />
        <span className="sr-only">{open ? t("collapseSection") : t("expandSection")}</span>
      </button>
      {open && (
        <div id={`rail-panel-${id}`} className="px-4 pb-4 border-t border-tbc-100 pt-3">
          {children}
        </div>
      )}
    </section>
  );
}

function PaymentsCard() {
  const { t } = useLanguage();
  const status = usePaymentsStatus();
  const provider =
    status.state === "online"
      ? status.profile.payment_provider ?? status.profile.provider
      : undefined;
  return (
    <RailSection
      id="payments"
      title={t("paymentsService")}
      icon={<IconReceipt width={15} height={15} />}
      defaultOpen={false}
      badge={
        status.state === "loading"
          ? t("checking")
          : status.state === "offline"
            ? t("offline")
            : t("online")
      }
      badgeTone={status.state === "offline" ? "danger" : "ok"}
    >
      <div className="space-y-2.5 text-sm">
        <RowKV k={t("base")} v="http://127.0.0.1:8010" mono />
        <RowKV k={t("provider")} v={provider ?? "—"} />
        {status.state === "online" && <RowKV k={t("checked")} v={status.checkedAt} mono />}
      </div>

      {status.state === "offline" && (
        <p className="mt-4 text-[11px] text-tbc-400 font-medium leading-snug">
          {t("startPayments")}
          <br />
          <span className="mono !text-tbc-500 break-all">
            uv run uvicorn services.payments.main:app --port 8010
          </span>
        </p>
      )}

      <p className="mt-3 text-[11px] leading-relaxed text-tbc-400">
        {t("walletReconciles")}{" "}
        <span className="mono !text-tbc-500">GET /v1/orders/&#123;id&#125;</span>
        {t("walletReconcilesNote")}
      </p>
    </RailSection>
  );
}

function SolanaCard() {
  const { t } = useLanguage();
  const status = useSolanaStatus();
  const [pda, setPda] = useState("");
  const [lookup, setLookup] = useState<
    | { state: "idle" }
    | { state: "loading" }
    | { state: "ok"; data: SolanaMandateStatus }
    | { state: "error"; message: string }
  >({ state: "idle" });

  async function doLookup(e: React.FormEvent) {
    e.preventDefault();
    const value = pda.trim();
    if (!value) return;
    setLookup({ state: "loading" });
    try {
      const data = await solanaApi.mandateStatus(value);
      setLookup({ state: "ok", data });
    } catch (err) {
      const message = err instanceof ApiError ? err.message : (err as Error).message;
      setLookup({ state: "error", message });
    }
  }

  return (
    <RailSection
      id="solana"
      title={t("solanaRoute")}
      defaultOpen={false}
      badge={
        status.state === "loading"
          ? t("checking")
          : status.state === "offline"
            ? t("adapterOffline")
            : t("adapterOnline")
      }
      badgeTone={status.state === "offline" ? "danger" : "ok"}
    >
      <div className="relative">
        <div className="absolute -top-10 -right-10 w-28 h-28 rounded-full bg-solana-purple-100 blur-3xl opacity-70 pointer-events-none" />
        <div className="relative">
          <div className="text-base text-tbc-500 font-extrabold">{t("programMandate")}</div>
          <p className="mt-1.5 text-xs text-tbc-400 leading-relaxed">{t("solanaDescription")}</p>

          {status.state === "online" && (
            <div className="mt-3 text-xs text-tbc-400 font-medium break-all">
              <span className="label !text-xs">rpc</span>{" "}
              <span className="mono !text-tbc-500">{status.health.rpc_url}</span>
            </div>
          )}

          <form onSubmit={doLookup} className="mt-4">
            <label className="label block mb-1.5">{t("mandatePda")}</label>
            <div className="relative">
              <IconSearch
                width={14}
                height={14}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-solana-purple-600 pointer-events-none"
              />
              <input
                type="text"
                value={pda}
                onChange={(e) => setPda(e.target.value)}
                placeholder={t("pdaPlaceholder")}
                className="w-full pl-9 pr-3 py-2 rounded-xl bg-white border border-solana-purple-200 font-mono tabular text-xs text-tbc-500 placeholder:text-tbc-300 focus:outline-none focus:border-solana-purple-500 focus:ring-2 focus:ring-solana-purple-200"
              />
            </div>
            <button
              type="submit"
              disabled={status.state !== "online" || !pda.trim() || lookup.state === "loading"}
              className="btn bg-solana-purple text-white hover:bg-solana-purple-600 disabled:opacity-40 disabled:pointer-events-none mt-2 w-full justify-center"
            >
              {lookup.state === "loading"
                ? t("fetchingOnChain")
                : status.state === "online"
                  ? t("fetchStatus")
                  : t("adapterOffline")}
            </button>
            {status.state === "offline" && (
              <p className="mt-2 text-[11px] text-tbc-400 font-medium leading-snug">
                {t("startSolana")}
                <br />
                <span className="mono !text-tbc-500 break-all">
                  uv run uvicorn solana.adapter.main:app --port 8005
                </span>
              </p>
            )}
          </form>

          {lookup.state === "error" && (
            <div className="mt-3 rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700 font-semibold break-all">
              {lookup.message}
            </div>
          )}

          {lookup.state === "ok" && <MandateReadout data={lookup.data} />}
        </div>
      </div>
    </RailSection>
  );
}

function MandateReadout({ data }: { data: SolanaMandateStatus }) {
  const { t } = useLanguage();
  const dailyPct =
    data.daily_limit_minor > 0
      ? Math.min(100, (data.spent_today_minor / data.daily_limit_minor) * 100)
      : 0;
  return (
    <div className="mt-4 rounded-xl border border-solana-purple-200 bg-white/70 p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="label">{t("onChain")}</div>
        {data.revoked ? (
          <span className="pill bg-red-50 text-red-700 ring-1 ring-red-300">{t("revoked")}</span>
        ) : (
          <span className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300">{t("active")}</span>
        )}
      </div>

      <div>
        <div className="flex items-center justify-between text-xs text-tbc-400 font-semibold">
          <span>{t("spentToday")}</span>
          <span className="tabular text-tbc-500">
            {formatMinor(data.spent_today_minor)} / {formatMinor(data.daily_limit_minor)}
          </span>
        </div>
        <div className="mt-1.5 h-2 rounded-full bg-tbc-100 overflow-hidden">
          <div className="h-full bg-solana-purple rounded-full" style={{ width: `${dailyPct}%` }} />
        </div>
      </div>

      <dl className="space-y-2 text-xs">
        <RowKV k={t("version")} v={`v${data.version}`} />
        <RowKV k={t("maxPerOrder")} v={formatMinor(data.max_order_minor)} />
        <RowKV k={t("merchant")} v={data.merchant} mono />
        <RowKV k={t("mint")} v={data.mint} mono />
        <RowKV k={t("executor")} v={data.executor} mono />
        <RowKV k={t("expires")} v={data.expires_at} mono />
        {data.revoked && data.revoked_at && <RowKV k={t("revokedAt")} v={data.revoked_at} mono />}
      </dl>
    </div>
  );
}

function RowKV({ k, v, mono }: { k: string; v: string; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="text-tbc-400 shrink-0 font-semibold">{k}</dt>
      <dd
        className={`text-right text-tbc-500 truncate font-semibold ${mono ? "font-mono tabular text-xs" : ""}`}
        title={v}
      >
        {v}
      </dd>
    </div>
  );
}

function MiniStat({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: "accent" | "warn";
}) {
  const toneClass =
    tone === "accent" ? "text-accent-600" : tone === "warn" ? "text-accent-700" : "text-tbc-500";
  const bgClass =
    tone === "warn" ? "bg-accent-50 border-accent-200" : "bg-tbc-50 border-tbc-100";
  return (
    <div className={`rounded-xl border px-2 py-2.5 text-center ${bgClass}`}>
      <div className={`text-xl font-extrabold tabular ${toneClass}`}>{value}</div>
      <div className="mt-1 text-[10px] font-bold uppercase tracking-wider text-tbc-400 leading-tight break-words">
        {label}
      </div>
    </div>
  );
}
