/**
 * Casca do painel da equipe: a mesma do app (menu verde à esquerda; no celular, barra no topo e
 * abas embaixo), com a assinatura "PAINEL DA EQUIPE" para nunca confundir com a tela do cliente.
 * Os números do menu são o que pede ação agora. Leis: Jakob, Miller (8 itens, em blocos de leitura curtos), Von Restorff (só o
 * que pede ação ganha número).
 */
import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowLeft,
  ChartColumn,
  CreditCard,
  HeartPulse,
  LogOut,
  Megaphone,
  MessagesSquare,
  ScrollText,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link, NavLink } from "react-router";

import { sairDoPainel, type AcessoPainel, type ContadoresPainel } from "@/api/admin";
import { chaves } from "@/api/chaves";
import { useContadores } from "@/api/hooks/admin";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { BarraAbasCelular } from "@/layout/BarraAbasCelular";
import { ID_CONTEUDO, PularParaConteudo } from "@/layout/LayoutApp";
import { CLASSE_MENU, ITEM_MENU, Marca, useGaveta } from "@/layout/MenuLateral";
import { dataComHora, inteiro } from "@/lib/formato";
import { useTelaLarga } from "@/lib/telaLarga";
import { cn } from "@/lib/utils";

type Item = {
  caminho: string;
  titulo: string;
  icone: LucideIcon;
  conta?: keyof ContadoresPainel;
};

const ITENS: readonly Item[] = [
  { caminho: "/admin/chamados", titulo: "Chamados", icone: MessagesSquare, conta: "chamados" },
  { caminho: "/admin/clientes", titulo: "Clientes", icone: Users, conta: "clientes" },
  { caminho: "/admin/cobranca", titulo: "Cobrança", icone: CreditCard, conta: "cobranca" },
  { caminho: "/admin/saude", titulo: "Saúde", icone: HeartPulse, conta: "saude" },
  { caminho: "/admin/numeros", titulo: "Números", icone: ChartColumn },
  { caminho: "/admin/uso", titulo: "Uso", icone: Activity },
  { caminho: "/admin/novidades", titulo: "Novidades", icone: Megaphone },
  { caminho: "/admin/registro", titulo: "Registro", icone: ScrollText },
];

const contagem = (c: ContadoresPainel | undefined, item: Item) =>
  (item.conta && c?.[item.conta]) ?? 0;

const MarcaPainel = () => <Marca para="/admin/chamados" assinatura="PAINEL DA EQUIPE" />;

function Menu({
  acesso,
  contadores,
  fechar,
}: {
  acesso: AcessoPainel;
  contadores: ContadoresPainel | undefined;
  fechar?: ReactNode;
}) {
  const cliente = useQueryClient();
  const sair = async () => {
    try {
      await sairDoPainel();
    } finally {
      cliente.removeQueries({ queryKey: chaves.painel });
      void cliente.invalidateQueries({ queryKey: chaves.acessoPainel });
    }
  };
  return (
    <>
      <div className="flex items-center">
        <MarcaPainel />
        {fechar}
      </div>
      <ul className="mt-9 mb-0 list-none p-0">
        {ITENS.map((item) => {
          const n = contagem(contadores, item);
          return (
            <li key={item.caminho}>
              <NavLink
                to={item.caminho}
                className={({ isActive }) =>
                  cn(
                    ITEM_MENU,
                    isActive
                      ? "bg-verde-700 font-semibold text-branco"
                      : "font-medium text-verde-100 hover:bg-verde-800",
                  )
                }
              >
                <item.icone aria-hidden="true" className="size-[18px] shrink-0" />
                <span className="flex-1">{item.titulo}</span>
                {n > 0 && (
                  <>
                    {" "}
                    <span className="rounded-pill bg-ouro-500 px-2 py-0.5 text-xs leading-4 font-semibold text-verde-950 tabular-nums">
                      {inteiro(n)}
                    </span>
                  </>
                )}
              </NavLink>
            </li>
          );
        })}
      </ul>
      <div className="min-h-10 flex-1" />
      <p className="mx-3 mt-0 mb-2 text-corpo-s text-verde-300">
        {acesso.nome}
        {acesso.vale_ate && (
          <>
            <br />
            Aberto até {dataComHora(acesso.vale_ate)}
          </>
        )}
      </p>
      <Link
        to="/app/visao-geral"
        className={cn(ITEM_MENU, "font-medium text-verde-100 hover:bg-verde-800")}
      >
        <ArrowLeft aria-hidden="true" className="size-[18px] shrink-0" />
        Voltar ao sistema
      </Link>
      <button
        type="button"
        onClick={() => void sair()}
        className={cn(
          ITEM_MENU,
          "w-full cursor-pointer border-0 bg-transparent text-left font-medium text-verde-100 hover:bg-verde-800",
        )}
      >
        <LogOut aria-hidden="true" className="size-[18px] shrink-0" />
        Fechar o painel
      </button>
    </>
  );
}

export function CascaPainel({ acesso, children }: { acesso: AcessoPainel; children: ReactNode }) {
  const larga = useTelaLarga();
  const gaveta = useGaveta();
  const { data: contadores } = useContadores();
  const menu = { acesso, contadores };
  return (
    <div className="flex min-h-screen flex-col bg-background lg:flex-row">
      <PularParaConteudo />
      {larga ? (
        <nav
          aria-label="Menu do painel"
          className={cn(CLASSE_MENU, "sticky top-0 h-screen w-[248px] shrink-0")}
        >
          <Menu {...menu} />
        </nav>
      ) : (
        <>
          <header className="sticky top-0 z-30 flex h-[calc(4rem+env(safe-area-inset-top))] items-center bg-verde-900 px-3 pt-[env(safe-area-inset-top)]">
            <MarcaPainel />
          </header>
          <Sheet open={gaveta.aberto} onOpenChange={gaveta.setAberto}>
            <SheetContent
              side="left"
              showCloseButton={false}
              className="w-[288px] max-w-[85vw] gap-0 border-r-0 bg-verde-900 p-0 pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] sm:max-w-[288px]"
            >
              <SheetTitle className="sr-only">Menu do painel</SheetTitle>
              <SheetDescription className="sr-only">Telas do painel e saída</SheetDescription>
              <nav aria-label="Menu do painel" className={cn(CLASSE_MENU, "min-h-full")}>
                <Menu
                  {...menu}
                  fechar={
                    <button
                      type="button"
                      aria-label="Fechar menu"
                      onClick={() => gaveta.setAberto(false)}
                      className="ml-auto grid size-11 cursor-pointer place-items-center rounded-lg border-0 bg-transparent text-verde-100 hover:bg-verde-800 hover:text-branco"
                    >
                      <X aria-hidden="true" className="size-5" />
                    </button>
                  }
                />
              </nav>
            </SheetContent>
          </Sheet>
        </>
      )}
      <div className="min-w-0 flex-1 px-4 pt-5 pb-[calc(6rem+env(safe-area-inset-bottom))] sm:px-6 sm:pt-6 lg:px-10 lg:pt-8 lg:pb-14">
        <main
          id={ID_CONTEUDO}
          tabIndex={-1}
          className="mx-auto flex max-w-[1200px] min-w-0 flex-col gap-5 outline-none sm:gap-7"
        >
          {children}
        </main>
      </div>
      {!larga && (
        <BarraAbasCelular
          abas={ITENS.slice(0, 4).map((i) => ({ ...i, contagem: contagem(contadores, i) }))}
          abrirMenu={() => gaveta.setAberto(true)}
          menuAberto={gaveta.aberto}
        />
      )}
    </div>
  );
}
