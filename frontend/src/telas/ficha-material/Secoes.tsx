/**
 * Seções da ficha do material. Só formatam o que a API manda: valores, estados, motivos e
 * origens chegam prontos (backend/app/services/ficha_material.py). NC/ND sempre com motivo.
 */
import { ClipboardList, PackageOpen, Truck } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import type { CampoAnalise, DataIso, Decimal, FichaMaterial, ValorDeclarado } from "@/api/tipos";
import { CartaoKpi } from "@/componentes/CartaoKpi";
import { EstadoVazio } from "@/componentes/EstadoVazio";
import { ImagemProtegida } from "@/componentes/ImagemProtegida";
import {
  data,
  decimal,
  decimalComCasas,
  inteiro,
  moeda,
  percentualDeFracao,
  TRACO,
} from "@/lib/formato";

import { textoDoMotivo } from "../analise-material/textos";

import { PorQueSemCalculo } from "./PorQueSemCalculo";
import {
  CADASTRO_VAZIO,
  COMPRABILIDADE_TEXTO,
  INDICADORES,
  NOTA_INDICADORES,
  NOTA_PEDIDOS,
  ORIGEM_VALOR,
  XYZ_TEXTO,
} from "./textos";

/* ------------------------------------------------------------------ selos do cabeçalho */

function Selo({ rotulo, children }: { rotulo: string; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-pill border border-borda bg-branco px-3 py-1 text-corpo-s text-tinta-900">
      <span className="text-tinta-600">{rotulo}</span>
      {children}
    </span>
  );
}

export function SelosDaFicha({ ficha }: { ficha: FichaMaterial }) {
  const c = ficha.classes;
  const ns = ficha.service_level;
  return (
    <div className="flex flex-wrap gap-2" aria-label="Classes e nível de serviço">
      <Selo rotulo="ABC">
        <b className="font-semibold">{c.abc.value ?? "NC"}</b>
      </Selo>
      <Selo rotulo="PQR saída / entrada">
        <b className="font-semibold">
          {c.pqr_output.value ?? "NC"} / {c.pqr_entry.value ?? "NC"}
        </b>
      </Selo>
      <Selo rotulo="XYZ">
        {c.xyz ? (
          <>
            <b className="font-semibold">{c.xyz.value}</b>
            <span className="text-tinta-600">
              · {XYZ_TEXTO[c.xyz.value] ?? c.xyz.value}
              {c.xyz.source === "agro_mro_default" && " (padrão)"}
            </span>
          </>
        ) : (
          <b className="font-semibold">NC</b>
        )}
      </Selo>
      <Selo rotulo="Comprabilidade">
        {c.purchasability ? (
          <>
            <b className="font-semibold">{c.purchasability.value}</b>
            <span className="text-tinta-600">
              · {COMPRABILIDADE_TEXTO[c.purchasability.value] ?? ""}
              {c.purchasability.source === "agro_mro_default" && " (padrão)"}
            </span>
          </>
        ) : (
          <b className="font-semibold">NC</b>
        )}
      </Selo>
      <Selo rotulo="NS">
        {ns?.value != null ? (
          <>
            <b className="font-semibold">{percentualDeFracao(ns.value)}</b>
            <span className="text-tinta-600">
              · {ns.case ? `matriz ${ns.case}` : (ORIGEM_VALOR[ns.source ?? ""] ?? ns.source)}
            </span>
          </>
        ) : (
          <b className="font-semibold">{ns ? textoDoMotivo(ns.reason) : "NC"}</b>
        )}
      </Selo>
    </div>
  );
}

/* ------------------------------------------------------------------ indicadores */

function valorDoIndicador(
  campo: CampoAnalise,
  unidade: string,
  tipo: (typeof INDICADORES)[number]["unidade"],
  casas: 1 | 2,
): string | null {
  if (campo.value === null) return null;
  const n = decimalComCasas(campo.value, casas);
  if (tipo === "un_dia") return `${n} ${unidade}/dia`;
  if (tipo === "dias") return `${n} dias`;
  if (tipo === "giro") return `${n}/ano`;
  return `${n} ${unidade}`;
}

