/**
 * Analisar material (/app/materiais/:materialId/analise): movigrama + os 4 perfis de decisão.
 * Pedido do Sander na reunião de 28/11/2026; ordem das seções do protótipo
 * prototipo-analise-material.html.
 *
 * - Lê POST /api/v1/materials/{id}/analysis. Trocar de perfil NÃO chama o backend (os 4 já
 *   vieram); trocar NS, recorte ou local chama.
 * - Perfil, NS e recorte ficam na URL (?perfil=&ns=&de=&ate=): voltar e compartilhar preservam.
 * - "Voltar" leva para quem abriu a página (state.de, com os filtros), ou para Materiais.
 * - Ler a análise não grava nada. "Levar o perfil para o plano" (POST /planejamento/simulacoes)
 *   guarda a proposta no Planejamento; não muda o parâmetro ativo nem o ERP.
 */
import { ArrowLeft, CalendarX2, SearchX } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router";

import { chaves } from "@/api/chaves";
import { ApiErro } from "@/api/cliente";
import { useAnaliseMaterial } from "@/api/hooks";
import { levarParaOPlano } from "@/api/planejamento";
import type {
  AnaliseMaterial,
  DataIso,
  Decimal,
  MotivoIndisponivel,
  OpcoesAnalise,
  PerfilDecisao,
} from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { Campo } from "@/componentes/Campo";
import { ChipFiltro } from "@/componentes/ChipFiltro";
import { Esqueleto } from "@/componentes/Esqueleto";
import { EstadoVazio } from "@/componentes/EstadoVazio";
import { FaixaConclusao } from "@/componentes/FaixaConclusao";
import { data, fracaoDoPercentualDigitado, percentualDeFracao } from "@/lib/formato";
import { AcaoProtegida } from "@/sessao/AcaoProtegida";

import { Movigrama } from "./Movigrama";
import {
  CartoesDoPerfil,
  ComoOMotorChegou,
  Frase,
  NumerosDaAnalise,
  rotuloDoNs,
  SelosDaPosicao,
  TabelaPerfis,
} from "./Secoes";
import {
  avisoLevadoAoPlano,
  NOTA_PLANO,
  ORDEM_PERFIS,
  PERFIS,
  PLANO_INCERTO,
  textoDoMotivo,
} from "./textos";

const DATA_ISO = /^\d{4}-\d{2}-\d{2}$/;
const ERRO_NS = "Informe zero ou um nível de 50% a menos de 100%, com até duas casas.";

function lerPerfil(valor: string | null): PerfilDecisao {
  return ORDEM_PERFIS.includes(valor as PerfilDecisao) ? (valor as PerfilDecisao) : "engine";
}

function lerData(valor: string | null): DataIso | null {
  return valor !== null && DATA_ISO.test(valor) ? (valor as DataIso) : null;
}

function lerNs(valor: string | null): Decimal | null {
  return valor !== null && /^(?:0|0\.\d{1,4})$/.test(valor) ? (valor as Decimal) : null;
}

/** Mesmo perfil e NS em outro local do mesmo SKU (o recorte volta ao período inteiro). */
function linkDoLocal(materialId: number, perfil: PerfilDecisao, ns: Decimal | null): string {
  const q = new URLSearchParams();
  if (perfil !== "engine") q.set("perfil", perfil);
  if (ns !== null) q.set("ns", ns);
  const texto = q.toString();
  return `/app/materiais/${materialId}/analise${texto ? `?${texto}` : ""}`;
}

/** Motivos do 422 "análise indisponível" (ex.: sem datas nos Dados Mestres). */
function motivosIndisponivel(erro: unknown): MotivoIndisponivel[] | null {
  if (!(erro instanceof ApiErro) || erro.status !== 422) return null;
  const d = erro.detalhe as { code?: unknown; issues?: unknown } | null;
  if (d?.code !== "analysis_unavailable" || !Array.isArray(d.issues)) return null;
  return d.issues as MotivoIndisponivel[];
}

