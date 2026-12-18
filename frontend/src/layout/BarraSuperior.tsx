import { Bell, CalendarDays, MapPin } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { haDias, inteiro, periodo } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { useSessao } from "@/sessao/contexto";

// No celular os chips descem para 36 px e ficam na mesma linha (a busca ocupa a linha de cima).
const CHIP =
  "inline-flex h-9 items-center gap-1.5 rounded-md border border-borda bg-branco px-2.5 text-[13px] font-medium text-tinta-900 sm:h-12 sm:gap-2 sm:px-esp-16 sm:text-sm";

/**
 * Barra superior (VisaoGeral.dc.html): busca global (F1-6), locais, período,
 * "Atualizado há N dias", notificações e avatar que leva a Minha conta.
 * Locais e período são informativos no F1: o filtro por local/período não tem design.
 */
export function BarraSuperior({ busca }: { busca?: ReactNode }) {
  const { espaco } = useSessao();

  return (
    <div className="flex flex-wrap items-center gap-2 sm:gap-3">
      {busca && (
        <div className="relative z-20 min-w-0 basis-full sm:flex-[1_1_320px] md:max-w-[460px] lg:basis-[200px]">
          {busca}
        </div>
      )}
      <span className={CHIP}>
        <MapPin aria-hidden="true" className="size-4 text-tinta-500" />
        Todos os locais ({inteiro(espaco.locais)})
      </span>
      {espaco.periodo && (
        <span className={`${CHIP} tabular-nums`}>
          <CalendarDays aria-hidden="true" className="size-4 text-tinta-500" />
          {periodo(espaco.periodo)}
        </span>
      )}
      <span className="hidden flex-1 lg:block" />
      {espaco.atualizacao && (
        <span className="inline-flex h-9 items-center gap-2 rounded-pill bg-verde-100 px-3 text-[13px] leading-[18px] font-semibold text-verde-700">
          <span aria-hidden="true" className="size-[7px] rounded-full bg-verde-700" />
          Atualizado {haDias(espaco.atualizacao.ha_dias)}
        </span>
      )}
      {/* Abaixo de 1024 px o sino (ainda sem função) some e o avatar vai para a barra verde. */}
      <button
        type="button"
        aria-label="Notificações"
        aria-disabled="true"
        title="Notificações: em breve"
        className="hidden size-12 cursor-not-allowed place-items-center rounded-lg border border-borda bg-branco text-tinta-900 lg:grid"
      >
        <Bell aria-hidden="true" className="size-5" />
      </button>
      <AvatarConta className="hidden lg:grid" />
    </div>
  );
}

/** Avatar com as iniciais que leva a Minha conta (barra superior e barra verde do celular). */
export function AvatarConta({ className }: { className?: string }) {
  const { usuario } = useSessao();
  return (
    <Link
      to="/app/conta"
      aria-label={`${usuario.iniciais} · Minha conta (${usuario.nome})`}
      className={cn(
        "grid size-11 shrink-0 place-items-center rounded-full bg-ouro-100 text-sm font-semibold text-ouro-700 no-underline",
        className,
      )}
    >
      {usuario.iniciais}
    </Link>
  );
}
