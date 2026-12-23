/**
 * Casos de controle (protótipo do Sander, tela "Ações para alertas"; CONTEXTO §10.2).
 * GET /api/v1/casos-controle traz os 8 alertas com código, gravidade, nome, descrição, a ação
 * que vale no espaço, a observação interna e quantas posições estão com o alerta agora.
 * O diagnóstico, a gravidade e o limite são regras Agro MRO (fixos). O cliente só troca o texto
 * da ação e da observação; isso não muda o cálculo. O front não conta nada: mostra o que a API
 * mandou e, quando a contagem não existe, o motivo.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bell, ChevronRight } from "lucide-react";
import { useId, useState } from "react";
import { Link } from "react-router";

import { restaurarCasoControle, salvarCasoControle } from "@/api/casosControle";
import { chaves } from "@/api/chaves";
import { ApiErro } from "@/api/cliente";
import { useCasosControle } from "@/api/hooks";
import type { CasoControle, CasosControle, GravidadeCaso } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { Destaque, FaixaConclusao } from "@/componentes/FaixaConclusao";
import { dataDoInstante, inteiro } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { linkMateriais } from "@/rotas/links";
import { AcaoProtegida } from "@/sessao/AcaoProtegida";
import { useSessao } from "@/sessao/contexto";

const ROTULO = "Encaminhamentos";
const TITULO = "Casos de controle";
const CONTEXTO =
  "Defina o que sua operação faz quando o sistema encontra cada alerta. O diagnóstico, a gravidade e o limite seguem as regras Agro MRO; a ação e a observação são suas.";
const TAMANHO_ACAO = 300;
const TAMANHO_OBSERVACAO = 500;
const SALVAR_INCERTO =
  "Não foi possível confirmar se a ação foi salva. Atualize a página e confira antes de tentar de novo.";

const GRAVIDADE: Record<GravidadeCaso, { texto: string; classe: string }> = {
  critico: { texto: "Crítico", classe: "bg-status-ruptura-bg text-status-ruptura-texto" },
  alto: { texto: "Alto", classe: "bg-status-alerta-bg text-status-alerta-texto" },
  moderado: { texto: "Moderado", classe: "bg-ouro-100 text-ouro-700" },
  baixo: { texto: "Baixo", classe: "bg-status-parado-bg text-status-parado" },
  informativo: { texto: "Informativo", classe: "bg-creme-100 text-tinta-600" },
};

function mensagemDeEscrita(erro: unknown): string | null {
  if (!erro) return null;
  if (erro instanceof ApiErro && erro.status >= 400 && erro.status < 500) return erro.mensagem;
  return SALVAR_INCERTO;
}

/** Sinal com filtro pronto abre o chip de Materiais; os outros vão por ?sinal=. */
function destino(caso: CasoControle): string | null {
  if (caso.filtro) return linkMateriais({ filtro: caso.filtro });
  if (caso.sinal) return linkMateriais({ sinal: caso.sinal });
  return null;
}

function Contagem({ caso }: { caso: CasoControle }) {
  if (caso.posicoes === null) {
    return <p className="m-0 text-corpo-s text-tinta-600">{caso.motivo}</p>;
  }
  const texto =
    caso.posicoes === 1
      ? "1 posição com este alerta agora"
      : `${inteiro(caso.posicoes)} posições com este alerta agora`;
  const link = caso.posicoes > 0 ? destino(caso) : null;
  if (!link) return <p className="m-0 text-sm leading-5 font-semibold text-tinta-900">{texto}</p>;
  return (
    <Link
      to={link}
      className="inline-flex min-h-11 items-center gap-1 self-start text-sm leading-5 font-semibold text-verde-700 hover:underline"
    >
      {texto}
      <ChevronRight aria-hidden="true" className="size-4" />
    </Link>
  );
}

const CLASSE_CAMPO =
  "w-full resize-y rounded-md border border-borda bg-branco px-3 py-2 text-sm leading-5 text-tinta-900 placeholder:text-tinta-300 read-only:bg-creme-100 focus-visible:border-verde-700 focus-visible:shadow-foco focus-visible:outline-none";

