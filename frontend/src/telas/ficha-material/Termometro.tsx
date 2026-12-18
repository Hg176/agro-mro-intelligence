/**
 * "Onde o saldo está hoje": termômetro horizontal saldo × ES/PP/EM do perfil salvo.
 * Faixas, marcas e a posição do saldo vêm prontas da API (percentuais da régua); o navegador
 * só faz o calc() da posição. Parcial: mostra o que existe e diz o que falta.
 */
import type { DataIso, FichaMaterial } from "@/api/tipos";
import { data, decimal, larguraDoPercentual } from "@/lib/formato";
import { cn } from "@/lib/utils";

import { textoDoMotivo } from "../analise-material/textos";
import { SeloSituacao } from "../analise-material/SeloSituacao";

import { PorQueSemCalculo } from "./PorQueSemCalculo";
import { FAIXA, NOTA_TERMOMETRO, SIGLA_LIMITE } from "./textos";

export function Termometro({ ficha }: { ficha: FichaMaterial }) {
  const t = ficha.thermometer;
  const unidade = ficha.identity.unit ?? "";
  const escala = t.scale;
  const saldo = t.stock ?? null;
  const posicaoSaldo = larguraDoPercentual(escala.stock_percent);
  const dataOficial = ficha.master_data.final_stock_date.value;

  const limites = (["safety_stock", "reorder_point", "maximum_stock"] as const).map((k) => ({
    k,
    campo: t.limits?.[k] ?? null,
  }));
  const resumo =
    saldo?.value != null
      ? `Saldo ${decimal(saldo.value)} ${unidade}. ` +
        limites
          .map(
            (l) =>
              `${SIGLA_LIMITE[l.k]} ${l.campo?.value != null ? `${decimal(l.campo.value)} ${unidade}` : textoDoMotivo(l.campo?.reason ?? null)}`,
          )
          .join(", ") +
        "."
      : "Sem saldo oficial para comparar com os limites.";

  return (
    <section
      aria-labelledby="titulo-termometro"
      className="rounded-xl border border-borda bg-branco p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="titulo-termometro" className="font-display text-titulo-s text-tinta-900">
            Onde o saldo está hoje
          </h2>
          <p className="mt-1 text-corpo-s text-tinta-600">
            Saldo oficial dos Dados Mestres
            {typeof dataOficial === "string" ? ` em ${data(dataOficial as DataIso)}` : ""} diante
            dos limites do perfil{" "}
            {ficha.saved_profile.source === "planning_parameter" ? "salvo" : "de leitura"} ·{" "}
            {ficha.saved_profile.name}
          </p>
        </div>
        <SeloSituacao situacao={ficha.situation} />
      </div>

      {t.state === "unavailable" ? (
        <p className="mt-4 text-corpo-m text-tinta-600">
          <span aria-hidden="true">○ </span>
          Sem saldo oficial para comparar: {textoDoMotivo(t.reason)}.
        </p>
      ) : (
        <figure className="m-0 mt-6">
          <figcaption className="sr-only">{resumo}</figcaption>
          <div aria-hidden="true" className="relative h-3.5 rounded-full bg-creme-100">
            {escala.bands.map((f) => (
              <div
                key={f.kind}
                className={cn(
                  "absolute inset-y-0",
                  FAIXA[f.kind].cor,
                  f.kind === "below_safety" && "rounded-l-full",
                  f.kind === "above_maximum" && "rounded-r-full",
                )}
                style={{
                  left: larguraDoPercentual(f.from_percent) ?? undefined,
                  width: `calc(${larguraDoPercentual(f.to_percent)} - ${larguraDoPercentual(f.from_percent)})`,
                }}
              />
            ))}
            {escala.marks.map((m) => (
              <div
                key={m.key}
                className="absolute -top-1.5 h-[26px] w-0.5 bg-tinta-900"
                style={{ left: larguraDoPercentual(m.percent) ?? undefined }}
              >
                <span className="absolute top-7 -translate-x-1/2 text-xs font-semibold whitespace-nowrap text-tinta-600">
                  {SIGLA_LIMITE[m.key]} {decimal(m.value)}
                </span>
              </div>
            ))}
            {posicaoSaldo && (
              <div
                className="absolute -top-2 h-8 w-[18px] -translate-x-1/2 rounded-full border-[3px] border-branco bg-verde-700"
                style={{ left: posicaoSaldo }}
                title={`Saldo ${decimal(saldo?.value ?? null)} ${unidade}`}
              />
            )}
          </div>
          <div className="h-8" />
        </figure>
      )}

      <dl className="m-0 mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {(["stock_quantity", "safety_stock", "reorder_point", "maximum_stock"] as const).map(
          (k) => {
            const campo = k === "stock_quantity" ? saldo : (t.limits?.[k] ?? null);
            return (
              <div key={k} className="min-w-0">
                <dt className="text-corpo-s text-tinta-600">{SIGLA_LIMITE[k]}</dt>
                <dd className="m-0 font-display text-lg font-semibold tabular-nums text-tinta-900">
                  {campo?.value != null ? (
                    `${decimal(campo.value)} ${unidade}`
                  ) : (
                    <span className="text-corpo-s font-semibold text-tinta-600">
                      {textoDoMotivo(campo?.reason ?? t.reason)}
                      <PorQueSemCalculo saude={ficha.data_health} rotulo={SIGLA_LIMITE[k] ?? k} />
                    </span>
                  )}
                </dd>
              </div>
            );
          },
        )}
      </dl>
      {t.state === "partial" && (
        <p role="status" className="mt-3 text-corpo-s text-status-alerta-texto">
          <span aria-hidden="true">▲ </span>
          Termômetro parcial: faltam {t.missing.map((k) => SIGLA_LIMITE[k] ?? k).join(", ")}. O
          saldo aparece; as faixas só com ES, PP e EM calculados.
        </p>
      )}
      <p className="mt-3 text-corpo-s text-tinta-600">{NOTA_TERMOMETRO}</p>
    </section>
  );
}
