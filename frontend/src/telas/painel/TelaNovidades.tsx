/** Novidades: publica no sino de TODOS os clientes (por isso pergunta antes) e tira do ar. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { publicarNovidade, removerNovidade, type NovidadePublicada } from "@/api/admin";
import { chaves } from "@/api/chaves";
import { useNovidadesPublicadas } from "@/api/hooks/admin";
import { Botao } from "@/componentes/Botao";
import { Campo } from "@/componentes/Campo";
import { Confirmacao } from "@/componentes/Confirmacao";
import { dataComHora } from "@/lib/formato";
import { Cabecalho, Cartao, Consultada, Linhas, Nada } from "@/telas/painel/comum";
import { AreaTexto, erroDeEnvio } from "@/telas/suporte/comum";

const TITULO_MAX = 120;
const TEXTO_MAX = 1000;

function Erro({ children }: { children: string | null }) {
  return children ? (
    <p role="alert" className="m-0 text-corpo-s text-status-ruptura-texto">
      {children}
    </p>
  ) : null;
}

function Publicar() {
  const cliente = useQueryClient();
  const [titulo, setTitulo] = useState("");
  const [texto, setTexto] = useState("");
  const [link, setLink] = useState("");
  const [tentou, setTentou] = useState(false);
  const [perguntando, setPerguntando] = useState(false);
  const reler = () => void cliente.invalidateQueries({ queryKey: chaves.novidadesDoPainel });
  const publicar = useMutation({
    mutationFn: () =>
      publicarNovidade({
        titulo: titulo.trim(),
        texto: texto.trim(),
        link: link.trim() || null,
      }),
    onSuccess: () => {
      setTitulo("");
      setTexto("");
      setLink("");
      setTentou(false);
      reler();
    },
    onError: reler,
  });

  return (
    <Cartao titulo="Publicar" apoio="Aparece no sino de todos os clientes por 180 dias.">
      <form
        noValidate
        aria-label="Publicar novidade"
        className="flex flex-col gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          setTentou(true);
          if (publicar.isPending || !titulo.trim() || !texto.trim()) return;
          setPerguntando(true);
        }}
      >
        <Campo
          rotulo="Título"
          value={titulo}
          maxLength={TITULO_MAX}
          onChange={(e) => setTitulo(e.target.value)}
          erro={tentou && !titulo.trim() ? "Escreva o título." : null}
        />
        <AreaTexto
          rotulo="Texto"
          rows={4}
          value={texto}
          maxLength={TEXTO_MAX}
          onChange={(e) => setTexto(e.target.value)}
          erro={tentou && !texto.trim() ? "Escreva o texto." : null}
        />
        <Campo
          rotulo="Link (opcional)"
          placeholder="/app/suporte"
          value={link}
          onChange={(e) => setLink(e.target.value)}
          ajuda="Uma tela do sistema, como /app/suporte, ou um endereço https://."
        />
        <Erro>
          {erroDeEnvio(
            publicar.error,
            "Não foi possível confirmar. Veja na lista se ela foi publicada antes de tentar de novo.",
          )}
        </Erro>
        <div className="flex flex-wrap items-center gap-3">
          <Botao type="submit" disabled={publicar.isPending}>
            {publicar.isPending ? "Publicando…" : "Publicar novidade"}
          </Botao>
          <span role="status" className="text-corpo-m text-tinta-600">
            {publicar.isSuccess && !titulo && !texto && "Publicada no sino."}
          </span>
        </div>
      </form>
      <Confirmacao
        aberta={perguntando}
        aoMudar={setPerguntando}
        titulo="Publicar para todos os clientes?"
        descricao={`“${titulo.trim()}” aparece agora no sino de todo mundo. Não dá para corrigir depois, só tirar e publicar de novo.`}
        textoConfirmar="Publicar para todos"
        aoConfirmar={() => {
          setPerguntando(false);
          publicar.mutate();
        }}
      />
    </Cartao>
  );
}

function Publicadas({ itens }: { itens: NovidadePublicada[] }) {
  const cliente = useQueryClient();
  const [aTirar, setATirar] = useState<NovidadePublicada | null>(null);
  const tirar = useMutation({
    mutationFn: (id: number) => removerNovidade(id),
    onSettled: () => void cliente.invalidateQueries({ queryKey: chaves.novidadesDoPainel }),
  });
  return (
    <Cartao titulo="Publicadas">
      <Erro>
        {erroDeEnvio(
          tirar.error,
          "Não foi possível confirmar. Confira se ela ainda está na lista.",
        )}
      </Erro>
      {itens.length === 0 ? (
        <Nada>Nenhuma novidade publicada.</Nada>
      ) : (
        <Linhas rotulo="Novidades publicadas">
          {itens.map((n) => (
            <li key={n.id} className="flex flex-col items-start gap-1 py-4 first:pt-0">
              <b className="text-corpo-m font-semibold text-tinta-900">{n.titulo}</b>
              <span className="text-corpo-m [overflow-wrap:anywhere] whitespace-pre-wrap text-tinta-900">
                {n.texto}
              </span>
              <span className="text-corpo-s break-all text-tinta-600">
                {dataComHora(n.publicada_em)}
                {n.link && ` · ${n.link}`}
              </span>
              <Botao
                variant="secundario"
                className="mt-2"
                disabled={tirar.isPending}
                aria-label={`Tirar do sino: ${n.titulo}`}
                onClick={() => setATirar(n)}
              >
                Tirar do sino
              </Botao>
            </li>
          ))}
        </Linhas>
      )}
      <Confirmacao
        aberta={aTirar !== null}
        aoMudar={(sim) => !sim && setATirar(null)}
        titulo="Tirar esta novidade do sino?"
        descricao={`“${aTirar?.titulo ?? ""}” some do sino de todos os clientes.`}
        textoConfirmar="Tirar do sino"
        variante="perigo"
        aoConfirmar={() => {
          if (aTirar) tirar.mutate(aTirar.id);
          setATirar(null);
        }}
      />
    </Cartao>
  );
}

export function TelaNovidades() {
  return (
    <>
      <Cabecalho titulo="Novidades" contexto="O que os clientes veem no sino." />
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-2">
        <Publicar />
        <Consultada consulta={useNovidadesPublicadas()} oQue="as novidades">
          {({ itens }) => <Publicadas itens={itens} />}
        </Consultada>
      </div>
    </>
  );
}
