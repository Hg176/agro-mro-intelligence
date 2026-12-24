/** Números do negócio: hoje e nos últimos 6 meses. As contas da equipe não entram. */
import type { ColumnDef } from "@tanstack/react-table";

import type { NumerosPainel } from "@/api/admin";
import { useNumeros } from "@/api/hooks/admin";
import { CartaoKpi } from "@/componentes/CartaoKpi";
import { TabelaDados } from "@/componentes/TabelaDados";
import { inteiro, moeda, percentual } from "@/lib/formato";
import { Cabecalho, Cartao, Consultada, Dado } from "@/telas/painel/comum";

type Mes = NumerosPainel["meses"][number];

const MESES = "jan fev mar abr mai jun jul ago set out nov dez".split(" ");

/** "2026-12" → "dez/2026". */
function nomeDoMes(mes: string): string {
  const [ano, numero] = mes.split("-");
  const nome = MESES[Number.parseInt(numero ?? "", 10) - 1];
  return nome ? `${nome}/${ano}` : mes;
}

const COLUNAS: ColumnDef<Mes, unknown>[] = [
  { id: "mes", header: "Mês", cell: ({ row }) => nomeDoMes(row.original.mes) },
  { id: "novas", header: "Contas novas", cell: ({ row }) => inteiro(row.original.contas_novas) },
  {
    id: "viraram",
    // Títulos curtos: a tabela inteira cabe no celular.
    header: "Assinaram",
    cell: ({ row }) => inteiro(row.original.viraram_assinatura),
  },
  {
    id: "cancelamentos",
    header: "Cancelaram",
    cell: ({ row }) => inteiro(row.original.cancelamentos),
  },
];

export function TelaNumeros() {
  return (
    <>
      <Cabecalho titulo="Números do negócio" contexto="As contas da equipe ficam de fora." />
      <Consultada consulta={useNumeros()} oQue="os números">
        {({ hoje, periodo, meses }) => (
          <>
            <div className="grid grid-cols-2 gap-3 sm:gap-esp-16 lg:grid-cols-4">
              <CartaoKpi
                rotulo="Assinaturas ativas"
                valor={inteiro(hoje.assinaturas_ativas)}
                apoio={`${moeda(hoje.valor_mensal)} por mês`}
              />
              <CartaoKpi
                rotulo="Contas novas"
                valor={inteiro(periodo.contas_novas)}
                apoio="Nos últimos 6 meses"
              />
              <CartaoKpi
                rotulo="Viraram assinatura"
                valor={periodo.percentual === null ? null : percentual(periodo.percentual)}
                motivo="Nenhuma conta nova no período"
                apoio={
                  periodo.percentual !== null &&
                  `${inteiro(periodo.viraram_assinatura)} das ${inteiro(periodo.contas_novas)} contas novas`
                }
              />
              <CartaoKpi
                rotulo="Cancelamentos"
                valor={inteiro(periodo.cancelamentos)}
                apoio="Nos últimos 6 meses"
              />
            </div>
            <Cartao
              titulo={hoje.contas === 1 ? "1 conta hoje" : `${inteiro(hoje.contas)} contas hoje`}
            >
              <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3.5 sm:grid-cols-4">
                <Dado rotulo="Demonstração">{inteiro(hoje.demonstracao)}</Dado>
                <Dado rotulo="Ativo">{inteiro(hoje.ativo)}</Dado>
                <Dado rotulo="Somente leitura">{inteiro(hoje.somente_leitura)}</Dado>
                <Dado rotulo="Bloqueado">{inteiro(hoje.bloqueado)}</Dado>
              </dl>
            </Cartao>
            <Cartao
              titulo="Mês a mês"
              apoio="“Assinaram” conta quem pagou a primeira fatura naquele mês, mesmo que a conta seja mais antiga."
            >
              <TabelaDados
                titulo="Números por mês"
                colunas={COLUNAS}
                dados={meses}
                idDaLinha={(m) => m.mes}
              />
            </Cartao>
            <p className="m-0 text-corpo-s text-tinta-600">
              Contas apagadas antes de o painel existir (24/12/2026) não deixaram registro e não
              entram. Das apagadas depois, ficam só as datas, sem nada que identifique a pessoa.
            </p>
          </>
        )}
      </Consultada>
    </>
  );
}