function CartaoCaso({ caso, podeEditar }: { caso: CasoControle; podeEditar: boolean }) {
  const cliente = useQueryClient();
  const id = useId();
  const [acao, setAcao] = useState(caso.acao);
  const [observacao, setObservacao] = useState(caso.observacao ?? "");
  const [aviso, setAviso] = useState<string | null>(null);

  const aplicar = (r: CasosControle) => {
    cliente.setQueryData(chaves.casosControle, r);
    const novo = r.casos.find((c) => c.codigo === caso.codigo);
    if (novo) {
      setAcao(novo.acao);
      setObservacao(novo.observacao ?? "");
    }
  };
  const salvar = useMutation({
    mutationFn: () => salvarCasoControle(caso.codigo, acao, observacao.trim() || null),
    onSuccess: (r) => {
      aplicar(r);
      setAviso("Ação salva.");
    },
  });
  const restaurar = useMutation({
    mutationFn: () => restaurarCasoControle(caso.codigo),
    onSuccess: (r) => {
      aplicar(r);
      setAviso("Voltou para a ação padrão Agro MRO.");
    },
  });

  const mudou = acao.trim() !== caso.acao || (observacao.trim() || null) !== caso.observacao;
  const ocupado = salvar.isPending || restaurar.isPending;
  const erro = mensagemDeEscrita(salvar.error) ?? mensagemDeEscrita(restaurar.error);
  const gravidade = GRAVIDADE[caso.gravidade];
  const mexer = () => {
    setAviso(null);
    salvar.reset();
    restaurar.reset();
  };

  return (
    <article
      aria-labelledby={`${id}-t`}
      className="flex flex-col gap-4 rounded-xl border border-borda bg-branco p-esp-24"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="font-mono text-xs leading-4 font-semibold tracking-[0.06em] text-ouro-700">
          {caso.codigo}
        </span>
        <span
          className={cn(
            "rounded-pill px-2.5 py-0.5 text-xs leading-[18px] font-semibold",
            gravidade.classe,
          )}
        >
          Gravidade: {gravidade.texto}
        </span>
        <span className="ml-auto text-xs leading-4 text-tinta-600">
          {caso.origem === "cliente"
            ? `Sua ação · ${dataDoInstante(caso.alterado_em)}`
            : "Padrão Agro MRO"}
        </span>
      </div>
      <div>
        <h2 id={`${id}-t`} className="m-0 font-display text-titulo-secao text-tinta-900">
          {caso.nome}
        </h2>
        <p className="mt-1 mb-0 text-corpo-s text-tinta-600">{caso.descricao}</p>
      </div>
      <Contagem caso={caso} />

      <div className="flex flex-col gap-1.5">
        <label htmlFor={`${id}-a`} className="text-xs leading-4 font-semibold text-tinta-600">
          Ação para sua operação
        </label>
        <textarea
          id={`${id}-a`}
          value={acao}
          readOnly={!podeEditar}
          onChange={(e) => {
            mexer();
            setAcao(e.target.value);
          }}
          rows={2}
          maxLength={TAMANHO_ACAO}
          className={CLASSE_CAMPO}
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <label htmlFor={`${id}-o`} className="text-xs leading-4 font-semibold text-tinta-600">
          Observação interna
        </label>
        <textarea
          id={`${id}-o`}
          value={observacao}
          readOnly={!podeEditar}
          placeholder="Opcional"
          onChange={(e) => {
            mexer();
            setObservacao(e.target.value);
          }}
          rows={2}
          maxLength={TAMANHO_OBSERVACAO}
          className={CLASSE_CAMPO}
        />
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <AcaoProtegida permissao="editar_regras">
          <Botao
            type="button"
            disabled={!mudou || ocupado || !acao.trim()}
            aria-label={`Salvar ação de ${caso.nome}`}
            aria-busy={salvar.isPending || undefined}
            onClick={() => {
              if (!ocupado) salvar.mutate();
            }}
          >
            Salvar ação
          </Botao>
        </AcaoProtegida>
        {caso.origem === "cliente" && (
          <AcaoProtegida permissao="editar_regras">
            <Botao
              type="button"
              variant="secundario"
              disabled={ocupado}
              aria-label={`Voltar ao padrão em ${caso.nome}`}
              aria-busy={restaurar.isPending || undefined}
              onClick={() => {
                if (!ocupado) restaurar.mutate();
              }}
            >
              Voltar ao padrão
            </Botao>
          </AcaoProtegida>
        )}
        {mudou && !ocupado && (
          <button
            type="button"
            onClick={() => {
              mexer();
              setAcao(caso.acao);
              setObservacao(caso.observacao ?? "");
            }}
            className="min-h-11 cursor-pointer text-sm leading-5 font-semibold text-tinta-600 hover:underline"
          >
            Desfazer
          </button>
        )}
      </div>
      {aviso && (
        <p role="status" className="m-0 text-corpo-s font-semibold text-verde-700">
          ✓ {aviso}
        </p>
      )}
      {erro && (
        <p role="alert" className="m-0 text-corpo-s text-status-ruptura-texto">
          {erro}
        </p>
      )}
    </article>
  );
}

