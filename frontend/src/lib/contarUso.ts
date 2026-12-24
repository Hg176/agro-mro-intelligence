/** Ganchos da contagem de uso (api/uso.ts). Um aviso por troca de tela e um por visita. */
import { useEffect } from "react";
import { useLocation } from "react-router";

import { contarTela, contarVisita, telaDoCaminho, type PaginaContada } from "@/api/uso";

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
