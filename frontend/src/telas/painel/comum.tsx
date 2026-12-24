/** Peças das telas do painel da equipe. */
import type { UseQueryResult } from "@tanstack/react-query";
import {
  Ban,
  Check,
  CircleAlert,
  CircleDashed,
  Clock,
  Eye,
  FlaskConical,
  Minus,
  type LucideIcon,
} from "lucide-react";
import { useId, type ReactNode } from "react";
import { Link } from "react-router";

import type { ContaCliente, SituacaoAssinatura } from "@/api/admin";
import type { EstadoPlano } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { dataComHora, dataDoInstante, inteiro } from "@/lib/formato";
import { cn } from "@/lib/utils";

export const ROTULO = "Painel da equipe";
export const CLASSE_LINK =
  "font-semibold text-verde-700 underline-offset-4 hover:text-verde-800 hover:underline";

export function Cabecalho(props: { titulo: string; contexto?: ReactNode; acoes?: ReactNode }) {
  return <CabecalhoPagina rotulo={ROTULO} {...props} />;
}

/** O endereço pode trazer qualquer coisa: só número inteiro vai para a API. */
export const idValido = (valor: string | undefined): string | null =>
  valor && /^[1-9]\d{0,8}$/.test(valor) ? valor : null;

export function lerPagina(valor: string | null): number {
  const pagina = Number.parseInt(valor ?? "1", 10);
  return Number.isInteger(pagina) && pagina > 0 ? pagina : 1;
}

/**
 * Carregando → esqueleto; erro sem nada na tela → "Tentar de novo"; senão, os dados. Uma releitura
 * que falha não apaga o que já está na tela.
 */
export function Consultada<T>({
  consulta,
  oQue,
  children,
}: {
  consulta: UseQueryResult<T>;
  /** Completa "Não foi possível carregar ..." (ex.: "os chamados"). */
  oQue: string;
  children: (dados: T) => ReactNode;
}) {
  if (consulta.data !== undefined) return children(consulta.data);
  if (consulta.isError) {
    return (
      <ErroDaTela
        titulo={`Não foi possível carregar ${oQue}.`}
        erro={consulta.error}
        aoTentarDeNovo={() => void consulta.refetch()}
      />
    );
  }
  return (
    <div role="status" aria-label={`Carregando ${oQue}`} className="flex flex-col gap-5">
      <Esqueleto className="h-[76px] w-full rounded-xl" />
      <Esqueleto className="h-[320px] w-full rounded-xl" />
    </div>
  );
}

export function Cartao({
  titulo,
  apoio,
  className,
  children,
}: {
  titulo: string;
  apoio?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className={cn("min-w-0 rounded-xl border border-borda bg-branco p-5 sm:p-esp-24", className)}
    >
      <h2 id={id} className="m-0 font-display text-titulo-secao text-tinta-900">
        {titulo}
      </h2>
      {apoio && <p className="mt-1 mb-0 text-corpo-s text-tinta-600">{apoio}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

export const Nada = ({ children }: { children: ReactNode }) => (
  <p className="m-0 text-corpo-m text-tinta-600">{children}</p>
);

/** Linhas de uma lista dentro de um cartão, separadas por um fio. */
export function Linhas({ rotulo, children }: { rotulo: string; children: ReactNode }) {
  return (
    <ul aria-label={rotulo} className="m-0 list-none divide-y divide-borda p-0">
      {children}
    </ul>
  );
}

export function Paginas({
  pagina,
  paginas,
  aoMudar,
}: {
  pagina: number;
  paginas: number;
  aoMudar: (pagina: number) => void;
}) {
  if (paginas <= 1) return null;
  return (
    <nav aria-label="Paginação" className="flex flex-wrap items-center justify-between gap-3">
      <span className="text-sm text-tinta-600">
        Página {inteiro(pagina)} de {inteiro(paginas)}
      </span>
      <span className="flex gap-2">
        <Botao variant="secundario" disabled={pagina <= 1} onClick={() => aoMudar(pagina - 1)}>
          Anterior
        </Botao>
        <Botao
          variant="secundario"
          disabled={pagina >= paginas}
          onClick={() => aoMudar(pagina + 1)}
        >
          Próxima
        </Botao>
      </span>
    </nav>
  );
}

/* ---------------------------------------------------------------- selos: ícone + texto + cor */

const TONS = {
  bom: "bg-verde-100 text-verde-800",
  neutro: "bg-creme-100 text-tinta-600",
  aviso: "bg-status-alerta-bg text-status-alerta-texto",
  ruim: "bg-status-ruptura-bg text-status-ruptura-texto",
} as const;
export type Tom = keyof typeof TONS;

export function Selo({ icone: Icone, tom, texto }: { icone: LucideIcon; tom: Tom; texto: string }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-pill px-2.5 py-0.5 text-xs leading-[18px] font-semibold whitespace-nowrap",
        TONS[tom],
      )}
    >
      <Icone aria-hidden="true" className="size-3.5" />
      {texto}
    </span>
  );
}

