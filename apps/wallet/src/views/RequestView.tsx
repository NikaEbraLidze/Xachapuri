import { useEffect, useState, type FormEvent } from "react";
import { retryPendingOrder, saveMandate, submitRequest, useWallet } from "../store";
import { formatMinor } from "../money";
import { IconRequest } from "../components/Icons";
import { useLanguage } from "../i18n";
import { bankDemo, demoGrant } from "../bank";
import { requests } from "../fixtures";
import { useSelectedPaymentRoute } from "../paymentSelection";

export function RequestView({ onSubmitted }: { onSubmitted: () => void }) {
  const { language, t } = useLanguage();
  const mandate = useWallet((s) => s.mandate);
  const saved = useWallet((s) => s.grantSaved);
  const selectedRoute = useSelectedPaymentRoute();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [pendingOrderId, setPendingOrderId] = useState<string>();
  useEffect(() => {
    if (!pendingOrderId) setError(undefined);
  }, [selectedRoute, pendingOrderId]);
  const active =
    (!bankDemo ||
      (saved && (!selectedRoute || mandate.allowed_routes?.includes(selectedRoute)))) &&
    !mandate.revoked_at &&
    Date.parse(mandate.expires_at) > Date.now();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!text.trim() || !active || busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(undefined);
    try {
      const result = await submitRequest(text.trim(), form.get("quote") === "revised");
      if (result.decisionError) {
        setPendingOrderId(result.orderId);
        setError(result.decisionError);
        return;
      }
      onSubmitted();
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  async function retryDecision() {
    if (!pendingOrderId || busy) return;
    setBusy(true);
    setError(undefined);
    try {
      await retryPendingOrder(pendingOrderId);
      setPendingOrderId(undefined);
      onSubmitted();
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  async function activateDefaultMandate() {
    if (busy) return;
    setBusy(true);
    setError(undefined);
    try {
      await saveMandate({
        max_order_minor: mandate.max_order_minor,
        allowed_merchants: mandate.allowed_merchants,
        allowed_skus: mandate.allowed_skus,
        expires_at: mandate.expires_at,
        daily_order_limit: mandate.daily_order_limit ?? demoGrant.daily_order_limit,
        daily_spend_limit_minor: mandate.daily_spend_limit_minor ?? demoGrant.daily_spend_limit_minor,
      });
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="relative overflow-hidden rounded-2xl border border-tbc-100 bg-white shadow-card">
      <div
        className="absolute inset-x-0 top-0 h-1"
        style={{
          background:
            "linear-gradient(90deg, #635BFF 0%, #533AFD 40%, #90E0FF 70%, #FFCB57 100%)",
        }}
      />
      <div className="absolute -right-20 -top-24 h-48 w-48 rounded-full bg-accent-100/70 blur-3xl pointer-events-none" />

      <div className="relative p-5 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 max-w-2xl">
            <div className="inline-flex items-center gap-2 rounded-full bg-accent-50 px-3 py-1 text-xs font-semibold tracking-wide text-accent-600 ring-1 ring-accent-100">
              <IconRequest width={14} height={14} />
              {t("shoppingRequestEyebrow")}
            </div>
            <h2 className="mt-3 text-2xl sm:text-3xl font-bold tracking-tight text-tbc-600">
              {t("newRequest")}
            </h2>
            <p className="mt-2 text-sm sm:text-base text-tbc-400 leading-relaxed">
              {t("shoppingRequestLead")}
            </p>
          </div>
          <div className="rounded-xl border border-tbc-100 bg-tbc-50 px-4 py-3 text-right shrink-0">
            <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-tbc-300">
              {t("mandateCap")}
            </div>
            <div className="mt-1 text-xl font-bold tabular text-tbc-600">
              {formatMinor(mandate.max_order_minor)}
            </div>
          </div>
        </div>

        <p className="mt-4 text-sm text-tbc-400 border-l-2 border-accent-200 pl-3">
          {t(bankDemo ? "bankTestModeNotice" : "replayModeNotice")}
        </p>

        <form onSubmit={submit} className="mt-6 space-y-5">
          <div>
            <label htmlFor="request-brief" className="label !text-tbc-400">
              {t("customerRequest")}
            </label>
            <p className="mt-1 text-xs text-tbc-300">{t("requestBriefHint")}</p>
            <textarea
              id="request-brief"
              rows={4}
              required
              maxLength={500}
              disabled={Boolean(pendingOrderId) || busy}
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder={t("requestBriefHint")}
              className="mt-2 block w-full rounded-xl border border-tbc-100 bg-tbc-50 px-4 py-3 text-sm sm:text-base text-tbc-500 placeholder:text-tbc-300 focus:outline-none focus:border-accent-400 focus:bg-white focus:ring-2 focus:ring-accent-100"
            />
            <button
              type="button"
              disabled={Boolean(pendingOrderId) || busy}
              className="mt-2 text-sm font-semibold text-accent-500 hover:text-accent-600 underline underline-offset-2"
              onClick={() => setText(language === "ka" ? requests[0].text_ka : requests[0].text_en)}
            >
              {t("useSampleRequest")}
            </button>
          </div>

          {!bankDemo && (
            <div>
              <label htmlFor="request-quote" className="label">
                {t("demoQuote")}
              </label>
              <select
                id="request-quote"
                name="quote"
                disabled={Boolean(pendingOrderId) || busy}
                className="input-bg mt-1 block w-full px-3 py-2"
              >
                <option value="original">{t("demoOriginal", { amount: formatMinor(13500) })}</option>
                <option value="revised">{t("demoRevised", { amount: formatMinor(16000) })}</option>
              </select>
            </div>
          )}

          {!active && (
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3">
              <p className="text-sm text-amber-900">{t("activeMandateRequired")}</p>
              {bankDemo && !mandate.revoked_at && (
                <button type="button" disabled={busy} className="btn-ghost" onClick={() => void activateDefaultMandate()}>
                  {t(busy ? "working" : "saveMandate")}
                </button>
              )}
            </div>
          )}

          {error && (
            <p role="alert" className="break-words text-sm text-red-700">
              {pendingOrderId ? t("requestDecisionPending") : t("requestFailed")} {error}
            </p>
          )}

          {pendingOrderId && (
            <div className="flex flex-wrap items-center gap-3">
              <span className="mono text-xs">{pendingOrderId}</span>
              <button type="button" disabled={busy} className="btn-primary" onClick={() => void retryDecision()}>
                {t(busy ? "working" : "retryDecision")}
              </button>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="submit"
              disabled={!active || busy || !text.trim() || Boolean(pendingOrderId)}
              className="btn-primary btn-lg"
            >
              {t(busy ? "working" : "submitRequest")}
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
