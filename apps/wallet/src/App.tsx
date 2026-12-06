import { useLanguage } from "./i18n";
import { useEffect, useRef, useState } from "react";
import { Header } from "./components/Header";
import { OrderPicker } from "./components/OrderPicker";
import { ContextRail } from "./components/ContextRail";
import { HeroOrder } from "./components/HeroOrder";
import { MandateView } from "./views/MandateView";
import { ReviewPanel } from "./views/ReviewPanel";
import { TimelineView } from "./views/TimelineView";
import { AuditView } from "./views/AuditView";
import { CheckoutSuccess } from "./views/CheckoutSuccess";
import { CheckoutCancel } from "./views/CheckoutCancel";
import { RequestView } from "./views/RequestView";
import { OfferLadder } from "./views/OfferLadder";
import { bankDemo } from "./bank";
import { useWallet } from "./store";
import { PaymentProviderSelector } from "./components/PaymentProviderSelector";
import {
  IconAudit,
  IconMandate,
  IconReview,
  IconRequest,
  IconTimeline,
} from "./components/Icons";
import { navigate, useLocation } from "./router";

type Tab = "customerRequest" | "timeline" | "review" | "mandate" | "audit" | "offerLadder";

const TABS: {
  id: Tab;
  icon: React.ComponentType<{ width?: number; height?: number }>;
}[] = [
  { id: "customerRequest", icon: IconRequest },
  { id: "offerLadder", icon: IconRequest },
  { id: "timeline", icon: IconTimeline },
  { id: "review", icon: IconReview },
  { id: "mandate", icon: IconMandate },
  { id: "audit", icon: IconAudit },
];

export function App() {
  const { pathname } = useLocation();

  return (
    <div className="min-h-full flex flex-col">
      <Header />
      {pathname === "/checkout/success" ? (
        <CheckoutSuccess />
      ) : pathname === "/checkout/cancel" ? (
        <CheckoutCancel />
      ) : (
        <WalletHome />
      )}
      <AppFooter />
    </div>
  );
}

function WalletHome() {
  const { t } = useLanguage();
  const hasExampleOrders = useWallet(s => s.orders.some(order => order.example));
  const { search } = useLocation();
  const tabParam = new URLSearchParams(search).get("tab");
  const requestedTab = TABS.some(tab => tab.id === tabParam) ? tabParam as Tab : undefined;
  const tab = requestedTab ?? (bankDemo ? "customerRequest" : "review");
  const [ladderVisited, setLadderVisited] = useState(tab === "offerLadder");

  useEffect(() => {
    if (tab === "offerLadder") setLadderVisited(true);
  }, [tab]);

  function openTab(id: Tab) {
    const url = new URL(window.location.href);
    url.searchParams.set("tab", id);
    navigate(url.pathname + url.search + url.hash);
  }

  const tabRefs = useRef<Record<Tab, HTMLButtonElement | null>>({
    customerRequest: null,
    offerLadder: null,
    timeline: null,
    review: null,
    mandate: null,
    audit: null,
  });

  function onTabKeyDown(event: React.KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = TABS.length - 1;
    let next = index;
    if (event.key === "ArrowRight") next = index === last ? 0 : index + 1;
    else if (event.key === "ArrowLeft") next = index === 0 ? last : index - 1;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = last;
    else return;
    event.preventDefault();
    const nextId = TABS[next].id;
    openTab(nextId);
    tabRefs.current[nextId]?.focus();
  }

  return (
    <main className={`flex-1 w-full mx-auto px-4 sm:px-6 xl:px-10 py-4 sm:py-6 grid grid-cols-1 gap-4 sm:gap-6 ${tab === "offerLadder" ? "max-w-[1240px]" : "xl:grid-cols-[minmax(0,1fr)_340px]"}`}>
      <section className="space-y-4 sm:space-y-6 min-w-0">
        <PaymentProviderSelector />
        {tab !== "offerLadder" && <><OrderPicker /><HeroOrder /></>}
        {tab !== "offerLadder" && hasExampleOrders && (
          <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900" role="note">
            {t("builtInOrdersHelp")}
          </p>
        )}

        <nav
          className="card inline-flex flex-wrap items-center gap-1 p-1.5"
          role="tablist"
          aria-label={t("walletName")}
        >
          {TABS.map(({ id, icon: Icon }, index) => {
            const active = tab === id;
            return (
              <button
                key={id}
                id={`tab-${id}`}
                ref={(el) => {
                  tabRefs.current[id] = el;
                }}
                role="tab"
                type="button"
                aria-selected={active}
                aria-controls={`tabpanel-${id}`}
                tabIndex={active ? 0 : -1}
                onClick={() => openTab(id)}
                onKeyDown={(event) => onTabKeyDown(event, index)}
                className={`inline-flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-sm font-bold transition whitespace-nowrap ${
                  active
                    ? "bg-tbc-500 text-white shadow-[0_6px_14px_-6px_rgba(11,56,157,0.55)]"
                    : "text-tbc-400 hover:text-tbc-500 hover:bg-tbc-50"
                }`}
              >
                <Icon width={16} height={16} />
                {t(id)}
              </button>
            );
          })}
        </nav>

        <div
          id={`tabpanel-${tab}`}
          role="tabpanel"
          aria-labelledby={`tab-${tab}`}
          tabIndex={0}
          className="focus:outline-none"
        >
          {tab === "customerRequest" && <RequestView onSubmitted={() => openTab("review")} />}
          {/* Keep the stream and purchase lock alive while visiting other wallet tabs. */}
          {(ladderVisited || tab === "offerLadder") && (
            <div hidden={tab !== "offerLadder"}><OfferLadder /></div>
          )}
          {tab === "timeline" && <TimelineView />}
          {tab === "review" && <ReviewPanel onOpenTimeline={() => openTab("timeline")} />}
          {tab === "mandate" && <MandateView />}
          {tab === "audit" && <AuditView onOpenTimeline={() => openTab("timeline")} />}
        </div>
      </section>

      {tab !== "offerLadder" && <aside className="h-fit min-w-0 xl:sticky xl:top-[80px]">
        <ContextRail />
      </aside>}
    </main>
  );
}

function AppFooter() {
  const { t } = useLanguage();
  return (
    <footer className="border-t border-tbc-100 bg-white/80 backdrop-blur">
      <div className="w-full px-4 sm:px-6 xl:px-10 py-3 text-xs text-tbc-400 font-medium flex flex-wrap items-center justify-between gap-2">
        <span>{t(bankDemo ? "testCatalogFooter" : "offlineReplayFooter")}</span>
      </div>
    </footer>
  );
}
