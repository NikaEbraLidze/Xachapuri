import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useLanguage } from "../i18n";
import { useWallet } from "../store";
import { useGatekeeperStatus } from "../useGatekeeper";
import { usePaymentsStatus } from "../usePayments";
import { bankDemo } from "../bank";
import { IconCard, IconFlask, IconMandate, IconShield } from "./Icons";

export function Header() {
  const { language, setLanguage, t } = useLanguage();
  const revokedAt = useWallet((s) => s.mandate.revoked_at);
  const mandateId = useWallet((s) => s.mandate.mandate_id);
  const mandateVersion = useWallet((s) => s.mandate.version);
  const grantSaved = useWallet((s) => s.grantSaved);
  const gatekeeper = useGatekeeperStatus();
  const payments = usePaymentsStatus();

  const modeLabel = t(bankDemo ? "testMode" : "offlineReplayMode");
  const mandateLabel = revokedAt
    ? t("mandateRevoked")
    : t(bankDemo && !grantSaved ? "unsaved" : "mandateActive");

  return (
    <header className="sticky top-0 z-20 border-b border-tbc-100 bg-white/90 backdrop-blur-xl">
      <div className="w-full px-4 sm:px-6 xl:px-10 h-14 sm:h-16 flex items-center gap-2 sm:gap-4">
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

        <div className="hidden 2xl:flex items-center gap-2 ml-4 min-w-0">
          <span className="label">{t("mandate")}</span>
          <span className="mono !text-tbc-500 truncate">{mandateId}</span>
          <span className="pill bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200">
            v{mandateVersion}
          </span>
        </div>

        <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
          <StatusIconChip
            title={modeLabel}
            className={
              bankDemo
                ? "bg-amber-50 text-amber-800 ring-amber-300"
                : "bg-tbc-100 text-tbc-500 ring-tbc-200"
            }
          >
            <IconFlask width={15} height={15} />
          </StatusIconChip>
          <GatekeeperChip status={gatekeeper} />
          <PaymentsChip status={payments} />
          <StatusIconChip
            title={mandateLabel}
            className={
              revokedAt
                ? "bg-red-50 text-red-700 ring-red-300"
                : "bg-emerald-50 text-emerald-700 ring-emerald-300"
            }
          >
            <span className="relative inline-flex">
              <IconMandate width={15} height={15} />
              <span
                className={`absolute -right-0.5 -top-0.5 w-1.5 h-1.5 rounded-full ${
                  revokedAt
                    ? "bg-red-500"
                    : "bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.8)]"
                }`}
              />
            </span>
          </StatusIconChip>
        </div>

        <select
          aria-label={t("language")}
          value={language}
          onChange={(event) => setLanguage(event.target.value === "ka" ? "ka" : "en")}
          className="shrink-0 rounded-lg border border-tbc-200 bg-white px-2 py-1.5 text-sm font-semibold text-tbc-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-tbc-400"
        >
          <option value="en" lang="en">
            English
          </option>
          <option value="ka" lang="ka">
            ქართული
          </option>
        </select>

        <div className="hidden lg:flex items-center gap-2.5 pl-3 ml-1 border-l border-tbc-100">
          <div className="w-9 h-9 rounded-full bg-accent-500 flex items-center justify-center text-white text-sm font-extrabold ring-2 ring-accent-100">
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

function StatusIconChip({
  title,
  className,
  children,
}: {
  title: string;
  className: string;
  children: ReactNode;
}) {
  const tipId = useId();
  const rootRef = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);

  useEffect(() => {
    if (!pinned) return;
    const onDoc = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) {
        setPinned(false);
        setOpen(false);
      }
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setPinned(false);
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [pinned]);

  return (
    <span
      ref={rootRef}
      className="relative inline-flex"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => {
        if (!pinned) setOpen(false);
      }}
    >
      <button
        type="button"
        aria-label={title}
        aria-describedby={open ? tipId : undefined}
        aria-expanded={open}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          if (!pinned) setOpen(false);
        }}
        onClick={() => {
          setPinned((value) => !value);
          setOpen(true);
        }}
        className={`inline-flex items-center justify-center w-8 h-8 rounded-full ring-1 shrink-0 transition hover:brightness-95 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-400 ${className}`}
      >
        {children}
      </button>
      {open && (
        <span id={tipId} role="tooltip" className="status-tip">
          {title}
        </span>
      )}
    </span>
  );
}

