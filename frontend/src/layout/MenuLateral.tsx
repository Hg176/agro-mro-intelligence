import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Leaf, LogOut, ShieldCheck, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router";

import { encerrarSessao, encerrarTodasAsSessoes } from "@/api/sessao";
import { limparBuscasRecentes } from "@/componentes/busca/recentes";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { AvatarConta } from "@/layout/BarraSuperior";
import { BuscaCelular } from "@/layout/BuscaCelular";
import { Sino } from "@/layout/Sino";
import { CartaoPlano } from "@/layout/CartaoPlano";
import { cn } from "@/lib/utils";
import { GRUPOS_MENU, telasDoMenu } from "@/rotas/mapa";
import { useSessao } from "@/sessao/contexto";
import { caminhoEscolherEspaco } from "@/sessao/RotaProtegida";

export const ITEM_MENU =
  "flex h-11 items-center gap-3 rounded-md px-3 text-corpo-m no-underline transition-colors motion-reduce:transition-none";

export const CLASSE_MENU =
  "rolagem-escura flex flex-col overflow-y-auto bg-verde-900 px-esp-16 pt-7 pb-esp-24 text-verde-100";

/** Marca do topo do menu (folha + Agro MRO INTELLIGENCE). O painel da equipe troca a assinatura. */
export function Marca({ para = "/", assinatura = "INTELLIGENCE" }) {
  return (
    <Link to={para} className="flex items-center gap-3 px-2 text-branco no-underline">
      <span className="grid size-10 place-items-center rounded-[11px] bg-ouro-500 text-verde-950">
        <Leaf aria-hidden="true" className="size-5" />
      </span>
      <span className="flex flex-col leading-none">
        <span className="text-[17px] font-semibold">Agro MRO</span>
        <span className="mt-1 text-[9px] font-semibold tracking-[0.24em] text-ouro-300">
          {assinatura}
        </span>
      </span>
    </Link>
  );
}

/**
 * Menu do sistema. Em telas de 1024 px ou mais é a coluna fixa verde-900 de 248px
 * (VisaoGeral.dc.html). Abaixo disso some, e a barra do topo (BarraMenuCelular) abre o mesmo
 * conteúdo numa gaveta pela esquerda (Jakob: padrão de "menu hambúrguer" que o usuário já conhece).
 */
export function MenuLateral() {
  return (
    <nav
      aria-label="Menu do sistema"
      className={cn(CLASSE_MENU, "sticky top-0 hidden h-screen w-[248px] shrink-0 lg:flex")}
    >
      <ConteudoMenu />
    </nav>
  );
}

/**
 * Barra do topo abaixo de 1024 px, como cabeçalho de app: marca, lupa da busca e avatar. O menu
 * completo abre numa gaveta pela aba "Mais" da barra de baixo (BarraAbasCelular), que fica ao
 * alcance do polegar; a gaveta fecha sozinha quando a rota muda (o usuário tocou num item).
 */
/**
 * Estado da gaveta do menu, aberta pelo botão Menu do topo ou pela aba "Mais" de baixo.
 * Guarda a rota em que a gaveta abriu: se a rota muda, ela conta como fechada, sem efeito.
 */
export function useGaveta() {
  const local = useLocation();
  const rota = `${local.pathname}${local.search}`;
  const [abertoEm, setAbertoEm] = useState<string | null>(null);
  return {
    aberto: abertoEm === rota,
    setAberto: (v: boolean) => setAbertoEm(v ? rota : null),
  };
}

export type Gaveta = ReturnType<typeof useGaveta>;

