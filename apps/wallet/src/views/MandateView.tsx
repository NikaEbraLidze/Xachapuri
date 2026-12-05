import { restoreMandate, revokeMandate, useWallet } from "../store";
import { formatMinor } from "../money";
import { IconMandate, IconRevoke } from "../components/Icons";

export function MandateView() {
  const mandate = useWallet((s) => s.mandate);
  const revoked = !!mandate.revoked_at;

  return (
    <section className="card p-6 md:p-7">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="flex items-start gap-3">
          <div className="w-11 h-11 rounded-2xl bg-tbc-100 text-tbc-500 flex items-center justify-center">
            <IconMandate width={20} height={20} />
          </div>
          <div>
            <div className="label">mandate</div>
            <h2 className="mt-1 text-xl font-extrabold text-tbc-500">
              Limits authorised by the customer
            </h2>
          </div>
        </div>
        {revoked ? (
          <button className="btn-ghost" onClick={restoreMandate}>
            Restore for demo
          </button>
        ) : (
          <button className="btn-danger" onClick={revokeMandate}>
            <IconRevoke width={15} height={15} />
            Revoke
          </button>
        )}
      </div>

      <dl className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Field label="Mandate ID" value={mandate.mandate_id} mono />
        <Field label="Version" value={`v${mandate.version}`} />
        <Field
          label="Max per order"
          value={formatMinor(mandate.max_order_minor, mandate.currency)}
          emphasis
        />
        <Field label="Currency" value={mandate.currency} />
        <Field
          label="Allowed merchants"
          value={mandate.allowed_merchants.join(", ")}
        />
        <Field
          label="Allowed SKUs"
          value={mandate.allowed_skus.join(", ")}
          mono
        />
        <Field label="Expires" value={mandate.expires_at} mono />
        <Field
          label="Revocation"
          value={revoked ? `revoked · ${mandate.revoked_at}` : "active"}
          tone={revoked ? "danger" : "ok"}
        />
      </dl>

      <p className="mt-6 text-sm text-tbc-400 leading-relaxed font-medium">
        Revocation stamps the audit log on every non-final order. The
        authorization bound to each approved quote remains single-use.
      </p>
    </section>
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
