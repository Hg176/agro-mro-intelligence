import { Check, Clock, MessageSquareReply } from "lucide-react";
import type { ComponentProps } from "react";
import { useId } from "react";

import { ApiErro } from "@/api/cliente";
import type { EstadoChamado } from "@/api/tipos";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

export const TAMANHO_TITULO = 120;
export const TAMANHO_MENSAGEM = 4000;

export const linkChamado = (id: number) => `/app/suporte?chamado=${id}`;

/** O id fica como texto: só vai para o endereço. O que não for número inteiro abre a lista. */
export function lerChamado(valor: string | null): string | null {
  return valor && /^[1-9]\d{0,8}$/.test(valor) ? valor : null;
}

const SELOS: Record<EstadoChamado, readonly [typeof Check, string, string]> = {
  aberto: [Clock, "Com a equipe", "bg-ouro-100 text-ouro-700"],
  respondido: [MessageSquareReply, "Respondido", "bg-verde-100 text-verde-800"],
  resolvido: [Check, "Resolvido", "bg-creme-100 text-tinta-600"],
};

/** Situação do chamado: sempre com texto e ícone, nunca só a cor. */
export function SeloChamado({ estado }: { estado: EstadoChamado }) {
  const [Icone, texto, classe] = SELOS[estado];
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

/** Recusa do backend (4xx): a mensagem dele. Sem resposta: não dá para saber se gravou. */
export function erroDeEnvio(erro: unknown, incerto: string): string | null {
  if (!erro) return null;
  return erro instanceof ApiErro && erro.status >= 400 && erro.status < 500
    ? erro.mensagem
    : incerto;
}

export const CLASSE_CAMPO =
  "w-full rounded-md border border-borda bg-branco px-3 text-base leading-6 text-tinta-900 placeholder:text-tinta-500 focus-visible:border-verde-700 focus-visible:shadow-foco focus-visible:outline-none aria-invalid:border-status-ruptura sm:text-sm sm:leading-5";

type PropsArea = Omit<ComponentProps<"textarea">, "id"> & { rotulo: string; erro?: string | null };

/** Texto longo, com o rótulo em cima e o erro colado (mesmo desenho do Campo). */
export function AreaTexto({ rotulo, erro, ...area }: PropsArea) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{rotulo}</Label>
      <textarea
        id={id}
        maxLength={TAMANHO_MENSAGEM}
        aria-invalid={erro ? true : undefined}
        aria-describedby={erro ? `${id}-erro` : undefined}
        className={cn(CLASSE_CAMPO, "resize-y py-2.5")}
        {...area}
      />
      {erro && (
        <p id={`${id}-erro`} className="text-corpo-s font-medium text-status-ruptura-texto">
          {erro}
        </p>
      )}
    </div>
  );
}
