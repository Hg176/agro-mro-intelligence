import type { SituacaoSaldo } from "@/api/tipos";
import { cn } from "@/lib/utils";

import { SITUACAO, textoDoMotivo } from "./textos";

/** Situação do saldo no perfil: cor + ícone + texto (o código vem da API). */
export function SeloSituacao({
  situacao,
  className,
}: {
  situacao: SituacaoSaldo;
  className?: string;
}) {
  const v = SITUACAO[situacao.code];
  return (
    <span
      title={situacao.code === "not_evaluated" ? textoDoMotivo(situacao.reason) : undefined}
      className={cn(
        "inline-flex items-center gap-[5px] rounded-pill py-[3px] pr-2.5 pl-2 text-xs leading-4 font-semibold whitespace-nowrap",
        v.cores,
        className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "text-[10px]",
          situacao.code === "AM-EST-001" && "motion-safe:animate-pulso-lento",
        )}
      >
        {v.icone}
      </span>
      {v.texto}
      {situacao.code === "not_evaluated" && (
        <span className="sr-only">: {textoDoMotivo(situacao.reason)}</span>
      )}
    </span>
  );
}