type Rotulo = readonly [LucideIcon, Tom, string];

const PLANOS: Record<EstadoPlano, Rotulo> = {
  demonstracao: [FlaskConical, "neutro", "Demonstração"],
  ativo: [Check, "bom", "Ativo"],
  somente_leitura: [Eye, "aviso", "Somente leitura"],
  bloqueado: [Ban, "ruim", "Bloqueado"],
};

const ASSINATURAS: Record<SituacaoAssinatura, Rotulo> = {
  sem_assinatura: [Minus, "neutro", "Sem assinatura"],
  criando: [CircleDashed, "neutro", "Sendo criada"],
  aguardando_pagamento: [Clock, "aviso", "Aguardando pagamento"],
  em_dia: [Check, "bom", "Em dia"],
  vencida: [CircleAlert, "ruim", "Fatura vencida"],
  cancelada: [Minus, "neutro", "Cancelada"],
};

function deRotulo([icone, tom, texto]: Rotulo) {
  return <Selo icone={icone} tom={tom} texto={texto} />;
}
export const SeloPlano = ({ plano }: { plano: EstadoPlano }) => deRotulo(PLANOS[plano]);
export const SeloAssinatura = ({ situacao }: { situacao: SituacaoAssinatura }) =>
  deRotulo(ASSINATURAS[situacao]);
export const nomeDoPlano = (plano: EstadoPlano) => PLANOS[plano][2];

/* ------------------------------------------------------------------------- dados do cliente */

export function Dado({ rotulo, children }: { rotulo: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-corpo-s text-tinta-500">{rotulo}</dt>
      <dd className="m-0 mt-0.5 text-corpo-m [overflow-wrap:anywhere] text-tinta-900">
        {children}
      </dd>
    </div>
  );
}

export const itensUsados = (c: ContaCliente) =>
  `${inteiro(c.itens_usados)} de ${inteiro(c.itens_limite)}`;
export const quando = (em: ContaCliente["ultimo_acesso"], nunca: string) =>
  em === null ? nunca : dataComHora(em);

export function AvisoExclusao({ em }: { em: NonNullable<ContaCliente["exclusao_em"]> }) {
  return (
    <p className="m-0 flex items-start gap-2 rounded-lg bg-status-alerta-bg px-3 py-2.5 text-corpo-s text-status-alerta-texto">
      <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      <span>
        Pediu para excluir a conta. Tudo será apagado em <b>{dataDoInstante(em)}</b>.
      </span>
    </p>
  );
}

/** Plano, assinatura, uso, último acesso e última importação: o que ajuda a responder. */
export function DadosDaConta({ conta }: { conta: ContaCliente }) {
  return (
    <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3.5">
      <Dado rotulo="Plano">
        <SeloPlano plano={conta.plano} />
      </Dado>
      <Dado rotulo="Assinatura">
        <SeloAssinatura situacao={conta.assinatura} />
      </Dado>
      <Dado rotulo="Itens usados">{itensUsados(conta)}</Dado>
      <Dado rotulo="Conta criada em">{dataDoInstante(conta.criada_em)}</Dado>
      <Dado rotulo="Último acesso">{quando(conta.ultimo_acesso, "Sem registro")}</Dado>
      <Dado rotulo="Última importação">{quando(conta.ultima_importacao, "Nunca importou")}</Dado>
    </dl>
  );
}

export function LinkCliente({ id, nome }: { id: number; nome: string }) {
  return (
    <Link to={`/admin/clientes/${id}`} className={CLASSE_LINK}>
      {nome}
    </Link>
  );
}
