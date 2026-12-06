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
      <div className="w-full px-4 sm:px-6 xl:px-10 h-14 sm:h-16 flex items-center gap-2 sm:gap-5">
        <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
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

        <div className="hidden 2xl:flex items-center gap-2 ml-5 min-w-0">
          <span className="label">{t("mandate")}</span>
          <span className="mono !text-tbc-500 truncate">{mandateId}</span>
          <span className="pill bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200">
            v{mandateVersion}
          </span>
        </div>

        <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
          <span className={`pill ${bankDemo ? "bg-amber-50 text-amber-800 ring-1 ring-amber-300" : "bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200"}`}>
            {t(bankDemo ? "testMode" : "offlineReplayMode")}
          </span>
          <GatekeeperChip status={gatekeeper} />
          <PaymentsChip status={payments} />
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
          className="shrink-0 rounded-lg border border-tbc-200 bg-white px-2 py-1.5 text-sm font-semibold text-tbc-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-tbc-400"
        >
          <option value="en" lang="en">English</option>
          <option value="ka" lang="ka">ქართული</option>
        </select>

        <div className="hidden lg:flex items-center gap-2.5 pl-4 ml-2 border-l border-tbc-100">
          <div className="w-9 h-9 rounded-full bg-tbc-500 flex items-center justify-center text-white text-sm font-extrabold ring-2 ring-tbc-100">
            M
          </div>
          <div className="leading-tight">
            <div className="text-sm text-tbc-500 font-bold">{t("reviewerName")}</div>
            <div className="text-xs text-tbc-400 font-medium">{t("reviewer")}</div>
          </div>
        </div>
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
      <span className="hidden md:inline-flex pill bg-tbc-100 text-tbc-400 ring-1 ring-tbc-200">
        <span className="w-1.5 h-1.5 rounded-full bg-tbc-300 animate-pulse" />
        {t("gatekeeper")} · {t("checking")}
      </span>
    );
  }
  if (status.state === "offline") {
    return (
      <span
        className="hidden md:inline-flex pill bg-red-50 text-red-700 ring-1 ring-red-300"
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
      className="hidden md:inline-flex pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300"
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
      <span className="hidden lg:inline-flex pill bg-tbc-100 text-tbc-400 ring-1 ring-tbc-200">
        <span className="w-1.5 h-1.5 rounded-full bg-tbc-300 animate-pulse" />
        {t("payments")} · {t("checking")}
      </span>
    );
  }
  if (status.state === "offline") {
    return (
      <span
        className="hidden lg:inline-flex pill bg-red-50 text-red-700 ring-1 ring-red-300"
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
      className="hidden lg:inline-flex pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300"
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
