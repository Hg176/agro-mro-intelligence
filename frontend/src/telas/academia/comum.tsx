import { Check, Clock, Lock, LockKeyhole } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import type { AcessoAcademia, Academia, AulaAcademia } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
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
        ? ([Lock, "Bloqueada", "bg-creme-100 text-tinta-600"] as const)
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

const AVISOS: Record<
  Exclude<AcessoAcademia, "liberado">,
  { titulo: string; texto: ReactNode; botao: string }
> = {
  regularizar: {
    titulo: "A Academia está bloqueada",
    texto:
      "Há um pagamento em aberto. Regularize sua assinatura para voltar a assistir às aulas. Seu progresso está guardado.",
    botao: "Regularizar assinatura",
  },
  assinar_de_novo: {
    titulo: "A Academia está bloqueada",
    texto:
      "Sua assinatura foi cancelada e o período pago terminou. Assine de novo para voltar a assistir às aulas. Seu progresso está guardado.",
    botao: "Assinar de novo",
  },
  assinar: {
    titulo: "A Academia é só para assinantes",
    texto: "Assine o plano Intelligence para assistir a todas as aulas.",
    botao: "Assinar o plano",
  },
};

/**
 * Bloqueio da Academia sem assinatura em dia. Vermelho só quando a conta perdeu o acesso; na
 * demonstração é um convite. Uma ação só (Hick): Seu plano, onde se paga ou assina.
 */
export function BloqueioAcademia({ acesso }: { acesso: Exclude<AcessoAcademia, "liberado"> }) {
  const { titulo, texto, botao } = AVISOS[acesso];
  const perdeu = acesso !== "assinar";
  return (
    <section
      aria-labelledby="t-academia-bloqueada"
      className={cn(
        "flex flex-wrap items-center gap-x-5 gap-y-4 rounded-xl border px-5 py-6 sm:px-7",
        perdeu ? "border-status-ruptura bg-status-ruptura-bg" : "border-borda bg-branco",
      )}
    >
      <span
        className={cn(
          "grid size-11 shrink-0 place-items-center rounded-lg",
          perdeu ? "bg-branco text-status-ruptura" : "bg-ouro-100 text-ouro-700",
        )}
      >
        <LockKeyhole aria-hidden="true" className="size-5" />
      </span>
      <div className="min-w-0 flex-[1_1_320px]">
        <h2
          id="t-academia-bloqueada"
          className={cn("text-titulo-s", perdeu ? "text-status-ruptura-texto" : "text-tinta-900")}
        >
          {titulo}
        </h2>
        <p className="mt-1 text-corpo-m text-tinta-900">{texto}</p>
      </div>
      <Botao asChild variant="cta">
        <Link to="/app/plano">{botao}</Link>
      </Botao>
    </section>
  );
}
