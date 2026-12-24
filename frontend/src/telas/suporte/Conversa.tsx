/** A conversa de um chamado (/app/suporte?chamado=N): mensagens em ordem, responder e resolver. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { chaves } from "@/api/chaves";
import { useChamado } from "@/api/hooks";
import { escreverNoChamado, resolverChamado } from "@/api/suporte";
import type { Chamado, MensagemChamado } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { dataComHora } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { AreaTexto, erroDeEnvio, SeloChamado } from "@/telas/suporte/comum";

const ENVIO_INCERTO =
  "Não foi possível confirmar o envio. Confira se a mensagem apareceu na conversa antes de enviar de novo.";

function Voltar() {
  return (
    <Link
      to="/app/suporte"
      className="inline-flex min-h-11 items-center gap-2 self-start text-sm font-semibold text-verde-700 hover:underline"
    >
      <ArrowLeft aria-hidden="true" className="size-4" />
      Todos os chamados
    </Link>
  );
}

function Mensagem({ m }: { m: MensagemChamado }) {
  const daEquipe = m.autor === "equipe";
  return (
    <li
      className={cn(
        "max-w-[min(100%,640px)] rounded-xl px-5 py-4",
        daEquipe ? "self-start border border-borda bg-branco" : "self-end bg-verde-100",
      )}
    >
      <p className="m-0 text-xs leading-4 text-tinta-600">
        <b className="font-semibold text-tinta-900">{daEquipe ? "Equipe Agro MRO" : "Você"}</b>
        {" · "}
        {dataComHora(m.criada_em)}
      </p>
      <p className="mt-1.5 mb-0 text-corpo-m [overflow-wrap:anywhere] whitespace-pre-wrap text-tinta-900">
        {m.texto}
      </p>
    </li>
  );
}

function Responder({ chamado }: { chamado: Chamado }) {
  const cliente = useQueryClient();
  const [texto, setTexto] = useState("");
  const [vazio, setVazio] = useState(false);
  const aplicar = (c: Chamado) => {
    cliente.setQueryData(chaves.chamado(String(c.id)), c);
    void cliente.invalidateQueries({ queryKey: chaves.suporte, exact: true });
  };
  // Sem resposta do servidor, a conversa é lida de novo: a pessoa vê se a mensagem entrou.
  const reler = () => void cliente.invalidateQueries({ queryKey: chaves.suporte });
  const enviar = useMutation({
    mutationFn: () => escreverNoChamado(chamado.id, texto.trim()),
    onSuccess: (c) => {
      aplicar(c);
      setTexto("");
    },
    onError: reler,
  });
  const resolver = useMutation({
    mutationFn: () => resolverChamado(chamado.id),
    onSuccess: aplicar,
    onError: reler,
  });
  const ocupado = enviar.isPending || resolver.isPending;
  const resolvido = chamado.estado === "resolvido";
  const erro =
    erroDeEnvio(enviar.error, ENVIO_INCERTO) ??
    erroDeEnvio(resolver.error, "Não foi possível confirmar. Confira a situação do chamado acima.");

  return (
    <form
      noValidate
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
        rotulo={resolvido ? "Voltou a acontecer? Escreva para reabrir" : "Sua mensagem"}
        rows={4}
        value={texto}
        erro={vazio ? "Escreva a mensagem antes de enviar." : null}
        onChange={(e) => {
          setTexto(e.target.value);
          setVazio(false);
        }}
      />
      {erro && (
        <p role="alert" className="m-0 text-corpo-s text-status-ruptura-texto">
          {erro}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Botao type="submit" disabled={ocupado} aria-busy={enviar.isPending || undefined}>
          {enviar.isPending ? "Enviando…" : "Enviar mensagem"}
        </Botao>
        {!resolvido && (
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
      </div>
    </form>
  );
}

export function Conversa({ id }: { id: string }) {
  const consulta = useChamado(id);
  if (consulta.isPending) {
    return (
      <>
        <Voltar />
        <div role="status" aria-label="Carregando a conversa" className="flex flex-col gap-4">
          <Esqueleto className="h-11 w-96 max-w-full" />
          <Esqueleto className="h-28 w-full max-w-[640px] rounded-xl" />
          <Esqueleto className="h-28 w-full max-w-[640px] self-end rounded-xl" />
        </div>
      </>
    );
  }
  // Uma releitura que falha não apaga a conversa que já está na tela.
  if (!consulta.data) {
    return (
      <>
        <Voltar />
        <CabecalhoPagina rotulo="Suporte" titulo={`Chamado ${id}`} />
        <ErroDaTela
          titulo="Não foi possível abrir este chamado."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      </>
    );
  }
  const chamado = consulta.data;
  return (
    <>
      <Voltar />
      <CabecalhoPagina
        rotulo={`Chamado ${chamado.id} · ${chamado.assunto_rotulo}`}
        titulo={chamado.titulo}
        contexto={`Aberto em ${dataComHora(chamado.criado_em)}`}
        acoes={
          <span role="status">
            <SeloChamado estado={chamado.estado} />
          </span>
        }
      />
      <ol aria-label="Conversa" className="m-0 flex list-none flex-col gap-3 p-0">
        {chamado.mensagens.map((m) => (
          <Mensagem key={m.id} m={m} />
        ))}
      </ol>
      <Responder chamado={chamado} />
    </>
  );
}
