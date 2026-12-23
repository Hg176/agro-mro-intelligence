/**
 * Academia (base: print 12 do protótipo do Sander, "Aprenda enquanto analisa").
 * GET /api/v1/academia traz as trilhas, a situação de cada aula e o progresso prontos; o front
 * não decide acesso nem calcula o percentual. Sem vídeo publicado, a aula aparece como "Em
 * breve" e não abre.
 * Leis: Zeigarnik (progresso e "Continuar"), Von Restorff (uma faixa escura), Hick (uma ação
 * principal), Fitts (a linha inteira da aula é o alvo).
 */
import { ChevronRight } from "lucide-react";
import { Link } from "react-router";

import { useAcademia } from "@/api/hooks";
import type { Academia, AulaAcademia } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { Destaque, FaixaConclusao } from "@/componentes/FaixaConclusao";
import { inteiro } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { duracao, linkAula, ROTULO, SeloAula, todasAsAulas } from "@/telas/academia/comum";

const cabecalho = (
  <CabecalhoPagina
    rotulo={ROTULO}
    titulo="Aprenda enquanto analisa"
    contexto="Aulas curtas e práticas, ligadas às decisões do seu dia a dia."
  />
);

function Progresso({ dados }: { dados: Academia }) {
  if (dados.percentual === null) {
    return (
      <FaixaConclusao
        frase={
          <>
            As aulas estão <Destaque>em produção</Destaque>. Assim que cada vídeo for publicado, ele
            abre aqui, nesta mesma lista.
          </>
        }
      />
    );
  }
  const proxima = todasAsAulas(dados).find((a) => a.slug === dados.proxima);
  return (
    <FaixaConclusao
      frase={
        <>
          <Destaque>
            {inteiro(dados.concluidas)} de {inteiro(dados.disponiveis)}
          </Destaque>{" "}
          {dados.disponiveis === 1 ? "aula concluída." : "aulas concluídas."}{" "}
          {proxima ? <>Próxima: {proxima.titulo}.</> : <>Você está em dia com a Academia.</>}
          <span
            role="progressbar"
            aria-label="Aulas concluídas"
            aria-valuenow={dados.percentual}
            aria-valuemin={0}
            aria-valuemax={100}
            className="mt-3 block h-2 overflow-hidden rounded-[4px] bg-verde-800"
          >
            <span
              className="block h-2 rounded-[4px] bg-ouro-500"
              style={{ width: `${dados.percentual}%` }}
            />
          </span>
        </>
      }
      acao={
        proxima && (
          <Botao asChild variant="secundario">
            <Link to={linkAula(proxima.slug)}>
              {dados.concluidas > 0 ? "Continuar" : "Começar"}
            </Link>
          </Botao>
        )
      }
    />
  );
}

function LinhaAula({ aula }: { aula: AulaAcademia }) {
  const abre = aula.situacao !== "em_breve";
  const conteudo = (
    <>
      <span
        aria-hidden="true"
        className="w-10 shrink-0 font-display text-titulo-m tabular-nums text-ouro-700"
      >
        {String(aula.numero).padStart(2, "0")}
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <span className="font-display text-titulo-s text-tinta-900">{aula.titulo}</span>
          <SeloAula aula={aula} />
        </span>
        <span className="mt-1 block text-corpo-m text-tinta-600">{aula.resumo}</span>
        {aula.duracao_s !== null && (
          <span className="mt-1 block text-corpo-s tabular-nums text-tinta-500">
            {duracao(aula.duracao_s)}
          </span>
        )}
      </span>
      {abre && <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-verde-700" />}
    </>
  );
  const classe = "flex items-center gap-4 px-5 py-5 sm:px-esp-24";
  if (!abre) return <div className={classe}>{conteudo}</div>;
  return (
    <Link
      to={linkAula(aula.slug)}
      className={cn(
        classe,
        "no-underline transition-colors hover:bg-verde-50 focus-visible:-outline-offset-2 motion-reduce:transition-none",
      )}
    >
      {conteudo}
    </Link>
  );
}

/** Só aparece quando existe aula publicada que o plano atual não abre. */
function ConvitePlano() {
  return (
    <section
      aria-labelledby="t-plano-academia"
      className="flex flex-wrap items-center gap-x-6 gap-y-4 rounded-xl border border-borda bg-branco p-esp-24"
    >
      <div className="min-w-0 flex-[1_1_320px]">
        <h2 id="t-plano-academia" className="text-titulo-s text-tinta-900">
          A Academia completa faz parte do plano Intelligence
        </h2>
        <p className="mt-1 text-corpo-m text-tinta-600">
          No seu acesso atual, as primeiras aulas continuam abertas.
        </p>
      </div>
      <Botao asChild variant="cta">
        <Link to="/app/plano">Ver o plano</Link>
      </Botao>
    </section>
  );
}

function Conteudo({ dados }: { dados: Academia }) {
  return (
    <>
      <Progresso dados={dados} />
      {dados.trilhas.map((t, i) => (
        <section key={t.nome} aria-labelledby={`t-trilha-${i}`}>
          <h2 id={`t-trilha-${i}`} className="mb-3 text-rotulo uppercase text-tinta-600">
            {t.nome}
          </h2>
          <ol
            aria-labelledby={`t-trilha-${i}`}
            className="m-0 list-none divide-y divide-borda overflow-hidden rounded-xl border border-borda bg-branco p-0"
          >
            {t.aulas.map((a) => (
              <li key={a.slug}>
                <LinhaAula aula={a} />
              </li>
            ))}
          </ol>
        </section>
      ))}
      {todasAsAulas(dados).some((a) => a.situacao === "bloqueada") && <ConvitePlano />}
    </>
  );
}

export default function TelaAcademia() {
  const consulta = useAcademia();
  return (
    <>
      {cabecalho}
      {consulta.isPending ? (
        <div role="status" aria-label="Carregando as aulas" className="flex flex-col gap-4">
          <Esqueleto className="h-[92px] w-full rounded-xl" />
          <Esqueleto className="h-[400px] w-full rounded-xl" />
        </div>
      ) : consulta.isError ? (
        <ErroDaTela
          titulo="Não foi possível carregar as aulas."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      ) : (
        <Conteudo dados={consulta.data} />
      )}
    </>
  );
}
