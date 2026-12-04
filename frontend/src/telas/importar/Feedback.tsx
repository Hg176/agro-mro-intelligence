/**
 * Feedback visual da importação (lei de Doherty: quando não dá para ser instantâneo, mostrar o
 * progresso real e o que está acontecendo; nada de spinner genérico sem texto). Sempre com texto,
 * cores dos tokens e animação só com motion-safe (respeita prefers-reduced-motion).
 */
import { Check, X } from "lucide-react";

import { inteiro } from "@/lib/formato";
import { cn } from "@/lib/utils";

/** Ponto que pulsa ao lado do texto (parado quando o sistema pede menos movimento). */
function Pulso() {
  return (
    <span
      aria-hidden="true"
      className="inline-block size-2.5 shrink-0 rounded-full bg-verde-700 motion-safe:animate-pulse"
    />
  );
}

/** "Lendo a planilha…" (ou outro texto) com o ponto pulsando. É um status anunciado. */
export function Carregando({
  texto = "Lendo a planilha…",
  className,
}: {
  texto?: string;
  className?: string;
}) {
  return (
    <p
      role="status"
      className={cn("m-0 flex items-center gap-2.5 text-corpo-m text-tinta-900", className)}
    >
      <Pulso />
      {texto}
    </p>
  );
}

/**
 * Envio do arquivo: barra com a % real do upload. Ao chegar a 100%, o arquivo está no servidor
 * e o texto passa a "Lendo a planilha…" (o backend lê e confere as colunas).
 */
export function ProgressoEnvio({ fracao }: { fracao: number }) {
  const porcento = Math.round(Math.min(Math.max(fracao, 0), 1) * 100);
  const lendo = porcento >= 100;
  return (
    <div className="flex w-full max-w-[420px] flex-col gap-2">
      <div className="flex items-center justify-between gap-3 text-corpo-s tabular-nums">
        {lendo ? (
          <Carregando className="text-corpo-s" />
        ) : (
          <span className="font-semibold text-tinta-900">Enviando a planilha…</span>
        )}
        <span className="text-tinta-600">{porcento}%</span>
      </div>
      <div
        role="progressbar"
        aria-label="Envio da planilha"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={porcento}
        className="h-2 w-full overflow-hidden rounded-[4px] bg-borda"
      >
        <div
          className="h-2 rounded-[4px] bg-verde-700 motion-safe:transition-[width] motion-safe:duration-200"
          style={{ width: `${porcento}%` }}
        />
      </div>
    </div>
  );
}

export type FaseConfirmacao =
  "validando" | "gravando" | "pronto" | "erro_validacao" | "erro_gravacao";

type EstadoEtapa = "feita" | "atual" | "pendente" | "falhou";

function estados(fase: FaseConfirmacao): [EstadoEtapa, EstadoEtapa, EstadoEtapa] {
  switch (fase) {
    case "validando":
      return ["atual", "pendente", "pendente"];
    case "gravando":
      return ["feita", "atual", "pendente"];
    case "pronto":
      return ["feita", "feita", "feita"];
    case "erro_validacao":
      return ["falhou", "pendente", "pendente"];
    case "erro_gravacao":
      return ["feita", "falhou", "pendente"];
  }
}

const NOME_ESTADO: Record<EstadoEtapa, string> = {
  feita: "concluída",
  atual: "em andamento",
  pendente: "a seguir",
  falhou: "não concluída",
};

function Marcador({ estado }: { estado: EstadoEtapa }) {
  if (estado === "feita") {
    return (
      <span className="grid size-6 shrink-0 place-items-center rounded-full bg-verde-700 text-branco motion-safe:animate-aparecer">
        <Check aria-hidden="true" className="size-3.5" strokeWidth={3} />
      </span>
    );
  }
  if (estado === "falhou") {
    return (
      <span className="grid size-6 shrink-0 place-items-center rounded-full bg-status-ruptura text-branco">
        <X aria-hidden="true" className="size-3.5" strokeWidth={3} />
      </span>
    );
  }
  return (
    <span
      className={cn(
        "grid size-6 shrink-0 place-items-center rounded-full border-2",
        estado === "atual" ? "border-verde-700" : "border-borda",
      )}
    >
      {estado === "atual" && <Pulso />}
    </span>
  );
}

/**
 * Etapas da confirmação: Validando linhas → Gravando posições/movimentos → Pronto, com o número
 * de linhas. O backend valida e grava numa transação só (tudo ou nada): a passagem de
 * "Validando" para "Gravando" é a ordem real do trabalho no servidor, e o estado final (pronto,
 * linha com erro ou gravação incerta) vem da resposta.
 */
export function EtapasConfirmacao({
  fase,
  linhas,
  dataset,
}: {
  fase: FaseConfirmacao;
  linhas: number;
  dataset: "master_data" | "movements";
}) {
  const [validar, gravar, pronto] = estados(fase);
  const oQue =
    dataset === "master_data"
      ? linhas === 1
        ? "posição"
        : "posições"
      : linhas === 1
        ? "movimento"
        : "movimentos";
  const etapas: [string, EstadoEtapa][] = [
    [`Validando ${inteiro(linhas)} ${linhas === 1 ? "linha" : "linhas"}`, validar],
    [`Gravando ${inteiro(linhas)} ${oQue}`, gravar],
    ["Pronto", pronto],
  ];
  return (
    <ol
      aria-label="Etapas da confirmação"
      aria-live="polite"
      className="m-0 flex list-none flex-wrap items-center gap-x-6 gap-y-3 rounded-xl border border-borda bg-creme-100 px-6 py-5"
    >
      {etapas.map(([texto, estado]) => (
        <li
          key={texto}
          aria-current={estado === "atual" ? "step" : undefined}
          className={cn(
            "flex items-center gap-2.5 text-corpo-m",
            estado === "pendente" ? "text-tinta-500" : "font-semibold text-tinta-900",
            estado === "falhou" && "text-status-ruptura-texto",
          )}
        >
          <Marcador estado={estado} />
          <span>
            {texto}
            {estado === "atual" && "…"}
            <span className="sr-only"> ({NOME_ESTADO[estado]})</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
