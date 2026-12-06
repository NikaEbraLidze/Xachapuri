import { useLanguage } from "../i18n";
import { useState, type FormEvent } from "react";
import { restoreMandate, revokeMandate, saveMandate, useWallet } from "../store";
import { formatMinor, parseGel } from "../money";
import { IconMandate, IconRevoke } from "../components/Icons";
import { bankDemo, demoGrant } from "../bank";
import { merchantDisplayName } from "../displayNames";

export function MandateView() {
  const { t } = useLanguage();
  const mandate = useWallet((s) => s.mandate);
  const grantSaved = useWallet(s => s.grantSaved);
  const revoked = !!mandate.revoked_at;
  const [editing, setEditing] = useState(bankDemo && !grantSaved);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function changeMandate(action: () => void | Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError(undefined);
    try {
      await action();
      setEditing(false);
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const max = parseGel(String(values.get("max")));
    const dailyInput = String(values.get("dailySpend")).trim();
    const dailySpend = dailyInput ? parseGel(dailyInput) : null;
    const dailyOrders = Number(values.get("dailyOrders"));
    const expiry = new Date(String(values.get("expiry")));
    const list = (key: string) => [...new Set(String(values.get(key)).split(",").map(value => value.trim()).filter(Boolean))];
    const merchants = list("merchants");
    const skus = list("skus");
    if (!max || (dailyInput && !dailySpend) || !Number.isSafeInteger(dailyOrders) ||
        dailyOrders < 1 || !(expiry.getTime() > Date.now()) || !merchants.length || !skus.length) {
      setError(t("invalidMandate"));
      return;
    }
    await changeMandate(() => saveMandate({
      max_order_minor: max,
      allowed_merchants: merchants,
      allowed_skus: skus,
      expires_at: expiry.toISOString(),
      daily_order_limit: dailyOrders,
      daily_spend_limit_minor: dailySpend ?? null,
    }));
  }

  return (
    <section className="card p-6 md:p-7">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="flex items-start gap-3">
          <div className="w-11 h-11 rounded-2xl bg-tbc-100 text-tbc-500 flex items-center justify-center">
            <IconMandate width={20} height={20} />
          </div>
          <div>
            <div className="label">{t("mandate")}</div>
            <h2 className="mt-1 text-xl font-extrabold text-tbc-500">
              {t("mandateLimits")}
            </h2>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {!editing && (
            <button className="btn-ghost" disabled={busy} onClick={() => setEditing(true)}>
              {t(revoked && bankDemo ? "grantNewMandate" : "editMandate")}
            </button>
          )}
          {revoked && !bankDemo && (
            <button className="btn-ghost" disabled={busy} onClick={restoreMandate}>
              {t("restoreDemo")}
            </button>
          )}
          {!revoked && (!bankDemo || grantSaved) && (
            <button className="btn-danger" disabled={busy} onClick={() => void changeMandate(revokeMandate)}>
              <IconRevoke width={15} height={15} />
              {t("revoke")}
            </button>
          )}
        </div>
      </div>

      {editing && (
        <form onSubmit={save} className="mt-6 rounded-xl border border-tbc-100 p-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <EditorField name="max" label={`${t("maxPerOrder")} (GEL)`}
              defaultValue={(mandate.max_order_minor / 100).toFixed(2)} inputMode="decimal" />
            <EditorField name="dailyOrders" label={t("dailyOrders")} type="number" min="1"
              defaultValue={String(mandate.daily_order_limit ?? demoGrant.daily_order_limit)} />
            <EditorField name="dailySpend" label={`${t("dailySpend")} (GEL)`} required={false}
              inputMode="decimal" defaultValue={mandate.daily_spend_limit_minor == null ? "" : (mandate.daily_spend_limit_minor / 100).toFixed(2)} />
            <EditorField name="expiry" label={t("expires")} type="datetime-local"
              defaultValue={toLocalInput(mandate.expires_at)} />
            <EditorField name="merchants" label={t("allowedMerchants")}
              defaultValue={mandate.allowed_merchants.join(", ")} />
            <EditorField name="skus" label={t("allowedSkus")}
              defaultValue={mandate.allowed_skus.join(", ")} />
          </div>
          <p className="mt-3 text-xs text-tbc-400">{t("mandateEditorHelp")}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button type="submit" disabled={busy} className="btn-primary">
              {t(busy ? "working" : "saveMandate")}
            </button>
            <button type="button" disabled={busy} className="btn-ghost" onClick={() => { setEditing(false); setError(undefined); }}>
              {t("cancelEdit")}
            </button>
          </div>
        </form>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}

      <dl className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Field label={t("mandateId")} value={mandate.mandate_id} mono />
        <Field label={t("version")} value={`v${mandate.version}`} />
        <Field
          label={t("maxPerOrder")}
          value={formatMinor(mandate.max_order_minor, mandate.currency)}
          emphasis
        />
        <Field label={t("currency")} value={mandate.currency} />
        <Field
          label={t("allowedMerchants")}
          value={mandate.allowed_merchants.map(merchantDisplayName).join(", ")}
        />
        <Field
          label={t("allowedSkus")}
          value={mandate.allowed_skus.join(", ")}
          mono
        />
        <Field label={t("expires")} value={mandate.expires_at} mono />
        <Field
          label={t("revocation")}
          value={revoked ? `${t("revoked")} · ${mandate.revoked_at}` : t(bankDemo && !grantSaved ? "unsaved" : "active")}
          tone={revoked ? "danger" : "ok"}
        />
      </dl>

      <p className="mt-6 text-sm text-tbc-400 leading-relaxed font-medium">
        {t(bankDemo ? "bankRevocationDescription" : "revocationDescription")}
      </p>
    </section>
  );
}

function toLocalInput(value: string) {
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function EditorField({ label, required = true, ...input }: React.ComponentProps<"input"> & { label: string }) {
  return (
    <label className="block min-w-0">
      <span className="label">{label}</span>
      <input {...input} required={required} className="input-bg mt-1 block w-full min-w-0 px-3 py-2 text-sm" />
    </label>
  );
}

function Field({
  label,
  value,
  mono,
  emphasis,
  tone,
}: {
  label: string;
  value: string;
  mono?: boolean;
  emphasis?: boolean;
  tone?: "ok" | "danger";
}) {
  const toneClass =
    tone === "ok"
      ? "text-emerald-700"
      : tone === "danger"
      ? "text-red-700"
      : "text-tbc-500";
  const sizeClass = emphasis
    ? "text-xl font-extrabold whitespace-nowrap"
    : "text-base font-bold";
  const monoClass = mono ? "font-mono tabular !text-sm" : "";
  return (
    <div className="rounded-xl bg-tbc-50 border border-tbc-100 px-4 py-3">
      <dt className="label">{label}</dt>
      <dd className={`mt-1.5 ${sizeClass} ${monoClass} ${toneClass}`}>
        {value}
      </dd>
    </div>
  );
}
