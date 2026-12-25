/**
 * Uso do sistema: quem está online, quantas pessoas usam, as telas mais abertas, quem parou de
 * entrar e o caminho da página inicial até a assinatura. Tudo vem pronto do backend
 * (services/uso.py); a tela só mostra. As contas da equipe ficam de fora.
 * Leis: Miller (blocos curtos), Von Restorff (online em destaque), proximidade (cada pergunta num cartão).
 */
import type { UsoPainel } from "@/api/admin";
import type { DataIso, Decimal } from "@/api/tipos";
import { useUso } from "@/api/hooks/admin";
import { CartaoKpi } from "@/componentes/CartaoKpi";
import { GraficoBarras } from "@/componentes/GraficoBarras";
import { data, dataDoInstante, inteiro, larguraDaFracao, percentualDeFracao } from "@/lib/formato";
import {
  Cabecalho,
  Cartao,
  Consultada,
  Dado,
  LinkCliente,
  Linhas,
  Nada,
  SeloPlano,
} from "@/telas/painel/comum";

/** "2026-12-23" → "23/12". */
const diaCurto = (dia: DataIso) => data(dia).slice(0, 5);

function Online({ online }: { online: UsoPainel["online"] }) {
  return (
    <Cartao
      titulo="Online agora"
      apoio={`Quem usou o sistema nos últimos ${inteiro(online.minutos)} minutos.`}
    >
      {online.pessoas.length === 0 ? (
        <Nada>Ninguém usou o sistema nos últimos {inteiro(online.minutos)} minutos.</Nada>
      ) : (
        <Linhas rotulo="Pessoas online">
          {online.pessoas.map((p) => (
            <li
              key={`${p.conta_id ?? "sem"}-${p.visto_em}-${p.nome}`}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 py-3"
            >
              <span className="min-w-0 flex-1 text-corpo-m text-tinta-900">
                {p.conta_id === null ? p.nome : <LinkCliente id={p.conta_id} nome={p.nome} />}
              </span>
              {p.plano && <SeloPlano plano={p.plano} />}
              <span className="text-corpo-s text-tinta-600">
                {p.visto_ha === "agora" ? "agora" : `há ${p.visto_ha}`}
              </span>
            </li>
          ))}
        </Linhas>
      )}
    </Cartao>
  );
}

function Telas({ telas, janela }: { telas: UsoPainel["telas"]; janela: number }) {
  return (
    <Cartao
      titulo="Telas mais usadas"
      apoio={`Quantas vezes cada tela foi aberta nos últimos ${inteiro(janela)} dias. Não guarda quem abriu.`}
    >
      {telas.length === 0 ? (
        <Nada>Nenhuma tela aberta no período.</Nada>
      ) : (
        <Linhas rotulo="Telas mais usadas">
          {telas.map((t) => {
            const largura = larguraDaFracao(t.fracao);
            return (
              <li key={t.tela} className="flex flex-col gap-1.5 py-3">
                <span className="flex items-baseline justify-between gap-3 text-corpo-m">
                  <span className="text-tinta-900">{t.nome}</span>
                  <span className="text-corpo-s text-tinta-600 tabular-nums">
                    {inteiro(t.aberturas)} · {percentualDeFracao(t.fracao)}
                  </span>
                </span>
                {largura && (
                  <span aria-hidden="true" className="h-1.5 rounded-pill bg-verde-50">
                    <span
                      className="block h-full rounded-pill bg-verde-500"
                      style={{ width: largura }}
                    />
                  </span>
                )}
              </li>
            );
          })}
        </Linhas>
      )}
    </Cartao>
  );
}

function Funil({ funil, janela }: { funil: UsoPainel["funil"]; janela: number }) {
  return (
    <Cartao
      titulo="Da página inicial até a assinatura"
      apoio={`Últimos ${inteiro(janela)} dias. A visita é contada a cada abertura da página, sem cookie: a mesma pessoa voltando conta de novo.`}
    >
      <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3.5 sm:grid-cols-4">
        <Dado rotulo="Visitas na página inicial">{inteiro(funil.visitas_landing)}</Dado>
        <Dado rotulo="Abriram Criar conta">{inteiro(funil.visitas_criar_conta)}</Dado>
        <Dado rotulo="Contas criadas">{inteiro(funil.contas_novas)}</Dado>
        <Dado rotulo="Pagaram a 1ª fatura">{inteiro(funil.assinaram)}</Dado>
      </dl>
    </Cartao>
  );
}

