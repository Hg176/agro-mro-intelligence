/**
 * "Por quê?" ao lado de um NC da ficha: balão com o que falta nos dados desta posição
 * (data_health da API, as mesmas causas da Saúde dos dados) e o caminho para corrigir.
 * Abre no clique, no toque e no Enter (um tooltip só de passar o mouse não funciona no celular
 * nem no teclado). Sem causa conhecida, não aparece: fica só o motivo do motor.
 */
import { CircleHelp } from "lucide-react";
import { Popover } from "radix-ui";
import { Link } from "react-router";

import type { SaudeDaPosicao } from "@/api/tipos";

import { ABC_TRAVADA, CAUSAS } from "../saude-dados/textos";

export function temCausa(saude: SaudeDaPosicao | undefined): saude is SaudeDaPosicao {
  return !!saude && (saude.causas.length > 0 || saude.abc_travada);
}

export function PorQueSemCalculo({
  saude,
  rotulo,
}: {
  saude: SaudeDaPosicao | undefined;
  /** O que está sem cálculo, para o leitor de tela (ex.: "PP"). */
  rotulo: string;
}) {
  if (!temCausa(saude)) return null;
  const linhas = [
    ...saude.causas.map((c) => ({
      chave: c,
      texto: CAUSAS[c].curta,
      informativa: c === "nivel_servico_zero" || c === "data_inicial_assumida",
    })),
    ...(saude.abc_travada
      ? [{ chave: "abc_travada", texto: ABC_TRAVADA, informativa: false }]
      : []),
  ];
  const soInformativa = linhas.every((l) => l.informativa);
  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={`Por que ${rotulo} está sem cálculo?`}
        className="ml-1 inline-flex min-h-6 min-w-6 cursor-pointer items-center justify-center rounded-full align-middle text-verde-700 hover:text-verde-800 focus-visible:outline-2 focus-visible:outline-verde-700"
      >
        <CircleHelp aria-hidden="true" className="size-4" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          sideOffset={6}
          collisionPadding={12}
          className="z-50 w-[min(20rem,calc(100vw-24px))] rounded-lg bg-verde-950 px-4 py-3 text-corpo-s text-branco shadow-lg motion-safe:animate-in motion-safe:fade-in-0"
        >
          <p className="font-semibold">Por que está sem cálculo</p>
          <ul className="mt-1.5 flex list-disc flex-col gap-1 pl-4">
            {linhas.map((l) => (
              <li key={l.chave}>{l.texto}.</li>
            ))}
          </ul>
          {!soInformativa && (
            <p className="mt-2">
              Corrija nos Dados Mestres e importe de novo.{" "}
              <Link to="/app/saude-dados" className="font-semibold text-ouro-300 underline">
                Ver em Saúde dos dados
              </Link>
            </p>
          )}
          <Popover.Arrow className="fill-verde-950" />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
