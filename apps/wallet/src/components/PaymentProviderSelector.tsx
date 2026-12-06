import { useEffect, useState } from "react";
import { api, type Profile } from "../api";
import { paymentsApi, type PaymentsProfile } from "../payments";
import { paymentRoutes, selectPaymentRoute, useSelectedPaymentRoute } from "../paymentSelection";
import type { PaymentRoute } from "../types";
import { useLanguage } from "../i18n";
import { bankDemo } from "../bank";

const names = { flitt: "Flitt / TBC", stripe: "Stripe", solana_devnet: "Solana Devnet" };
export function PaymentProviderSelector() {
  const { language, t } = useLanguage();
  const selected = useSelectedPaymentRoute();
  const [guard, setGuard] = useState<Profile>();
  const [profiles, setProfiles] = useState<Partial<Record<PaymentRoute, PaymentsProfile>>>({});
  const [error, setError] = useState("");
  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [guard, card, chain] = await Promise.all([
          api.profile(), paymentsApi.profile().catch(() => undefined),
          paymentsApi.profile("solana_devnet").catch(() => undefined),
        ]);
        if (cancelled) return;
        setGuard(guard); setProfiles({flitt:card, stripe:card, solana_devnet:chain}); setError("");
      } catch { if (!cancelled) setError(t("providerUnavailable")); }
    }
    void load(); const timer = setInterval(() => void load(), 10000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [language]);
  if (!bankDemo) return null;
  const value = selected ?? guard?.payment_provider ?? "flitt";
  function available(route: PaymentRoute) {
    const profile = profiles[route];
    return guard && profile?.mode === "sandbox" &&
      (guard.enabled_payment_providers ?? [guard.payment_provider]).includes(route) &&
      (profile.enabled_payment_providers ?? [profile.payment_provider]).includes(route);
  }
  const missing = profiles[value as PaymentRoute]?.missing;
  return <section className="card px-4 py-3 flex flex-wrap items-center justify-between gap-3">
    <div><label htmlFor="payment-provider" className="label">{t("payWith")}</label>
      <p className="mt-1 text-xs text-tbc-400">{t("providerSelectionHelp")}</p></div>
    <select id="payment-provider" value={value} disabled={!guard}
      className="rounded-lg border border-tbc-200 bg-white px-3 py-2 text-sm font-bold text-tbc-500"
      onChange={e => selectPaymentRoute(e.target.value as PaymentRoute)}>
      {paymentRoutes.map(route => <option key={route} value={route} disabled={!available(route)}>
        {names[route]}{!available(route) ? ` · ${t("providerUnavailable")}` : ""}
      </option>)}
    </select>
    {(error || !available(value as PaymentRoute) || missing?.length) &&
      <p role="status" className="w-full text-xs text-amber-800">{error || (missing?.length
        ? `${t("providerSetupNeeded")}: ${missing.join(", ")}` : t("providerUnavailable"))}</p>}
  </section>;
}