function Pararam({ pararam }: { pararam: UsoPainel["pararam"] }) {
  const resto = pararam.total - pararam.itens.length;
  return (
    <Cartao
      titulo={
        pararam.total === 0
          ? "Ninguém parou de entrar"
          : pararam.total === 1
            ? "1 conta parou de entrar"
            : `${inteiro(pararam.total)} contas pararam de entrar`
      }
      apoio={`Assinantes e demonstrações sem acesso há mais de ${inteiro(pararam.dias)} dias. Quem parou há menos tempo vem primeiro: ainda dá para chamar de volta.`}
    >
      {pararam.itens.length === 0 ? (
        <Nada>Todas as contas entraram nos últimos {inteiro(pararam.dias)} dias.</Nada>
      ) : (
        <>
          <Linhas rotulo="Contas que pararam de entrar">
            {pararam.itens.map((c) => (
              <li key={c.conta_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-3">
                <span className="flex min-w-0 flex-1 flex-col">
                  <LinkCliente id={c.conta_id} nome={c.nome} />
                  {c.email && (
                    <span className="text-corpo-s [overflow-wrap:anywhere] text-tinta-600">
                      {c.email}
                    </span>
                  )}
                </span>
                <SeloPlano plano={c.plano} />
                <span className="text-corpo-s text-tinta-600">
                  Parado há {c.parado_ha} (desde {dataDoInstante(c.ultimo_acesso)})
                </span>
              </li>
            ))}
          </Linhas>
          {resto > 0 && (
            <p className="mt-3 mb-0 text-corpo-s text-tinta-600">
              E mais {inteiro(resto)}. A lista mostra as 50 que pararam há menos tempo.
            </p>
          )}
        </>
      )}
    </Cartao>
  );
}

export function TelaUso() {
  return (
    <>
      <Cabecalho
        titulo="Uso do sistema"
        contexto="Atualiza a cada 15 segundos. As contas da equipe ficam de fora."
      />
      <Consultada consulta={useUso()} oQue="o uso do sistema">
        {(uso) => (
          <>
            <div className="grid grid-cols-2 gap-3 sm:gap-esp-16 lg:grid-cols-4">
              <CartaoKpi
                rotulo="Online agora"
                valor={inteiro(uso.online.total)}
                apoio={`Nos últimos ${inteiro(uso.online.minutos)} minutos`}
              />
              <CartaoKpi rotulo="Ativos hoje" valor={inteiro(uso.ativos.hoje)} apoio="Pessoas" />
              <CartaoKpi
                rotulo="Ativos em 7 dias"
                valor={inteiro(uso.ativos.dias_7)}
                apoio="Pessoas diferentes"
              />
              <CartaoKpi
                rotulo="Ativos em 30 dias"
                valor={inteiro(uso.ativos.dias_30)}
                apoio="Pessoas diferentes"
              />
            </div>
            <Online online={uso.online} />
            <Cartao
              titulo="Pessoas ativas por dia"
              apoio={`De ${data(uso.desde)} até hoje. Conta quem entrou logado no dia, uma vez por pessoa.`}
            >
              <GraficoBarras
                titulo="Pessoas ativas por dia"
                pontos={uso.por_dia.map((d) => ({
                  rotulo: diaCurto(d.dia),
                  // Contagem inteira que já veio pronta; só muda o tipo para o gráfico.
                  valor: String(d.ativos) as Decimal,
                }))}
                formatar={(v) => (v === null ? "—" : v === "1" ? "1 pessoa" : `${v} pessoas`)}
              />
            </Cartao>
            <div className="grid items-start gap-5 sm:gap-7 lg:grid-cols-2">
              <Telas telas={uso.telas} janela={uso.janela_dias} />
              <Funil funil={uso.funil} janela={uso.janela_dias} />
            </div>
            <Pararam pararam={uso.pararam} />
            <p className="m-0 text-corpo-s text-tinta-600">
              Contado aqui mesmo, sem Google Analytics e sem cookie novo. Guardamos só o dia em que
              cada pessoa usou o sistema (some quando ela apaga a conta) e o total de aberturas de
              cada tela e da página inicial. Fica guardado por 13 meses. O uso começou a ser contado
              quando esta tela foi ao ar: antes disso não há registro.
            </p>
          </>
        )}
      </Consultada>
    </>
  );
}
