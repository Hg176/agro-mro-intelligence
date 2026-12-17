/**
 * Seções da página "Analisar material". Só formatam o que a API manda: valores, estados,
 * motivos, diferença para o Motor, linha escolhida e frase vêm prontos do backend.
 */
import type {
  AnaliseMaterial,
  CampoAnalise,
  DiferencaMotor,
  FamiliaMetodos,
  LinhaMetodo,
  OrigemParametro,
  PerfilAnalise,
  PerfilDecisao,
  TrechoFrase,
} from "@/api/tipos";
import { Destaque } from "@/componentes/FaixaConclusao";
import { decimal, decimalComCasas, inteiro, moeda, percentualDeFracao, TRACO } from "@/lib/formato";
import { cn } from "@/lib/utils";

import { SeloSituacao } from "./SeloSituacao";
import {
  FAMILIAS,
  NOTA_METODOS,
  NOTA_NC,
  ORDEM_DE_ESCOLHA,
  ORDEM_PERFIS,
  ORIGEM,
  PERFIS,
  siglaDoMotivo,
  textoDoMotivo,
} from "./textos";

/** Valor com unidade, ou o motivo (NC/ND nunca vira zero). */
function comUnidade(campo: CampoAnalise, unidade: string): string {
  return campo.value === null ? textoDoMotivo(campo.reason) : `${decimal(campo.value)} ${unidade}`;
}

/* ------------------------------------------------------------------ cabeçalho */

function Selo({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-pill border border-borda bg-branco px-3 py-1 text-corpo-s text-tinta-900">
      <span className="text-tinta-600">{rotulo}</span>
      {children}
    </span>
  );
}

export function SelosDaPosicao({ analise }: { analise: AnaliseMaterial }) {
  const { classes: c, parameters: p, identity: id } = analise;
  const dias = (o: OrigemParametro) =>
    o.value === null
      ? "ND"
      : `${typeof o.value === "number" ? inteiro(o.value) : decimal(o.value)} d`;
  return (
    <div className="flex flex-wrap gap-2" aria-label="Classes e parâmetros">
      <Selo rotulo="SKU · Local">
        <b className="font-semibold tabular-nums">
          {id.code} · {id.location} · {id.unit}
        </b>
      </Selo>
      <Selo rotulo="ABC">
        <b className="font-semibold">{c.abc.value ?? "NC"}</b>
      </Selo>
      <Selo rotulo="PQR saída / entrada">
        <b className="font-semibold">
          {c.pqr_output.value ?? "NC"} / {c.pqr_entry.value ?? "NC"}
        </b>
      </Selo>
      <Selo rotulo="XYZ">
        <b className="font-semibold">{c.xyz.value}</b>
        <span className="text-tinta-600">· {ORIGEM[c.xyz.source] ?? c.xyz.source}</span>
      </Selo>
      <Selo rotulo="Comprabilidade">
        <b className="font-semibold">{c.purchasability.value}</b>
        <span className="text-tinta-600">
          · {ORIGEM[c.purchasability.source] ?? c.purchasability.source}
        </span>
      </Selo>
      <Selo rotulo="LT · σLT · R">
        <b className="font-semibold tabular-nums">
          {dias(p.lead_time_days)} · {dias(p.lead_time_std_dev)} · {dias(p.review_period_days)}
        </b>
      </Selo>
    </div>
  );
}

/* ---------------------------------------------------------------- frase */

export function Frase({ trechos }: { trechos: TrechoFrase[] }) {
  return (
    <>
      {trechos.map((t, i) =>
        t.emphasis ? <Destaque key={i}>{t.text}</Destaque> : <span key={i}>{t.text}</span>,
      )}
    </>
  );
}

/* ---------------------------------------------------------------- cartões */

function textoDiferenca(d: DiferencaMotor, unidade: string): string {
  if (d.state === "unavailable") return `Sem comparação · ${textoDoMotivo(d.reason)}`;
  if (d.state === "zero" || d.delta === null) return "Igual ao Motor";
  const sinal = d.delta.startsWith("-") ? "" : "+";
  return `${sinal}${decimal(d.delta)} ${unidade} vs. Motor`;
}

