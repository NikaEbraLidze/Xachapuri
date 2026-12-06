import { useLanguage } from "../i18n";
import { useEffect, useRef, useState } from "react";
import { selectOrder, useWallet } from "../store";
import { formatMinor } from "../money";
import { RoutePill, StatePill } from "./Badge";
import { bankDemo } from "../bank";
import { IconChevronDown, IconList, IconSearch } from "./Icons";

export function OrderPicker() {
  const { t } = useLanguage();
  const orders = useWallet((s) => s.orders);
  const selectedId = useWallet((s) => s.selectedOrderId);
  const selected = orders.find((o) => o.order_id === selectedId);

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const wrapperRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!wrapperRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const q = query.toLowerCase().trim();
  const filtered = q
    ? orders.filter(
        (o) =>
          o.order_id.toLowerCase().includes(q) ||
          o.intent.merchant_id.toLowerCase().includes(q) ||
          o.intent.items.some((i) => i.name.toLowerCase().includes(q)) ||
          o.intent.quote_id.toLowerCase().includes(q)
      )
    : orders;

  function pick(id: string) {
    selectOrder(id);
    setOpen(false);
    setQuery("");
  }

  return (
    <div ref={wrapperRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="listbox"
        className={`card w-full flex items-center gap-3 px-4 sm:px-5 py-3 sm:py-4 text-left transition hover:border-tbc-200 ${
          open ? "border-tbc-300 shadow-card-hover" : ""
        }`}
      >
        <div className="w-10 h-10 rounded-xl bg-tbc-100 text-tbc-500 flex items-center justify-center shrink-0">
          <IconList width={18} height={18} />
        </div>
        <div className="flex-1 min-w-0">
          <div className="label">{t("order")}</div>
          {selected ? (
            <>
              <div className="mt-0.5 flex items-center gap-2 flex-wrap">
                <span className="text-sm sm:text-base text-tbc-500 font-bold truncate">
                  {selected.intent.items[0]?.name}
                </span>
                <StatePill state={selected.state} />
              </div>
              <div className="mono mt-0.5 truncate">
                {selected.order_id} · {formatMinor(selected.intent.total_minor)}
              </div>
            </>
          ) : (
            <div className="mt-1 text-sm text-tbc-400 font-medium">
              {t("selectOrder")}
            </div>
          )}
        </div>
        <div className="hidden sm:flex items-center gap-1.5 shrink-0">
          <span className="pill bg-tbc-50 text-tbc-500 ring-1 ring-tbc-100">
            {t("orderCount", { count: orders.length })}
          </span>
        </div>
        <IconChevronDown
          width={18}
          height={18}
          className={`text-tbc-400 shrink-0 transition-transform ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      {open && (
        <div className="absolute left-0 right-0 top-full mt-2 z-30 card overflow-hidden shadow-card-hover">
          <div className="p-3 border-b border-tbc-100">
            <div className="relative">
              <IconSearch
                width={16}
                height={16}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-tbc-400 pointer-events-none"
              />
              <input
                type="text"
                autoFocus
                placeholder={t("orderSearch")}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="w-full pl-10 pr-3 py-2.5 rounded-xl bg-tbc-50 border border-tbc-100 text-sm font-medium text-tbc-500 placeholder:text-tbc-300 focus:outline-none focus:border-tbc-300 focus:ring-2 focus:ring-tbc-200/60"
              />
            </div>
            <div className="mt-2 flex items-center justify-between text-xs text-tbc-400 font-medium">
              <span>
                {t("orderMatches", { matches: filtered.length, count: orders.length })}
              </span>
              <span className="hidden sm:inline">
                <kbd className="font-mono tabular text-[10px] rounded border border-tbc-200 bg-white px-1.5 py-0.5 text-tbc-400">
                  Esc
                </kbd>{" "}
                {t("closeHint")}
              </span>
            </div>
          </div>

          <ul
            className="divide-y divide-tbc-100 max-h-[380px] overflow-y-auto scroll-pane"
            role="listbox"
          >
            {filtered.length === 0 && (
              <li className="px-5 py-8 text-sm text-tbc-400 font-medium text-center">
                {t("noOrderMatches", { query })}
              </li>
            )}
            {filtered.map((o) => {
              const active = o.order_id === selectedId;
              const isSolana = o.intent.route === "solana_devnet";
              return (
                <li key={o.order_id}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={active}
                    onClick={() => pick(o.order_id)}
                    className={`w-full text-left px-4 py-3 transition relative ${
                      active
                        ? isSolana
                          ? "bg-solana-purple-50"
                          : "bg-tbc-50"
                        : "hover:bg-tbc-50"
                    }`}
                  >
                    {active && (
                      <span
                        aria-hidden
                        className={`absolute left-0 top-2 bottom-2 w-1 rounded-r-full ${
                          isSolana
                            ? "bg-solana-purple shadow-[0_0_10px_rgba(153,69,255,0.6)]"
                            : "bg-tbc-500 shadow-[0_0_10px_rgba(11,56,157,0.5)]"
                        }`}
                      />
                    )}
                    <div className="flex items-center justify-between gap-2">
                      <span className="mono truncate">{o.order_id}</span>
                      <StatePill state={o.state} />
                    </div>
                    <div className="mt-1.5 text-sm text-tbc-500 font-bold truncate">
                      {o.intent.items[0]?.name}
                    </div>
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <RoutePill route={o.intent.route} offline={!bankDemo} />
                      <span className="text-sm text-tbc-500 tabular font-extrabold whitespace-nowrap">
                        {formatMinor(o.intent.total_minor)}
                      </span>
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
