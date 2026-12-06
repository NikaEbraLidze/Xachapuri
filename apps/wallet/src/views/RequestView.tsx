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
  const mandate = useWallet(s => s.mandate);
  const saved = useWallet(s => s.grantSaved);
  const selectedRoute = useSelectedPaymentRoute();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [pendingOrderId, setPendingOrderId] = useState<string>();
  useEffect(() => { if (!pendingOrderId) setError(undefined); }, [selectedRoute, pendingOrderId]);
  const active = (!bankDemo || (saved && (!selectedRoute || mandate.allowed_routes?.includes(selectedRoute)))) && !mandate.revoked_at && Date.parse(mandate.expires_at) > Date.now();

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
    <section className="card p-5 sm:p-7">
      <h2 className="flex items-center gap-2 text-xl font-extrabold">
        <IconRequest width={20} height={20} /> {t("newRequest")}
      </h2>
      <p className="mt-2 text-sm text-tbc-400">{t(bankDemo ? "bankTestModeNotice" : "replayModeNotice")}</p>
      <form onSubmit={submit} className="mt-5 space-y-4">
        <div>
          <label htmlFor="request-brief" className="label">{t("customerRequest")}</label>
          <textarea id="request-brief" rows={3} required maxLength={500}
            disabled={Boolean(pendingOrderId) || busy}
            value={text} onChange={event => setText(event.target.value)}
            className="input-bg mt-1 block w-full px-3 py-2" />
          <button type="button" disabled={Boolean(pendingOrderId) || busy} className="mt-2 text-sm font-semibold underline"
            onClick={() => setText(language === "ka" ? requests[0].text_ka : requests[0].text_en)}>
            {t("useSampleRequest")}
          </button>
        </div>
        {!bankDemo && <div>
          <label htmlFor="request-quote" className="label">{t("demoQuote")}</label>
          <select id="request-quote" name="quote" disabled={Boolean(pendingOrderId) || busy} className="input-bg mt-1 block w-full px-3 py-2">
            <option value="original">{t("demoOriginal", { amount: formatMinor(13500) })}</option>
            <option value="revised">{t("demoRevised", { amount: formatMinor(16000) })}</option>
          </select>
        </div>}
        <p className="text-sm font-semibold">{t("mandateCap")} · {formatMinor(mandate.max_order_minor)}</p>
        {!active && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="text-sm text-tbc-400">{t("activeMandateRequired")}</p>
            {bankDemo && !mandate.revoked_at && (
              <button type="button" disabled={busy} className="btn-ghost" onClick={() => void activateDefaultMandate()}>
                {t(busy ? "working" : "saveMandate")}
              </button>
            )}
          </div>
        )}
        {error && <p role="alert" className="break-words text-sm text-red-700">{pendingOrderId ? t("requestDecisionPending") : t("requestFailed")} {error}</p>}
        {pendingOrderId && (
          <div className="flex flex-wrap items-center gap-3">
            <span className="mono text-xs">{pendingOrderId}</span>
            <button type="button" disabled={busy} className="btn-primary" onClick={() => void retryDecision()}>
              {t(busy ? "working" : "retryDecision")}
            </button>
          </div>
        )}
        <button type="submit" disabled={!active || busy || !text.trim() || Boolean(pendingOrderId)} className="btn-primary">
          {t(busy ? "working" : "submitRequest")}
        </button>
      </form>
    </section>
  );
}