export function Indicadores({ ficha }: { ficha: FichaMaterial }) {
  return (
    <section aria-labelledby="titulo-indicadores" className="flex flex-col gap-3">
      <h2 id="titulo-indicadores" className="font-display text-titulo-s text-tinta-900">
        Indicadores do período
      </h2>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        {INDICADORES.map((i) => {
          const campo = ficha.physical[i.chave];
          return (
            <CartaoKpi
              key={i.chave}
              rotulo={i.rotulo}
              valor={valorDoIndicador(campo, ficha.identity.unit ?? "", i.unidade, i.casas)}
              motivo={textoDoMotivo(campo.reason)}
            />
          );
        })}
      </div>
      <p className="text-corpo-s text-tinta-600">
        {ficha.period
          ? `Período dos Dados Mestres: ${data(ficha.period.start)} a ${data(ficha.period.end)}. `
          : ""}
        {NOTA_INDICADORES}
      </p>
    </section>
  );
}

/* ------------------------------------------------------------------ cadastro e dados mestres */

function Fato({
  rotulo,
  origem,
  children,
}: {
  rotulo: string;
  origem?: string | null;
  children: ReactNode;
}) {
  return (
    <div className="min-w-0 border-b border-borda px-3.5 py-3 sm:odd:border-r">
      <dt className="text-corpo-s text-tinta-600">
        {rotulo}
        {origem && (
          <span className="ml-1.5 text-[10.5px] leading-[14px] font-semibold tracking-[0.04em] uppercase text-ouro-700">
            {origem}
          </span>
        )}
      </dt>
      <dd className="m-0 text-corpo-m font-semibold break-words text-tinta-900">{children}</dd>
    </div>
  );
}

function origemDe(v: ValorDeclarado): string | null {
  return v.state === "not_declared" ? null : (ORIGEM_VALOR[v.source ?? ""] ?? v.source);
}

/** Valor declarado: ND quando ausente (nunca zero). */
function textoDeclarado(
  v: ValorDeclarado,
  formatar: (valor: string | number) => string,
): ReactNode {
  if (v.value === null) {
    return <span className="text-tinta-600">ND · não informado</span>;
  }
  return formatar(v.value);
}

const comoDecimal = (valor: string | number) =>
  typeof valor === "number" ? inteiro(valor) : decimal(valor as Decimal);

export function CadastroTecnico() {
  return (
    <section
      aria-labelledby="titulo-cadastro"
      className="flex min-w-0 flex-col gap-3 rounded-xl border border-borda bg-branco p-5"
    >
      <h2 id="titulo-cadastro" className="font-display text-titulo-s text-tinta-900">
        Cadastro técnico
      </h2>
      <EstadoVazio
        icone={ClipboardList}
        titulo="Cadastro ainda não importado"
        texto={CADASTRO_VAZIO}
        className="py-esp-24"
        acao={
          <Link to="/app/importar" className="font-semibold text-verde-700">
            Importar dados
          </Link>
        }
      />
    </section>
  );
}