export default function TelaAnaliseMaterial() {
  const { materialId: idDaRota } = useParams();
  const local = useLocation();
  const [busca, setBusca] = useSearchParams();
  const materialId = /^\d+$/.test(idDaRota ?? "") ? Number(idDaRota) : null; // guarda-ok: id da rota

  const perfil = lerPerfil(busca.get("perfil"));
  const opcoes: OpcoesAnalise = {
    service_level: lerNs(busca.get("ns")),
    visual_start: lerData(busca.get("de")),
    visual_end: lerData(busca.get("ate")),
  };
  const voltarPara =
    typeof (local.state as { de?: unknown } | null)?.de === "string"
      ? (local.state as { de: string }).de
      : "/app/materiais";

  const consulta = useAnaliseMaterial(materialId, opcoes);
  const analise = consulta.data;

  function mudar(chaves: Record<string, string | null>) {
    const nova = new URLSearchParams(busca);
    for (const [k, v] of Object.entries(chaves)) {
      if (v === null) nova.delete(k);
      else nova.set(k, v);
    }
    setBusca(nova, { replace: true, state: local.state });
  }

  const voltar = (
    <Link
      to={voltarPara}
      className="inline-flex min-h-11 items-center gap-2 text-sm leading-5 font-semibold text-verde-700 no-underline hover:text-verde-800"
    >
      <ArrowLeft aria-hidden="true" className="size-4" />
      Voltar
    </Link>
  );

  if (materialId === null || (consulta.error instanceof ApiErro && consulta.error.status === 404)) {
    return (
      <div className="flex flex-col gap-6">
        {voltar}
        <EstadoVazio
          icone={SearchX}
          titulo="Material não encontrado"
          texto="Esta posição não existe no seu espaço. Procure de novo pela busca ou em Materiais."
          acao={
            <Link to="/app/materiais" className="font-semibold text-verde-700">
              Ir para Materiais
            </Link>
          }
        />
      </div>
    );
  }

  const motivos = motivosIndisponivel(consulta.error);

  return (
    <div className="flex min-w-0 flex-col gap-6">
      {voltar}
      <CabecalhoPagina
        rotulo="Analisar e planejar"
        titulo={analise?.identity.description ?? "Analisar material"}
        contexto={
          analise
            ? `Período dos Dados Mestres ${data(analise.period.start)} a ${data(analise.period.end)} (${analise.period.days} dias)`
            : undefined
        }
      />
      {analise && <SelosDaPosicao analise={analise} />}

      {analise && (
        <FaixaConclusao frase={<Frase trechos={analise.scenarios[perfil].summary_sentence} />} />
      )}

      <Filtros
        // Recomeça o formulário quando o NS ou o recorte da URL mudam (voltar/avançar, local).
        key={`${opcoes.service_level}|${opcoes.visual_start}|${opcoes.visual_end}`}
        analise={analise ?? null}
        perfil={perfil}
        opcoes={opcoes}
        carregando={consulta.isFetching}
        mudar={mudar}
        estadoDeVolta={local.state}
        erroDoNs={
          consulta.error instanceof ApiErro &&
          consulta.error.status === 422 &&
          opcoes.service_level !== null &&
          !motivos
            ? ERRO_NS
            : null
        }
      />

      {consulta.isPending && <EsqueletoDaAnalise />}

      {motivos && (
        <EstadoVazio
          icone={CalendarX2}
          titulo="Sem datas nos Dados Mestres"
          texto={
            <>
              O motor precisa do período do saldo para analisar este material.
              <span className="mt-2 block">
                {motivos.map((m) => (
                  <span key={`${m.code}-${m.field}`} className="block">
                    {m.message}
                  </span>
                ))}
              </span>
            </>
          }
          acao={
            <Link to="/app/importar" className="font-semibold text-verde-700">
              Importar Dados Mestres
            </Link>
          }
        />
      )}

      {consulta.isError && !motivos && !analise && (
        <section
          role="alert"
          className="rounded-xl border border-status-ruptura bg-status-ruptura-bg px-5 py-4 text-status-ruptura-texto"
        >
          <p className="font-semibold">Não foi possível carregar a análise.</p>
          <p className="mt-1 text-corpo-s">
            {consulta.error instanceof ApiErro ? consulta.error.mensagem : "Tente de novo."} Seus
            filtros continuam aqui.
          </p>
          <div className="mt-3 flex flex-wrap gap-3">
            <Botao variant="secundario" onClick={() => void consulta.refetch()}>
              Tentar de novo
            </Botao>
            {opcoes.service_level !== null && (
              <Botao variant="fantasma" onClick={() => mudar({ ns: null })}>
                Voltar ao NS da matriz
              </Botao>
            )}
          </div>
        </section>
      )}

      {analise && <Conteudo analise={analise} perfil={perfil} />}
    </div>
  );
}

