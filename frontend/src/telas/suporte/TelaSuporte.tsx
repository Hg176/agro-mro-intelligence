/**
 * Suporte (protótipo do Sander, tela "Fale com a equipe"): formulário, os chamados da pessoa e as
 * respostas rápidas. ?chamado=N abre a conversa (é o link do sino e do e-mail).
 * Leis: Jakob (o formulário de chamado que todo mundo conhece), Hick (três campos), Pareto
 * (respostas rápidas), Zeigarnik (situação de cada chamado), Pico-fim (confirmação depois do envio).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, MessagesSquare } from "lucide-react";
import { useId, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { chaves } from "@/api/chaves";
import { useSuporte } from "@/api/hooks";
import { abrirChamado } from "@/api/suporte";
import type { AssuntoChamado, ResumoChamado, Suporte } from "@/api/tipos";
import { Botao, variantesBotao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { Campo } from "@/componentes/Campo";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { Destaque, FaixaConclusao } from "@/componentes/FaixaConclusao";
import { Label } from "@/components/ui/label";
import { dataComHora, inteiro } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { useSessao } from "@/sessao/contexto";
import {
  AreaTexto,
  CLASSE_CAMPO,
  erroDeEnvio,
  lerChamado,
  linkChamado,
  SeloChamado,
  TAMANHO_TITULO,
} from "@/telas/suporte/comum";
import { Conversa } from "@/telas/suporte/Conversa";
import { RespostasRapidas } from "@/telas/suporte/RespostasRapidas";

const ENVIO_INCERTO =
  "Não foi possível confirmar o envio. Veja em Seus chamados se ele entrou antes de enviar de novo.";

function Cabecalho() {
  const { plano } = useSessao();
  return (
    <CabecalhoPagina
      rotulo="Central de ajuda"
      titulo="Fale com a equipe"
      contexto={
        plano.estado === "ativo"
          ? "Conte o que aconteceu. Respondemos em até 1 dia útil, aqui e por e-mail."
          : "Conte o que aconteceu. A resposta chega aqui e por e-mail."
      }
    />
  );
}

function Frase({ dados }: { dados: Suporte }) {
  const { abertos, respondidos } = dados;
  if (respondidos > 0) {
    return (
      <>
        A equipe respondeu{" "}
        <Destaque>
          {inteiro(respondidos)} {respondidos === 1 ? "chamado seu" : "chamados seus"}
        </Destaque>
        . Abra para ler e marque como resolvido se deu certo.
      </>
    );
  }
  if (abertos > 0) {
    return (
      <>
        <Destaque>
          {inteiro(abertos)} {abertos === 1 ? "chamado está" : "chamados estão"} com a equipe
        </Destaque>
        . O sino avisa quando a resposta chegar.
      </>
    );
  }
  return <>Você não tem chamado em aberto. Escreva abaixo ou veja as respostas rápidas.</>;
}

/** Atalho para a resposta mais recente: no celular a lista fica depois do formulário. */
function AbrirResposta({ dados }: { dados: Suporte }) {
  const respondido = dados.chamados.find((c) => c.estado === "respondido");
  if (!respondido) return null;
  return (
    <Link
      to={linkChamado(respondido.id)}
      className={cn(variantesBotao({ variant: "secundario" }), "no-underline")}
    >
      {dados.respondidos === 1 ? "Abrir a resposta" : "Abrir a mais recente"}
    </Link>
  );
}

