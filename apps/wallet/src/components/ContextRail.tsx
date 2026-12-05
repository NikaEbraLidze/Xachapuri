import { restoreMandate, revokeMandate, useWallet } from "../store";
import { formatMinor } from "../money";
import { IconMandate, IconRevoke } from "./Icons";

export function ContextRail() {
  const mandate = useWallet((s) => s.mandate);
  const orders = useWallet((s) => s.orders);
  const revoked = !!mandate.revoked_at;

  const paymentCalls = orders.filter((o) => !!o.receipt).length;
  const awaitingReview = orders.filter(
    (o) => o.state === "awaiting_review"
  ).length;
  const authorized = orders.filter((o) => o.state === "authorized").length;

  return (
    <div className="space-y-6">
      <section className="card p-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-tbc-100 text-tbc-500 flex items-center justify-center">
              <IconMandate width={18} height={18} />
            </div>
            <div className="label">mandate</div>
          </div>
          {revoked ? (
            <span className="pill bg-red-50 text-red-700 ring-1 ring-red-300">
              revoked
            </span>
          ) : (
            <span className="pill bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300">
              active
            </span>
          )}
        </div>

        <div className="mt-5">
          <div className="label">cap per order</div>
          <div className="mt-1.5 text-2xl font-extrabold text-tbc-500 tabular tracking-tight whitespace-nowrap">
            {formatMinor(mandate.max_order_minor, mandate.currency)}
          </div>
        </div>

        <dl className="mt-5 space-y-3 text-sm">
          <RowKV k="mandate_id" v={mandate.mandate_id} mono />
          <RowKV k="version" v={`v${mandate.version}`} />
          <RowKV k="merchants" v={mandate.allowed_merchants.join(", ")} />
          <RowKV k="skus" v={mandate.allowed_skus.join(", ")} mono />
          <RowKV k="expires" v={mandate.expires_at} mono />
        </dl>

        {revoked ? (
          <button
            className="btn-ghost mt-6 w-full justify-center"
            onClick={restoreMandate}
          >
            Restore for demo
          </button>
        ) : (
          <button
            className="btn-danger mt-6 w-full justify-center"
            onClick={revokeMandate}
          >
            <IconRevoke width={15} height={15} />
            Revoke mandate
          </button>
        )}
      </section>

      <section className="card p-6">
        <div className="label">live stats</div>
        <div className="mt-3 grid grid-cols-3 gap-2.5">
          <MiniStat label="Pay calls" value={paymentCalls} tone="accent" />
          <MiniStat
            label="To review"
            value={awaitingReview}
            tone={awaitingReview ? "warn" : undefined}
          />
          <MiniStat label="Authorized" value={authorized} />
        </div>
        <p className="mt-4 text-sm leading-relaxed text-tbc-400">
          Replayed from{" "}
          <span className="mono !text-tbc-500">contracts/fixtures</span>.
          Nothing in this UI calls a payment provider.
        </p>
      </section>

      <section className="card p-6 relative overflow-hidden">
        <div className="absolute -top-16 -right-16 w-44 h-44 rounded-full bg-solana-purple-100 blur-3xl opacity-80" />
        <div className="relative">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-solana-purple shadow-[0_0_10px_rgba(153,69,255,0.8)]" />
            <div className="label !text-solana-purple-700">solana devnet</div>
          </div>
          <div className="mt-2 text-lg text-tbc-500 font-extrabold">
            Program-controlled mandate
          </div>
          <p className="mt-2 text-sm text-tbc-400 leading-relaxed">
            A Solana-routed order enforces merchant, mint, amount and expiry
            on-chain. The wallet shows the same mandate shape here.
          </p>
          <div className="mt-4 flex items-center justify-between gap-2">
            <span className="label">status</span>
            <span className="pill bg-solana-purple-100 text-solana-purple-700 ring-1 ring-solana-purple-400">
              waiting on Ibrahim
            </span>
          </div>
        </div>
      </section>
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
