/**
 * Feedback visual da importação (lei de Doherty: quando não dá para ser instantâneo, mostrar o
 * progresso real e o que está acontecendo; nada de spinner genérico sem texto). Sempre com texto,
 * cores dos tokens e animação só com motion-safe (respeita prefers-reduced-motion).
 */
import { Check, Upload, X } from "lucide-react";
import { useEffect, useState } from "react";

import type { DatasetImportacao } from "@/api/tipos";
import { inteiro, tamanhoDeArquivo } from "@/lib/formato";
import { cn } from "@/lib/utils";

import { textoDeLinhas } from "./contarLinhas";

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

/** Depois deste tempo sem nenhum sinal de % do envio, o texto passa a "Lendo…" (ver abaixo). */
export const SEM_SINAL_MS = 1200;
/** Depois deste tempo, uma linha a mais avisa que planilhas grandes levam alguns segundos. */
export const DEMORANDO_MS = 4000;

/**
 * Planilha desenhada que "sobe" enquanto é enviada e é varrida por uma faixa verde enquanto o
 * servidor lê as linhas. Decorativa (aria-hidden): o que importa está no texto ao lado.
 */
function PlanilhaAnimada({ lendo }: { lendo: boolean }) {
  return (
    <div aria-hidden="true" className="relative">
      <div
        className={cn(
          "relative h-[76px] w-[64px] overflow-hidden rounded-[10px] border border-borda bg-branco shadow-sm",
          !lendo && "motion-safe:animate-flutuar",
        )}
      >
        <div className="h-3 bg-verde-700" />
        <div className="flex flex-col gap-[7px] px-2 pt-2">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="flex gap-1">
              <span className="h-1.5 w-3 rounded-full bg-verde-100" />
              <span className="h-1.5 flex-1 rounded-full bg-borda" />
            </div>
          ))}
        </div>
        {lendo && (
          <div
            className="absolute inset-x-0 top-3 h-3 bg-verde-500/35 opacity-0 motion-safe:animate-varrer motion-reduce:opacity-100"
            style={{ ["--varrer-ate" as string]: "56px" }}
          />
        )}
      </div>
      {!lendo && (
        <span className="absolute -top-2 -right-2 grid size-6 place-items-center rounded-full bg-verde-700 text-branco shadow-sm motion-safe:animate-flutuar">
          <Upload className="size-3.5" strokeWidth={2.5} />
        </span>
      )}
    </div>
  );
}

/**
 * Envio e leitura da planilha (o POST só responde depois de o backend ler o arquivo).
 *
 * - Enquanto o navegador informa a % real do envio (0 < fração < 1): "Enviando a planilha…" com
 *   a barra na %.
 * - Envio terminado, ou nenhum sinal de % depois de SEM_SINAL_MS (rede local, ou o service
 *   worker do modo misto do dev, que entrega o corpo de uma vez e só avisa no fim): "Lendo …
 *   linhas…" com a barra correndo sem %, porque o tempo da leitura no servidor não é conhecido.
 * - O número de linhas é uma estimativa lida no navegador (contarLinhas.ts), só para o texto; o
 *   número que vale aparece no cartão do arquivo, vindo da API.
 *
 * Tudo que se move usa motion-safe: com "reduzir movimento", nada anda e o texto continua.
 */
export function ProgressoEnvio({
  fracao,
  linhas = null,
  arquivo = null,
}: {
  fracao: number;
  linhas?: number | null;
  arquivo?: { nome: string; tamanho: number } | null;
}) {
  const [semSinal, setSemSinal] = useState(false);
  const [demorando, setDemorando] = useState(false);
  useEffect(() => {
    const t1 = setTimeout(() => setSemSinal(true), SEM_SINAL_MS);
    const t2 = setTimeout(() => setDemorando(true), DEMORANDO_MS);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
  }, []);

  const f = Math.min(Math.max(fracao, 0), 1);
  const porcento = Math.round(f * 100);
  const enviando = f > 0 ? f < 1 : !semSinal;
  const comPorcento = f > 0 && f < 1;
  const texto = enviando
    ? "Enviando a planilha…"
    : linhas !== null
      ? `Lendo ${textoDeLinhas(linhas)}…`
      : "Lendo a planilha…";

  return (
    <div className="flex w-full max-w-[440px] flex-col items-center gap-5">
      <PlanilhaAnimada lendo={!enviando} />
      <div className="flex w-full flex-col gap-2">
        <div className="flex items-center justify-between gap-3 text-corpo-s tabular-nums">
          <p role="status" className="m-0 font-semibold text-tinta-900">
            {texto}
          </p>
          {comPorcento && <span className="text-tinta-600">{porcento}%</span>}
        </div>
        <div
          role="progressbar"
          aria-label={enviando ? "Envio da planilha" : "Leitura da planilha"}
          aria-valuemin={comPorcento ? 0 : undefined}
          aria-valuemax={comPorcento ? 100 : undefined}
          aria-valuenow={comPorcento ? porcento : undefined}
          aria-valuetext={comPorcento ? undefined : texto}
          className="relative h-2 w-full overflow-hidden rounded-[4px] bg-borda"
        >
          {comPorcento ? (
            <div
              className="h-2 rounded-[4px] bg-verde-700 motion-safe:transition-[width] motion-safe:duration-200"
              style={{ width: `${porcento}%` }}
            />
          ) : (
            <div className="absolute inset-y-0 left-0 w-1/3 rounded-[4px] bg-verde-700 motion-safe:animate-deslizar motion-reduce:w-full motion-reduce:opacity-40" />
          )}
        </div>
        {arquivo && (
          <p className="m-0 text-xs leading-4 text-tinta-600">
            {arquivo.nome} · {tamanhoDeArquivo(arquivo.tamanho)}
          </p>
        )}
        {demorando && (
          <p className="m-0 text-xs leading-4 text-tinta-600 motion-safe:animate-aparecer">
            Planilhas grandes levam alguns segundos.
          </p>
        )}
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
  dataset: DatasetImportacao;
}) {
  const [validar, gravar, pronto] = estados(fase);
  const oQue = {
    master_data: linhas === 1 ? "posição" : "posições",
    movements: linhas === 1 ? "movimento" : "movimentos",
    pipeline: linhas === 1 ? "pedido" : "pedidos",
  }[dataset];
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
