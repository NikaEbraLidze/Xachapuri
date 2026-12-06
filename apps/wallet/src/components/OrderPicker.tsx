import { useLanguage } from "../i18n";
import { useEffect, useRef, useState } from "react";
import { selectOrder, useWallet } from "../store";
import { formatMinor } from "../money";
import { RoutePill, StatePill } from "./Badge";
import { bankDemo } from "../bank";
import { IconChevronDown, IconList, IconSearch } from "./Icons";

export function OrderPicker({ compact = false }: { compact?: boolean }) {
  const { t } = useLanguage();
  const orders = useWallet((s) => s.orders);
  const selectedId = useWallet((s) => s.selectedOrderId);
  const selected = orders.find((o) => o.order_id === selectedId);

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!wrapperRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => {
      document.removeEventListener("mousedown", onDoc);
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

  useEffect(() => {
    if (!open) return;
    if (activeIndex >= filtered.length) {
      setActiveIndex(filtered.length === 0 ? 0 : filtered.length - 1);
    }
  }, [open, filtered.length, activeIndex]);

  useEffect(() => {
    if (!open) return;
    const el = listRef.current?.querySelector<HTMLElement>(
      `[data-option-index="${activeIndex}"]`
    );
    el?.scrollIntoView({ block: "nearest" });
  }, [activeIndex, open]);

  function pick(id: string) {
    selectOrder(id);
    setOpen(false);
    setQuery("");
    setActiveIndex(0);
  }

  function onInputKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      setOpen(false);
      return;
    }
    if (filtered.length === 0) return;
    const last = filtered.length - 1;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((i) => (i >= last ? 0 : i + 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((i) => (i <= 0 ? last : i - 1));
    } else if (event.key === "Home") {
      event.preventDefault();
      setActiveIndex(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setActiveIndex(last);
    } else if (event.key === "Enter") {
      event.preventDefault();
      const target = filtered[activeIndex];
      if (target) pick(target.order_id);
    }
  }

  function onTriggerKeyDown(event: React.KeyboardEvent<HTMLButtonElement>) {
    if (!open && (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      setOpen(true);
      const initial = Math.max(
        0,
        filtered.findIndex((o) => o.order_id === selectedId)
      );
      setActiveIndex(initial);
    }
  }

  return (
    <div ref={wrapperRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        onKeyDown={onTriggerKeyDown}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls="order-picker-listbox"
        className={`w-full flex items-center text-left transition border bg-white ${
          compact
            ? "rounded-xl border-tbc-100 px-3 py-2 gap-2.5 shadow-sm hover:border-accent-200"
            : "card gap-3 px-4 sm:px-5 py-3 sm:py-4 hover:border-tbc-200"
        } ${open ? "border-accent-300 shadow-card-hover" : ""}`}
      >
        <div
          className={`rounded-xl flex items-center justify-center shrink-0 ${
            compact
              ? "w-8 h-8 bg-accent-50 text-accent-600"
              : "w-10 h-10 bg-tbc-50 text-accent-500"
          }`}
        >
          <IconList width={compact ? 15 : 18} height={compact ? 15 : 18} />
        </div>
        <div className="flex-1 min-w-0">
          {!compact && <div className="label">{t("order")}</div>}
          {selected ? (
            <>
              <div className={`flex items-center gap-2 flex-wrap ${compact ? "" : "mt-0.5"}`}>
                <span
                  className={`text-tbc-500 font-bold truncate ${
                    compact ? "text-sm" : "text-sm sm:text-base"
                  }`}
                >
                  {selected.intent.items[0]?.name}
                </span>
                <StatePill state={selected.state} example={selected.example} />
              </div>
              {!compact && (
                <div className="mono mt-0.5 truncate">
                  {selected.order_id} · {formatMinor(selected.intent.total_minor)}
                </div>
              )}
              {compact && (
                <div className="mono truncate text-[11px]">
                  {formatMinor(selected.intent.total_minor)} · {selected.order_id}
                </div>
              )}
            </>
          ) : (
            <div className={`${compact ? "" : "mt-1"} text-sm text-tbc-400 font-medium`}>
              {t("selectOrder")}
            </div>
          )}
        </div>
        {!compact && (
          <div className="hidden sm:flex items-center gap-1.5 shrink-0">
            <span className="pill bg-tbc-50 text-tbc-500 ring-1 ring-tbc-100">
              {t("orderCount", { count: orders.length })}
            </span>
          </div>
        )}
        {compact && (
          <span className="hidden sm:inline pill bg-accent-50 text-accent-600 ring-1 ring-accent-100">
            {t("orderCount", { count: orders.length })}
          </span>
        )}
        <IconChevronDown
          width={compact ? 16 : 18}
          height={compact ? 16 : 18}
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
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActiveIndex(0);
                }}
                onKeyDown={onInputKeyDown}
                role="combobox"
                aria-expanded={open}
                aria-controls="order-picker-listbox"
                aria-activedescendant={
                  filtered[activeIndex]
                    ? `order-option-${filtered[activeIndex].order_id}`
                    : undefined
                }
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
            id="order-picker-listbox"
            ref={listRef}
            className="divide-y divide-tbc-100 max-h-[380px] overflow-y-auto scroll-pane"
            role="listbox"
          >
            {filtered.length === 0 && (
              <li className="px-5 py-8 text-sm text-tbc-400 font-medium text-center">
                {t("noOrderMatches", { query })}
              </li>
            )}
            {filtered.map((o, i) => {
              const active = o.order_id === selectedId;
              const highlighted = i === activeIndex;
              const isSolana = o.intent.route === "solana_devnet";
              return (
                <li key={o.order_id}>
                  <button
                    id={`order-option-${o.order_id}`}
                    data-option-index={i}
                    type="button"
                    role="option"
                    aria-selected={active}
                    tabIndex={-1}
                    onMouseEnter={() => setActiveIndex(i)}
                    onClick={() => pick(o.order_id)}
                    className={`w-full text-left px-4 py-3 transition relative ${
                      active
                        ? isSolana
                          ? "bg-solana-purple-50"
                          : "bg-tbc-50"
                        : highlighted
                        ? "bg-tbc-50/60"
                        : "hover:bg-tbc-50"
                    } ${highlighted ? "ring-2 ring-inset ring-tbc-300" : ""}`}
                  >
                    {active && (
                      <span
                        aria-hidden
                        className={`absolute left-0 top-2 bottom-2 w-1 rounded-r-full ${
                          isSolana
                            ? "bg-solana-purple shadow-[0_0_10px_rgba(153,69,255,0.6)]"
                            : "bg-accent-500 shadow-[0_0_10px_rgba(83,58,253,0.45)]"
                        }`}
                      />
                    )}
                    <div className="flex items-center justify-between gap-2">
                      <span className="mono truncate">{o.order_id}</span>
                      <StatePill state={o.state} example={o.example} />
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