export function CartoesDoPerfil({
  analise,
  perfil,
  chave,
}: {
  analise: AnaliseMaterial;
  perfil: PerfilAnalise;
  chave: PerfilDecisao;
}) {
  const un = analise.identity.unit ?? "";
  const saldo = analise.physical.stock_quantity;
  const apoio = (familia: "safety_stock" | "reorder_point" | "maximum_stock") =>
    chave === "engine"
      ? "Referência dos perfis"
      : textoDiferenca(perfil.difference_to_engine[familia], un);
  const piso =
    perfil.maximum_stock.value !== null &&
    perfil.maximum_selected !== null &&
    perfil.maximum_selected !== perfil.maximum_stock.value
      ? `Escolhido ${decimal(perfil.maximum_selected)} · piso pelo PP`
      : null;
  const cartoes = [
    {
      rotulo: "Saldo oficial",
      campo: saldo,
      apoio: "Dados Mestres no fim do período",
      cor: "border-verde-800",
    },
    {
      rotulo: "Estoque de segurança",
      campo: perfil.safety_stock,
      apoio: apoio("safety_stock"),
      cor: "border-ouro-500",
    },
    {
      rotulo: "Ponto de pedido",
      campo: perfil.reorder_point,
      apoio: apoio("reorder_point"),
      cor: "border-status-alerta",
    },
    {
      rotulo: "Estoque máximo",
      campo: perfil.maximum_stock,
      apoio: perfil.manual_conflict
        ? textoDoMotivo("manual_maximum_below_reorder")
        : (piso ?? apoio("maximum_stock")),
      cor: "border-verde-500",
    },
  ];
  return (
    <ul
      className="grid grid-cols-1 gap-3 min-[420px]:grid-cols-2 lg:grid-cols-4"
      aria-label="O que o perfil escolhido propõe"
    >
      {cartoes.map((c) => (
        <li
          key={c.rotulo}
          className={cn("rounded-xl border border-l-4 border-borda bg-branco px-5 py-4", c.cor)}
        >
          <p className="text-rotulo uppercase text-tinta-500">{c.rotulo}</p>
          {c.campo.value === null ? (
            <p className="mt-1.5 text-corpo-m text-tinta-600">
              <span aria-hidden="true">○ </span>
              {textoDoMotivo(c.campo.reason)}
            </p>
          ) : (
            <p className="numero mt-1 text-numero-l text-tinta-900">
              {decimal(c.campo.value)} <span className="text-corpo-m text-tinta-600">{un}</span>
            </p>
          )}
          <p className="mt-1 text-corpo-s text-tinta-600">{c.apoio}</p>
        </li>
      ))}
    </ul>
  );
}

/* ---------------------------------------------------------------- perfis lado a lado */

