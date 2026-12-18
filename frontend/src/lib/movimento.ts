/**
 * "Reduzir movimento" do sistema (prefers-reduced-motion). As animações em JavaScript (números
 * que contam, gráficos que se desenham) só rodam quando ele está desligado. Sem matchMedia (jsdom
 * nos testes) vale como movimento reduzido: a tela já nasce no estado final.
 */
import { useSyncExternalStore } from "react";

const CONSULTA = "(prefers-reduced-motion: no-preference)";

function assinar(aviso: () => void) {
  if (typeof window === "undefined" || !window.matchMedia) return () => {};
  const consulta = window.matchMedia(CONSULTA);
  consulta.addEventListener("change", aviso);
  return () => consulta.removeEventListener("change", aviso);
}

function podeAnimar() {
  if (typeof window === "undefined" || !window.matchMedia) return false;
  return window.matchMedia(CONSULTA).matches;
}

export function usePodeAnimar() {
  return useSyncExternalStore(assinar, podeAnimar, () => false);
}

/**
 * Props de animação dos gráficos Recharts (linha que se desenha, barras que sobem), na entrada.
 * Tooltip continua sem animação.
 */
export function useAnimacaoGrafico() {
  const anima = usePodeAnimar();
  return {
    isAnimationActive: anima,
    animationDuration: 1100,
    animationEasing: "ease-out" as const,
  };
}
