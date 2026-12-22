/**
 * Cartões que passam sozinhos na landing (pedido do Hugo, 22/12/2026: o visitante não percebia
 * que dava para clicar em "Escolha o próximo ponto").
 *
 * - Só anda com a seção na tela; pausa com o mouse ou o foco do teclado em cima do bloco.
 * - Depois do primeiro clique do visitante, para de vez: quem clicou já entendeu e manda.
 * - O tempo é marcado por uma animação invisível no item ativo: quando ela termina, avança.
 *   A barrinha visível saiu a pedido do Hugo (22/12). Com "reduzir movimento", nada anda.
 *
 * Tempo de cada cartão = tempo de leitura do texto que está aberto no painel:
 *   palavras ÷ 230 palavras/min (média de leitura silenciosa de adulto em texto corrido)
 *   + 1,5 s para bater o olho no exemplo visual; limitado entre 6 s e 20 s.
 * Medido em 22/12 (palavras → tempo): GPS 49–90 → 14–20 s; jornada 41–54 → 12–16 s;
 * perfis 24–28 → 8–9 s. Quem lê mais devagar pausa com o mouse em cima.
 */
import { useEffect, useMemo, useState } from "react";

import { usePodeAnimar } from "@/lib/movimento";
import { cn } from "@/lib/utils";

const PALAVRAS_POR_MINUTO = 230;
const OLHAR_EXEMPLO_MS = 1500;
const MINIMO_MS = 6000;
const MAXIMO_MS = 20000;

export function tempoDeLeitura(texto: string): number {
  const palavras = texto.trim().split(/\s+/).filter(Boolean).length;
  const ms = (palavras / PALAVRAS_POR_MINUTO) * 60_000 + OLHAR_EXEMPLO_MS;
  return Math.round(Math.min(MAXIMO_MS, Math.max(MINIMO_MS, ms)));
}

/**
 * `marcarArea`: o bloco que pausa com mouse/foco e que precisa estar na tela.
 * `marcarPainel`: o conteúdo aberto (com key = item atual), de onde sai o texto para medir o
 * tempo de leitura. Os dois são callback refs: o elemento novo chega a cada troca de cartão.
 */
export function useAutoAvanco(atual: number, total: number, irPara: (i: number) => void) {
  const anima = usePodeAnimar();
  const [area, marcarArea] = useState<HTMLElement | null>(null);
  const [painel, marcarPainel] = useState<HTMLElement | null>(null);
  const [visivel, setVisivel] = useState(false);
  const [pausado, setPausado] = useState(false);
  const [desligado, setDesligado] = useState(false);
  const temObservador = typeof IntersectionObserver !== "undefined";
  const ligado = anima && temObservador && !desligado;

  useEffect(() => {
    if (!ligado || !area) return;
    const observador = new IntersectionObserver(
      (entradas) => setVisivel(entradas.some((e) => e.isIntersecting)),
      { threshold: 0.4 },
    );
    observador.observe(area);
    const pausar = () => setPausado(true);
    const seguir = () => setPausado(false);
    const aoSairFoco = (e: FocusEvent) => {
      if (!area.contains(e.relatedTarget as Node | null)) setPausado(false);
    };
    area.addEventListener("mouseenter", pausar);
    area.addEventListener("mouseleave", seguir);
    area.addEventListener("focusin", pausar);
    area.addEventListener("focusout", aoSairFoco);
    return () => {
      observador.disconnect();
      area.removeEventListener("mouseenter", pausar);
      area.removeEventListener("mouseleave", seguir);
      area.removeEventListener("focusin", pausar);
      area.removeEventListener("focusout", aoSairFoco);
    };
  }, [ligado, area]);

  // Tempo do texto do painel que acabou de abrir (o elemento muda a cada troca de cartão).
  const duracaoMs = useMemo(
    () => (painel ? tempoDeLeitura(painel.textContent ?? "") : MINIMO_MS),
    [painel],
  );

  return {
    marcarArea,
    marcarPainel,
    ligado,
    rodando: ligado && visivel && !pausado,
    duracaoMs,
    avancar: () => irPara((atual + 1) % total),
    escolher: (i: number) => {
      setDesligado(true);
      irPara(i);
    },
  };
}

/**
 * Relógio do item ativo: animação invisível (visibility: hidden continua animando). Quando
 * termina, chama `aoTerminar`. Pausa junto com `rodando`.
 */
export function BarraTempo({
  duracaoMs,
  rodando,
  aoTerminar,
  className,
  cor = "bg-verde-700",
}: {
  duracaoMs: number;
  rodando: boolean;
  aoTerminar: () => void;
  className?: string;
  /** Verde no fundo claro; ouro-300 só sobre verde-900 (dourado forte é só do CTA). */
  cor?: string;
}) {
  return (
    <span
      aria-hidden="true"
      className={cn("pointer-events-none invisible absolute overflow-hidden", className)}
    >
      <span
        onAnimationEnd={aoTerminar}
        style={{
          animationDuration: `${duracaoMs}ms`,
          animationPlayState: rodando ? "running" : "paused",
        }}
        className={cn("block h-full w-full origin-left animate-progresso rounded-full", cor)}
      />
    </span>
  );
}
