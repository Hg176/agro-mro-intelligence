/**
 * Número que conta do zero até o valor na entrada da tela (ESPECIFICACAO-TELAS.md, "Contagem dos
 * números do resumo"). Recebe o TEXTO já formatado a partir da API (ex.: "R$ 2,4 mi", "156 · 520")
 * e anima só os números dentro dele, com as mesmas casas decimais e o ponto de milhar. O último
 * quadro é o texto original, sem nenhuma conta do front (regra: o front não calcula).
 * O leitor de tela lê só o valor final. Com "reduzir movimento", mostra o valor final direto.
 */
import { useEffect, useState } from "react";

import { escrever, separar } from "@/lib/contagem";
import { usePodeAnimar } from "@/lib/movimento";

const DURACAO_MS = 1100;

/** Desacelera no fim (ease-out cúbico), como o gráfico. */
const suavizar = (t: number) => 1 - (1 - t) ** 3;

export function NumeroAnimado({ texto }: { texto: string }) {
  const anima = usePodeAnimar();
  const [quadro, setQuadro] = useState<{ de: string; t: number } | null>(null);

  useEffect(() => {
    if (!anima || !/\d/.test(texto)) return;
    let pedido = 0;
    const inicio = performance.now();
    const passo = (agora: number) => {
      const t = Math.min(1, (agora - inicio) / DURACAO_MS);
      setQuadro(t < 1 ? { de: texto, t: suavizar(t) } : null);
      if (t < 1) pedido = requestAnimationFrame(passo);
    };
    pedido = requestAnimationFrame(passo);
    return () => cancelAnimationFrame(pedido);
  }, [anima, texto]);

  // Fora da animação (ou quadro de outro texto): o texto da API, igual.
  if (!quadro || quadro.de !== texto) return <>{texto}</>;
  return (
    <>
      <span className="sr-only">{texto}</span>
      <span aria-hidden="true">{escrever(separar(texto), quadro.t)}</span>
    </>
  );
}
