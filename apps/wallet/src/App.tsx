import { useLanguage } from "./i18n";
import { useState } from "react";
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
  IconMandate,
  IconReview,
  IconRequest,
  IconTimeline,
} from "./components/Icons";
import { useLocation } from "./router";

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
  const { search } = useLocation();
  const tabParam = new URLSearchParams(search).get("tab");
  const requestedTab = TABS.some(tab => tab.id === tabParam) ? tabParam as Tab : undefined;
  const [tab, setTab] = useState<Tab>(requestedTab ?? (bankDemo ? "customerRequest" : "review"));
  return (
    <main className={`flex-1 w-full mx-auto px-4 sm:px-6 xl:px-10 py-4 sm:py-6 grid grid-cols-1 gap-4 sm:gap-6 ${tab === "offerLadder" ? "max-w-[1240px]" : "xl:grid-cols-[minmax(0,1fr)_340px]"}`}>
      <section className="space-y-4 sm:space-y-6 min-w-0">
        {tab !== "offerLadder" && <><OrderPicker /><HeroOrder /></>}

        <nav
          className="card inline-flex flex-wrap items-center gap-1 p-1.5"
          role="tablist"
        >
          {TABS.map(({ id, icon: Icon }) => {
            const active = tab === id;
            return (
              <button
                key={id}
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setTab(id);
                  const url = new URL(window.location.href);
                  url.searchParams.set("tab", id);
                  window.history.replaceState(window.history.state, "", url);
                }}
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

        {tab === "customerRequest" && <RequestView onSubmitted={() => setTab("review")} />}
        {tab === "offerLadder" && <OfferLadder />}
        {tab === "timeline" && <TimelineView />}
        {tab === "review" && <ReviewPanel />}
        {tab === "mandate" && <MandateView />}
        {tab === "audit" && <AuditView onOpenTimeline={() => setTab("timeline")} />}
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
