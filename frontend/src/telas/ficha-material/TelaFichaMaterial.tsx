/**
 * Ficha do material (/app/materiais/:materialId), protótipo "Ficha do material" (30/11/2026).
 * Ordem: galeria + cabeçalho (frase e ações) → onde o saldo está hoje → 12 meses →
 * indicadores → cadastro técnico e dados mestres → pedidos e prévia em Materiais.
 *
 * - Lê GET /api/v1/materials/{id}/sheet (só leitura). Termômetro, meses, indicadores,
 *   situação e frase vêm prontos; a tela não calcula.
 * - Fotos: até 3, capa = a primeira (Galeria). Mexer nas fotos recarrega a ficha e Materiais.
 * - "Analisar e planejar" é a única ação principal (leva à análise, com volta para cá).
 * - "Voltar" leva para quem abriu a página (state.de, com os filtros), ou para Materiais.
 * Leis de UX: Hick e Von Restorff (uma ação principal), Fitts (alvos de 44 px no tablet),
 * Proximidade (galeria e identidade juntas), Doherty (esqueleto e progresso no envio).
 */
import { ArrowLeft, CalendarX2, SearchX } from "lucide-react";
import { Link, useLocation, useParams } from "react-router";

import { ApiErro } from "@/api/cliente";
import { useFichaMaterial } from "@/api/hooks";
import type { FichaMaterial } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { EstadoVazio } from "@/componentes/EstadoVazio";
import { FaixaConclusao } from "@/componentes/FaixaConclusao";

import { Frase } from "../analise-material/Secoes";
import { SeloSituacao } from "../analise-material/SeloSituacao";

import { Galeria } from "./Galeria";
import { MovimentoMensal } from "./MovimentoMensal";
import {
  CadastroTecnico,
  DadosMestres,
  Indicadores,
  PedidosEmAberto,
  PreviaNoCatalogo,
  SelosDaFicha,
} from "./Secoes";
import { Termometro } from "./Termometro";
import { MOTIVO_EDITAR_EM_BREVE } from "./textos";

export default function TelaFichaMaterial() {
  const { materialId: idDaRota } = useParams();
  const local = useLocation();
  const materialId = /^\d+$/.test(idDaRota ?? "") ? Number(idDaRota) : null; // guarda-ok: id da rota
  const consulta = useFichaMaterial(materialId);
  const ficha = consulta.data;

  const voltarPara =
    typeof (local.state as { de?: unknown } | null)?.de === "string"
      ? (local.state as { de: string }).de
      : "/app/materiais";
  const voltar = (
    <Link
      to={voltarPara}
      className="inline-flex min-h-11 items-center gap-2 self-start text-sm leading-5 font-semibold text-verde-700 no-underline hover:text-verde-800"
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

  if (consulta.isPending) {
    return (
      <div className="flex flex-col gap-6">
        {voltar}
        <EsqueletoDaFicha />
      </div>
    );
  }

  if (!ficha) {
    return (
      <div className="flex flex-col gap-6">
        {voltar}
        <ErroDaTela
          titulo="Não foi possível carregar a ficha do material."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      </div>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-6">
      {voltar}
      <Topo ficha={ficha} materialId={materialId} />
      {ficha.availability.state === "unavailable" && <AvisoSemDatas ficha={ficha} />}
      <Termometro ficha={ficha} />
      <MovimentoMensal ficha={ficha} />
      <Indicadores ficha={ficha} />
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <CadastroTecnico />
        <DadosMestres ficha={ficha} />
      </div>
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <PedidosEmAberto ficha={ficha} />
        <PreviaNoCatalogo ficha={ficha} />
      </div>
    </div>
  );
}

function Topo({ ficha, materialId }: { ficha: FichaMaterial; materialId: number }) {
  const local = useLocation();
  const id = ficha.identity;
  return (
    <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      <Galeria
        materialId={materialId}
        descricao={id.short_description ?? id.code}
        imagens={ficha.images}
      />
      <div className="flex min-w-0 flex-col gap-4">
        <div className="flex flex-col gap-2">
          <p className="text-rotulo uppercase text-ouro-700">Ficha técnica</p>
          <h1 className="font-display text-titulo-pagina text-balance text-tinta-900">
            {id.short_description}
          </h1>
          <div className="flex flex-wrap items-center gap-2 text-corpo-m text-tinta-600">
            <b className="font-semibold tabular-nums text-tinta-900">
              {id.code} · {id.location} · {id.unit}
            </b>
            <SeloSituacao situacao={ficha.situation} />
          </div>
          {id.locations.length > 1 && (
            <p className="text-corpo-s text-tinta-600">
              Mesmo SKU em:{" "}
              {id.locations
                .filter((l) => !l.current)
                .map((l, i) => (
                  <span key={l.material_id}>
                    {i > 0 && ", "}
                    <Link
                      to={`/app/materiais/${l.material_id}`}
                      state={local.state}
                      className="font-semibold text-verde-700"
                    >
                      {l.location}
                    </Link>
                  </span>
                ))}
            </p>
          )}
        </div>
        <SelosDaFicha ficha={ficha} />
        <FaixaConclusao frase={<Frase trechos={ficha.summary_sentence} />} />
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap gap-3">
            <Botao asChild>
              <Link
                to={`/app/materiais/${materialId}/analise`}
                state={{ de: `${local.pathname}${local.search}` }}
              >
                Analisar e planejar
              </Link>
            </Botao>
            <Botao
              variant="secundario"
              aria-disabled="true"
              aria-describedby="motivo-editar"
              onClick={(e) => e.preventDefault()}
            >
              Editar cadastro
            </Botao>
          </div>
          <p id="motivo-editar" className="text-corpo-s text-tinta-500">
            Em breve: {MOTIVO_EDITAR_EM_BREVE}
          </p>
        </div>
      </div>
    </div>
  );
}

function AvisoSemDatas({ ficha }: { ficha: FichaMaterial }) {
  return (
    <EstadoVazio
      icone={CalendarX2}
      titulo="Sem datas nos Dados Mestres"
      texto={
        <>
          Saldo, limites e indicadores precisam do período do saldo. As fotos e os dados mestres
          continuam disponíveis.
          {ficha.availability.issues.length > 0 && (
            <span className="mt-2 block">
              {ficha.availability.issues.map((m) => (
                <span key={`${m.code}-${m.field}`} className="block">
                  {m.message}
                </span>
              ))}
            </span>
          )}
        </>
      }
      acao={
        <Link to="/app/importar" className="font-semibold text-verde-700">
          Importar Dados Mestres
        </Link>
      }
    />
  );
}

function EsqueletoDaFicha() {
  return (
    <div role="status" aria-label="Carregando a ficha" className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Esqueleto className="aspect-[4/3] w-full rounded-xl" />
        <div className="flex flex-col gap-3">
          <Esqueleto className="h-10 w-3/4 rounded-lg" />
          <Esqueleto className="h-24 w-full rounded-xl" />
          <Esqueleto className="h-11 w-48 rounded-lg" />
        </div>
      </div>
      <Esqueleto className="h-32 w-full rounded-xl" />
      <Esqueleto className="h-72 w-full rounded-xl" />
    </div>
  );
}
