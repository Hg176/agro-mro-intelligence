import { Box, ClipboardList, LayoutDashboard, Menu, Upload, type LucideIcon } from "lucide-react";
import { NavLink, useLocation } from "react-router";

import { inteiro } from "@/lib/formato";
import { cn } from "@/lib/utils";

/** contagem: o que pede ação naquela tela (painel da equipe). Zero não aparece. */
export type Aba = { caminho: string; titulo: string; icone: LucideIcon; contagem?: number };

/**
 * As quatro telas de uso diário. Nomes curtos porque cabem embaixo do ícone (as mesmas telas do
 * menu: Visão geral, Materiais, Planejamento e Importar dados).
 */
export const ABAS: Aba[] = [
  { caminho: "/app/visao-geral", titulo: "Visão geral", icone: LayoutDashboard },
  { caminho: "/app/materiais", titulo: "Materiais", icone: Box },
  { caminho: "/app/planejamento", titulo: "Planejamento", icone: ClipboardList },
  { caminho: "/app/importar", titulo: "Importar", icone: Upload },
];

const ITEM =
  "group flex min-h-14 flex-1 cursor-pointer flex-col items-center justify-center gap-1 border-0 bg-transparent px-1 pt-1.5 pb-1 text-[11px] leading-none font-semibold no-underline select-none";

/** Pílula atrás do ícone: some na aba inativa, cresce do centro na ativa. */
function Icone({
  icone: IconeAba,
  ativa,
  contagem = 0,
}: {
  icone: LucideIcon;
  ativa: boolean;
  contagem?: number;
}) {
  return (
    <span className="relative grid h-8 w-14 place-items-center">
      <span
        aria-hidden="true"
        className={cn(
          "absolute inset-0 rounded-full bg-verde-100 motion-safe:transition-transform motion-safe:duration-300 motion-safe:ease-out",
          ativa ? "scale-x-100" : "scale-x-0",
        )}
      />
      <IconeAba
        aria-hidden="true"
        className="relative size-[22px] motion-safe:transition-transform motion-safe:duration-150 group-active:scale-90"
      />
      {contagem > 0 && (
        <span
          aria-hidden="true"
          className="absolute -top-0.5 right-1 grid h-[18px] min-w-[18px] place-items-center rounded-pill bg-status-ruptura px-1 text-[10px] leading-none font-semibold text-branco tabular-nums"
        >
          {inteiro(contagem)}
        </span>
      )}
    </span>
  );
}

/**
 * Barra de abas fixa embaixo, só abaixo de 1024 px: o jeito de navegar de app de celular (Jakob:
 * é o padrão que o usuário já conhece; Fitts: fica onde o polegar alcança, alvos de 56 px de
 * altura; Hick: quatro telas do dia a dia e "Mais", que abre o menu completo).
 */
export function BarraAbasCelular({
  abas = ABAS,
  abrirMenu,
  menuAberto,
}: {
  abas?: readonly Aba[];
  abrirMenu: () => void;
  menuAberto: boolean;
}) {
  const { pathname } = useLocation();
  const emAba = abas.some((a) => pathname === a.caminho || pathname.startsWith(`${a.caminho}/`));

  return (
    <nav
      aria-label="Atalhos"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-branco/95 pb-[env(safe-area-inset-bottom)] shadow-[0_-4px_16px_rgb(11_42_32/0.06)] backdrop-blur lg:hidden"
    >
      <ul className="mx-auto my-0 flex max-w-xl list-none py-0 pr-[max(0.25rem,env(safe-area-inset-right))] pl-[max(0.25rem,env(safe-area-inset-left))]">
        {abas.map((aba) => (
          <li key={aba.caminho} className="flex flex-1">
            <NavLink
              to={aba.caminho}
              className={({ isActive }) =>
                cn(ITEM, isActive ? "text-verde-800" : "text-tinta-500 hover:text-verde-800")
              }
            >
              {({ isActive }) => (
                <>
                  <Icone icone={aba.icone} ativa={isActive} contagem={aba.contagem} />
                  {aba.titulo}
                  {aba.contagem ? (
                    <>
                      {" "}
                      <span className="sr-only">({inteiro(aba.contagem)})</span>
                    </>
                  ) : null}
                </>
              )}
            </NavLink>
          </li>
        ))}
        <li className="flex flex-1">
          <button
            type="button"
            aria-haspopup="dialog"
            aria-expanded={menuAberto}
            onClick={abrirMenu}
            className={cn(
              ITEM,
              !emAba || menuAberto ? "text-verde-800" : "text-tinta-500 hover:text-verde-800",
            )}
          >
            <Icone icone={Menu} ativa={!emAba || menuAberto} />
            Mais
          </button>
        </li>
      </ul>
    </nav>
  );
}
