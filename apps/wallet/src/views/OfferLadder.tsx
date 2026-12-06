import { useEffect, useRef, useState } from "react";
import { bank, bankDemo, demoGrant } from "../bank";
import { formatMinor } from "../money";
import type { AgentOffer, PurchaseIntent } from "../types";
import type { BankDecision } from "../bank";
import { registerLadderMandate, registerLadderOrder, refreshBankOrder } from "../store";
import { Disclosure } from "../components/Disclosure";
import { useLanguage } from "../i18n";
import { OfferLadderDisplay } from "../components/OfferLadderDisplay";

type Offer = Omit<AgentOffer, "screening">;
export type Row = { offer: Offer; checks: Record<string, boolean>; delivery_date: string | null;
  qualifies: boolean; quote_id: string | null };
export type Event = { type: string; message?: string; payment_calls?: number; verified?: boolean;
  intent?: PurchaseIntent; decision?: BankDecision;
  deadline?: string; order_id?: string; receipt?: { status: string; provider_reference: string;
    checkout_url?: string; order: { total_minor: number; currency: string; merchant_id: string } } };
const BASE = (import.meta.env.VITE_AGENT_API_BASE || "/agent").replace(/\/$/, "");

export function OfferLadder() {
  const { t } = useLanguage();
  const [offers, setOffers] = useState<Offer[]>([]);
  const [model, setModel] = useState("");
  const [cap, setCap] = useState("150");
  const [enabled, setEnabled] = useState(false);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [event, setEvent] = useState<Event>();
  const [deadline, setDeadline] = useState("");
  const [orderId, setOrderId] = useState("");
  const [runCap, setRunCap] = useState<number>();
  const lock = useRef(false);
  useEffect(() => {
    fetch(`${BASE}/v1/agent/offer-ladder/catalog`).then(async r => {
      if (!r.ok) throw new Error("Test catalog unavailable");
      const data = await r.json() as { offers: Offer[]; enabled: boolean };
      setOffers(data.offers); setEnabled(data.enabled);
      const counts = new Map<string, number>();
      data.offers.forEach(o => { const id = String(o.attributes.model_id); counts.set(id, (counts.get(id) || 0) + 1); });
      setModel([...counts].sort((a, b) => b[1] - a[1])[0]?.[0] || "");
    }).catch(e => setEvent({ type: "error", message: String(e) })).finally(() => setCatalogLoading(false));
  }, []);
  const models = [...new Map(offers.map(o => [String(o.attributes.model_id), o.name])).entries()];

  async function run() {
    if (lock.current) return;
    const value = cap.trim();
    if (!/^\d+(\.\d{1,2})?$/.test(value)) { setEvent({ type: "error", message: "Enter a positive GEL budget with at most two decimal places." }); return; }
    const [gel, tetri = ""] = value.split(".");
    const minor = Number(gel) * 100 + Number(tetri.padEnd(2, "0"));
    if (!Number.isSafeInteger(minor) || minor <= 0 || minor > 1000000) { setEvent({ type: "error", message: "Choose a budget between 0.01 and 10,000 GEL." }); return; }
    lock.current = true; setBusy(true); setRows([]); setEvent(undefined);
    setRunCap(minor); setDeadline("");
    const runId = crypto.randomUUID();
    setOrderId(`ladder-${runId}`);
    sessionStorage.setItem("gaia-last-ladder-order", `ladder-${runId}`);
    try {
      const route = await bank.route();
      const eligible = offers.filter(o => o.attributes.model_id === model);
      // Clicking Run grants this one purchase; the server independently checks every offer.
      const grant = { ...demoGrant, mandate_id: `ladder-mandate-${runId}`, version: 1,
        allowed_merchants: [...new Set(eligible.map(o => o.merchant_id))],
        allowed_skus: [...new Set(eligible.map(o => o.sku))], allowed_routes: [route],
        max_order_minor: minor, daily_order_limit: 1, daily_spend_limit_minor: minor,
        expires_at: new Date(Date.now() + 3600_000).toISOString() };
      await bank.saveMandate(grant);
      registerLadderMandate(grant);
      const response = await fetch(`${BASE}/v1/agent/offer-ladder/run`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run_id: runId, mandate_id: grant.mandate_id, model_id: model, cap_minor: minor }),
      });
      if (!response.ok || !response.body) throw new Error(`Ladder could not start (${response.status})`);
      const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = "";
      let terminal = false;
      for (;;) {
        const { value: chunk, done } = await reader.read();
        buffer += decoder.decode(chunk, { stream: !done });
        const lines = buffer.split("\n"); buffer = lines.pop() || "";
        for (const line of lines.filter(Boolean)) {
          const next = JSON.parse(line) as Event & Row;
          if (next.type === "paying" && next.intent && next.decision) registerLadderOrder(grant, next.intent, next.decision);
          if (next.type === "receipt" && next.verified) await refreshBankOrder(`ladder-${runId}`).catch(() => undefined);
          if (next.type === "recheck_failed") setRows(current => current.map(row => row.quote_id === next.quote_id
            ? { ...row, qualifies: false, checks: { ...row.checks, fresh_quote: false } } : row));
          if (next.deadline) setDeadline(next.deadline);
          if (next.type === "offer") setRows(current => [...current, next]);
          else setEvent(next);
          if (["receipt", "no_qualifying_offer", "payment_unconfirmed", "unavailable", "guard_refused", "error"].includes(next.type)) terminal = true;
        }
        if (done) break;
      }
      if (!terminal) throw new Error("Connection ended before a final result. Reconcile the order before retrying.");
    } catch (e) { setEvent({ type: "error", message: String(e) }); }
    finally { lock.current = false; setBusy(false); }
  }
  return <section className="card overflow-hidden">
    <div className="ladder-intro px-5 py-6 sm:px-7 sm:py-7">
      <div className="flex items-center justify-between gap-3 flex-wrap"><span className="label !text-tbc-500">Offer Ladder</span><span className="pill bg-white/80 text-tbc-500 ring-1 ring-tbc-200">Test suppliers · sandbox payments</span></div>
      <h2 className="mt-4 text-2xl sm:text-3xl font-extrabold tracking-tight text-tbc-600">Your brief. Every offer. One good match.</h2>
      <p className="mt-2 max-w-xl text-sm leading-relaxed text-tbc-400">Give your agent the rules. Watch it check each offer while the price comes down.</p>
      <div className="mt-6 grid gap-3 md:grid-cols-[minmax(0,1fr)_120px]">
        <label className="text-xs font-bold text-tbc-500 min-w-0">BUY THIS EXACT MODEL<select disabled={busy} className="mt-2 block w-full rounded-xl border border-tbc-200 bg-white px-3 py-3 text-sm font-semibold shadow-sm" value={model} onChange={e => setModel(e.target.value)}>{models.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
        <label className="text-xs font-bold text-tbc-500">UP TO · GEL<input className="mt-2 block w-full rounded-xl border border-tbc-200 bg-white px-3 py-3 text-sm font-semibold tabular shadow-sm" inputMode="decimal" value={cap} disabled={busy} onChange={e => setCap(e.target.value)} aria-label="All-in cap (GEL)" /></label>
      </div>
      <div className="mt-4 flex flex-wrap gap-3 items-center justify-between">
        <p className="text-xs text-tbc-400">Delivered tomorrow to Tbilisi · delivery included · one purchase</p>
        <button className="btn-primary !rounded-full !px-6" disabled={busy || !enabled || !model || !bankDemo} onClick={() => void run()}>{busy ? "Watching offers…" : "Authorize & start watching"}<span aria-hidden="true">{busy ? "◌" : "→"}</span></button>
      </div>
    </div>
    <div className="p-5 sm:p-7 space-y-5">
    {catalogLoading ? <p className="text-xs text-tbc-400">Connecting to the test supplier catalog…</p> : !enabled && event?.type !== "error" && <p className="text-sm">Offer Ladder purchasing is disabled on the agent server.</p>}
    {busy || rows.length > 0 ? (
      <OfferLadderDisplay rows={rows} busy={busy} event={event} deadline={deadline} capMinor={runCap ?? (Number(cap) * 100 || 15000)} />
    ) : (
      <Disclosure title={t("comparisonPreview")}>
        <OfferLadderDisplay rows={rows} busy={busy} event={event} deadline={deadline} capMinor={runCap ?? (Number(cap) * 100 || 15000)} />
      </Disclosure>
    )}
    <div role="status" aria-live="polite" className={`rounded-2xl p-5 text-sm border transition-colors duration-500 ${event?.type === "receipt" && event.verified ? "border-emerald-200 bg-emerald-50 text-emerald-900" : "border-tbc-100 bg-tbc-50 text-tbc-500"}`}>
      {event?.type === "no_qualifying_offer" ? <strong>No qualifying offer · 0 payment attempts</strong>
        : event?.type === "receipt" && event.verified ? <><strong>Sandbox payment verified</strong><p>{formatMinor(event.receipt!.order.total_minor)} · {event.receipt!.provider_reference}</p><p>Stripe API confirmed amount, currency and order. {event.payment_calls} payment attempt.</p>{event.receipt?.checkout_url && <a className="underline" href={`/checkout/success${new URL(event.receipt.checkout_url).search}`}>View verified receipt</a>}</>
        : <p>{event?.message || (event?.type === "paying" ? "VeriGuard authorized the exact quote. Paying and checking provider status…" : event?.type === "payment_unconfirmed" ? "Payment is not confirmed. Reconcile this order; no second payment was attempted." : event?.type === "guard_refused" ? "VeriGuard refused this purchase. No payment attempted." : busy ? "Waiting for supplier quotes…" : "Choose your rules and start the test.")}</p>}
      {orderId && <p className="mt-2 text-xs break-all">Order: {orderId}</p>}
    </div>
    <p className="text-[11px] leading-relaxed text-tbc-400">All supplier identities, tax claims, prices, stock and delivery promises are test data. No physical order is placed. A lower price only qualifies when every buyer rule passes.</p>
    </div>
  </section>;
}
