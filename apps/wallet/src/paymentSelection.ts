import { useSyncExternalStore } from "react";
import type { PaymentRoute } from "./types";

const key = "gaia-payment-provider";
const event = "gaia:payment-provider";
export const paymentRoutes: PaymentRoute[] = ["flitt", "stripe", "solana_devnet"];
export function selectedPaymentRoute(): PaymentRoute | undefined {
  try {
    const value = localStorage.getItem(key);
    return paymentRoutes.includes(value as PaymentRoute) ? value as PaymentRoute : undefined;
  } catch { return undefined; }
}
export function selectPaymentRoute(route: PaymentRoute) {
  localStorage.setItem(key, route);
  window.dispatchEvent(new Event(event));
}
export function useSelectedPaymentRoute() {
  return useSyncExternalStore(listener => {
    window.addEventListener(event, listener);
    window.addEventListener("storage", listener);
    return () => { window.removeEventListener(event, listener); window.removeEventListener("storage", listener); };
  }, selectedPaymentRoute);
}
