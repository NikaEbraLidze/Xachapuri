import { useEffect, useState } from "react";

// Tiny path-based router. We only need to switch between the wallet root,
// /checkout/success and /checkout/cancel. If routing gets more complex,
// swap this for react-router.

const NAV_EVENT = "gaia:navigate";

export function useLocation() {
  const [loc, setLoc] = useState(() => ({
    pathname: window.location.pathname,
    search: window.location.search,
  }));

  useEffect(() => {
    const read = () =>
      setLoc({
        pathname: window.location.pathname,
        search: window.location.search,
      });
    window.addEventListener("popstate", read);
    window.addEventListener(NAV_EVENT, read);
    return () => {
      window.removeEventListener("popstate", read);
      window.removeEventListener(NAV_EVENT, read);
    };
  }, []);

  return loc;
}

export function navigate(path: string) {
  if (path === window.location.pathname + window.location.search) return;
  window.history.pushState(null, "", path);
  window.dispatchEvent(new Event(NAV_EVENT));
}

export function useQuery() {
  const { search } = useLocation();
  return new URLSearchParams(search);
}
