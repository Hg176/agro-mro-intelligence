/** Um chamado: a conversa, a resposta e, ao lado, quem é o cliente. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { responderChamado, resolverPelaEquipe, type ChamadoDaEquipe } from "@/api/admin";
import { chaves } from "@/api/chaves";
import { useChamadoDaEquipe } from "@/api/hooks/admin";
import { Botao } from "@/componentes/Botao";
import { dataComHora } from "@/lib/formato";
import { cn } from "@/lib/utils";
import {
  AvisoExclusao,
  Cabecalho,
  Cartao,
  CLASSE_LINK,
  Consultada,
  DadosDaConta,
  idValido,
  LinkCliente,
} from "@/telas/painel/comum";
import { NaoEncontrada } from "@/telas/provisorias";
import { AreaTexto, erroDeEnvio, SeloChamado } from "@/telas/suporte/comum";

const ENVIO_INCERTO =
  "Não foi possível confirmar o envio. Confira se a resposta apareceu na conversa antes de enviar de novo.";

export function Voltar({ para, children }: { para: string; children: string }) {
  return (
    <Link
      to={para}
      className="inline-flex min-h-11 items-center gap-2 self-start text-sm font-semibold text-verde-700 hover:underline"
    >
      <ArrowLeft aria-hidden="true" className="size-4" />
      {children}
    </Link>
  );
}

function Mensagens({ c }: { c: ChamadoDaEquipe }) {
  return (
    <ol aria-label="Conversa" className="m-0 flex list-none flex-col gap-3 p-0">
      {c.mensagens.map((m) => {
        const daEquipe = m.autor === "equipe";
        return (
          <li
            key={m.id}
            className={cn(
              "max-w-[min(100%,640px)] rounded-xl px-5 py-4",
              daEquipe ? "self-end bg-verde-100" : "self-start border border-borda bg-branco",
            )}
          >
            <p className="m-0 text-xs leading-4 text-tinta-600">
              <b className="font-semibold text-tinta-900">
                {daEquipe ? "Equipe Agro MRO" : c.pessoa}
              </b>
              {" · "}
              {dataComHora(m.criada_em)}
            </p>
            <p className="mt-1.5 mb-0 text-corpo-m [overflow-wrap:anywhere] whitespace-pre-wrap text-tinta-900">
              {m.texto}
            </p>
          </li>
        );
      })}
    </ol>
  );
}

function Responder({ c }: { c: ChamadoDaEquipe }) {
  const cliente = useQueryClient();
  const [texto, setTexto] = useState("");
  const [vazio, setVazio] = useState(false);
  // Fila, contadores do menu e ficha do cliente mudam junto. Num erro sem resposta do servidor, a
  // conversa também é lida de novo: dá para ver se a resposta entrou.
  const reler = () => void cliente.invalidateQueries({ queryKey: chaves.painel });
  const aplicar = (novo: ChamadoDaEquipe) => {
    cliente.setQueryData(chaves.chamadoDaEquipe(String(novo.id)), novo);
    reler();
  };
  const enviar = useMutation({
    mutationFn: () => responderChamado(c.id, texto.trim()),
    onSuccess: (novo) => {
      aplicar(novo);
      setTexto("");
    },
    onError: reler,
  });
  const resolver = useMutation({
    mutationFn: () => resolverPelaEquipe(c.id),
    onSuccess: aplicar,
    onError: reler,
  });
  const ocupado = enviar.isPending || resolver.isPending;
  const erro =
    erroDeEnvio(enviar.error, ENVIO_INCERTO) ??
    erroDeEnvio(resolver.error, "Não foi possível confirmar. Confira a situação do chamado acima.");
  const feito =
    c.estado === "respondido" && enviar.isSuccess
      ? "Resposta enviada."
      : c.estado === "resolvido" && resolver.isSuccess
        ? "Chamado resolvido."
        : null;

  return (
    <form
      noValidate
      aria-label="Responder"
      className="flex flex-col gap-4 rounded-xl border border-borda bg-branco p-5 sm:p-esp-24"
      onSubmit={(e) => {
        e.preventDefault();
        if (ocupado) return;
        setVazio(!texto.trim());
        if (!texto.trim()) return;
        resolver.reset();
        enviar.mutate();
      }}
    >
      <AreaTexto
        rotulo="Sua resposta"
        rows={5}
        value={texto}
        erro={vazio ? "Escreva a resposta antes de enviar." : null}
        onChange={(e) => {
          setTexto(e.target.value);
          setVazio(false);
        }}
      />
      <p className="m-0 text-corpo-s text-tinta-600">
        {c.pessoa_ativa
          ? "A pessoa recebe pela tela de Suporte, pelo sino e por e-mail."
          : "Esta conta está saindo: a pessoa não consegue entrar, a resposta chega só por e-mail."}
      </p>
      {erro && (
        <p role="alert" className="m-0 text-corpo-s text-status-ruptura-texto">
          {erro}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Botao type="submit" disabled={ocupado} aria-busy={enviar.isPending || undefined}>
          {enviar.isPending ? "Enviando…" : "Enviar resposta"}
        </Botao>
        {c.estado !== "resolvido" && (
          <Botao
            type="button"
            variant="secundario"
            disabled={ocupado}
            aria-busy={resolver.isPending || undefined}
            onClick={() => {
              enviar.reset();
              resolver.mutate();
            }}
          >
            Marcar como resolvido
          </Botao>
        )}
        <span role="status" className="text-corpo-m text-tinta-600">
          {feito && (
            <>
              {feito}{" "}
              <Link to="/admin/chamados" className={CLASSE_LINK}>
                Voltar à fila
              </Link>
            </>
          )}
        </span>
      </div>
    </form>
  );
}

function Chamado({ id }: { id: string }) {
  const consulta = useChamadoDaEquipe(id);
  return (
    <>
      <Voltar para="/admin/chamados">Voltar à fila</Voltar>
      <Consultada consulta={consulta} oQue="este chamado">
        {(c) => (
          <>
            <Cabecalho
              titulo={c.titulo}
              contexto={`Chamado ${c.id} · ${c.assunto} · aberto em ${dataComHora(c.criado_em)}`}
              acoes={<SeloChamado estado={c.estado} />}
            />
            {/* No celular o cliente vem antes da conversa; no computador, ao lado. */}
            <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
              <Cartao
                titulo={c.pessoa}
                className="lg:sticky lg:top-8 lg:col-start-2 lg:row-start-1"
              >
                <div className="flex flex-col gap-4">
                  <a href={`mailto:${c.email_da_pessoa}`} className={cn(CLASSE_LINK, "break-all")}>
                    {c.email_da_pessoa}
                  </a>
                  {c.conta.exclusao_em && <AvisoExclusao em={c.conta.exclusao_em} />}
                  <DadosDaConta conta={c.conta} />
                  <LinkCliente id={c.conta_id} nome="Ver ficha do cliente" />
                </div>
              </Cartao>
              <div className="flex min-w-0 flex-col gap-5 lg:col-start-1 lg:row-start-1">
                <Mensagens c={c} />
                <Responder c={c} />
              </div>
            </div>
          </>
        )}
      </Consultada>
    </>
  );
}

export function TelaChamado() {
  const id = idValido(useParams().id);
  // key: o rascunho de um chamado não vai para outro.
  return id === null ? <NaoEncontrada dentroDoApp /> : <Chamado key={id} id={id} />;
}