export function DadosMestres({ ficha }: { ficha: FichaMaterial }) {
  const md = ficha.master_data;
  const un = ficha.identity.unit ?? "";
  const dias = (v: string | number) => `${comoDecimal(v)} dias`;
  const quantidade = (v: string | number) => `${comoDecimal(v)} ${un}`;
  const politica = md.quantity_policy;
  return (
    <section
      aria-labelledby="titulo-md"
      className="flex min-w-0 flex-col gap-3 rounded-xl border border-borda bg-branco p-5"
    >
      <h2 id="titulo-md" className="font-display text-titulo-s text-tinta-900">
        Dados mestres e parâmetros
      </h2>
      <dl className="m-0 grid grid-cols-1 overflow-hidden rounded-xl border border-borda sm:grid-cols-2">
        <Fato
          rotulo="Período dos Dados Mestres"
          origem={md.initial_stock_date.source === "oldest_movement" ? "início assumido" : null}
        >
          {md.period ? (
            `${data(md.period.start)} a ${data(md.period.end)}`
          ) : (
            <span className="text-tinta-600">NC · sem datas nos Dados Mestres</span>
          )}
        </Fato>
        <Fato rotulo="Saldo inicial" origem={origemDe(md.initial_stock)}>
          {textoDeclarado(md.initial_stock, quantidade)}
        </Fato>
        <Fato rotulo="Saldo oficial" origem={origemDe(md.final_stock)}>
          {textoDeclarado(md.final_stock, quantidade)}
          {md.final_stock.value !== null && typeof md.final_stock_date.value === "string" && (
            <span className="font-normal text-tinta-600">
              {" "}
              em {data(md.final_stock_date.value as DataIso)}
            </span>
          )}
        </Fato>
        <Fato rotulo="Preço contábil" origem={origemDe(md.accounting_price)}>
          {textoDeclarado(md.accounting_price, (v) => `${moeda(v as Decimal)} / ${un}`)}
        </Fato>
        <Fato rotulo="Valor do estoque" origem={md.stock_value.value !== null ? "cálculo" : null}>
          {md.stock_value.value !== null ? (
            moeda(md.stock_value.value)
          ) : (
            <span className="text-tinta-600">
              {textoDoMotivo(md.stock_value.reason)}
              <PorQueSemCalculo saude={ficha.data_health} rotulo="o valor do estoque" />
            </span>
          )}
        </Fato>
        <Fato rotulo="Prazo de reposição (LT)" origem={origemDe(md.lead_time_days)}>
          {textoDeclarado(md.lead_time_days, dias)}
        </Fato>
        <Fato rotulo="Variação do prazo (σLT)" origem={origemDe(md.lead_time_std_dev)}>
          {textoDeclarado(md.lead_time_std_dev, dias)}
        </Fato>
        <Fato rotulo="Revisão (R)" origem={origemDe(md.review_period_days)}>
          {textoDeclarado(md.review_period_days, dias)}
        </Fato>
        <Fato
          rotulo="Embalagem"
          origem={
            md.package_multiple.value !== null
              ? origemDe(md.package_multiple)
              : politica
                ? (ORIGEM_VALOR[politica.origin ?? ""] ?? politica.origin)
                : null
          }
        >
          {md.package_multiple.value !== null ? (
            quantidade(md.package_multiple.value)
          ) : politica?.quantum ? (
            <>
              <span className="text-tinta-600">ND · </span>
              {politica.nature ?? "inteiro"} usa {decimal(politica.quantum as Decimal)}
            </>
          ) : (
            <span className="text-tinta-600">ND · não informado</span>
          )}
        </Fato>
        <Fato rotulo="Máximo no MD" origem={origemDe(md.maximum_stock_md)}>
          {textoDeclarado(md.maximum_stock_md, quantidade)}
        </Fato>
        <Fato
          rotulo="Perfil salvo"
          origem={
            ficha.saved_profile.source === "planning_parameter"
              ? "planejamento"
              : "padrão de leitura"
          }
        >
          {ficha.saved_profile.name}
        </Fato>
      </dl>
    </section>
  );
}

/* ------------------------------------------------------------------ pedidos e prévia */

const LINK_IMPORTAR_PEDIDOS = (
  <Link to="/app/importar?aba=pipeline" className="font-semibold text-verde-700">
    Importar pedidos
  </Link>
);

/**
 * Pedidos de compra ainda não entregues (só aviso; não entram no saldo nem no cálculo). Lista,
 * totais e "atrasado" vêm prontos da API (pending_orders).
 */
