import { useLanguage } from "./i18n";
import { useState } from "react";
import { Disclosure } from "./components/Disclosure";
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
  const hasOrders = useWallet(s => s.orders.length > 0);
  const tabParam = new URLSearchParams(search).get("tab");
  const requestedTab = TABS.some(tab => tab.id === tabParam) ? tabParam as Tab : undefined;
  const [tab, setTab] = useState<Tab>(requestedTab ?? (bankDemo ? "customerRequest" : "review"));
  return (
    <main className="flex-1 w-full max-w-[1120px] mx-auto px-4 sm:px-6 py-5 sm:py-8">
      <section className="space-y-5 sm:space-y-6 min-w-0">

        <nav
          className="flex flex-wrap items-center gap-1 border-b border-tbc-100 pb-3"
          aria-label={t("walletName")}
        >
          {TABS.map(({ id, icon: Icon }) => {
            const active = tab === id;
            return (
              <button
                key={id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => {
                  setTab(id);
                  const url = new URL(window.location.href);
                  url.searchParams.set("tab", id);
                  window.history.replaceState(window.history.state, "", url);
                }}
                className={`inline-flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-sm font-bold transition whitespace-nowrap ${
                  active
                    ? "bg-tbc-500 text-white"
                    : "text-tbc-400 hover:text-tbc-500 hover:bg-tbc-50"
                }`}
              >
                <Icon width={16} height={16} />
                {t(id)}
              </button>
            );
          })}
        </nav>

        {(tab === "review" || tab === "timeline") && <><OrderPicker /><HeroOrder /></>}

        {tab === "customerRequest" && <RequestView onSubmitted={() => setTab("review")} />}
        {tab === "offerLadder" && <OfferLadder />}
        {tab === "timeline" && <TimelineView />}
        {tab === "review" && <ReviewPanel />}
        {tab === "mandate" && <MandateView />}
        {tab === "audit" && <AuditView onOpenTimeline={() => setTab("timeline")} />}
        {hasOrders && tab !== "offerLadder" && tab !== "review" && tab !== "timeline" && (
          <Disclosure title={t("currentOrderOverview")} className="card px-5 sm:px-7">
            <div className="space-y-4 pb-4"><OrderPicker /><HeroOrder /></div>
          </Disclosure>
        )}
        {tab !== "offerLadder" && (
          <Disclosure title={t("walletDetails")} className="border-t border-tbc-100 pt-2">
            <ContextRail />
          </Disclosure>
        )}
      </section>
    </main>
  );
}

function AppFooter() {
  const { t } = useLanguage();
  return (
    <footer className="border-t border-tbc-100 bg-white/80 backdrop-blur">
      <div className="w-full max-w-[1120px] mx-auto px-4 sm:px-6 py-3 text-xs text-tbc-400 font-medium flex flex-wrap items-center justify-between gap-2">
        <span>{t(bankDemo ? "testCatalogFooter" : "offlineReplayFooter")}</span>
      </div>
    </footer>
  );
}
