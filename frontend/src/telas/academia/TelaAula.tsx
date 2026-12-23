/**
 * Uma aula da Academia: player, resumo, "Marcar como concluída" e a próxima aula.
 * O endereço do player vem assinado do backend e vale pouco tempo: é pedido ao abrir a página e
 * não é guardado nem renovado em segundo plano (renovar recarregaria o vídeo no meio da aula).
 * A CSP do Nginx só deixa abrir o player do Bunny Stream (infra/nginx/snippets/agro-seguranca.conf).
 */
import { ArrowLeft, Clock, Lock } from "lucide-react";
import { useParams, Link } from "react-router";

import { ApiErro } from "@/api/cliente";
import { useAcademia, useMarcarAula, useVideoAula } from "@/api/hooks";
import type { Academia, AulaAcademia } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { EstadoVazio } from "@/componentes/EstadoVazio";
import { dataDoInstante } from "@/lib/formato";
import { duracao, linkAula, ROTULO, SeloAula, todasAsAulas } from "@/telas/academia/comum";
import { NaoEncontrada } from "@/telas/provisorias";

const MARCAR_INCERTO =
  "Não foi possível confirmar a mudança. Atualize a página e confira antes de tentar de novo.";

function Player({ aula }: { aula: AulaAcademia }) {
  const video = useVideoAula(aula.slug);
  if (video.isPending) {
    return (
      <div role="status" aria-label="Carregando o vídeo">
        <Esqueleto className="aspect-video w-full rounded-xl" />
      </div>
    );
  }
  if (video.isError) {
    return (
      <ErroDaTela
        titulo="Não foi possível abrir o vídeo."
        erro={video.error}
        aoTentarDeNovo={() => void video.refetch()}
      />
    );
  }
  return (
    <iframe
      src={video.data.url}
      title={`Vídeo da aula ${aula.titulo}`}
      allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
      allowFullScreen
      referrerPolicy="strict-origin-when-cross-origin"
      className="block aspect-video w-full rounded-xl border-0 bg-verde-950"
    />
  );
}

function Conclusao({ aula, proxima }: { aula: AulaAcademia; proxima: AulaAcademia | undefined }) {
  const marcar = useMarcarAula(aula.slug);
  const feita = aula.concluida_em !== null;
  const erro = marcar.error;
  return (
    <section
      aria-label="Progresso da aula"
      className="flex flex-col gap-3 rounded-xl border border-borda bg-branco p-esp-24"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <p role="status" className="m-0 min-w-0 flex-[1_1_240px] text-corpo-m text-tinta-600">
          {feita
            ? `Você concluiu esta aula em ${dataDoInstante(aula.concluida_em)}.`
            : "Terminou de assistir? Marque para acompanhar seu progresso."}
        </p>
        <Botao
          type="button"
          variant={feita ? "secundario" : "default"}
          disabled={marcar.isPending}
          aria-busy={marcar.isPending || undefined}
          onClick={() => marcar.mutate(!feita)}
        >
          {feita ? "Desmarcar" : "Marcar como concluída"}
        </Botao>
        {feita && proxima && (
          <Botao asChild>
            <Link to={linkAula(proxima.slug)}>Próxima aula: {proxima.titulo}</Link>
          </Botao>
        )}
      </div>
      {erro && (
        <p role="alert" className="m-0 text-corpo-s text-status-ruptura-texto">
          {erro instanceof ApiErro && erro.status >= 400 && erro.status < 500
            ? erro.mensagem
            : MARCAR_INCERTO}
        </p>
      )}
    </section>
  );
}

function Conteudo({ dados, aula }: { dados: Academia; aula: AulaAcademia }) {
  // A próxima é a seguinte na lista que já dá para assistir, não a primeira pendente.
  const proxima = todasAsAulas(dados).find(
    (a) => a.numero > aula.numero && a.situacao === "disponivel",
  );
  return (
    <>
      <CabecalhoPagina
        rotulo={`${ROTULO} · Aula ${aula.numero}`}
        titulo={aula.titulo}
        contexto={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
            {aula.resumo}
            {aula.duracao_s !== null && <span>{duracao(aula.duracao_s)}</span>}
            <SeloAula aula={aula} />
          </span>
        }
      />
      {aula.situacao === "disponivel" ? (
        <>
          <Player key={aula.slug} aula={aula} />
          <Conclusao key={`c-${aula.slug}`} aula={aula} proxima={proxima} />
        </>
      ) : aula.situacao === "bloqueada" ? (
        <EstadoVazio
          icone={Lock}
          titulo="Esta aula faz parte do plano Intelligence"
          texto="Com o plano ativo, todas as aulas da Academia ficam abertas."
          acao={
            <Botao asChild variant="cta">
              <Link to="/app/plano">Ver o plano</Link>
            </Botao>
          }
        />
      ) : (
        <EstadoVazio
          icone={Clock}
          titulo="Esta aula ainda não foi publicada"
          texto="O vídeo está em produção e vai abrir nesta página."
        />
      )}
    </>
  );
}

export default function TelaAula() {
  const { slug } = useParams();
  const consulta = useAcademia();
  const aula = consulta.data && todasAsAulas(consulta.data).find((a) => a.slug === slug);
  if (consulta.data && !aula) return <NaoEncontrada dentroDoApp />;
  return (
    <>
      <Link
        to="/app/academia"
        className="inline-flex min-h-11 items-center gap-2 self-start font-semibold text-verde-700"
      >
        <ArrowLeft aria-hidden="true" className="size-4" />
        Todas as aulas
      </Link>
      {consulta.data && aula ? (
        <Conteudo dados={consulta.data} aula={aula} />
      ) : consulta.isError ? (
        <ErroDaTela
          titulo="Não foi possível carregar a aula."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      ) : (
        <div role="status" aria-label="Carregando a aula" className="flex flex-col gap-4">
          <Esqueleto className="h-11 w-80 max-w-full" />
          <Esqueleto className="aspect-video w-full rounded-xl" />
        </div>
      )}
    </>
  );
}