function Conteudo({ analise, perfil }: { analise: AnaliseMaterial; perfil: PerfilDecisao }) {
  const p = analise.scenarios[perfil];
  const semHistorico = analise.trail.status === "unavailable";
  return (
    <>
      {analise.parameters.physical_only && (
        <p
          role="status"
          className="rounded-xl border border-status-alerta bg-status-alerta-bg px-5 py-3 text-corpo-m text-status-alerta-texto"
        >
          <span aria-hidden="true">▲ </span>
          Leitura só física: {textoDoMotivo(analise.parameters.physical_only_reason)}. Saldos e
          consumo aparecem; ES, PP e EM ficam sem cálculo.
        </p>
      )}
      {semHistorico ? (
        <EstadoVazio
          icone={CalendarX2}
          titulo="Sem histórico de movimentos"
          texto={`${textoDoMotivo(analise.trail.reason)}. Dias sem registro não provam consumo zero, então o movigrama não é desenhado.`}
        />
      ) : (
        <Movigrama analise={analise} perfil={p} />
      )}
      <section aria-labelledby="titulo-proposta">
        <h2 id="titulo-proposta" className="font-display text-titulo-s text-tinta-900">
          O que o perfil escolhido propõe
        </h2>
        <p className="mt-1 mb-3 text-corpo-s text-tinta-600">
          {rotuloDoNs(analise)}
          {analise.parameters.quantity_policy.quantum !== null &&
            ` · arredondado por embalagem de ${analise.parameters.quantity_policy.quantum} ${analise.identity.unit ?? ""}`}
        </p>
        <CartoesDoPerfil analise={analise} perfil={p} chave={perfil} />
      </section>
      <TabelaPerfis analise={analise} ativo={perfil} />
      <ComoOMotorChegou perfil={p} unidade={analise.identity.unit ?? ""} />
      <NumerosDaAnalise analise={analise} />
      <Acoes
        perfil={perfil}
        materialId={analise.identity.id}
        nsSimulado={
          analise.parameters.service_level.simulated ? analise.parameters.service_level.value : null
        }
      />
    </>
  );
}

function Acoes({
  perfil,
  materialId,
  nsSimulado,
}: {
  perfil: PerfilDecisao;
  materialId: number;
  nsSimulado: Decimal | null;
}) {
  const local = useLocation();
  const cliente = useQueryClient();
  const levar = useMutation({
    mutationFn: () => levarParaOPlano(materialId, perfil, nsSimulado),
    onSuccess: () => void cliente.invalidateQueries({ queryKey: chaves.todoPlanejamento }),
  });
  const erro =
    levar.error instanceof ApiErro && levar.error.status >= 400 && levar.error.status < 500
      ? levar.error.mensagem
      : levar.error
        ? PLANO_INCERTO
        : null;
  return (
    <section aria-label="Ações" className="flex flex-col gap-2 border-t border-borda pt-5">
      <div className="flex flex-wrap items-start gap-3">
        <AcaoProtegida permissao="simular">
          <Botao
            disabled={levar.isPending}
            aria-busy={levar.isPending || undefined}
            onClick={() => {
              if (!levar.isPending) {
                levar.reset();
                levar.mutate();
              }
            }}
          >
            {levar.isPending
              ? "Levando para o plano…"
              : `Levar o perfil ${PERFIS[perfil].nome} para o plano`}
          </Botao>
        </AcaoProtegida>
        <Botao variant="secundario" asChild>
          <Link
            to={`/app/materiais/${materialId}`}
            state={{ de: `${local.pathname}${local.search}` }}
          >
            Abrir a ficha do material
          </Link>
        </Botao>
      </div>
      <p className="text-corpo-s text-tinta-600">{NOTA_PLANO}</p>
      {levar.data && (
        <p role="status" className="rounded-xl bg-verde-50 px-4 py-3 text-sm leading-5">
          {avisoLevadoAoPlano(levar.data)}{" "}
          <Link
            to={`/app/planejamento?filtro=${levar.data.status === "ready" ? "ready" : "testing"}`}
            className="font-semibold text-verde-700"
          >
            Abrir o plano
          </Link>
        </p>
      )}
      {erro && (
        <p
          role="alert"
          className="rounded-xl bg-status-ruptura-bg px-4 py-3 text-sm leading-5 text-status-ruptura-texto"
        >
          {erro}
        </p>
      )}
    </section>
  );
}

