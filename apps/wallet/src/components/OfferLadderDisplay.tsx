import { useEffect, useRef, useState } from "react";
import type { Event, Row } from "../views/OfferLadder";
import { formatMinor } from "../money";

const labels: Record<string, string> = {
  exact_model: "Different model or capacity", budget_including_delivery: "Over your all-in budget",
  in_stock: "Not enough stock", delivery_by_deadline: "Arrives after your deadline",
  permitted_supplier: "Supplier outside your mandate", permitted_sku: "Item outside your mandate",
  payment_route: "Payment route unavailable", input_screen: "Unsafe supplier content",
  quote_valid: "No valid quote", fresh_quote: "Offer changed during recheck",
};
const supplier = (name: string) => name.replace(/ · Test (Supplier|Seller|Profile)$/, "");
const date = (value: string | null) => value
  ? new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(`${value}T12:00:00Z`))
  : "Not confirmed";

function useAmount(value?: number) {
  const [display, setDisplay] = useState(value);
  const previous = useRef(value);
  useEffect(() => {
    if (value == null) { setDisplay(undefined); previous.current = undefined; return; }
    if (previous.current == null || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setDisplay(value); previous.current = value; return;
    }
    const start = previous.current;
    const began = performance.now(); let frame = 0;
    const tick = (now: number) => {
      const progress = Math.min(1, (now - began) / 600);
      const current = Math.round(start + (value - start) * (1 - (1 - progress) ** 3));
      previous.current = current; setDisplay(current);
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return display;
}

function CheckMark({ passed }: { passed?: boolean }) {
  return <span className={`ladder-check shrink-0 flex h-8 w-8 items-center justify-center rounded-full transition-colors duration-500 ${passed === true ? "bg-emerald-100 text-emerald-700" : passed === false ? "bg-amber-100 text-amber-800" : "bg-tbc-50 text-tbc-300"}`}>
    {passed === undefined ? <span className="h-2 w-2 rounded-full bg-current" /> : passed ? <svg width="15" height="15" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg> : <span aria-hidden="true" className="text-lg">−</span>}
  </span>;
}

export function OfferLadderDisplay({ rows, busy, event, deadline, capMinor }: {
  rows: Row[]; busy: boolean; event?: Event; deadline: string; capMinor: number;
}) {
  const [inspected, setInspected] = useState<number | null>(null);
  useEffect(() => setInspected(null), [rows.length]);
  const selected = inspected ?? rows.length - 1;
  const row = rows[selected];
  const latest = rows.at(-1);
  const price = useAmount(latest?.offer.total_minor);
  const confirmed = event?.type === "receipt" && event.verified;
  const noMatch = event?.type === "no_qualifying_offer";
  const criteriaTitle = inspected !== null
    ? row?.qualifies ? "This offer meets your brief." : "This offer misses your rules."
    : noMatch ? "No offer met your brief."
    : row?.qualifies ? "This one meets your brief."
    : row ? "Still looking for your match." : "Four rules. One decision.";
  const passed = row ? ["exact_model", "budget_including_delivery", "in_stock", "delivery_by_deadline"].filter(key => row.checks[key]).length : 0;
  const reduction = latest && rows.length > 1 ? rows[0].offer.total_minor - latest.offer.total_minor : 0;
  const previousDrop = rows.length > 1 ? rows[rows.length - 2].offer.total_minor - latest!.offer.total_minor : 0;
  const max = Math.max(capMinor * 1.2, ...rows.map(r => r.offer.total_minor), 1);
  const min = Math.min(capMinor * .65, ...rows.map(r => r.offer.total_minor));
  const y = (amount: number) => 152 - (amount - min) / Math.max(1, max - min) * 120;
  const x = (index: number) => 24 + index * 432 / Math.max(5, rows.length - 1);
  const checks = [
    { key: "exact_model", title: "The exact model", detail: row?.offer.name || "No substitutions" },
    { key: "budget_including_delivery", title: "Within your budget", detail: row ? `${formatMinor(row.offer.total_minor)} total · cap ${formatMinor(capMinor)}` : `Up to ${formatMinor(capMinor)}, delivery included` },
    { key: "in_stock", title: "Ready to buy", detail: row ? `${row.offer.stock_qty} in stock · 1 needed` : "At least one in stock" },
    { key: "delivery_by_deadline", title: "Delivered tomorrow", detail: row ? `Arrives ${date(row.delivery_date)} · due ${date(deadline || null)}` : "To Tbilisi, by tomorrow" },
  ];

  return <div className="space-y-5">
    <div className="grid gap-4 md:grid-cols-2">
      <section className="rounded-3xl border border-tbc-100 bg-white p-5 sm:p-6 min-w-0" aria-label="Live buyer criteria">
        <div className="flex items-center justify-between gap-3">
          <span className="label !text-tbc-500">01 · Your criteria</span>
          <span className="text-[11px] font-semibold text-tbc-400">{inspected !== null ? "Inspecting offer" : busy ? "Checking live" : rows.length ? "Last offer checked" : "Ready when you are"}</span>
        </div>
        <div className="mt-5 flex items-center gap-4">
          <div className="relative h-16 w-16 shrink-0">
            <svg className="-rotate-90" width="64" height="64" viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="27" fill="none" stroke="#edf1f8" strokeWidth="5" /><circle cx="32" cy="32" r="27" fill="none" stroke={passed === 4 ? "#10b981" : "#2F57AB"} strokeWidth="5" strokeLinecap="round" strokeDasharray="169.65" strokeDashoffset={169.65 * (1 - passed / 4)} style={{ transition: "stroke-dashoffset 650ms ease, stroke 500ms ease" }} /></svg>
            <span className="absolute inset-0 flex items-center justify-center text-sm font-extrabold tabular">{passed}<span className="text-tbc-300 font-medium">/4</span></span>
          </div>
          <div className="min-w-0"><h3 className="text-lg font-extrabold tracking-tight">{criteriaTitle}</h3><p className="mt-1 text-xs text-tbc-400 truncate">{row ? supplier(row.offer.merchant_name) : "Each offer is checked independently"}</p></div>
        </div>
        <div className="mt-5 space-y-1">
          {checks.map(check => <div key={check.key} className="flex items-center gap-3 rounded-xl py-3">
            <CheckMark passed={row?.checks[check.key]} />
            <div className="min-w-0 flex-1"><div className="flex items-center justify-between gap-2"><h4 className="text-sm font-bold">{check.title}</h4><span className={`text-[10px] font-bold uppercase tracking-wide ${!row ? "text-tbc-300" : row.checks[check.key] ? "text-emerald-700" : "text-amber-700"}`}>{!row ? "Waiting" : row.checks[check.key] ? "Met" : "Not met"}</span></div><p className="mt-0.5 text-xs leading-relaxed text-tbc-400">{check.detail}</p></div>
          </div>)}
        </div>
        <div className="mt-3 rounded-xl bg-tbc-50 px-3 py-2.5 text-[11px] leading-relaxed text-tbc-400">
          {row ? row.qualifies ? "All buyer rules pass. VeriGuard must authorize the exact quote before payment." : Object.entries(row.checks).filter(([, pass]) => !pass).map(([key]) => labels[key] || key).join(" · ") : "Supplier safety, mandate permissions and quote validity are checked before any payment."}
        </div>
      </section>

      <section className="ladder-price-panel relative overflow-hidden rounded-3xl border border-tbc-100 p-5 sm:p-6 min-w-0" aria-label="Live price movement">
        <div className="flex items-center justify-between gap-2"><span className="label !text-tbc-500">02 · Price watch</span><span className="flex items-center gap-1.5 text-[11px] font-semibold text-tbc-400"><span className={`h-1.5 w-1.5 rounded-full ${busy ? "bg-emerald-500 ladder-live" : "bg-tbc-300"}`} />{busy ? "Live arrivals" : rows.length ? "Run complete" : "Waiting for quotes"}</span></div>
        <p className="mt-6 text-xs font-semibold text-tbc-400">Latest offer · including delivery</p>
        <div className="mt-1 flex items-baseline gap-2"><span className="text-[42px] sm:text-[48px] leading-tight tracking-[-.045em] font-extrabold tabular">{price == null ? "—" : (price / 100).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span><span className="text-sm font-bold text-tbc-400">GEL</span></div>
        <div className="mt-2 min-h-5 text-xs font-semibold text-tbc-400">{previousDrop > 0 ? <span className="text-emerald-700">↓ {formatMinor(previousDrop)} from the previous offer</span> : rows.length ? "First quote received. Watching the next arrival." : "The chart starts with the first real quote."}</div>
        <div className="relative mt-4">
          <svg viewBox="0 0 480 180" className="w-full overflow-visible" role="img" aria-label={`${rows.length} offers received. Budget ${formatMinor(capMinor)}. Latest price ${latest ? formatMinor(latest.offer.total_minor) : "not yet available"}.`}>
            {[44, 92, 140].map(level => <line key={level} x1="20" y1={level} x2="460" y2={level} stroke="#e3eaf5" strokeWidth="1" />)}
            <line x1="20" x2="460" y1={y(capMinor)} y2={y(capMinor)} stroke="#6581BF" strokeDasharray="4 5" />
            <text x="458" y={y(capMinor) - 8} textAnchor="end" fill="#6581BF" fontSize="10" fontWeight="600">Your cap · {formatMinor(capMinor)}</text>
            {rows.map((r, i) => <g key={`${i}-${r.quote_id || r.offer.sku}`}>
              {i > 0 && <path className="ladder-segment" d={`M ${x(i - 1)} ${y(rows[i - 1].offer.total_minor)} H ${x(i)} V ${y(r.offer.total_minor)}`} fill="none" stroke="#2F57AB" strokeWidth="2.5" strokeLinejoin="round" pathLength="1" />}
              <circle cx={x(i)} cy={y(r.offer.total_minor)} r={i === rows.length - 1 ? 6 : 4} fill={r.qualifies ? "#10b981" : "#2F57AB"} stroke="white" strokeWidth="2" className="ladder-point" />
            </g>)}
            {!rows.length && <text x="240" y="125" textAnchor="middle" fill="#a1b3d7" fontSize="12">Offers will appear here</text>}
          </svg>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-3 border-t border-tbc-100 pt-4"><div><p className="text-[10px] font-bold uppercase tracking-wider text-tbc-400">Offers checked</p><p className="mt-1 text-lg font-extrabold tabular">{rows.length.toString().padStart(2, "0")}</p></div><div><p className="text-[10px] font-bold uppercase tracking-wider text-tbc-400">Price movement</p><p className="mt-1 text-lg font-extrabold tabular">{reduction > 0 ? `−${formatMinor(reduction)}` : "—"}</p></div></div>
        <p className="mt-3 text-[10px] leading-relaxed text-tbc-400">A lower quote can still fail your rules. Price movement compares all arriving offers, including near-matches.</p>
      </section>
    </div>

    <section aria-label="Supplier offer arrivals">
      <div className="flex items-center justify-between gap-3 mb-3"><h3 className="text-sm font-extrabold">The offers, as they arrive</h3><span className="text-[11px] text-tbc-400">Tap an offer to inspect its checks</span></div>
      <div className="space-y-2">
        {!rows.length && <div className="rounded-2xl border border-dashed border-tbc-200 px-5 py-7 text-center text-sm text-tbc-400">{busy ? "Listening for the first supplier quote…" : "Your agent’s search will unfold here."}</div>}
        {rows.map((r, i) => <button key={`${i}-${r.quote_id || r.offer.sku}`} type="button" onClick={() => setInspected(i)} aria-pressed={selected === i} className={`ladder-arrival w-full text-left flex items-start sm:items-center gap-3 rounded-2xl border p-4 transition-colors duration-300 ${r.qualifies ? "bg-emerald-50/70 border-emerald-200" : selected === i ? "border-tbc-300 bg-tbc-50/60" : "border-tbc-100 bg-white hover:bg-tbc-50/50"}`}>
          <span className={`h-7 w-7 shrink-0 rounded-full flex items-center justify-center text-[11px] font-bold ${r.qualifies ? "bg-emerald-100 text-emerald-700" : "bg-tbc-50 text-tbc-400"}`}>{r.qualifies ? "✓" : String(i + 1).padStart(2, "0")}</span>
          <span className="min-w-0 flex-1"><span className="block text-xs font-bold">{supplier(r.offer.merchant_name)}</span><span className="block mt-0.5 text-[11px] text-tbc-400 leading-relaxed">{r.offer.name}</span><span className={`block mt-1 text-[10px] font-medium ${r.qualifies ? "text-emerald-700" : "text-amber-700"}`}>{r.qualifies ? confirmed ? "Every rule met · payment verified" : "Every rule met · authorization required" : Object.entries(r.checks).filter(([, pass]) => !pass).map(([key]) => labels[key] || key).join(" · ")}</span></span>
          <span className="shrink-0 text-right"><span className="block text-sm sm:text-base font-extrabold tabular whitespace-nowrap">{formatMinor(r.offer.total_minor)}</span><span className="block mt-1 text-[10px] text-tbc-400">{r.offer.stock_qty} in stock · {date(r.delivery_date)}</span></span>
        </button>)}
      </div>
      {(confirmed || noMatch) && <div className={`ladder-arrival mt-4 flex items-center gap-3 rounded-2xl px-4 py-3 ${confirmed ? "bg-emerald-50 text-emerald-800" : "bg-tbc-50 text-tbc-500"}`}><span className="text-lg" aria-hidden="true">{confirmed ? "✓" : "○"}</span><div><p className="text-sm font-bold">{confirmed ? "A match found. A purchase verified." : "No qualifying offer. Your money stays put."}</p><p className="text-xs mt-0.5 opacity-75">{confirmed ? "Your agent stayed inside every rule." : "No payment attempt was made."}</p></div></div>}
    </section>
  </div>;
}
