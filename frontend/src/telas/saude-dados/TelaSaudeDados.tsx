/**
 * Saúde dos dados. GET /api/v1/saude-dados traz a nota geral (posições com cálculo completo) e
 * as pendências agrupadas por causa, com quantas posições cada uma afeta. O front só formata e
 * escolhe o texto pela causa (textos.ts); nenhuma conta aqui.
 *
 * Leis de UX: Pareto (a pendência que mais afeta vem primeiro), Hick (uma ação por cartão:
 * baixar a planilha da causa), Proximidade (o que trava e como resolver juntos no cartão),
 * Von Restorff (só a faixa de conclusão é escura), Zeigarnik (a nota mostra quanto falta).
 */
import { CheckCircle2, Database, Upload } from "lucide-react";
import { Link } from "react-router";

import { useSaudeDados } from "@/api/hooks";
import { baixarPlanilhaDeCorrecao } from "@/api/saudeDados";
import type { PendenciaSaude, SaudeDados, VisaoGeralCalculando } from "@/api/tipos";
import { calculando } from "@/api/visaoGeral";
import { BotaoBaixarExcel } from "@/componentes/BotaoBaixarExcel";
import { variantesBotao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { EstadoVazio } from "@/componentes/EstadoVazio";
import { Destaque, FaixaConclusao } from "@/componentes/FaixaConclusao";
import { dataDoInstante, inteiro, percentual } from "@/lib/formato";
import { cn } from "@/lib/utils";

import { CAUSAS, textoTravamAbc } from "./textos";

const ROTULO = "Dados";
const TITULO = "Saúde dos dados";

/** Pareto: as pendências a corrigir pela quantidade de posições que travam; informativas no fim. */
function emOrdem(pendencias: PendenciaSaude[]): PendenciaSaude[] {
  const peso = (p: PendenciaSaude) => p.posicoes + (p.travam_abc ?? 0);
  const corrigir = pendencias.filter((p) => p.tipo === "corrigir");
  const informativas = pendencias.filter((p) => p.tipo === "informativa");
  return [...[...corrigir].sort((a, b) => peso(b) - peso(a)), ...informativas];
}

function Frase({ dados, principal }: { dados: SaudeDados; principal: PendenciaSaude | null }) {
  return (
    <>
      <Destaque>{percentual(dados.percentual_completas)}</Destaque> das posições com cálculo
      completo ({inteiro(dados.completas)} de {inteiro(dados.posicoes)}).
      {principal ? (
        <>
          {" "}
          O que mais trava: <Destaque>{CAUSAS[principal.causa].titulo.toLowerCase()}</Destaque>.
        </>
      ) : (
        " Nenhuma pendência para corrigir nos dados."
      )}
    </>
  );
}

function Exemplos({ p }: { p: PendenciaSaude }) {
  if (p.exemplos.length === 0) return null;
  return (
    <p className="text-corpo-s text-tinta-600">
      Ex.:{" "}
      {p.exemplos.map((e, i) => (
        <span key={e.material_id}>
          {i > 0 && ", "}
          <Link
            to={`/app/materiais/${e.material_id}`}
            className="font-semibold text-verde-700 tabular-nums"
          >
            {e.code} · {e.location}
          </Link>
        </span>
      ))}
      {p.posicoes > p.exemplos.length && ` e mais ${inteiro(p.posicoes - p.exemplos.length)}`}
    </p>
  );
}

function Cartao({ p }: { p: PendenciaSaude }) {
  const t = CAUSAS[p.causa];
  const informativa = p.tipo === "informativa";
  const id = `pendencia-${p.causa}`;
  return (
    <article
      aria-labelledby={id}
      className={cn(
        "flex flex-col gap-3 rounded-xl border bg-branco px-6 py-5",
        informativa ? "border-dashed border-borda" : "border-borda",
      )}
    >
      <header className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 id={id} className="text-base leading-6 font-bold text-tinta-900">
          {t.titulo}
        </h3>
        <span
          className={cn(
            "rounded-pill px-2.5 py-0.5 text-xs leading-[18px] font-semibold tabular-nums",
            informativa
              ? "bg-creme-100 text-tinta-600"
              : "bg-status-alerta-bg text-status-alerta-texto",
          )}
        >
          {p.posicoes === 1 ? "1 posição" : `${inteiro(p.posicoes)} posições`}
        </span>
        {informativa && <span className="text-corpo-s text-tinta-600">Não é erro</span>}
      </header>
      {p.travam_abc !== null && p.travam_abc > 0 && (
        <p className="text-corpo-s font-semibold text-status-alerta-texto">
          <span aria-hidden="true">▲ </span>
          {textoTravamAbc(p.travam_abc)}
        </p>
      )}
      <dl className="m-0 grid gap-3 md:grid-cols-2">
        <div>
          <dt className="text-rotulo uppercase text-tinta-500">Fica sem cálculo</dt>
          <dd className="m-0 mt-1 text-corpo-m text-tinta-900">{t.trava}</dd>
        </div>
        <div>
          <dt className="text-rotulo uppercase text-tinta-500">Como resolver</dt>
          <dd className="m-0 mt-1 text-corpo-m text-tinta-900">{t.resolver}</dd>
        </div>
      </dl>
      <Exemplos p={p} />
      {p.planilha && (
        <div>
          <BotaoBaixarExcel
            baixar={() => baixarPlanilhaDeCorrecao(p.causa)}
            texto="Baixar planilha para corrigir"
            tamanho="default"
            permissao="importar"
          />
        </div>
      )}
      {p.causa === "nivel_servico_zero" && (
        <Link to="/app/nivel-servico" className="text-sm font-semibold text-verde-700">
          Abrir Nível de serviço →
        </Link>
      )}
    </article>
  );
}

function Conteudo({ dados }: { dados: SaudeDados }) {
  const lista = emOrdem(dados.pendencias);
  const principal = lista.find((p) => p.tipo === "corrigir") ?? null;
  const cabecalho = (
    <CabecalhoPagina
      rotulo={ROTULO}
      titulo={TITULO}
      contexto={
        dados.posicoes > 0
          ? `${inteiro(dados.posicoes)} posições (material + local) · leitura de ${dataDoInstante(dados.calculado_em)}`
          : undefined
      }
      acoes={
        <Link
          to="/app/importar"
          className={variantesBotao({ variant: "secundario", size: "grande" })}
        >
          <Upload aria-hidden="true" />
          Importar dados
        </Link>
      }
    />
  );

  if (dados.posicoes === 0) {
    return (
      <>
        {cabecalho}
        <EstadoVazio
          icone={Database}
          titulo="Nenhum dado importado ainda"
          texto="Importe os Dados Mestres e os Movimentos. Depois, esta tela mostra o que falta em cada posição para o cálculo sair completo."
        />
      </>
    );
  }

  return (
    <>
      {cabecalho}
      <FaixaConclusao frase={<Frase dados={dados} principal={principal} />} />
      <section aria-labelledby="t-pendencias" className="flex flex-col gap-3">
        <div>
          <h2 id="t-pendencias" className="text-rotulo uppercase text-tinta-600">
            Pendências por causa
          </h2>
          <p className="mt-1 text-corpo-s text-tinta-600">
            Uma posição pode aparecer em mais de uma causa. Baixe a planilha, preencha o que está em
            amarelo e importe em Dados Mestres: o cálculo é refeito sozinho.
          </p>
        </div>
        {lista.length === 0 ? (
          <EstadoVazio
            icone={CheckCircle2}
            titulo="Tudo certo com os dados"
            texto="Todas as posições têm o que o cálculo precisa."
          />
        ) : (
          lista.map((p) => <Cartao key={p.causa} p={p} />)
        )}
      </section>
    </>
  );
}

function Carregando() {
  return (
    <div role="status" aria-label="Carregando a Saúde dos dados" className="flex flex-col gap-5">
      <CabecalhoPagina
        rotulo={ROTULO}
        titulo={TITULO}
        contexto={<Esqueleto className="h-5 w-96" />}
      />
      <Esqueleto className="h-[100px] w-full rounded-xl" />
      {[0, 1, 2].map((i) => (
        <Esqueleto key={i} className="h-40 w-full rounded-xl" />
      ))}
    </div>
  );
}

function Calculando({ aviso }: { aviso: VisaoGeralCalculando }) {
  return (
    <>
      <CabecalhoPagina rotulo={ROTULO} titulo={TITULO} />
      <p
        role="status"
        className="rounded-xl border border-borda bg-branco px-6 py-5 text-corpo-m text-tinta-900"
      >
        {aviso.etapa === "falhou"
          ? aviso.message
          : `Conferindo os dados importados. ${aviso.message}`}
      </p>
      <div aria-hidden="true" className="flex flex-col gap-3">
        {[0, 1, 2].map((i) => (
          <Esqueleto key={i} className="h-40 w-full rounded-xl" />
        ))}
      </div>
    </>
  );
}

export default function TelaSaudeDados() {
  const consulta = useSaudeDados();
  if (consulta.isPending) return <Carregando />;
  if (consulta.isError) {
    return (
      <>
        <CabecalhoPagina rotulo={ROTULO} titulo={TITULO} />
        <ErroDaTela
          titulo="Não foi possível carregar a Saúde dos dados."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      </>
    );
  }
  if (calculando<SaudeDados>(consulta.data)) return <Calculando aviso={consulta.data} />;
  return <Conteudo dados={consulta.data} />;
}
