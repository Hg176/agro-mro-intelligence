/** Cobrança: quem está com fatura vencida e o que vence nos próximos dias. Só leitura. */
import type { CobrancaPainel } from "@/api/admin";
import { useCobrancaPainel } from "@/api/hooks/admin";
import { Destaque, FaixaConclusao } from "@/componentes/FaixaConclusao";
import { data, inteiro, moeda } from "@/lib/formato";
import { Cabecalho, Cartao, Consultada, LinkCliente, Linhas, Nada } from "@/telas/painel/comum";

function Frase({ c }: { c: CobrancaPainel }) {
  const n = c.vencidas.length;
  const ativas = (
    <>
      {inteiro(c.assinaturas_ativas)}{" "}
      {c.assinaturas_ativas === 1 ? "assinatura ativa" : "assinaturas ativas"}
    </>
  );
  if (n === 0) return <>Nenhuma fatura vencida. {ativas}.</>;
  return (
    <>
      <Destaque>
        {inteiro(n)} {n === 1 ? "fatura vencida" : "faturas vencidas"}
      </Destaque>
      , no total de <Destaque>{moeda(c.total_vencido)}</Destaque>. {ativas}.
    </>
  );
}

function Linha({
  l,
  detalhe,
}: {
  l: Pick<CobrancaPainel["vencidas"][number], "conta_id" | "nome" | "email" | "valor">;
  detalhe: string;
}) {
  return (
    <li className="flex items-start justify-between gap-4 py-3.5">
      <span className="min-w-0">
        <LinkCliente id={l.conta_id} nome={l.nome} />
        <span className="block text-corpo-s break-all text-tinta-600">{l.email}</span>
        <span className="mt-1 block text-corpo-m text-tinta-900">{detalhe}</span>
      </span>
      <b className="shrink-0 text-corpo-m font-semibold tabular-nums">{moeda(l.valor)}</b>
    </li>
  );
}

const vence = (dias: string) =>
  dias === "hoje" ? "hoje" : dias === "1 dia" ? "amanhã" : `daqui a ${dias}`;

export function TelaCobranca() {
  return (
    <>
      <Cabecalho titulo="Cobrança" contexto="As faturas que o Asaas informou ao sistema." />
      <Consultada consulta={useCobrancaPainel()} oQue="a cobrança">
        {(c) => (
          <>
            {(!c.ligada || c.de_teste) && (
              <p className="m-0 rounded-lg bg-status-alerta-bg px-4 py-3 text-corpo-m text-status-alerta-texto">
                {c.ligada
                  ? "A cobrança está no ambiente de testes do Asaas: estes valores não são dinheiro de verdade."
                  : "A cobrança está desligada neste servidor."}
              </p>
            )}
            <FaixaConclusao frase={<Frase c={c} />} />
            <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-2">
              <Cartao titulo="Faturas vencidas" apoio="A mais antiga primeiro.">
                {c.vencidas.length === 0 ? (
                  <Nada>Nenhuma fatura vencida.</Nada>
                ) : (
                  <Linhas rotulo="Faturas vencidas">
                    {c.vencidas.map((l) => (
                      <Linha
                        key={l.fatura_id}
                        l={l}
                        detalhe={`Venceu em ${data(l.em)}, há ${l.dias}`}
                      />
                    ))}
                  </Linhas>
                )}
              </Cartao>
              <Cartao
                titulo="Perto de vencer"
                apoio={`Nos próximos ${inteiro(c.janela_dias)} dias.`}
              >
                {c.perto_de_vencer.length === 0 ? (
                  <Nada>Nada vence nos próximos {inteiro(c.janela_dias)} dias.</Nada>
                ) : (
                  <Linhas rotulo="Perto de vencer">
                    {c.perto_de_vencer.map((l) => (
                      <Linha
                        key={`${l.tipo}-${l.conta_id}`}
                        l={l}
                        detalhe={
                          l.tipo === "renovacao"
                            ? `Próxima fatura em ${data(l.em)}, ${vence(l.dias)}`
                            : `Cancelou: o acesso pago acaba em ${data(l.em)}, ${vence(l.dias)}`
                        }
                      />
                    ))}
                  </Linhas>
                )}
              </Cartao>
            </div>
          </>
        )}
      </Consultada>
    </>
  );
}
