/**
 * "Preparando a sua visão geral": o que aparece entre a carga e a Visão geral pronta (API 202).
 *
 * Calmo de propósito (leis de Doherty, Zeigarnik e pico-fim): três etapas com a atual marcada e
 * uma trilha de quatro trechos que se completam em saltos, com o trecho atual brilhando de leve.
 * Nada rasteja: uma barra contínua e lenta convida a ficar olhando e parece demorar mais. Sem
 * porcentagem nem contagem regressiva. O primeiro trecho fecha cedo (sensação de avanço logo no
 * começo) e o último fica "Montando os indicadores" até a tela trocar sozinha.
 *
 * Os trechos são só indicação visual de tempo: tempo que já passou (o "decorrido_s" da API,
 * quando vem, mais o relógio da tela) sobre a estimativa da API. Não é cálculo do estoque.
 * Tudo que se move usa motion-safe: com "reduzir movimento", nada anda e o texto continua.
 */
import { Check } from "lucide-react";
import { useEffect, useState } from "react";

import type { VisaoGeralCalculando } from "@/api/tipos";
import { cn } from "@/lib/utils";

/** Trechos da trilha, na ordem em que o cálculo trabalha. */
export const TRECHOS = [
  "Lendo os dados",
  "Classificando os materiais",
  "Calculando estoque de segurança e ponto de pedido",
  "Montando os indicadores",
] as const;

/** Fração da estimativa em que cada trecho fecha (o último só fecha quando a tela fica pronta). */
const FECHA_EM = [0.1, 0.45, 0.8];

/** Índice do trecho atual (0 a 3) pelo tempo que passou sobre a estimativa. */
export function trechoAtual(decorrido: number, estimativa: number): number {
  const f = Math.max(decorrido, 0) / Math.max(estimativa, 1);
  return FECHA_EM.filter((limite) => f >= limite).length;
}

/**
 * Segundos de cálculo: o "decorrido_s" da API (a cada consulta) mais o relógio da tela, de 1 em
 * 1 s. Cada consulta nova ressincroniza com a API.
 */
function useSegundosCalculando(aviso: VisaoGeralCalculando): number {
  const calculandoAgora = (aviso.etapa ?? "calculando") === "calculando";
  const base = aviso.decorrido_s ?? null;
  const [segundos, setSegundos] = useState(0);

  useEffect(() => {
    if (!calculandoAgora) return;
    const inicio = Date.now() - (base ?? 0) * 1000;
    const marcar = () => setSegundos((Date.now() - inicio) / 1000);
    const primeiro = setTimeout(marcar, 0);
    const id = setInterval(marcar, 1000);
    return () => {
      clearTimeout(primeiro);
      clearInterval(id);
    };
    // Sem decorrido da API (PC/testes), conta da primeira vez que viu "calculando".
  }, [calculandoAgora, base]);

  return calculandoAgora ? segundos : 0;
}

/**
 * Gráfico desenhado que "se monta": barras subindo e descendo devagar, em tempos diferentes.
 * Decorativo (aria-hidden), no mesmo traço da planilha da importação.
 */
function GraficoMontando({ parado }: { parado: boolean }) {
  const barras: [number, string][] = [
    [0.55, "0s"],
    [0.85, "0.3s"],
    [0.4, "0.6s"],
    [1, "0.9s"],
  ];
  return (
    <div
      aria-hidden="true"
      className="flex h-[76px] w-[64px] shrink-0 flex-col overflow-hidden rounded-[10px] border border-borda bg-branco shadow-sm"
    >
      <div className="h-3 bg-verde-700" />
      <div className="flex flex-1 items-end gap-[5px] px-2 pb-2">
        {barras.map(([altura, atraso], i) => (
          <span
            key={i}
            className={cn(
              "w-full origin-bottom rounded-t-[3px]",
              i === 3 ? "bg-ouro-600" : "bg-verde-500",
              !parado && "motion-safe:animate-montar",
            )}
            style={{ height: `${altura * 100}%`, animationDelay: atraso }}
          />
        ))}
      </div>
    </div>
  );
}

/** O que a pessoa vai encontrar na Visão geral: a espera ensina algo, sem pressa. */
export const DICAS = [
  "Em “O que resolver primeiro” ficam os itens que pedem atenção antes dos outros.",
  "“Abaixo do ponto de pedido” mostra quantas posições já pedem reposição.",
  "“Parado há +180 dias” mostra o dinheiro em itens sem saída há mais de seis meses.",
  "A matriz ABC × PQR cruza o valor de consumo de cada item com a frequência com que ele sai.",
  "Em Materiais, cada item abre a ficha com fotos e a análise do consumo.",
] as const;
export const TROCA_DICA_MS = 8000;

