import type { ReactNode } from "react";
import { Navigate, Outlet, useLocation } from "react-router";

import { BuscaGlobal } from "@/componentes/busca/BuscaGlobal";
import { AvisoSomenteLeitura } from "@/layout/AvisoSomenteLeitura";
import { BarraSuperior } from "@/layout/BarraSuperior";
import { BarraMenuCelular, MenuLateral } from "@/layout/MenuLateral";
import { useTelaLarga } from "@/lib/telaLarga";
import { useSessao } from "@/sessao/contexto";

export const ID_CONTEUDO = "conteudo";

/**
 * Conta bloqueada (estorno ou contestação no cartão): o backend responde 403 em tudo que não é
 * sessão, plano e conta. A casca leva direto para Seu plano, onde está o motivo e o contato.
 */
const LIVRES_NO_BLOQUEIO = ["/app/plano", "/app/conta"];

/** Pular para o conteúdo: primeiro elemento focável da página. */
export function PularParaConteudo() {
  return (
    <a
      href={`#${ID_CONTEUDO}`}
      className="sr-only z-50 rounded-lg bg-verde-700 px-esp-16 py-3 text-botao text-branco focus:not-sr-only focus:fixed focus:top-4 focus:left-4"
    >
      Pular para o conteúdo
    </a>
  );
}

/**
 * Casca do app (VisaoGeral.dc.html): menu lateral de 248px + conteúdo com padding
 * 32/40/56 e coluna de até 1200px, gap de 28px entre blocos.
 * Abaixo de 1024 px o menu vira gaveta (BarraMenuCelular) e o respiro lateral cai para 16/24 px.
 */
export function LayoutApp({ busca = <BuscaGlobal /> }: { busca?: ReactNode }) {
  // Uma busca geral só na página: na barra superior (1024 px ou mais) ou atrás da lupa da barra
  // verde (celular e tablet), para não repetir ids nem o estado do campo.
  const larga = useTelaLarga();
  const { plano } = useSessao();
  const { pathname } = useLocation();
  if (
    plano.estado === "bloqueado" &&
    !LIVRES_NO_BLOQUEIO.some((c) => pathname === c || pathname.startsWith(`${c}/`))
  ) {
    return <Navigate to="/app/plano" replace />;
  }
  return (
    <div className="flex min-h-screen flex-col bg-background lg:flex-row">
      <PularParaConteudo />
      <BarraMenuCelular busca={larga ? undefined : busca} />
      <MenuLateral />
      <div className="min-w-0 flex-1 px-4 pt-5 pb-10 sm:px-6 sm:pt-6 lg:px-10 lg:pt-8 lg:pb-14">
        <div className="mx-auto flex max-w-[1200px] flex-col gap-5 sm:gap-7">
          <BarraSuperior busca={larga ? busca : undefined} />
          <AvisoSomenteLeitura />
          <main
            id={ID_CONTEUDO}
            tabIndex={-1}
            className="flex min-w-0 flex-col gap-5 outline-none sm:gap-7"
          >
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  );
}