export function BarraMenuCelular({ busca, gaveta }: { busca?: ReactNode; gaveta: Gaveta }) {
  const { aberto, setAberto } = gaveta;

  return (
    // Área segura: no app instalado (tela cheia) a barra verde passa por trás do relógio e da
    // bateria do celular; o recuo do topo empurra só o conteúdo dela.
    <div className="sticky top-0 z-30 flex h-[calc(4rem+env(safe-area-inset-top))] items-center gap-2 bg-verde-900 pt-[env(safe-area-inset-top)] pr-[max(0.5rem,env(safe-area-inset-right))] pl-[max(0.5rem,env(safe-area-inset-left))] lg:hidden">
      <span className="pl-1">
        <Marca />
      </span>
      {busca ? <BuscaCelular busca={busca} /> : <span className="ml-auto" />}
      <Sino variante="verde" />
      <AvatarConta className="mr-1" />
      <Sheet open={aberto} onOpenChange={setAberto}>
        <SheetContent
          side="left"
          showCloseButton={false}
          className="w-[288px] max-w-[85vw] gap-0 border-r-0 bg-verde-900 p-0 pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] sm:max-w-[288px]"
        >
          <SheetTitle className="sr-only">Menu</SheetTitle>
          <SheetDescription className="sr-only">Telas do sistema e saída</SheetDescription>
          <nav aria-label="Menu do sistema" className={cn(CLASSE_MENU, "min-h-full")}>
            <ConteudoMenu
              fechar={
                <button
                  type="button"
                  aria-label="Fechar menu"
                  onClick={() => setAberto(false)}
                  className="ml-auto grid size-11 cursor-pointer place-items-center rounded-lg border-0 bg-transparent text-verde-100 hover:bg-verde-800 hover:text-branco"
                >
                  <X aria-hidden="true" className="size-5" />
                </button>
              }
            />
          </nav>
        </SheetContent>
      </Sheet>
    </div>
  );
}

function ConteudoMenu({ fechar }: { fechar?: ReactNode }) {
  const telas = telasDoMenu();
  const cliente = useQueryClient();
  const navegar = useNavigate();
  const local = useLocation();
  const { tem_outros_espacos: temOutrosEspacos, equipe } = useSessao();

  // "Sair de todos os aparelhos" segue o mesmo caminho do Sair; sem confirmação, porque a única
  // consequência é pedir login de novo nos outros aparelhos (Fitts: alvo de 44 px; Von Restorff:
  // fica discreto, abaixo do Sair, para não competir com ele).
  const sair = async (todas = false) => {
    try {
      await (todas ? encerrarTodasAsSessoes() : encerrarSessao());
    } finally {
      cliente.clear();
      limparBuscasRecentes();
      void navegar("/entrar", { replace: true });
    }
  };

  return (
    <>
      <div className="flex items-center">
        <Marca />
        {fechar}
      </div>

      {GRUPOS_MENU.map((grupo, i) => (
        <div key={grupo}>
          <p
            className={cn(
              "mx-2 mb-2 text-rotulo uppercase text-verde-300",
              i === 0 ? "mt-9" : "mt-esp-24",
            )}
          >
            {grupo}
          </p>
          <ul className="m-0 list-none p-0">
            {telas
              .filter((t) => t.grupo === grupo)
              .map((t) => (
                <li key={t.caminho}>
                  <NavLink
                    to={t.caminho}
                    className={({ isActive }) =>
                      cn(
                        ITEM_MENU,
                        isActive
                          ? "bg-verde-700 font-semibold text-branco"
                          : "font-medium text-verde-100 hover:bg-verde-800",
                      )
                    }
                  >
                    <t.icone aria-hidden="true" className="size-[18px] shrink-0" />
                    {t.titulo}
                  </NavLink>
                </li>
              ))}
          </ul>
        </div>
      ))}

      <div className="min-h-10 flex-1" />
      <CartaoPlano />
      {equipe && (
        <Link
          to="/admin/chamados"
          className={cn(ITEM_MENU, "mt-3 font-medium text-verde-100 hover:bg-verde-800")}
        >
          <ShieldCheck aria-hidden="true" className="size-[18px] shrink-0" />
          Painel da equipe
        </Link>
      )}
      {temOutrosEspacos && (
        <Link
          to={caminhoEscolherEspaco(`${local.pathname}${local.search}`)}
          className={cn(ITEM_MENU, "mt-3 font-medium text-verde-100 hover:bg-verde-800")}
        >
          <ArrowLeftRight aria-hidden="true" className="size-[18px] shrink-0" />
          Trocar de espaço
        </Link>
      )}
      <button
        type="button"
        onClick={() => void sair()}
        className={cn(
          ITEM_MENU,
          "mt-3 w-full cursor-pointer border-0 bg-transparent text-left font-medium text-verde-100 hover:bg-verde-800",
        )}
      >
        <LogOut aria-hidden="true" className="size-[18px] shrink-0" />
        Sair
      </button>
      <button
        type="button"
        onClick={() => void sair(true)}
        className="ml-[42px] inline-flex min-h-11 cursor-pointer items-center self-start border-0 bg-transparent p-0 text-left text-corpo-s text-verde-300 underline-offset-4 hover:text-branco hover:underline focus-visible:text-branco focus-visible:underline"
      >
        Sair de todos os aparelhos
      </button>
    </>
  );
}