function Frase({ dados }: { dados: CasosControle }) {
  if (dados.casos_com_posicoes === null) {
    return <>As contagens estão sendo calculadas. As ações já podem ser ajustadas.</>;
  }
  return (
    <>
      <Destaque>
        {inteiro(dados.casos_com_posicoes)} de {inteiro(dados.casos.length)}
      </Destaque>{" "}
      alertas marcam posições na leitura atual. Cada cartão abre a lista dessas posições em
      Materiais.
    </>
  );
}

function Conteudo({ dados }: { dados: CasosControle }) {
  const { permissoes } = useSessao();
  return (
    <>
      <CabecalhoPagina
        rotulo={ROTULO}
        titulo={TITULO}
        contexto={CONTEXTO}
        acoes={
          <span className="inline-flex items-center gap-2 rounded-pill border border-borda bg-branco px-3.5 py-1.5 text-[13px] leading-[18px] font-medium text-tinta-600">
            <span
              aria-hidden="true"
              className={cn(
                "size-2 rounded-full",
                dados.personalizados ? "bg-ouro-500" : "bg-verde-700",
              )}
            />
            {dados.personalizados
              ? `${inteiro(dados.personalizados)} ${dados.personalizados === 1 ? "ação sua" : "ações suas"}`
              : "Ações padrão Agro MRO"}
          </span>
        }
      />
      <FaixaConclusao frase={<Frase dados={dados} />} />
      <p className="m-0 rounded-xl bg-verde-50 px-4 py-3 text-corpo-s text-tinta-600">
        <b className="font-semibold text-tinta-900">Como ler o código:</b> AM é Agro MRO, a sigla do
        meio é a família (EST estoque, REP reposição, DAD dados, COB cobertura, GIR giro, PAR
        parâmetros) e o número não muda. AM-EST-001 é sempre “Saldo negativo”.
      </p>
      <p className="m-0 flex flex-wrap items-center gap-x-2 text-corpo-s text-tinta-600">
        <Bell aria-hidden="true" className="size-4 text-tinta-500" />
        Quando um alerta ganha posições novas, o sino avisa você.
        <Link to="/app/conta#avisos" className="font-medium text-verde-700">
          Escolher quais alertas avisam
        </Link>
      </p>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {dados.casos.map((c) => (
          <CartaoCaso key={c.codigo} caso={c} podeEditar={permissoes.editar_regras} />
        ))}
      </div>
    </>
  );
}

function Carregando() {
  return (
    <>
      <CabecalhoPagina rotulo={ROTULO} titulo={TITULO} contexto={CONTEXTO} />
      <div
        role="status"
        aria-label="Carregando os casos de controle"
        className="flex flex-col gap-4"
      >
        <Esqueleto className="h-[76px] w-full rounded-xl" />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <Esqueleto key={i} className="h-[360px] w-full rounded-xl" />
          ))}
        </div>
      </div>
    </>
  );
}

export default function TelaCasosControle() {
  const consulta = useCasosControle();
  if (consulta.isPending) return <Carregando />;
  if (consulta.isError) {
    return (
      <>
        <CabecalhoPagina rotulo={ROTULO} titulo={TITULO} contexto={CONTEXTO} />
        <ErroDaTela
          titulo="Não foi possível carregar os casos de controle."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      </>
    );
  }
  return <Conteudo dados={consulta.data} />;
}
