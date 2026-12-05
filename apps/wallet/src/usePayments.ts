import { useEffect, useState } from "react";
import { paymentsApi, type PaymentsProfile } from "./payments";

export type PaymentsStatus =
  | { state: "loading" }
  | { state: "offline"; error: string }
  | { state: "online"; profile: PaymentsProfile; checkedAt: string };

export function usePaymentsStatus(pollMs = 10000): PaymentsStatus {
  const [status, setStatus] = useState<PaymentsStatus>({ state: "loading" });

  useEffect(() => {
    let cancelled = false;

    async function check() {
      try {
        await paymentsApi.health();
        let profile: PaymentsProfile = {};
        try {
          profile = await paymentsApi.profile();
        } catch {
          // health was ok but profile might not exist in older builds;
          // treat as online with an empty profile.
        }
        if (!cancelled) {
          setStatus({
            state: "online",
            profile,
            checkedAt: new Date().toISOString(),
          });
        }
      } catch (e) {
        if (!cancelled) {
          setStatus({ state: "offline", error: (e as Error).message });
        }
      }
    }

    check();
    const id = setInterval(check, pollMs);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [pollMs]);

  return status;
}
