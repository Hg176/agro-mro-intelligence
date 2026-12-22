/**
 * Barra de navegação da landing, retrátil (pedido do Hugo, 21/12/2026):
 * - fixa no topo; transparente sobre o hero, verde sólido depois que a página rola;
 * - some ao rolar para baixo (passados 120 px) e volta ao rolar para cima, ao receber foco
 *   pelo teclado ou com o menu do celular aberto;
 * - no celular (< 1024 px) os links ficam num menu que desce com animação curta.
 * - sai e volta em 500 ms, com curva suave e esmaecer (saída refeita em 22/12).
 * Com "reduzir movimento" ela continua sumindo e voltando, mas sem deslizar.
 * Leis de UX: Jakob (padrão comum em sites), Fitts (alvos de 44 px), Hick (4 links + 2 ações).
 */
import { Leaf, Menu, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { variantesBotao } from "@/componentes/Botao";
import { cn } from "@/lib/utils";

const LINKS = [
  ["#como-funciona", "Como funciona"],
  ["#recursos", "O que você recebe"],
  ["#preco", "Preço"],
  ["#duvidas", "Dúvidas"],
] as const;

/** Quanto rolar antes de esconder, e a menor mudança que conta (evita tremer no trackpad). */
const ESCONDER_DEPOIS_DE = 120;
const SENSIBILIDADE = 6;

function useBarraRetratil() {
  const [rolou, setRolou] = useState(false);
  const [escondida, setEscondida] = useState(false);
  const ultimo = useRef(0);

  useEffect(() => {
    let pedido = 0;
    const aoRolar = () => {
      cancelAnimationFrame(pedido);
      pedido = requestAnimationFrame(() => {
        const y = window.scrollY;
        const delta = y - ultimo.current;
        setRolou(y > 8);
        if (y < ESCONDER_DEPOIS_DE) setEscondida(false);
        else if (delta > SENSIBILIDADE) setEscondida(true);
        else if (delta < -SENSIBILIDADE) setEscondida(false);
        if (Math.abs(delta) > SENSIBILIDADE) ultimo.current = y;
      });
    };
    window.addEventListener("scroll", aoRolar, { passive: true });
    return () => {
      window.removeEventListener("scroll", aoRolar);
      cancelAnimationFrame(pedido);
    };
  }, []);

  return { rolou, escondida, mostrar: () => setEscondida(false) };
}

export function BarraLanding({ testar }: { testar: string }) {
  const { rolou, escondida, mostrar } = useBarraRetratil();
  const [menuAberto, setMenuAberto] = useState(false);
  const oculta = escondida && !menuAberto;

  useEffect(() => {
    if (!menuAberto) return;
    const aoTeclar = (e: KeyboardEvent) => e.key === "Escape" && setMenuAberto(false);
    const telaGrande = window.matchMedia?.("(min-width: 1024px)");
    const aoMudar = (e: MediaQueryListEvent) => e.matches && setMenuAberto(false);
    window.addEventListener("keydown", aoTeclar);
    telaGrande?.addEventListener("change", aoMudar);
    return () => {
      window.removeEventListener("keydown", aoTeclar);
      telaGrande?.removeEventListener("change", aoMudar);
    };
  }, [menuAberto]);

  return (
    <div
      onFocusCapture={mostrar}
      className={cn(
        "fixed inset-x-0 top-0 z-40 text-branco transition-[translate,opacity,background-color,box-shadow] motion-reduce:transition-none",
        // Sai e volta com a mesma suavidade (Hugo, 22/12: a saída parecia um corte; o motivo era
        // que o Tailwind 4 move com a propriedade `translate`, que não estava na transição). Sai em 500 ms com curva suave nas duas pontas, esmaecendo junto; volta em
        // 500 ms desacelerando no fim.
        oculta
          ? "-translate-y-full opacity-0 duration-500 ease-[cubic-bezier(0.45,0,0.2,1)]"
          : "translate-y-0 opacity-100 duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]",
        rolou || menuAberto ? "bg-verde-900/95 backdrop-blur-sm" : "bg-transparent",
        (rolou || menuAberto) && !oculta && "shadow-[0_1px_0_var(--verde-800)]",
      )}
    >
      <nav
        aria-label="Principal"
        className="mx-auto flex max-w-[1280px] items-center gap-6 px-6 py-3.5 lg:px-20"
      >
        <a href="#topo" className="flex items-center gap-3 text-branco no-underline">
          <span className="grid size-10 place-items-center rounded-[11px] bg-ouro-500">
            <Leaf aria-hidden="true" className="size-5 text-verde-950" />
          </span>
          <span className="flex flex-col leading-none">
            <span className="text-[17px] font-semibold">Agro MRO</span>
            <span className="mt-1 text-[9px] font-semibold tracking-[0.24em] text-ouro-300">
              INTELLIGENCE
            </span>
          </span>
        </a>
        <div className="hidden flex-1 justify-center gap-1 lg:flex">
          {LINKS.map(([href, texto]) => (
            <a
              key={href}
              href={href}
              className="relative px-3 py-2.5 text-[14px] text-verde-100 no-underline transition-colors hover:text-branco after:absolute after:inset-x-3 after:bottom-1.5 after:h-px after:origin-left after:scale-x-0 after:bg-ouro-300 after:transition-transform after:duration-300 hover:after:scale-x-100 motion-reduce:after:transition-none"
            >
              {texto}
            </a>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2 lg:ml-0">
          <Link
            to="/entrar"
            className="inline-flex min-h-11 items-center px-3 text-[14px] font-semibold text-branco no-underline sm:px-4"
          >
            Entrar
          </Link>
          <Link to={testar} className={cn(variantesBotao({ variant: "cta" }), "max-sm:hidden")}>
            Testar grátis
          </Link>
          <button
            type="button"
            aria-expanded={menuAberto}
            aria-controls="menu-landing"
            aria-label={menuAberto ? "Fechar menu" : "Abrir menu"}
            onClick={() => setMenuAberto((v) => !v)}
            className="grid size-11 cursor-pointer place-items-center rounded-lg bg-transparent text-branco hover:bg-verde-800 lg:hidden"
          >
            {menuAberto ? (
              <X aria-hidden="true" className="size-6" />
            ) : (
              <Menu aria-hidden="true" className="size-6" />
            )}
          </button>
        </div>
      </nav>
      <div
        id="menu-landing"
        hidden={!menuAberto}
        className="border-t border-verde-800 px-6 pb-5 motion-safe:animate-entrada lg:hidden"
      >
        <ul className="m-0 flex list-none flex-col p-0 pt-2">
          {LINKS.map(([href, texto]) => (
            <li key={href}>
              <a
                href={href}
                onClick={() => setMenuAberto(false)}
                className="flex min-h-12 items-center border-b border-verde-800 text-[16px] text-verde-100 no-underline hover:text-branco"
              >
                {texto}
              </a>
            </li>
          ))}
        </ul>
        <Link
          to={testar}
          className={cn(
            variantesBotao({ variant: "cta", size: "grande" }),
            "mt-4 w-full sm:hidden",
          )}
        >
          Testar grátis
        </Link>
      </div>
    </div>
  );
}
