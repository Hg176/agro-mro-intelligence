/** Ganchos da contagem de uso (api/uso.ts). Um aviso por troca de tela e um por visita. */
import { useEffect } from "react";
import { useLocation } from "react-router";

import {
  contarTela,
  contarVisita,
  marcarPresenca,
  telaDoCaminho,
  type PaginaContada,
} from "@/api/uso";

/** Dentro da casca do /app: conta a tela a cada troca de caminho (não a cada render). */
export function useContarTela(): void {
  const { pathname } = useLocation();
  useEffect(() => {
    const tela = telaDoCaminho(pathname);
    if (tela !== null) contarTela(tela);
  }, [pathname]);
}

/** Landing e Criar conta: conta uma vez ao abrir a página. */
export function useContarVisita(pagina: PaginaContada): void {
  useEffect(() => {
    contarVisita(pagina);
  }, [pagina]);
}

export const PRESENCA_A_CADA_MS = 30_000;

/**
 * "Online agora": dentro da casca do /app, avisa a cada 30 s enquanto a aba está visível, e na hora
 * em que ela volta a ficar visível. Aba escondida ou fechada para de avisar (sai do online em até 2 min).
 */
export function usePresenca(): void {
  useEffect(() => {
    const visivel = () => document.visibilityState === "visible";
    if (visivel()) marcarPresenca();
    const relogio = setInterval(() => {
      if (visivel()) marcarPresenca();
    }, PRESENCA_A_CADA_MS);
    const aoMudar = () => {
      if (visivel()) marcarPresenca();
    };
    document.addEventListener("visibilitychange", aoMudar);
    return () => {
      clearInterval(relogio);
      document.removeEventListener("visibilitychange", aoMudar);
    };
  }, []);
}
