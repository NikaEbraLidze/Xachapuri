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
import {
  IconAudit,
  IconMandate,
  IconReview,
  IconTimeline,
} from "./components/Icons";
import { useLocation } from "./router";

type Tab = "timeline" | "review" | "mandate" | "audit";

const TABS: {
  id: Tab;
  label: string;
  icon: React.ComponentType<{ width?: number; height?: number }>;
}[] = [
  { id: "timeline", label: "Timeline", icon: IconTimeline },
  { id: "review", label: "Review", icon: IconReview },
  { id: "mandate", label: "Mandate", icon: IconMandate },
  { id: "audit", label: "Audit", icon: IconAudit },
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
  const [tab, setTab] = useState<Tab>("review");
  return (
    <main className="flex-1 w-full mx-auto px-4 sm:px-6 xl:px-10 py-4 sm:py-6 grid gap-4 sm:gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
      <section className="space-y-4 sm:space-y-6 min-w-0">
        <OrderPicker />
        <HeroOrder />

        <nav
          className="card inline-flex flex-wrap items-center gap-1 p-1.5"
          role="tablist"
        >
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                role="tab"
                aria-selected={active}
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-sm font-bold transition whitespace-nowrap ${
                  active
                    ? "bg-tbc-500 text-white shadow-[0_6px_14px_-6px_rgba(11,56,157,0.55)]"
                    : "text-tbc-400 hover:text-tbc-500 hover:bg-tbc-50"
                }`}
              >
                <Icon width={16} height={16} />
                {t.label}
              </button>
            );
          })}
        </nav>

        {tab === "timeline" && <TimelineView />}
        {tab === "review" && <ReviewPanel />}
        {tab === "mandate" && <MandateView />}
        {tab === "audit" && <AuditView />}
      </section>

      <aside className="h-fit xl:sticky xl:top-[80px]">
        <ContextRail />
      </aside>
    </main>
  );
}

function AppFooter() {
  return (
    <footer className="border-t border-tbc-100 bg-white/80 backdrop-blur">
      <div className="w-full px-4 sm:px-6 xl:px-10 py-3 text-xs text-tbc-400 font-medium flex flex-wrap items-center justify-between gap-2">
        <span>
          apps/wallet · Mariam · replays fixtures from{" "}
          <span className="mono !text-tbc-500">contracts/fixtures</span>
        </span>
        <span>no payment calls are made from this UI</span>
      </div>
    </footer>
  );
}
