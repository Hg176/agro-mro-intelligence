/**
 * "Preparando a sua visão geral": o que aparece entre a carga e a Visão geral pronta (API 202).
 *
 * Calmo de propósito (leis de Doherty, Zeigarnik e pico-fim): três etapas com a atual marcada,
 * uma barra fina que anda devagar e nunca chega ao fim antes da hora, e nenhum número de
 * porcentagem ou contagem regressiva (que deixam a pessoa olhando o relógio). O texto vem da API.
 *
 * A barra é só uma indicação visual de tempo: tempo que já passou (o "decorrido_s" da API, quando
 * vem, mais o relógio da tela) sobre a estimativa da API. Não é cálculo do estoque.
 * Tudo que se move usa motion-safe: com "reduzir movimento", nada anda e o texto continua.
 */
import { Check } from "lucide-react";
import { useEffect, useState } from "react";

import type { VisaoGeralCalculando } from "@/api/tipos";
import { cn } from "@/lib/utils";

/** Até a estimativa, a barra vai a 90%; depois, chega devagar perto de 97% e para ali. */
export function fracaoDaBarra(decorrido: number, estimativa: number): number {
  const est = Math.max(estimativa, 1);
  const t = Math.max(decorrido, 0);
  if (t <= est) return 0.04 + 0.86 * (1 - (1 - t / est) ** 2); // começa rápido, desacelera
  return 0.9 + 0.07 * (1 - Math.exp(-(t - est) / est));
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
  const fracao =
    estimativa !== null && !naFila && !falhou ? fracaoDaBarra(segundos, estimativa) : null;
  const passouDaConta = estimativa !== null && !naFila && segundos > estimativa * 1.3;

  return (
    <section
      aria-label="Preparando a sua visão geral"
      className="flex flex-col gap-5 rounded-xl border border-borda bg-branco px-7 py-6"
    >
      <div className="flex flex-col gap-1.5">
        <h2 className="m-0 text-titulo-s font-semibold text-tinta-900">
          {falhou ? "Não deu para preparar agora" : "Preparando a sua visão geral"}
        </h2>
        <p role="status" aria-live="polite" className="m-0 text-corpo-m text-tinta-600">
          {aviso.message}
        </p>
      </div>

      {!falhou && <Etapas passos={passos} />}

      {!falhou && (
        <div
          role="progressbar"
          aria-label="Preparo da visão geral"
          aria-valuetext={naFila ? "Aguardando a vez na fila" : "Calculando os indicadores"}
          className="relative h-1.5 w-full overflow-hidden rounded-full bg-verde-50"
        >
          {fracao !== null ? (
            <div
              className="h-full rounded-full bg-verde-700 motion-safe:transition-[width] motion-safe:duration-1000 motion-safe:ease-linear"
              style={{ width: `${Math.round(fracao * 1000) / 10}%` }}
            />
          ) : (
            <div className="absolute inset-y-0 left-0 w-1/4 rounded-full bg-verde-500/60 motion-safe:animate-deslizar motion-reduce:w-full motion-reduce:opacity-30" />
          )}
        </div>
      )}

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
