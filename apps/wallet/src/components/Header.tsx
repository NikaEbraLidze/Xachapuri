import { useLanguage } from "../i18n";
import { useWallet } from "../store";
import { useGatekeeperStatus } from "../useGatekeeper";
import { usePaymentsStatus } from "../usePayments";
import { bankDemo } from "../bank";

export function Header() {
  const { language, setLanguage, t } = useLanguage();
  const revokedAt = useWallet((s) => s.mandate.revoked_at);
  const mandateId = useWallet((s) => s.mandate.mandate_id);
  const mandateVersion = useWallet((s) => s.mandate.version);
  const grantSaved = useWallet(s => s.grantSaved);
  const gatekeeper = useGatekeeperStatus();
  const payments = usePaymentsStatus();

  return (
    <header className="sticky top-0 z-20 border-b border-tbc-100 bg-tbc-50/85 backdrop-blur-xl">
      <div className="w-full max-w-[1120px] mx-auto px-4 sm:px-6 min-h-16 py-3 flex flex-wrap items-center gap-2 sm:gap-4">
        <div className="order-1 flex flex-1 sm:flex-none items-center gap-2.5 sm:gap-3 min-w-0">
          <Logo />
          <div className="leading-tight min-w-0">
            <div className="text-sm sm:text-base font-extrabold tracking-tight text-tbc-500 truncate">
              {t("walletName")}
            </div>
            <div className="hidden sm:block truncate text-xs text-tbc-400 font-medium">
              {t("walletSubtitle")}
            </div>
          </div>
        </div>

        <div className="order-4 sm:order-2 basis-full sm:basis-auto sm:ml-auto flex items-center gap-1.5 sm:gap-2">
          <span className={`pill ${bankDemo ? "bg-amber-50 text-amber-800 ring-1 ring-amber-300" : "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200"}`}>
            <span className="sm:hidden">{t(bankDemo ? "testModeCompact" : "offlineModeCompact")}</span>
            <span className="hidden sm:inline">{t(bankDemo ? "testMode" : "offlineReplayMode")}</span>
          </span>
          {revokedAt ? (
            <span className="pill bg-red-50 text-red-700 ring-1 ring-red-300">
              <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
              <span className="sr-only sm:not-sr-only">{t("mandateRevoked")}</span>
            </span>
          ) : (
            <span className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.8)]" />
              <span className="sr-only sm:not-sr-only">{t(bankDemo && !grantSaved ? "unsaved" : "mandateActive")}</span>
            </span>
          )}
        </div>

        <select
          aria-label={t("language")}
          value={language}
          onChange={(event) => setLanguage(event.target.value === "ka" ? "ka" : "en")}
          className="order-2 sm:order-3 shrink-0 rounded-lg border border-tbc-200 bg-white px-2 py-1.5 text-sm font-semibold text-tbc-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-tbc-400"
        >
          <option value="en" lang="en">English</option>
          <option value="ka" lang="ka">ქართული</option>
        </select>

        <details className="disclosure order-3 sm:order-4 relative shrink-0">
          <summary aria-label={t("serviceDetails")} className="cursor-pointer rounded-lg border border-tbc-200 bg-white px-3 py-1.5 text-sm font-bold focus-visible:outline focus-visible:outline-2 focus-visible:outline-tbc-400">
            <span aria-hidden="true">•••</span>
          </summary>
          <div className="absolute right-0 top-full mt-3 w-[min(320px,calc(100vw-2rem))] rounded-2xl border border-tbc-100 bg-white p-5 shadow-card-hover space-y-4">
            <div className="text-sm font-bold">{t("serviceDetails")}</div>
            <div className="flex flex-wrap gap-2"><GatekeeperChip status={gatekeeper} /><PaymentsChip status={payments} /></div>
            <div className="text-xs text-tbc-400 break-all">{t("mandate")} · {mandateId} · v{mandateVersion}</div>
            <div className="border-t border-tbc-100 pt-3 text-sm"><span className="font-bold">{t("reviewerName")}</span> · {t("reviewer")}</div>
          </div>
        </details>
      </div>
    </header>
  );
}

function GatekeeperChip({
  status,
}: {
  status: ReturnType<typeof useGatekeeperStatus>;
}) {
  const { t } = useLanguage();
  if (status.state === "loading") {
    return (
      <span className="pill bg-tbc-100 text-tbc-400 ring-1 ring-tbc-200">
        <span className="w-1.5 h-1.5 rounded-full bg-tbc-300 animate-pulse" />
        {t("gatekeeper")} · {t("checking")}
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
        {t("gatekeeper")} · {t("offline")}
      </span>
    );
  }
  const { mandate_backend, payment_provider, app_env } = status.profile;
  return (
    <span
      className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300"
      title={`${t("environment")} ${app_env} · ${t("checked")} ${status.checkedAt}`}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.8)]" />
      {t("gatekeeper")} · {mandate_backend} · {payment_provider}
    </span>
  );
}

function PaymentsChip({
  status,
}: {
  status: ReturnType<typeof usePaymentsStatus>;
}) {
  const { t } = useLanguage();
  if (status.state === "loading") {
    return (
      <span className="pill bg-tbc-100 text-tbc-400 ring-1 ring-tbc-200">
        <span className="w-1.5 h-1.5 rounded-full bg-tbc-300 animate-pulse" />
        {t("payments")} · {t("checking")}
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
        {t("payments")} · {t("offline")}
      </span>
    );
  }
  const provider =
    status.profile.payment_provider ?? status.profile.provider ?? "";
  return (
    <span
      className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300"
      title={`${t("checked")} ${status.checkedAt}`}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.8)]" />
      {t("payments")}{provider ? ` · ${provider}` : ""}
    </span>
  );
}

function Logo() {
  return (
    <div className="relative w-9 h-9 sm:w-10 sm:h-10 shrink-0">
      <div
        className="absolute inset-0 rounded-xl"
        style={{
          background:
            "linear-gradient(135deg, #0B389D 0%, #2F57AB 55%, #6581BF 115%)",
        }}
      />
      <div className="absolute inset-0 rounded-xl ring-1 ring-white/30" />
      <div className="absolute inset-0 flex items-center justify-center text-white font-extrabold text-base">
        G
      </div>
    </div>
  );
}
