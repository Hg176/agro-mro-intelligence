/**
 * Diz se a tela tem 1024 px ou mais (o ponto em que o menu lateral aparece fixo).
 * Sem matchMedia (jsdom nos testes) vale como tela larga, o layout de desktop.
 */
import { useSyncExternalStore } from "react";

export const CONSULTA_TELA_LARGA = "(min-width: 1024px)";

function assinar(aviso: () => void) {
  if (typeof window === "undefined" || !window.matchMedia) return () => {};
  const consulta = window.matchMedia(CONSULTA_TELA_LARGA);
  consulta.addEventListener("change", aviso);
  return () => consulta.removeEventListener("change", aviso);
}

function ler() {
  if (typeof window === "undefined" || !window.matchMedia) return true;
  return window.matchMedia(CONSULTA_TELA_LARGA).matches;
}

export function useTelaLarga() {
  return useSyncExternalStore(assinar, ler, () => true);
}
