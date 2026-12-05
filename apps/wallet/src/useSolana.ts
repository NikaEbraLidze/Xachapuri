import { useEffect, useState } from "react";
import { solanaApi, type SolanaHealth } from "./solana";

export type SolanaAdapterStatus =
  | { state: "loading" }
  | { state: "offline"; error: string }
  | { state: "online"; health: SolanaHealth; checkedAt: string };

export function useSolanaStatus(pollMs = 10000): SolanaAdapterStatus {
  const [status, setStatus] = useState<SolanaAdapterStatus>({ state: "loading" });

  useEffect(() => {
    let cancelled = false;

    async function check() {
      try {
        const health = await solanaApi.health();
        if (!cancelled) {
          setStatus({
            state: "online",
            health,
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