function EsqueletoDaAnalise() {
  return (
    <div role="status" aria-label="Carregando a análise" className="flex flex-col gap-4">
      <Esqueleto className="h-24 w-full rounded-xl" />
      <Esqueleto className="h-80 w-full rounded-xl" />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[1, 2, 3, 4].map((i) => (
          <Esqueleto key={i} className="h-24 rounded-xl" />
        ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ filtros */

type PropsFiltros = {
  analise: AnaliseMaterial | null;
  perfil: PerfilDecisao;
  opcoes: OpcoesAnalise;
  carregando: boolean;
  erroDoNs: string | null;
  estadoDeVolta: unknown;
  mudar: (chaves: Record<string, string | null>) => void;
};

function Filtros({
  analise,
  perfil,
  opcoes,
  carregando,
  erroDoNs,
  estadoDeVolta,
  mudar,
}: PropsFiltros) {
  const simulado = opcoes.service_level !== null;
  const [simulando, setSimulando] = useState(simulado);
  const [rascunhoNs, setRascunhoNs] = useState(
    simulado ? percentualDeFracao(opcoes.service_level).replace("%", "") : "95",
  );
  const [erroLocal, setErroLocal] = useState<string | null>(null);
  const [de, setDe] = useState<string>(opcoes.visual_start ?? "");
  const [ate, setAte] = useState<string>(opcoes.visual_end ?? "");

  function aplicarNs(evento: FormEvent) {
    evento.preventDefault();
    const fracao = fracaoDoPercentualDigitado(rascunhoNs);
    if (fracao === null) {
      setErroLocal(ERRO_NS);
      return;
    }
    setErroLocal(null);
    mudar({ ns: fracao });
  }

  function aplicarRecorte(evento: FormEvent) {
    evento.preventDefault();
    mudar({ de: DATA_ISO.test(de) ? de : null, ate: DATA_ISO.test(ate) ? ate : null });
  }

  const periodo = analise?.trail.period ?? null;
  const rotuloMatriz =
    analise && !analise.parameters.service_level.simulated
      ? rotuloDoNs(analise)
      : "NS da matriz ou gravado";

  return (
    <section
      aria-label="Filtros"
      aria-busy={carregando}
      className="flex flex-col gap-4 rounded-xl border border-borda bg-branco p-5"
    >
      <fieldset className="flex flex-col gap-2">
        <legend className="text-rotulo uppercase text-tinta-500">
          Perfil de decisão (cenário)
        </legend>
        <div className="flex flex-wrap gap-2">
          {ORDEM_PERFIS.map((k) => (
            <ChipFiltro
              key={k}
              rotulo={PERFIS[k].nome}
              ativo={perfil === k}
              aoAlternar={() => mudar({ perfil: k === "engine" ? null : k })}
            />
          ))}
        </div>
      </fieldset>

      <fieldset className="flex flex-col gap-2">
        <legend className="text-rotulo uppercase text-tinta-500">Nível de serviço</legend>
        <div className="flex flex-wrap gap-2">
          <ChipFiltro
            rotulo={rotuloMatriz}
            ativo={!simulado}
            aoAlternar={() => {
              setSimulando(false);
              setErroLocal(null);
              mudar({ ns: null });
            }}
          />
          <ChipFiltro
            rotulo={
              simulado
                ? `Simulado · ${percentualDeFracao(opcoes.service_level)}`
                : "Simular outro NS"
            }
            ativo={simulado || simulando}
            aoAlternar={() => setSimulando(true)}
          />
        </div>
        {(simulando || simulado) && (
          <form onSubmit={aplicarNs} className="flex flex-wrap items-end gap-3">
            <Campo
              rotulo="NS simulado (%)"
              inputMode="decimal"
              autoComplete="off"
              value={rascunhoNs}
              onChange={(e) => setRascunhoNs(e.target.value)}
              erro={erroLocal ?? erroDoNs}
              ajuda="Zero ou de 50% a menos de 100%. Só simula: nada é gravado."
              className="w-56"
            />
            <Botao type="submit" variant="secundario">
              Simular
            </Botao>
          </form>
        )}
      </fieldset>

      {analise && analise.identity.locations.length > 1 && (
        <fieldset className="flex flex-col gap-2">
          <legend className="text-rotulo uppercase text-tinta-500">Local</legend>
          <div className="flex flex-wrap gap-2">
            {analise.identity.locations.map((l) => (
              <Link
                key={l.material_id}
                to={linkDoLocal(l.material_id, perfil, opcoes.service_level)}
                state={estadoDeVolta}
                aria-current={l.current ? "page" : undefined}
                className={
                  l.current
                    ? "inline-flex min-h-11 items-center rounded-pill border border-verde-700 bg-verde-700 px-3.5 text-sm font-semibold text-branco no-underline"
                    : "inline-flex min-h-11 items-center rounded-pill border border-borda bg-branco px-3.5 text-sm font-semibold text-tinta-900 no-underline hover:bg-verde-50"
                }
              >
                {l.location}
              </Link>
            ))}
          </div>
        </fieldset>
      )}

      {periodo && (
        <form onSubmit={aplicarRecorte} className="flex flex-wrap items-end gap-3">
          <Campo
            rotulo="Recorte: de"
            type="date"
            min={periodo.start}
            max={periodo.end}
            value={de}
            onChange={(e) => setDe(e.target.value)}
            className="w-44"
          />
          <Campo
            rotulo="até"
            type="date"
            min={periodo.start}
            max={periodo.end}
            value={ate}
            onChange={(e) => setAte(e.target.value)}
            className="w-44"
          />
          <Botao type="submit" variant="secundario">
            Aplicar recorte
          </Botao>
          {(opcoes.visual_start || opcoes.visual_end) && (
            <Botao type="button" variant="fantasma" onClick={() => mudar({ de: null, ate: null })}>
              Período inteiro
            </Botao>
          )}
        </form>
      )}
    </section>
  );
}