function Formulario({ assuntos }: { assuntos: Suporte["assuntos"] }) {
  const cliente = useQueryClient();
  const navegar = useNavigate();
  const id = useId();
  const [assunto, setAssunto] = useState<AssuntoChamado | "">("");
  const [titulo, setTitulo] = useState("");
  const [mensagem, setMensagem] = useState("");
  const [tentou, setTentou] = useState(false);
  const enviar = useMutation({
    mutationFn: (codigo: AssuntoChamado) =>
      abrirChamado({ assunto: codigo, titulo: titulo.trim(), mensagem: mensagem.trim() }),
    onSuccess: (c) => {
      cliente.setQueryData(chaves.chamado(String(c.id)), c);
      void cliente.invalidateQueries({ queryKey: chaves.suporte, exact: true });
      void navegar(linkChamado(c.id));
    },
    onError: () => void cliente.invalidateQueries({ queryKey: chaves.suporte, exact: true }),
  });
  const faltaAssunto = tentou && !assunto;
  const erro = erroDeEnvio(enviar.error, ENVIO_INCERTO);

  return (
    <form
      noValidate
      aria-label="Abrir chamado"
      className="flex flex-col gap-5 rounded-xl border border-borda bg-branco p-5 sm:p-esp-24"
      onSubmit={(e) => {
        e.preventDefault();
        setTentou(true);
        if (enviar.isPending || !assunto || !titulo.trim() || !mensagem.trim()) return;
        enviar.mutate(assunto);
      }}
    >
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`${id}-a`}>Assunto</Label>
        <select
          id={`${id}-a`}
          value={assunto}
          onChange={(e) => setAssunto(e.target.value as AssuntoChamado | "")}
          aria-invalid={faltaAssunto || undefined}
          aria-describedby={faltaAssunto ? `${id}-a-erro` : undefined}
          className={cn(CLASSE_CAMPO, "h-11 cursor-pointer")}
        >
          <option value="">Escolha o assunto</option>
          {assuntos.map((a) => (
            <option key={a.codigo} value={a.codigo}>
              {a.rotulo}
            </option>
          ))}
        </select>
        {faltaAssunto && (
          <p id={`${id}-a-erro`} className="text-corpo-s font-medium text-status-ruptura-texto">
            Escolha o assunto.
          </p>
        )}
      </div>
      <Campo
        rotulo="Título"
        placeholder="Em que podemos ajudar?"
        value={titulo}
        maxLength={TAMANHO_TITULO}
        onChange={(e) => setTitulo(e.target.value)}
        erro={tentou && !titulo.trim() ? "Escreva um título curto." : null}
      />
      <AreaTexto
        rotulo="Mensagem"
        rows={7}
        placeholder="Descreva o que aconteceu e o que você esperava. Se for sobre um item, diga o código e o local."
        value={mensagem}
        onChange={(e) => setMensagem(e.target.value)}
        erro={tentou && !mensagem.trim() ? "Conte o que aconteceu." : null}
      />
      <p className="m-0 text-corpo-s text-tinta-500">Não envie senha nem dados de cartão.</p>
      {erro && (
        <p role="alert" className="m-0 text-corpo-s text-status-ruptura-texto">
          {erro}
        </p>
      )}
      <Botao
        type="submit"
        disabled={enviar.isPending}
        aria-busy={enviar.isPending || undefined}
        className="self-start"
      >
        {enviar.isPending ? "Enviando…" : "Enviar chamado"}
      </Botao>
    </form>
  );
}

function ItemChamado({ c }: { c: ResumoChamado }) {
  return (
    <li className="border-t border-borda first:border-t-0">
      <Link
        to={linkChamado(c.id)}
        className="flex items-center gap-3 px-5 py-4 no-underline hover:bg-verde-50 sm:px-esp-24"
      >
        <span className="min-w-0 flex-1">
          <span className="block text-corpo-m font-semibold [overflow-wrap:anywhere] text-tinta-900">
            {c.titulo}
          </span>
          <span className="mt-1 mb-2 block text-corpo-s text-tinta-500">
            {c.assunto_rotulo} · {dataComHora(c.atualizado_em)}
          </span>
          <SeloChamado estado={c.estado} />
        </span>
        <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-tinta-500" />
      </Link>
    </li>
  );
}

function SeusChamados({ chamados }: { chamados: ResumoChamado[] }) {
  return (
    <section
      aria-labelledby="t-chamados"
      className="overflow-hidden rounded-xl border border-borda bg-branco"
    >
      <h2
        id="t-chamados"
        className="m-0 px-5 pt-5 pb-3 font-display text-titulo-secao text-tinta-900 sm:px-esp-24"
      >
        Seus chamados
      </h2>
      {chamados.length === 0 ? (
        <div className="flex items-start gap-3 px-5 pb-6 sm:px-esp-24">
          <MessagesSquare aria-hidden="true" className="size-5 shrink-0 text-tinta-500" />
          <p className="m-0 text-corpo-m text-tinta-600">
            Nenhum chamado ainda. O que você enviar aparece aqui, com a resposta da equipe.
          </p>
        </div>
      ) : (
        <ul aria-labelledby="t-chamados" className="m-0 list-none p-0">
          {chamados.map((c) => (
            <ItemChamado key={c.id} c={c} />
          ))}
        </ul>
      )}
    </section>
  );
}

function Inicio() {
  const consulta = useSuporte();
  return (
    <>
      <Cabecalho />
      {consulta.isPending ? (
        <div role="status" aria-label="Carregando o suporte" className="flex flex-col gap-5">
          <Esqueleto className="h-[76px] w-full rounded-xl" />
          <Esqueleto className="h-[420px] w-full rounded-xl" />
        </div>
      ) : consulta.data ? (
        <>
          <FaixaConclusao
            frase={<Frase dados={consulta.data} />}
            acao={<AbrirResposta dados={consulta.data} />}
          />
          <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
            <Formulario assuntos={consulta.data.assuntos} />
            <SeusChamados chamados={consulta.data.chamados} />
          </div>
        </>
      ) : (
        <ErroDaTela
          titulo="Não foi possível carregar o suporte."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      )}
      <RespostasRapidas />
    </>
  );
}

export default function TelaSuporte() {
  const [busca] = useSearchParams();
  const id = lerChamado(busca.get("chamado"));
  // key: trocar de chamado (pelo sino) não leva o rascunho de uma conversa para a outra.
  return id === null ? <Inicio /> : <Conversa key={id} id={id} />;
}
