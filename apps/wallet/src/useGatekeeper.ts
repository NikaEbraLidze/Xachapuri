import { useEffect, useState } from "react";
import { api, type Profile } from "./api";

export type GatekeeperStatus =
  | { state: "loading" }
  | { state: "offline"; error: string }
  | { state: "online"; profile: Profile; checkedAt: string };

export function useGatekeeperStatus(pollMs = 5000): GatekeeperStatus {
  const [status, setStatus] = useState<GatekeeperStatus>({ state: "loading" });

  useEffect(() => {
    let cancelled = false;

    async function check() {
      try {
        await api.health();
        const profile = await api.profile();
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
