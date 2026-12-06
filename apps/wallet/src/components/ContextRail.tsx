import { useLanguage } from "../i18n";
import { useState } from "react";
import { checkoutAttempted, restoreMandate, revokeMandate, useWallet } from "../store";
import { formatMinor } from "../money";
import { IconMandate, IconRevoke, IconSearch } from "./Icons";
import { useSolanaStatus } from "../useSolana";
import { usePaymentsStatus } from "../usePayments";
import { ApiError } from "../api";
import { solanaApi, type SolanaMandateStatus } from "../solana";
import { IconReceipt } from "./Icons";
import { bankDemo } from "../bank";
import { merchantDisplayName } from "../displayNames";

export function ContextRail() {
  const { t } = useLanguage();
  const mandate = useWallet((s) => s.mandate);
  const orders = useWallet((s) => s.orders);
  const grantSaved = useWallet(s => s.grantSaved);
  const revoked = !!mandate.revoked_at;

  const liveOrders = orders.filter(order => !order.example);
  const paymentCalls = liveOrders.filter(checkoutAttempted).length;
  const awaitingReview = liveOrders.filter(
    (o) => o.state === "awaiting_review"
  ).length;
  const authorized = liveOrders.filter((o) => o.state === "authorized" || o.state === "offline_test_authorized").length;

  return (
    <div className="space-y-6">
      <section className="card p-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-tbc-100 text-tbc-500 flex items-center justify-center">
              <IconMandate width={18} height={18} />
            </div>
            <div className="label">{t("mandate")}</div>
          </div>
          {revoked ? (
            <span className="pill bg-red-50 text-red-700 ring-1 ring-red-300">
              {t("revoked")}
            </span>
          ) : (
            <span className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300">
              {t(bankDemo && !grantSaved ? "unsaved" : "active")}
            </span>
          )}
        </div>

        <div className="mt-5">
          <div className="label">{t("maxPerOrder")}</div>
          <div className="mt-1.5 text-2xl font-extrabold text-tbc-500 tabular tracking-tight whitespace-nowrap">
            {formatMinor(mandate.max_order_minor, mandate.currency)}
          </div>
        </div>

        <dl className="mt-5 space-y-3 text-sm">
          <RowKV k={t("mandateId")} v={mandate.mandate_id} mono />
          <RowKV k={t("version")} v={`v${mandate.version}`} />
          <RowKV k={t("merchants")} v={mandate.allowed_merchants.map(merchantDisplayName).join(", ")} />
          <RowKV k={t("skus")} v={mandate.allowed_skus.join(", ")} mono />
          <RowKV k={t("expires")} v={mandate.expires_at} mono />
        </dl>

        {!bankDemo && (revoked ? (
          <button
            className="btn-ghost mt-6 w-full justify-center"
            onClick={restoreMandate}
          >
            {t("restoreDemo")}
          </button>
        ) : (
          <button
            className="btn-danger mt-6 w-full justify-center"
            onClick={revokeMandate}
          >
            <IconRevoke width={15} height={15} />
            {t("revokeMandate")}
          </button>
        ))}
      </section>

      <section className="card p-6">
        <div className="label">{t("liveStats")}</div>
        <div className="mt-3 grid grid-cols-3 gap-2.5">
          <MiniStat label={t("checkoutAttempts")} value={paymentCalls} tone="accent" />
          <MiniStat
            label={t("toReview")}
            value={awaitingReview}
            tone={awaitingReview ? "warn" : undefined}
          />
          <MiniStat label={t(bankDemo ? "statsAuthorized" : "statsOfflineAuthorized")} value={authorized} />
        </div>
        <p className="mt-4 text-sm leading-relaxed text-tbc-400">
          {t(bankDemo ? "testServicesNote" : "replayNote")}
        </p>
      </section>

      <PaymentsCard />

      <SolanaCard />
    </div>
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
    <section className="card p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="w-10 h-10 rounded-xl bg-tbc-100 text-tbc-500 flex items-center justify-center">
            <IconReceipt width={18} height={18} />
          </div>
          <div className="label">{t("paymentsService")}</div>
        </div>
        <StatusPill
          state={status.state === "online" ? "online" : status.state}
          errorHint={status.state === "offline" ? status.error : undefined}
        />
      </div>

      <div className="mt-4 space-y-2.5 text-sm">
        <RowKV k={t("base")} v="http://127.0.0.1:8010" mono />
        <RowKV k={t("provider")} v={provider ?? "—"} />
        {status.state === "online" && (
          <RowKV k={t("checked")} v={status.checkedAt} mono />
        )}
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
        {t("walletReconciles")}{" "}<span className="mono !text-tbc-500">GET /v1/orders/&#123;id&#125;</span>{t("walletReconcilesNote")}
      </p>
    </section>
  );
}