export function TabelaPerfis({
  analise,
  ativo,
}: {
  analise: AnaliseMaterial;
  ativo: PerfilDecisao;
}) {
  const un = analise.identity.unit ?? "";
  return (
    <section
      aria-labelledby="titulo-perfis"
      className="rounded-xl border border-borda bg-branco p-5"
    >
      <h2 id="titulo-perfis" className="font-display text-titulo-s text-tinta-900">
        Os quatro perfis lado a lado
      </h2>
      <p className="mt-1 text-corpo-s text-tinta-600">
        Mesmo histórico, mesmos parâmetros. Só muda a regra de escolha entre os métodos.
      </p>
      <div className="relative mt-4 overflow-x-auto">
        <table className="w-full min-w-[480px] text-corpo-s tabular-nums">
          <caption className="sr-only">ES, PP, EM e situação do saldo em cada perfil</caption>
          <thead className="text-left text-tinta-600">
            <tr>
              <th scope="col" className="py-2 pr-3">
                Perfil
              </th>
              <th scope="col" className="py-2 pr-3 text-right">
                ES
              </th>
              <th scope="col" className="py-2 pr-3 text-right">
                PP
              </th>
              <th scope="col" className="py-2 pr-3 text-right">
                EM
              </th>
              <th scope="col" className="py-2">
                Saldo {comUnidade(analise.physical.stock_quantity, un)}
              </th>
            </tr>
          </thead>
          <tbody>
            {ORDEM_PERFIS.map((k) => {
              const s = analise.scenarios[k];
              const celula = (c: CampoAnalise) =>
                c.value === null ? (
                  <span title={textoDoMotivo(c.reason)}>{siglaDoMotivo(c.reason)}</span>
                ) : (
                  decimal(c.value)
                );
              return (
                <tr
                  key={k}
                  aria-current={k === ativo ? "true" : undefined}
                  className={cn(
                    "border-t border-borda",
                    k === ativo && "bg-verde-50 font-semibold",
                  )}
                >
                  <th scope="row" className="py-2 pr-3 text-left">
                    {PERFIS[k].nome}
                    {k === ativo && <span className="sr-only"> (escolhido)</span>}
                  </th>
                  <td className="py-2 pr-3 text-right">{celula(s.safety_stock)}</td>
                  <td className="py-2 pr-3 text-right">{celula(s.reorder_point)}</td>
                  <td className="py-2 pr-3 text-right">{celula(s.maximum_stock)}</td>
                  <td className="py-2">
                    <SeloSituacao situacao={s.situation} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <h3 className="mt-5 text-corpo-m font-semibold text-tinta-900">Como cada perfil escolhe</h3>
      <dl className="mt-2 grid gap-2 sm:grid-cols-2">
        {ORDEM_PERFIS.map((k) => (
          <div key={k}>
            <dt className="text-corpo-s font-semibold text-tinta-900">{PERFIS[k].nome}</dt>
            <dd className="m-0 text-corpo-s text-tinta-600">{PERFIS[k].como}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-corpo-s text-tinta-600">{ORDEM_DE_ESCOLHA}</p>
    </section>
  );
}

/* ---------------------------------------------------------------- como o motor chegou */

const AGREGADO: Record<NonNullable<FamiliaMetodos["aggregate"]>["kind"], string> = {
  mean_of_applied: "Média dos aplicados",
  largest_applied: "Maior aplicado",
  smallest_positive_applied: "Menor aplicado positivo",
};

function LinhaDoMetodo({ m, comparativo = false }: { m: LinhaMetodo; comparativo?: boolean }) {
  const manual = m.selection_role === "manual";
  const nc = (v: string | null) =>
    v === null ? (
      <span title={textoDoMotivo(m.reason)}>{manual ? "ND" : siglaDoMotivo(m.reason)}</span>
    ) : null;
  const nota = m.selected
    ? "Escolhido"
    : comparativo
      ? m.value === null
        ? textoDoMotivo(m.reason)
        : "Só comparação"
      : m.value === null
        ? textoDoMotivo(m.reason)
        : "";
  return (
    <tr
      className={cn(
        "border-t border-borda",
        m.selected && "bg-verde-50 font-semibold",
        comparativo && "text-tinta-600",
      )}
    >
      <th scope="row" className="py-1.5 pr-3 text-left font-normal">
        {m.label}
        {m.method_id && <span className="text-tinta-600"> · {m.method_id}</span>}
      </th>
      <td className="py-1.5 pr-3">{manual ? "Manual" : m.rule}</td>
      <td className="py-1.5 pr-3 text-right">{nc(m.raw_value) ?? decimal(m.raw_value)}</td>
      <td className="py-1.5 pr-3 text-right">{nc(m.value) ?? decimal(m.value)}</td>
      <td className="py-1.5">{nota}</td>
    </tr>
  );
}

export function ComoOMotorChegou({ perfil, unidade }: { perfil: PerfilAnalise; unidade: string }) {
  return (
    <details className="rounded-xl border border-borda bg-branco p-5">
      <summary className="cursor-pointer font-display text-titulo-s text-tinta-900">
        Como o motor chegou a esses números
      </summary>
      <p className="mt-2 text-corpo-s text-tinta-600">{NOTA_METODOS}</p>
      <div className="relative mt-3 overflow-x-auto">
        <table className="w-full min-w-[560px] text-corpo-s tabular-nums">
          <caption className="sr-only">Métodos de cada família no perfil {perfil.name}</caption>
          <thead className="text-left text-tinta-600">
            <tr>
              <th scope="col" className="py-2 pr-3">
                Método
              </th>
              <th scope="col" className="py-2 pr-3">
                Regra
              </th>
              <th scope="col" className="py-2 pr-3 text-right">
                Bruto
              </th>
              <th scope="col" className="py-2 pr-3 text-right">
                Aplicado
              </th>
              <th scope="col" className="py-2">
                Situação
              </th>
            </tr>
          </thead>
          {FAMILIAS.map((f) => {
            const fam = perfil.calculation_methods[f.chave];
            const escolhido =
              f.chave === "maximum_stock" ? perfil.maximum_selected : perfil[f.chave].value;
            return (
              <tbody key={f.chave}>
                <tr className="border-t-2 border-borda bg-creme-100">
                  <th scope="rowgroup" colSpan={5} className="py-2 pl-2 text-left">
                    {f.nome} ({f.sigla}) · escolhido{" "}
                    {escolhido === null
                      ? textoDoMotivo(perfil[f.chave].reason)
                      : `${decimal(escolhido)} ${unidade}`}
                  </th>
                </tr>
                {fam.rows
                  .filter((m) => m.selection_role !== "comparison_only")
                  .map((m) => (
                    <LinhaDoMetodo key={m.key} m={m} />
                  ))}
                {fam.aggregate && (
                  <tr className="border-t border-borda bg-verde-50 font-semibold">
                    <th scope="row" className="py-1.5 pr-3 text-left">
                      {AGREGADO[fam.aggregate.kind]}
                    </th>
                    <td className="py-1.5 pr-3">{fam.aggregate.rule}</td>
                    <td className="py-1.5 pr-3 text-right">{TRACO}</td>
                    <td className="py-1.5 pr-3 text-right">{decimal(fam.aggregate.value)}</td>
                    <td className="py-1.5">Escolhido pelo perfil</td>
                  </tr>
                )}
                {f.chave === "maximum_stock" &&
                  perfil.comparison_maximum_methods.map((m) => (
                    <LinhaDoMetodo key={m.key} m={m} comparativo />
                  ))}
              </tbody>
            );
          })}
        </table>
      </div>
      <p className="mt-3 text-corpo-s text-tinta-600">{NOTA_NC}</p>
    </details>
  );
}

/* ---------------------------------------------------------------- números */

function Bloco({
  titulo,
  subtitulo,
  linhas,
  nota,
}: {
  titulo: string;
  subtitulo: string;
  linhas: [string, string][];
  nota: string;
}) {
  return (
    <div className="rounded-xl border border-borda bg-branco p-5">
      <h3 className="text-corpo-m font-semibold text-tinta-900">{titulo}</h3>
      <p className="text-corpo-s text-tinta-600">{subtitulo}</p>
      <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2">
        {linhas.map(([rotulo, valor]) => (
          <div key={rotulo}>
            <dt className="text-corpo-s text-tinta-600">{rotulo}</dt>
            <dd className="m-0 text-corpo-m font-semibold tabular-nums text-tinta-900">{valor}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-corpo-s text-tinta-600">{nota}</p>
    </div>
  );
}

export function NumerosDaAnalise({ analise }: { analise: AnaliseMaterial }) {
  const f = analise.physical;
  const un = analise.identity.unit ?? "";
  const v = (c: CampoAnalise, texto: (x: CampoAnalise["value"]) => string) =>
    c.value === null ? textoDoMotivo(c.reason) : texto(c.value);
  const c = analise.classes;
  return (
    <section aria-labelledby="titulo-numeros">
      <h2 id="titulo-numeros" className="font-display text-titulo-s text-tinta-900">
        Números que sustentam a análise
      </h2>
      <div className="mt-3 grid gap-3 md:grid-cols-3">
        <Bloco
          titulo="Entrada"
          subtitulo="Como o material chega"
          linhas={[
            ["Recebido", v(f.incoming_quantity, (x) => `${decimal(x)} ${un}`)],
            ["Eventos", inteiro(f.movement_counts.IN)],
            [
              "Frequência",
              c.pqr_entry.frequency_year === null
                ? "NC"
                : `${decimalComCasas(c.pqr_entry.frequency_year, 1)}/ano`,
            ],
            [
              "Intervalo",
              f.entry_interval_days === null
                ? "NC"
                : `${decimalComCasas(f.entry_interval_days, 1)} dias`,
            ],
          ]}
          nota="O intervalo entre entradas não é o prazo de reposição."
        />
        <Bloco
          titulo="Saída"
          subtitulo="O que sustenta a demanda"
          linhas={[
            ["Consumido", v(f.outgoing_quantity, (x) => `${decimal(x)} ${un}`)],
            [
              "Consumo médio",
              v(f.average_daily_consumption, (x) => `${decimalComCasas(x, 2)} ${un}/dia`),
            ],
            ["Desvio diário", v(f.daily_demand_std_dev, (x) => `${decimalComCasas(x, 2)} ${un}`)],
            ["TMEA", v(f.tmea_days, (x) => `${decimalComCasas(x, 1)} dias`)],
          ]}
          nota={`${inteiro(f.movement_counts.OUT)} saídas · maior saída diária ${v(f.maximum_daily_consumption, (x) => `${decimal(x)} ${un}`)}.`}
        />
        <Bloco
          titulo="Saldo"
          subtitulo="Onde o estoque está"
          linhas={[
            ["Saldo oficial", v(f.stock_quantity, (x) => `${decimal(x)} ${un}`)],
            ["Estoque médio", v(f.average_stock, (x) => `${decimalComCasas(x, 1)} ${un}`)],
            ["Cobertura", v(f.coverage_days, (x) => `${decimalComCasas(x, 1)} dias`)],
            ["Giro", v(f.turnover, (x) => `${decimalComCasas(x, 2)}/ano`)],
          ]}
          nota={`Valor ${v(f.stock_value, (x) => moeda(x))} pelo preço do MD. Negativo continua negativo.`}
        />
      </div>
    </section>
  );
}

/** Rótulo do NS em uso (matriz, gravado ou simulado). */
export function rotuloDoNs(analise: AnaliseMaterial): string {
  const ns = analise.parameters.service_level;
  if (ns.value === null) return `NS ${textoDoMotivo(ns.reason)}`;
  const pct = percentualDeFracao(ns.value);
  if (ns.simulated) return `NS simulado · ${pct}`;
  if (ns.case) return `Matriz ${ns.case} · ${pct}`;
  return `NS gravado · ${pct}`;
}
