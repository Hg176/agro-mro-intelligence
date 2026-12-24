/**
 * Clientes, só leitura: quem acessou por último vem primeiro. No computador é uma tabela; no
 * celular, cartões. Nenhum dado de estoque aparece aqui (LGPD): só quantos itens e quando importou.
 */
import type { ColumnDef } from "@tanstack/react-table";
import { ChevronRight, SearchX } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import type { ContaCliente, FiltroClientes } from "@/api/admin";
import { useClientes } from "@/api/hooks/admin";
import { Botao } from "@/componentes/Botao";
import { Campo } from "@/componentes/Campo";
import { ChipFiltro } from "@/componentes/ChipFiltro";
import { EstadoVazio } from "@/componentes/EstadoVazio";
import { TabelaDados } from "@/componentes/TabelaDados";
import { inteiro } from "@/lib/formato";
import { useTelaLarga } from "@/lib/telaLarga";
import {
  AvisoExclusao,
  Cabecalho,
  Consultada,
  DadosDaConta,
  itensUsados,
  lerPagina,
  LinkCliente,
  Paginas,
  quando,
  SeloAssinatura,
  SeloPlano,
} from "@/telas/painel/comum";

const FILTROS: readonly { codigo: FiltroClientes; rotulo: string }[] = [
  { codigo: "todos", rotulo: "Todos" },
  { codigo: "demonstracao", rotulo: "Demonstração" },
  { codigo: "ativo", rotulo: "Ativos" },
  { codigo: "somente_leitura", rotulo: "Somente leitura" },
  { codigo: "bloqueado", rotulo: "Bloqueados" },
  { codigo: "exclusao_pedida", rotulo: "Exclusão pedida" },
];

const COLUNAS: ColumnDef<ContaCliente, unknown>[] = [
  {
    id: "cliente",
    header: "Cliente",
    cell: ({ row: { original: c } }) => (
      <span className="flex flex-col">
        <LinkCliente id={c.id} nome={c.nome} />
        <span className="text-corpo-s text-tinta-600">
          {c.email}
          {c.da_equipe && " · equipe"}
          {c.exclusao_em && (
            <b className="font-semibold text-status-alerta-texto"> · exclusão pedida</b>
          )}
        </span>
      </span>
    ),
  },
  { id: "plano", header: "Plano", cell: ({ row }) => <SeloPlano plano={row.original.plano} /> },
  {
    id: "assinatura",
    header: "Assinatura",
    cell: ({ row }) => <SeloAssinatura situacao={row.original.assinatura} />,
  },
  { id: "itens", header: "Itens usados", cell: ({ row }) => itensUsados(row.original) },
  {
    id: "acesso",
    header: "Último acesso",
    cell: ({ row }) => quando(row.original.ultimo_acesso, "Sem registro"),
  },
  {
    id: "importacao",
    header: "Última importação",
    cell: ({ row }) => quando(row.original.ultima_importacao, "Nunca importou"),
  },
];

function CartaoCliente({ c }: { c: ContaCliente }) {
  return (
    <li className="flex flex-col gap-4 rounded-xl border border-borda bg-branco p-5">
      <Link
        to={`/admin/clientes/${c.id}`}
        className="-m-2 flex min-h-11 items-center gap-3 rounded-lg p-2 no-underline hover:bg-verde-50"
      >
        <span className="min-w-0 flex-1">
          <span className="block text-corpo-m font-semibold text-tinta-900">{c.nome}</span>
          <span className="block text-corpo-s break-all text-tinta-600">
            {c.email}
            {c.da_equipe && " · equipe"}
          </span>
        </span>
        <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-tinta-500" />
      </Link>
      {c.exclusao_em && <AvisoExclusao em={c.exclusao_em} />}
      <DadosDaConta conta={c} />
    </li>
  );
}

function Busca({ valor, aoBuscar }: { valor: string; aoBuscar: (texto: string) => void }) {
  const [texto, setTexto] = useState(valor);
  return (
    <form
      role="search"
      className="flex items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        aoBuscar(texto.trim());
      }}
    >
      <Campo
        rotulo="Buscar por nome ou e-mail"
        type="search"
        maxLength={120}
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        className="min-w-0 flex-1 sm:max-w-[380px]"
      />
      <Botao type="submit" variant="secundario">
        Buscar
      </Botao>
    </form>
  );
}

export function TelaClientes() {
  const larga = useTelaLarga();
  const [url, setUrl] = useSearchParams();
  const busca = url.get("busca") ?? "";
  const filtro = FILTROS.find((f) => f.codigo === url.get("filtro"))?.codigo ?? "todos";
  const consulta = useClientes({ busca, filtro, pagina: lerPagina(url.get("pagina")) });

  const mudar = (novo: { busca?: string; filtro?: FiltroClientes; pagina?: number }) => {
    const p = { busca, filtro, pagina: 1, ...novo };
    setUrl({
      ...(p.busca && { busca: p.busca }),
      ...(p.filtro !== "todos" && { filtro: p.filtro }),
      ...(p.pagina > 1 && { pagina: String(p.pagina) }),
    });
  };

  return (
    <>
      <Cabecalho titulo="Clientes" contexto="Quem acessou por último vem primeiro." />
      <div className="flex flex-col gap-4">
        <Busca key={busca} valor={busca} aoBuscar={(texto) => mudar({ busca: texto })} />
        <div role="group" aria-label="Filtrar clientes" className="flex flex-wrap gap-2">
          {FILTROS.map((f) => (
            <ChipFiltro
              key={f.codigo}
              rotulo={f.rotulo}
              ativo={f.codigo === filtro}
              aoAlternar={() => mudar({ filtro: f.codigo })}
            />
          ))}
        </div>
      </div>
      <Consultada consulta={consulta} oQue="os clientes">
        {(dados) => (
          <>
            <p role="status" className="m-0 text-corpo-s text-tinta-600">
              {inteiro(dados.total)} {dados.total === 1 ? "cliente" : "clientes"}
            </p>
            {dados.itens.length === 0 ? (
              <EstadoVazio
                icone={SearchX}
                titulo="Nenhum cliente encontrado"
                texto="Mude a busca ou o filtro."
              />
            ) : larga ? (
              <div className="rounded-xl border border-borda bg-branco px-esp-24 py-3">
                <TabelaDados
                  titulo="Clientes"
                  colunas={COLUNAS}
                  dados={dados.itens}
                  idDaLinha={(c) => String(c.id)}
                />
              </div>
            ) : (
              <ul aria-label="Clientes" className="m-0 flex list-none flex-col gap-4 p-0">
                {dados.itens.map((c) => (
                  <CartaoCliente key={c.id} c={c} />
                ))}
              </ul>
            )}
            <Paginas
              pagina={dados.pagina}
              paginas={dados.paginas}
              aoMudar={(pagina) => mudar({ pagina })}
            />
          </>
        )}
      </Consultada>
    </>
  );
}
