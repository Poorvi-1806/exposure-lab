// Motion helpers. Every effect checks "reduce motion" (an OS setting) and switches itself off.
import { useEffect, useState } from "react";
import Lenis from "lenis";

const query = "(prefers-reduced-motion: reduce)";
export const prefersReduced = () => !!window.matchMedia?.(query).matches;

export function useReducedMotion() {
  const [reduced, setReduced] = useState(prefersReduced);
  useEffect(() => {
    const m = window.matchMedia?.(query);
    if (!m) return;
    const on = () => setReduced(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return reduced;
}

// Lenis smooth scrolling for the whole page. Elements marked data-lenis-prevent (the left score
// panel, the AI chat, dialogs) keep normal scrolling.
export function useSmoothScroll() {
  const reduced = useReducedMotion();
  useEffect(() => {
    if (reduced) return;
    const lenis = new Lenis({ autoRaf: true, lerp: 0.12, smoothWheel: true });
    return () => lenis.destroy();
  }, [reduced]);
}
