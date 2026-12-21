/**
 * Animações suaves da landing (pedido do Hugo, 21/12/2026: "sem muito exagero").
 * - useAoAparecer: avisa uma vez quando o bloco entra na tela (IntersectionObserver).
 * - Revelar: o bloco sobe 16 px e aparece (0,7 s), com atraso opcional para cascata.
 * Com "reduzir movimento", ou sem IntersectionObserver (jsdom), tudo já nasce visível.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";

import { NumeroAnimado } from "@/componentes/NumeroAnimado";
import { cn } from "@/lib/utils";
import { usePodeAnimar } from "@/lib/movimento";

export function useAoAparecer<T extends Element>() {
  const ref = useRef<T>(null);
  const anima = usePodeAnimar();
  const temObservador = typeof IntersectionObserver !== "undefined";
  const [visto, setVisto] = useState(false);

  useEffect(() => {
    const alvo = ref.current;
    if (!anima || !temObservador || !alvo) return;
    const observador = new IntersectionObserver(
      (entradas) => {
        if (entradas.some((e) => e.isIntersecting)) {
          setVisto(true);
          observador.disconnect();
        }
      },
      { threshold: 0.15, rootMargin: "0px 0px -40px 0px" },
    );
    observador.observe(alvo);
    return () => observador.disconnect();
  }, [anima, temObservador]);

  return { ref, visivel: !anima || !temObservador || visto, anima };
}

export function Revelar({
  children,
  atraso = 0,
  className,
}: {
  children: ReactNode;
  /** Em milissegundos, para cascata entre cartões vizinhos. */
  atraso?: number;
  className?: string;
}) {
  const { ref, visivel } = useAoAparecer<HTMLDivElement>();
  return (
    <div
      ref={ref}
      style={atraso ? { transitionDelay: `${atraso}ms` } : undefined}
      className={cn(
        "transition-[opacity,transform] duration-700 ease-out motion-reduce:transition-none",
        visivel ? "translate-y-0 opacity-100" : "translate-y-4 opacity-0",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** Número fixo da landing que conta quando aparece (o último quadro é o texto original). */
export function NumeroAoAparecer({ texto }: { texto: string }) {
  const { ref, visivel } = useAoAparecer<HTMLSpanElement>();
  return <span ref={ref}>{visivel ? <NumeroAnimado key="v" texto={texto} /> : texto}</span>;
}