function GatekeeperChip({
  status,
}: {
  status: ReturnType<typeof useGatekeeperStatus>;
}) {
  const { t } = useLanguage();
  if (status.state === "loading") {
    const title = `${t("gatekeeper")} · ${t("checking")}`;
    return (
      <StatusIconChip title={title} className="bg-tbc-100 text-tbc-400 ring-tbc-200">
        <span className="relative inline-flex text-tbc-500">
          <IconShield width={15} height={15} />
          <span className="absolute -right-0.5 -top-0.5 w-1.5 h-1.5 rounded-full bg-tbc-300 animate-pulse" />
        </span>
      </StatusIconChip>
    );
  }
  if (status.state === "offline") {
    const title = status.error
      ? `${t("gatekeeper")} · ${t("offline")} · ${status.error}`
      : `${t("gatekeeper")} · ${t("offline")}`;
    return (
      <StatusIconChip title={title} className="bg-red-50 text-red-700 ring-red-300">
        <span className="relative inline-flex">
          <IconShield width={15} height={15} />
          <span className="absolute -right-0.5 -top-0.5 w-1.5 h-1.5 rounded-full bg-red-500" />
        </span>
      </StatusIconChip>
    );
  }
  const { mandate_backend, payment_provider, app_env } = status.profile;
  const title = `${t("gatekeeper")} · ${mandate_backend} · ${payment_provider} · ${t("environment")} ${app_env} · ${t("checked")} ${status.checkedAt}`;
  return (
    <StatusIconChip title={title} className="bg-emerald-50 text-emerald-700 ring-emerald-300">
      <span className="relative inline-flex">
        <IconShield width={15} height={15} />
        <span className="absolute -right-0.5 -top-0.5 w-1.5 h-1.5 rounded-full bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.8)]" />
      </span>
    </StatusIconChip>
  );
}

function PaymentsChip({
  status,
}: {
  status: ReturnType<typeof usePaymentsStatus>;
}) {
  const { t } = useLanguage();
  if (status.state === "loading") {
    const title = `${t("payments")} · ${t("checking")}`;
    return (
      <StatusIconChip title={title} className="bg-tbc-100 text-tbc-400 ring-tbc-200">
        <span className="relative inline-flex text-tbc-500">
          <IconCard width={15} height={15} />
          <span className="absolute -right-0.5 -top-0.5 w-1.5 h-1.5 rounded-full bg-tbc-300 animate-pulse" />
        </span>
      </StatusIconChip>
    );
  }
  if (status.state === "offline") {
    const title = status.error
      ? `${t("payments")} · ${t("offline")} · ${status.error}`
      : `${t("payments")} · ${t("offline")}`;
    return (
      <StatusIconChip title={title} className="bg-red-50 text-red-700 ring-red-300">
        <span className="relative inline-flex">
          <IconCard width={15} height={15} />
          <span className="absolute -right-0.5 -top-0.5 w-1.5 h-1.5 rounded-full bg-red-500" />
        </span>
      </StatusIconChip>
    );
  }
  const provider = status.profile.payment_provider ?? status.profile.provider ?? "";
  const title = `${t("payments")}${provider ? ` · ${provider}` : ""} · ${t("checked")} ${status.checkedAt}`;
  return (
    <StatusIconChip title={title} className="bg-emerald-50 text-emerald-700 ring-emerald-300">
      <span className="relative inline-flex">
        <IconCard width={15} height={15} />
        <span className="absolute -right-0.5 -top-0.5 w-1.5 h-1.5 rounded-full bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.8)]" />
      </span>
    </StatusIconChip>
  );
}

function Logo() {
  return (
    <div className="relative w-9 h-9 sm:w-10 sm:h-10 shrink-0">
      <div
        className="absolute inset-0 rounded-xl"
        style={{
          background:
            "linear-gradient(135deg, #0A2540 0%, #533AFD 55%, #635BFF 115%)",
        }}
      />
      <div className="absolute inset-0 rounded-xl ring-1 ring-white/30" />
      <div className="absolute inset-0 flex items-center justify-center text-white font-extrabold text-base">
        G
      </div>
    </div>
  );
}
