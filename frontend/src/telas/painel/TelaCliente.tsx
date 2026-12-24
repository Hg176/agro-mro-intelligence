/** Ficha do cliente: conta, assinatura, faturas, chamados e as duas ações do dia a dia. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";

import {
  cancelarExclusao,
  desbloquearConta,
  type DetalheCliente,
  type SituacaoFatura,
} from "@/api/admin";
import { chaves } from "@/api/chaves";
import { useCliente } from "@/api/hooks/admin";
import { Botao } from "@/componentes/Botao";
import { Confirmacao } from "@/componentes/Confirmacao";
import { data, dataComHora, dataDoInstante, moeda } from "@/lib/formato";
import {
  AvisoExclusao,
  Cabecalho,
  Cartao,
  CLASSE_LINK,
  Consultada,
  Dado,
  DadosDaConta,
  idValido,
  Linhas,
  Nada,
} from "@/telas/painel/comum";
import { Voltar } from "@/telas/painel/TelaChamado";
import { NaoEncontrada } from "@/telas/provisorias";
import { erroDeEnvio, SeloChamado } from "@/telas/suporte/comum";

const FATURA: Record<SituacaoFatura, string> = {
  pendente: "Em aberto",
  paga: "Paga",
  vencida: "Vencida",
  estornada: "Estornada",
};

const ACOES = {
  desbloquear: {
    botao: "Desbloquear conta",
    titulo: "Desbloquear esta conta?",
    texto:
      "O bloqueio veio de um estorno ou de uma contestação no cartão. O plano volta ao que as faturas dizem: ativo se estiver tudo pago, somente leitura se houver fatura vencida.",
    feito: "Conta desbloqueada.",
    executar: desbloquearConta,
  },
  cancelar_exclusao: {
    botao: "Cancelar a exclusão",
    titulo: "Cancelar a exclusão desta conta?",
    texto: "A pessoa volta a entrar normalmente e nada é apagado. Faça só se ela pediu.",
    feito: "Exclusão cancelada. A pessoa já pode entrar.",
    executar: cancelarExclusao,
  },
} as const;

type NomeDaAcao = keyof typeof ACOES;

function Acoes({ c }: { c: DetalheCliente }) {
  const cliente = useQueryClient();
  const [aberta, setAberta] = useState<NomeDaAcao | null>(null);
  const reler = () => void cliente.invalidateQueries({ queryKey: chaves.painel });
  const fazer = useMutation({
    mutationFn: (nome: NomeDaAcao) => ACOES[nome].executar(c.id),
    onSuccess: (novo) => {
      cliente.setQueryData(chaves.clienteDoPainel(String(c.id)), novo);
      reler();
    },
    onError: reler,
  });
  const possiveis = (Object.keys(ACOES) as NomeDaAcao[]).filter((nome) => c.acoes[nome]);
  const erro = erroDeEnvio(
    fazer.error,
    "Não foi possível confirmar. Confira a situação da conta nesta tela antes de tentar de novo.",
  );
  if (possiveis.length === 0 && !fazer.isSuccess && !erro) return null;
  const pergunta = aberta && ACOES[aberta];

  return (
    <Cartao titulo="O que fazer nesta conta">
      <div className="flex flex-col gap-4">
        {c.exclusao_em && <AvisoExclusao em={c.exclusao_em} />}
        {c.plano === "bloqueado" && (
          <Nada>O acesso está bloqueado por estorno ou contestação no cartão.</Nada>
        )}
        {fazer.isSuccess && (
          <p role="status" className="m-0 text-corpo-m font-semibold text-verde-800">
            {ACOES[fazer.variables].feito}
          </p>
        )}
        {erro && (
          <p role="alert" className="m-0 text-corpo-m text-status-ruptura-texto">
            {erro}
          </p>
        )}
        {possiveis.length > 0 && (
          <div className="flex flex-wrap gap-3">
            {possiveis.map((nome) => (
              <Botao key={nome} disabled={fazer.isPending} onClick={() => setAberta(nome)}>
                {fazer.isPending && fazer.variables === nome ? "Fazendo…" : ACOES[nome].botao}
              </Botao>
            ))}
          </div>
        )}
      </div>
      {pergunta && (
        <Confirmacao
          aberta
          aoMudar={(sim) => !sim && setAberta(null)}
          titulo={pergunta.titulo}
          descricao={pergunta.texto}
          textoConfirmar={pergunta.botao}
          textoCancelar="Voltar"
          aoConfirmar={() => {
            setAberta(null);
            fazer.mutate(aberta);
          }}
        />
      )}
    </Cartao>
  );
}

function Assinatura({ c }: { c: DetalheCliente }) {
  const a = c.assinatura_detalhe;
  return (
    <Cartao titulo="Assinatura e faturas">
      {a ? (
        <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3.5">
          <Dado rotulo="Valor por mês">{moeda(a.valor)}</Dado>
          <Dado rotulo="Assina desde">{a.desde ? data(a.desde) : "Ainda não pagou"}</Dado>
          {a.cancelada_em && <Dado rotulo="Cancelada em">{dataDoInstante(a.cancelada_em)}</Dado>}
          {a.ativa_ate && <Dado rotulo="Ativa até">{data(a.ativa_ate)}</Dado>}
        </dl>
      ) : (
        <Nada>Nunca assinou.</Nada>
      )}
      {c.faturas.length > 0 && (
        <div className="mt-5 border-t border-borda">
          <Linhas rotulo="Faturas">
            {c.faturas.map((f) => (
              <li key={f.id} className="flex flex-wrap justify-between gap-x-4 py-3 text-corpo-m">
                <span>
                  Vence em {data(f.vencimento)}
                  <span className="block text-corpo-s text-tinta-600">
                    {FATURA[f.situacao]}
                    {f.paga_em && ` em ${data(f.paga_em)}`}
                  </span>
                </span>
                <b className="font-semibold tabular-nums">{moeda(f.valor)}</b>
              </li>
            ))}
          </Linhas>
        </div>
      )}
    </Cartao>
  );
}

function Chamados({ c }: { c: DetalheCliente }) {
  return (
    <Cartao titulo="Últimos chamados">
      {c.chamados.length === 0 ? (
        <Nada>Nenhum chamado.</Nada>
      ) : (
        <Linhas rotulo="Últimos chamados">
          {c.chamados.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
              <span className="min-w-0">
                <Link to={`/admin/chamados/${t.id}`} className={CLASSE_LINK}>
                  {t.titulo}
                </Link>
                <span className="block text-corpo-s text-tinta-600">
                  {dataComHora(t.atualizado_em)}
                </span>
              </span>
              <SeloChamado estado={t.estado} />
            </li>
          ))}
        </Linhas>
      )}
    </Cartao>
  );
}

function Cliente({ id }: { id: string }) {
  const consulta = useCliente(id);
  return (
    <>
      <Voltar para="/admin/clientes">Todos os clientes</Voltar>
      <Consultada consulta={consulta} oQue="este cliente">
        {(c) => (
          <>
            <Cabecalho
              titulo={c.nome}
              contexto={
                <>
                  Conta {c.id}
                  {c.email && (
                    <>
                      {" · "}
                      <a href={`mailto:${c.email}`} className={CLASSE_LINK}>
                        {c.email}
                      </a>
                    </>
                  )}
                  {c.da_equipe && " · da equipe"}
                </>
              }
            />
            <Acoes c={c} />
            <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-2">
              <Cartao
                titulo="Conta"
                apoio="Materiais, saldos e preços do cliente não aparecem no painel."
              >
                <DadosDaConta conta={c} />
              </Cartao>
              <Assinatura c={c} />
              <Chamados c={c} />
            </div>
          </>
        )}
      </Consultada>
    </>
  );
}

export function TelaCliente() {
  const id = idValido(useParams().id);
  return id === null ? <NaoEncontrada dentroDoApp /> : <Cliente key={id} id={id} />;
}
