import { useState, type FormEvent } from "react";
import { submitRequest, useWallet } from "../store";
import { formatMinor } from "../money";
import { IconRequest } from "../components/Icons";
import { useLanguage } from "../i18n";
import { bankDemo } from "../bank";
import { requests } from "../fixtures";

export function RequestView({ onSubmitted }: { onSubmitted: () => void }) {
  const { language, t } = useLanguage();
  const mandate = useWallet(s => s.mandate);
  const saved = useWallet(s => s.grantSaved);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const active = (!bankDemo || saved) && !mandate.revoked_at && Date.parse(mandate.expires_at) > Date.now();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!text.trim() || !active || busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(undefined);
    try {
      await submitRequest(text.trim(), form.get("quote") === "revised");
      onSubmitted();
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
      <p className="mt-2 text-sm text-tbc-400">{t("demoCatalogNotice")}</p>
      <form onSubmit={submit} className="mt-5 space-y-4">
        <div>
          <label htmlFor="request-brief" className="label">{t("customerRequest")}</label>
          <textarea id="request-brief" rows={3} required maxLength={500}
            value={text} onChange={event => setText(event.target.value)}
            className="input-bg mt-1 block w-full px-3 py-2" />
          <button type="button" className="mt-2 text-sm font-semibold underline"
            onClick={() => setText(language === "ka" ? requests[0].text_ka : requests[0].text_en)}>
            {t("useSampleRequest")}
          </button>
        </div>
        <div>
          <label htmlFor="request-quote" className="label">{t("demoQuote")}</label>
          <select id="request-quote" name="quote" className="input-bg mt-1 block w-full px-3 py-2">
            <option value="original">{t("demoOriginal", { amount: formatMinor(13500) })}</option>
            <option value="revised">{t("demoRevised", { amount: formatMinor(16000) })}</option>
          </select>
        </div>
        <p className="text-sm font-semibold">{t("mandateCap")} · {formatMinor(mandate.max_order_minor)}</p>
        {!active && <p className="text-sm text-tbc-400">{t("activeMandateRequired")}</p>}
        {error && <p role="alert" className="break-words text-sm text-red-700">{t("requestFailed")} {error}</p>}
        <button type="submit" disabled={!active || busy || !text.trim()} className="btn-primary">
          {t(busy ? "working" : "submitRequest")}
        </button>
      </form>
    </section>
  );
}
