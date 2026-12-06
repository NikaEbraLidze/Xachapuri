import { useLanguage, type MessageKey } from "./i18n";
import { useRef, useState } from "react";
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
import {
  IconAudit,
  IconLadder,
  IconMandate,
  IconReview,
  IconRequest,
  IconTimeline,
} from "./components/Icons";
import { useLocation } from "./router";

type Tab = "customerRequest" | "timeline" | "review" | "mandate" | "audit" | "offerLadder";

const TABS: {
  id: Tab;
  labelKey: MessageKey;
  icon: React.ComponentType<{ width?: number; height?: number }>;
}[] = [
  { id: "customerRequest", labelKey: "tabCustomerRequest", icon: IconRequest },
  { id: "offerLadder", labelKey: "tabOfferLadder", icon: IconLadder },
  { id: "timeline", labelKey: "timeline", icon: IconTimeline },
  { id: "review", labelKey: "review", icon: IconReview },
  { id: "mandate", labelKey: "mandate", icon: IconMandate },
  { id: "audit", labelKey: "audit", icon: IconAudit },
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
  const { search } = useLocation();
  const tabParam = new URLSearchParams(search).get("tab");
  const requestedTab = TABS.some((tab) => tab.id === tabParam) ? (tabParam as Tab) : undefined;
  const [tab, setTab] = useState<Tab>(requestedTab ?? (bankDemo ? "customerRequest" : "review"));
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
    setTab(nextId);
    tabRefs.current[nextId]?.focus();
  }

  return (
    <main
      className={`flex-1 w-full mx-auto px-4 sm:px-6 xl:px-10 py-4 sm:py-6 grid grid-cols-1 gap-4 sm:gap-6 ${
        tab === "offerLadder" ? "max-w-[1240px]" : "xl:grid-cols-[minmax(0,1fr)_340px]"
      }`}
    >
      <section className="space-y-4 sm:space-y-5 min-w-0">
        <nav className="tablist" role="tablist" aria-label={t("walletName")}>
          {TABS.map(({ id, labelKey, icon: Icon }, index) => {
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
                onClick={() => setTab(id)}
                onKeyDown={(event) => onTabKeyDown(event, index)}
                className={`tab ${active ? "tab-active" : ""}`}
              >
                <Icon width={16} height={16} />
                {t(labelKey)}
              </button>
            );
          })}
        </nav>

        {(tab === "timeline" || tab === "review" || tab === "audit") && (
          <div className="space-y-3">
            <OrderPicker compact />
            <HeroOrder compact />
          </div>
        )}

        <div
          id={`tabpanel-${tab}`}
          role="tabpanel"
          aria-labelledby={`tab-${tab}`}
          tabIndex={0}
          className="focus:outline-none"
        >
          {tab === "customerRequest" && <RequestView onSubmitted={() => setTab("review")} />}
          {tab === "offerLadder" && <OfferLadder />}
          {tab === "timeline" && <TimelineView />}
          {tab === "review" && <ReviewPanel />}
          {tab === "mandate" && <MandateView />}
          {tab === "audit" && <AuditView onOpenTimeline={() => setTab("timeline")} />}
        </div>
      </section>

      {tab !== "offerLadder" && (
        <aside className="h-fit min-w-0 xl:sticky xl:top-[80px]">
          <ContextRail onNavigate={setTab} />
        </aside>
      )}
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
