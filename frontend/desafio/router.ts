import { useEffect, useState } from "react";

export type Route =
  | { view: "month"; month: string | null }
  | { view: "season"; year: number | null };

export function parseRoute(hash: string): Route {
  const [head, tail] = hash.replace(/^#\/?/, "").split("/");
  if (head === "ano") {
    return { view: "season", year: tail && /^\d{4}$/.test(tail) ? Number(tail) : null };
  }
  return {
    view: "month",
    month: head === "mes" && tail && /^\d{4}-(0[1-9]|1[0-2])$/.test(tail) ? tail : null,
  };
}

export function useRoute(): Route {
  const [hash, setHash] = useState(() => window.location.hash);

  useEffect(() => {
    const onChange = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [hash]);

  return parseRoute(hash);
}