function Dica() {
  const [i, setI] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setI((n) => (n + 1) % DICAS.length), TROCA_DICA_MS);
    return () => clearInterval(id);
  }, []);
  return (
    <p className="m-0 flex gap-2 rounded-lg bg-verde-50 px-4 py-3 text-corpo-s text-tinta-600">
      <span className="shrink-0 font-semibold text-verde-800">Enquanto isso:</span>
      <span key={i} className="motion-safe:animate-dica">
        {DICAS[i]}
      </span>
    </p>
  );
}

type Passo = { rotulo: string; estado: "feito" | "atual" | "depois" };

function Etapas({ passos }: { passos: Passo[] }) {
  return (
    <ol className="m-0 flex list-none flex-wrap items-center gap-x-3 gap-y-2 p-0 text-corpo-s">
      {passos.map((p, i) => (
        <li key={p.rotulo} className="flex items-center gap-3">
          {i > 0 && <span aria-hidden="true" className="h-px w-6 bg-borda" />}
          <span
            className={cn(
              "flex items-center gap-2",
              p.estado === "feito" && "text-tinta-600",
              p.estado === "atual" && "font-semibold text-tinta-900",
              p.estado === "depois" && "text-tinta-500",
            )}
            aria-current={p.estado === "atual" ? "step" : undefined}
          >
            {p.estado === "feito" ? (
              <span className="grid size-5 place-items-center rounded-full bg-verde-100 text-verde-700">
                <Check className="size-3" strokeWidth={3} aria-hidden="true" />
              </span>
            ) : (
              <span
                aria-hidden="true"
                className={cn(
                  "size-2.5 rounded-full",
                  p.estado === "atual" ? "bg-verde-700 motion-safe:animate-pulse" : "bg-borda",
                )}
              />
            )}
            {p.rotulo}
            {p.estado === "feito" && <span className="sr-only">(concluído)</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

/**
 * Quatro trechos: os feitos cheios (crescem rápido ao fechar), o atual com brilho leve, os
 * próximos vazios. Na fila (atual null), todos vazios e o texto diz que aguarda a vez.
 */
function Trilha({ atual }: { atual: number | null }) {
  const texto = atual === null ? "Aguardando a vez na fila" : TRECHOS[atual];
  return (
    <div className="flex flex-col gap-2">
      <div
        role="progressbar"
        aria-label="Preparo da visão geral"
        aria-valuetext={texto}
        className="flex w-full gap-1.5"
      >
        {TRECHOS.map((t, i) => (
          <div key={t} className="relative h-1.5 flex-1 overflow-hidden rounded-full bg-verde-50">
            {atual !== null && i < atual && (
              <div className="h-full origin-left rounded-full bg-verde-700 motion-safe:animate-crescer" />
            )}
            {atual === i && (
              <div className="h-full rounded-full bg-verde-100 motion-safe:brilho-skeleton" />
            )}
          </div>
        ))}
      </div>
      <p key={texto} className="m-0 text-xs leading-4 text-tinta-600 motion-safe:animate-dica">
        {texto}…
      </p>
    </div>
  );
}

export function PreparandoVisao({ aviso }: { aviso: VisaoGeralCalculando }) {
  const etapa = aviso.etapa ?? "calculando";
  const segundos = useSegundosCalculando(aviso);
  const estimativa = aviso.estimativa_s ?? null;
  const falhou = etapa === "falhou";
  const naFila = etapa === "fila";

  const passos: Passo[] = [
    { rotulo: "Dados recebidos", estado: "feito" },
    { rotulo: naFila ? "Na fila" : "Calculando os indicadores", estado: "atual" },
    { rotulo: "Visão geral pronta", estado: "depois" },
  ];
  const atual = estimativa !== null ? trechoAtual(segundos, estimativa) : 0;
  const passouDaConta = estimativa !== null && !naFila && segundos > estimativa * 1.3;

  return (
    <section
      aria-label="Preparando a sua visão geral"
      className="flex flex-col gap-5 rounded-xl border border-borda bg-branco px-7 py-6"
    >
      <div className="flex items-center gap-5">
        <GraficoMontando parado={falhou} />
        <div className="flex flex-col gap-1.5">
          <h2 className="m-0 text-titulo-s font-semibold text-tinta-900">
            {falhou ? "Não deu para preparar agora" : "Preparando a sua visão geral"}
          </h2>
          <p role="status" aria-live="polite" className="m-0 text-corpo-m text-tinta-600">
            {aviso.message}
          </p>
        </div>
      </div>

      {!falhou && <Etapas passos={passos} />}

      {!falhou && <Trilha atual={naFila ? null : atual} />}

      {!falhou && <Dica />}

      <p className="m-0 text-xs leading-4 text-tinta-500">
        {falhou
          ? "Seus dados estão guardados. Pode sair desta tela; tentamos de novo sozinhos."
          : passouDaConta
            ? "Está levando um pouco mais que o normal, mas segue calculando. Seus dados já estão guardados."
            : "Pode navegar pelo sistema enquanto isso. A tela se atualiza sozinha quando terminar."}
      </p>
    </section>
  );
}