export function PedidosEmAberto({ ficha }: { ficha: FichaMaterial }) {
  const pedidos = ficha.pending_orders;
  const unidade = ficha.identity.unit;
  const qtd = (v: Decimal | null) =>
    v === null ? TRACO : `${decimal(v)}${unidade ? ` ${unidade}` : ""}`;
  return (
    <section
      aria-labelledby="titulo-pedidos"
      className="flex min-w-0 flex-col gap-3 rounded-xl border border-borda bg-branco p-5"
    >
      <h2 id="titulo-pedidos" className="font-display text-titulo-s text-tinta-900">
        Pedidos em aberto
      </h2>
      {pedidos === null ? (
        <EstadoVazio
          icone={Truck}
          titulo="Nenhum pedido importado"
          texto={`Ainda não há pedidos importados neste espaço. ${NOTA_PEDIDOS}`}
          className="py-esp-24"
          acao={LINK_IMPORTAR_PEDIDOS}
        />
      ) : pedidos.count === 0 ? (
        <EstadoVazio
          icone={Truck}
          titulo="Nenhum pedido em aberto"
          texto={`A última lista de pedidos não tem este material. ${NOTA_PEDIDOS}`}
          className="py-esp-24"
        />
      ) : (
        <>
          <p className="text-corpo-m text-tinta-900">
            <b className="font-semibold">
              {inteiro(pedidos.count)} {pedidos.count === 1 ? "pedido" : "pedidos"}
            </b>{" "}
            somando <b className="font-semibold tabular-nums">{qtd(pedidos.total_quantity)}</b>
            {pedidos.total_value !== null && (
              <>
                {" "}
                e <b className="font-semibold tabular-nums">{moeda(pedidos.total_value)}</b>
                {pedidos.without_value > 0 && ` (${inteiro(pedidos.without_value)} sem valor)`}
              </>
            )}
            .
            {pedidos.overdue > 0 && (
              <span className="text-status-alerta-texto">
                {" "}
                {inteiro(pedidos.overdue)}{" "}
                {pedidos.overdue === 1 ? "está atrasado" : "estão atrasados"}.
              </span>
            )}
          </p>
          <div className="relative overflow-x-auto">
            <table className="w-full text-left text-corpo-s tabular-nums">
              <caption className="sr-only">Pedidos em aberto deste material</caption>
              <thead className="text-tinta-600">
                <tr>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Entrega prevista
                  </th>
                  <th scope="col" className="py-2 pr-3 text-right font-medium">
                    Quantidade
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Pedido
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Fornecedor
                  </th>
                  <th scope="col" className="py-2 text-right font-medium">
                    Valor
                  </th>
                </tr>
              </thead>
              <tbody>
                {pedidos.orders.map((p, i) => (
                  <tr key={i} className="border-t border-borda">
                    <td className="py-2 pr-3">
                      {data(p.expected_on)}
                      {p.overdue && (
                        <span className="ml-2 rounded-pill bg-status-alerta-bg px-2 py-0.5 text-[11px] font-semibold text-status-alerta-texto">
                          Atrasado
                        </span>
                      )}
                    </td>
                    <td className="py-2 pr-3 text-right">{qtd(p.quantity)}</td>
                    <td className="py-2 pr-3">{p.reference ?? TRACO}</td>
                    <td className="py-2 pr-3">{p.supplier ?? TRACO}</td>
                    <td className="py-2 text-right">
                      {p.supply_value === null ? TRACO : moeda(p.supply_value)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {pedidos.count > pedidos.orders.length && (
            <p className="text-corpo-s text-tinta-600">
              Mostrando os {inteiro(pedidos.orders.length)} primeiros por data de entrega.
            </p>
          )}
          <p className="text-corpo-s text-tinta-600">{NOTA_PEDIDOS}</p>
        </>
      )}
    </section>
  );
}

export function PreviaNoCatalogo({ ficha }: { ficha: FichaMaterial }) {
  const capa = ficha.images[0] ?? null;
  const pp = ficha.thermometer.limits?.reorder_point ?? null;
  const saldo = ficha.physical.stock_quantity;
  return (
    <section
      aria-labelledby="titulo-previa"
      className="flex min-w-0 flex-col gap-3 rounded-xl border border-borda bg-branco p-5"
    >
      <h2 id="titulo-previa" className="font-display text-titulo-s text-tinta-900">
        Como aparece em Materiais
      </h2>
      <div className="w-60 max-w-full overflow-hidden rounded-xl border border-borda bg-branco">
        <div className="grid h-[120px] place-items-center overflow-hidden border-b border-borda bg-creme-100">
          {capa ? (
            <ImagemProtegida
              url={capa.thumb_url}
              alt={`Capa de ${ficha.identity.short_description}`}
              className="h-[120px] w-full object-cover"
            />
          ) : (
            <span className="flex items-center gap-2 text-corpo-s text-tinta-600">
              <PackageOpen aria-hidden="true" className="size-5" />
              Sem foto
            </span>
          )}
        </div>
        <div className="flex flex-col gap-0.5 px-3.5 py-3">
          <b className="text-corpo-m font-semibold text-tinta-900">
            {ficha.identity.short_description}
          </b>
          <span className="text-corpo-s tabular-nums text-tinta-600">
            {ficha.identity.code} · Saldo{" "}
            {saldo.value === null ? TRACO : `${decimal(saldo.value)} ${ficha.identity.unit ?? ""}`}{" "}
            · PP {pp?.value != null ? decimal(pp.value) : "NC"}
          </span>
        </div>
      </div>
    </section>
  );
}