function StatusPill({
  state,
  errorHint,
}: {
  state: "loading" | "online" | "offline";
  errorHint?: string;
}) {
  const { t } = useLanguage();
  if (state === "loading") {
    return (
      <span className="pill bg-tbc-100 text-tbc-400 ring-1 ring-tbc-200">
        <span className="w-1.5 h-1.5 rounded-full bg-tbc-300 animate-pulse" />
        {t("checking")}
      </span>
    );
  }
  if (state === "offline") {
    return (
      <span
        className="pill bg-red-50 text-red-700 ring-1 ring-red-300"
        title={errorHint}
      >
        <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
        {t("offline")}
      </span>
    );
  }
  return (
    <span className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300">
      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.8)]" />
      {t("online")}
    </span>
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
      const message =
        err instanceof ApiError ? err.message : (err as Error).message;
      setLookup({ state: "error", message });
    }
  }

  return (
    <section className="card p-6 relative overflow-hidden">
      <div className="absolute -top-16 -right-16 w-44 h-44 rounded-full bg-solana-purple-100 blur-3xl opacity-80" />
      <div className="relative">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-solana-purple shadow-[0_0_10px_rgba(153,69,255,0.8)]" />
            <div className="label !text-solana-purple-700">{t("solanaRoute")}</div>
          </div>
          <AdapterPill status={status} />
        </div>

        <div className="mt-2 text-lg text-tbc-500 font-extrabold">
          {t("programMandate")}
        </div>
        <p className="mt-2 text-sm text-tbc-400 leading-relaxed">
          {t("solanaDescription")}
        </p>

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
            disabled={
              status.state !== "online" ||
              !pda.trim() ||
              lookup.state === "loading"
            }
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

        {lookup.state === "ok" && (
          <MandateReadout data={lookup.data} />
        )}
      </div>
    </section>
  );
}

function AdapterPill({
  status,
}: {
  status: ReturnType<typeof useSolanaStatus>;
}) {
  const { t } = useLanguage();
  if (status.state === "loading") {
    return (
      <span className="pill bg-tbc-100 text-tbc-400 ring-1 ring-tbc-200">
        <span className="w-1.5 h-1.5 rounded-full bg-tbc-300 animate-pulse" />
        {t("checking")}
      </span>
    );
  }
  if (status.state === "offline") {
    return (
      <span
        className="pill bg-red-50 text-red-700 ring-1 ring-red-300"
        title={status.error}
      >
        <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
        {t("adapterOffline")}
      </span>
    );
  }
  return (
    <span
      className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300"
      title={`${t("checked")} ${status.checkedAt}`}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.8)]" />
      {t("adapterOnline")}
    </span>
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
          <span className="pill bg-red-50 text-red-700 ring-1 ring-red-300">
            {t("revoked")}
          </span>
        ) : (
          <span className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300">
            {t("active")}
          </span>
        )}
      </div>

      <div>
        <div className="flex items-center justify-between text-xs text-tbc-400 font-semibold">
          <span>{t("spentToday")}</span>
          <span className="tabular text-tbc-500">
            {formatMinor(data.spent_today_minor)} /{" "}
            {formatMinor(data.daily_limit_minor)}
          </span>
        </div>
        <div className="mt-1.5 h-2 rounded-full bg-tbc-100 overflow-hidden">
          <div
            className="h-full bg-solana-purple rounded-full"
            style={{ width: `${dailyPct}%` }}
          />
        </div>
      </div>

      <dl className="space-y-2 text-xs">
        <RowKV k={t("version")} v={`v${data.version}`} />
        <RowKV k={t("maxPerOrder")} v={formatMinor(data.max_order_minor)} />
        <RowKV k={t("merchant")} v={data.merchant} mono />
        <RowKV k={t("mint")} v={data.mint} mono />
        <RowKV k={t("executor")} v={data.executor} mono />
        <RowKV k={t("expires")} v={data.expires_at} mono />
        {data.revoked && data.revoked_at && (
          <RowKV k={t("revokedAt")} v={data.revoked_at} mono />
        )}
      </dl>
    </div>
  );
}

function RowKV({ k, v, mono }: { k: string; v: string; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="text-tbc-400 shrink-0 font-semibold">{k}</dt>
      <dd
        className={`text-right text-tbc-500 truncate font-semibold ${
          mono ? "font-mono tabular text-xs" : ""
        }`}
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
    tone === "accent"
      ? "text-tbc-500"
      : tone === "warn"
      ? "text-solana-purple-700"
      : "text-tbc-500";
  const bgClass =
    tone === "warn"
      ? "bg-solana-purple-50 border-solana-purple-200"
      : "bg-tbc-50 border-tbc-100";
  return (
    <div className={`rounded-xl border px-2 py-3 text-center ${bgClass}`}>
      <div className={`text-2xl font-extrabold tabular ${toneClass}`}>
        {value}
      </div>
      <div className="mt-1 text-[10px] font-bold uppercase tracking-wider text-tbc-400 leading-tight break-words">
        {label}
      </div>
    </div>
  );
}
