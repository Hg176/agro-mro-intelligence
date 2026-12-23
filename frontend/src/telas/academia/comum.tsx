import { Check, Clock, Lock } from "lucide-react";

import type { Academia, AulaAcademia } from "@/api/tipos";
import { cn } from "@/lib/utils";

export const ROTULO = "Academia Agro MRO";
export const linkAula = (slug: string) => `/app/academia/${slug}`;

export const todasAsAulas = (a: Academia): AulaAcademia[] => a.trilhas.flatMap((t) => t.aulas);

/** 420 → "7 min"; 555 → "9 min 15 s". */
export function duracao(segundos: number): string {
  const min = Math.floor(segundos / 60);
  const s = segundos % 60;
  return [min > 0 && `${min} min`, s > 0 && `${s} s`].filter(Boolean).join(" ");
}

/** Situação da aula: sempre com texto e ícone, nunca só a cor. */
export function SeloAula({ aula }: { aula: AulaAcademia }) {
  const [Icone, texto, classe] = aula.concluida_em
    ? ([Check, "Concluída", "bg-verde-100 text-verde-800"] as const)
    : aula.situacao === "em_breve"
      ? ([Clock, "Em breve", "bg-creme-100 text-tinta-600"] as const)
      : aula.situacao === "bloqueada"
        ? ([Lock, "Plano Intelligence", "bg-ouro-100 text-ouro-700"] as const)
        : [];
  if (!Icone) return null;
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-pill px-2.5 py-0.5 text-xs leading-[18px] font-semibold",
        classe,
      )}
    >
      <Icone aria-hidden="true" className="size-3.5" />
      {texto}
    </span>
  );
}
