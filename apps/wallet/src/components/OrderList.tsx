import { useLanguage } from "../i18n";
import { selectOrder, useWallet } from "../store";
import { formatMinor } from "../money";
import { RoutePill, StatePill } from "./Badge";
import { bankDemo } from "../bank";

export function OrderList() {
  const { t } = useLanguage();
  const orders = useWallet((s) => s.orders);
  const selectedId = useWallet((s) => s.selectedOrderId);

  return (
    <div className="card overflow-hidden">
      <div className="px-4 py-3 flex items-center justify-between border-b border-tbc-100">
        <div>
          <div className="label">{t("orders")}</div>
          <div className="text-base text-tbc-500 font-extrabold mt-0.5">
            {t(bankDemo ? "testOrders" : "replayFeed")}
          </div>
        </div>
        <span className="pill bg-tbc-100 text-tbc-500 ring-1 ring-tbc-200">
          {orders.length}
        </span>
      </div>

      <ul className="divide-y divide-tbc-100 scroll-pane">
        {orders.map((o) => {
          const active = o.order_id === selectedId;
          const isSolana = o.intent.route === "solana_devnet";
          return (
            <li key={o.order_id}>
              <button
                onClick={() => selectOrder(o.order_id)}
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
  );
}
