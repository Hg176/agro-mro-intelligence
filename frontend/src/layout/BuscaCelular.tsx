/**
 * Busca geral no celular (abaixo de 1024 px). Na tela Materiais o celular mostrava duas barras
 * de busca seguidas, e não ficava claro o que cada uma fazia. Aqui a busca geral vira um ícone na
 * barra verde (lei de Hick: uma escolha a menos à vista; Jakob: lupa que abre a busca é um padrão
 * conhecido). O toque abre a barra cobrindo a marca, num deslize da direita para a esquerda
 * (só com motion-safe), e o campo já recebe o foco.
 * Fecha no X, no Esc com o campo vazio e quando a rota muda (o usuário escolheu um resultado).
 */
import { Search, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router";

import { cn } from "@/lib/utils";

export function BuscaCelular({ busca }: { busca: ReactNode }) {
  const local = useLocation();
  const rota = `${local.pathname}${local.search}`;
  // Guarda a rota em que abriu: se a rota muda, a busca conta como fechada, sem efeito.
  const [abertaEm, setAbertaEm] = useState<string | null>(null);
  const aberta = abertaEm === rota;
  const painel = useRef<HTMLDivElement>(null);
  const botao = useRef<HTMLButtonElement>(null);
  const id = useId();

  const fechar = () => {
    setAbertaEm(null);
    botao.current?.focus();
  };

  // Ao abrir, o foco vai para o campo e o Esc
  // com o campo vazio fecha. Com texto, o primeiro Esc é da própria busca (fecha a lista ou limpa).
  useEffect(() => {
    const el = painel.current;
    if (!aberta || !el) return;
    const quadro = requestAnimationFrame(() => el.querySelector("input")?.focus());
    const tecla = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const campo = e.target;
      if (!(campo instanceof HTMLInputElement) || campo.value === "") {
        setAbertaEm(null);
        botao.current?.focus();
      }
    };
    el.addEventListener("keydown", tecla);
    return () => {
      cancelAnimationFrame(quadro);
      el.removeEventListener("keydown", tecla);
    };
  }, [aberta]);

  return (
    <>
      <button
        ref={botao}
        type="button"
        aria-label="Abrir busca"
        aria-expanded={aberta}
        aria-controls={id}
        onClick={() => setAbertaEm(rota)}
        className="ml-auto grid size-11 cursor-pointer place-items-center rounded-lg border-0 bg-transparent text-branco hover:bg-verde-800"
      >
        <Search aria-hidden="true" className="size-[22px]" />
      </button>
      <div
        ref={painel}
        id={id}
        role="search"
        aria-label="Busca geral"
        className={cn(
          // z-10: o sino e o avatar vêm depois no HTML e o sino é posicionado; sem isso ele fica por
          // cima do campo e rouba o toque. Cobre a barra inteira para o contador do sino, que sai um
          // pouco do botão, não aparecer na borda. O topo desconta o relógio no app instalado.
          "absolute inset-x-0 top-[env(safe-area-inset-top)] bottom-0 z-10 flex items-center gap-1 bg-verde-900 pr-[max(0.5rem,env(safe-area-inset-right))] pl-[max(0.5rem,env(safe-area-inset-left))]",
          // Revela da direita (onde fica a lupa) para a esquerda. A borda de baixo do recorte vai
          // longe para não cortar a lista de resultados, que abre abaixo do campo.
          "motion-safe:duration-300 motion-safe:ease-out",
          // Ao abrir, visibility muda na hora (o campo precisa aceitar o foco já no 1º quadro);
          // ao fechar, ela espera o fim da animação.
          aberta
            ? "visible [clip-path:inset(0_0_-100vh_0_round_0px)] opacity-100 motion-safe:transition-[clip-path,opacity]"
            : "invisible [clip-path:inset(0_0_-100vh_calc(100%-44px)_round_8px)] opacity-0 motion-safe:transition-[clip-path,opacity,visibility]",
        )}
      >
        <div className="relative z-20 min-w-0 flex-1">{busca}</div>
        <button
          type="button"
          aria-label="Fechar busca"
          onClick={fechar}
          className="grid size-11 shrink-0 cursor-pointer place-items-center rounded-lg border-0 bg-transparent text-verde-100 hover:bg-verde-800 hover:text-branco"
        >
          <X aria-hidden="true" className="size-5" />
        </button>
      </div>
    </>
  );
}
