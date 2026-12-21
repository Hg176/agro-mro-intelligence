/**
 * Prévia da Visão geral no hero da landing: desenho fixo, com números fictícios (avisado
 * logo abaixo). Não chama a API nem calcula nada. Textos do print do Sander (19/12/2026).
 * Único elemento da landing com sombra (shadow-previa).
 */
import { Lightbulb } from "lucide-react";

import { cn } from "@/lib/utils";

const KPIS = [
  {
    rotulo: "VALOR EM ESTOQUE",
    valor: "R$ 2,4 mi",
    nota: "1.204 posições · 3 locais",
    alerta: false,
  },
  { rotulo: "SEM SAÍDA +180 DIAS", valor: "R$ 412 mil", nota: "Valor ilustrativo", alerta: true },
  { rotulo: "ABAIXO DO PP", valor: "23 itens", nota: "5 são classe A", alerta: true },
] as const;

/** Intensidade do verde em cada célula (quanto mais itens, mais escuro). */
const MATRIZ = [
  {
    classe: "A",
    selo: "bg-verde-100 text-verde-700",
    celulas: [
      { n: "14", cor: "bg-status-ruptura-bg ring-2 ring-status-ruptura ring-inset" },
      { n: "22", cor: "bg-verde-700/20" },
      { n: "9", cor: "bg-verde-700/10" },
    ],
  },
  {
    classe: "B",
    selo: "bg-ouro-100 text-ouro-700",
    celulas: [
      { n: "31", cor: "bg-ouro-100" },
      { n: "48", cor: "bg-ouro-100" },
      { n: "27", cor: "bg-ouro-100" },
    ],
  },
  {
    classe: "C",
    selo: "bg-status-parado-bg text-status-parado",
    celulas: [
      { n: "66", cor: "bg-verde-700/10" },
      { n: "140", cor: "bg-verde-700/10" },
      { n: "211", cor: "bg-verde-700/10" },
    ],
  },
] as const;

const FILA = [
  {
    classe: "A",
    nome: "Rolamento 6205 2RS",
    codigo: "0000 0012 3456",
    selo: "● Abaixo do PP",
    cor: "bg-status-ruptura-bg text-status-ruptura-texto",
  },
  {
    classe: "A",
    nome: "Correia B-52",
    codigo: "0000 0045 1180",
    selo: "▲ Abaixo do PP",
    cor: "bg-status-alerta-bg text-status-alerta-texto",
  },
  {
    classe: "C",
    nome: "Filtro hidráulico",
    codigo: "0000 0078 2093",
    selo: "■ Sem saída +180d",
    cor: "bg-status-parado-bg text-status-parado",
  },
] as const;

const SELO_CLASSE: Record<string, string> = {
  A: "bg-verde-100 text-verde-700",
  C: "bg-status-parado-bg text-status-parado",
};

export function PreviaVisaoGeral() {
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <figure
        aria-label="Prévia da Visão geral, exemplo ilustrativo"
        className="m-0 overflow-hidden rounded-xl bg-branco text-tinta-900 shadow-previa"
      >
        <div className="flex items-center gap-1.5 border-b border-borda px-4 py-3">
          <span aria-hidden="true" className="size-2.5 rounded-full bg-status-ruptura" />
          <span aria-hidden="true" className="size-2.5 rounded-full bg-ouro-500" />
          <span aria-hidden="true" className="size-2.5 rounded-full bg-verde-500" />
          <span className="flex-1 text-center text-xs text-tinta-500">
            Visão geral · exemplo ilustrativo
          </span>
        </div>
        <div className="flex flex-col gap-3 bg-creme-100 p-4">
          <p className="m-0 flex gap-2.5 rounded-lg bg-verde-900 px-3.5 py-3 text-[13px] leading-[19px] text-branco">
            <Lightbulb aria-hidden="true" className="mt-px size-[18px] flex-none text-ouro-300" />
            <span>
              <b className="font-semibold text-ouro-300">R$ 412 mil</b> em itens sem saída há mais
              de 180 dias. E <b className="font-semibold text-ouro-300">23 itens</b> já estão abaixo
              do ponto de pedido.
            </span>
          </p>

          <div className="grid grid-cols-3 gap-2">
            {KPIS.map((k) => (
              <div
                key={k.rotulo}
                className="rounded-[10px] border border-borda bg-branco px-3 py-2.5"
              >
                <div className="text-[9px] leading-3 font-semibold tracking-[0.1em] text-tinta-500">
                  {k.rotulo}
                </div>
                <div
                  className={cn(
                    "font-display text-base leading-6 font-bold tabular-nums sm:text-xl sm:leading-[26px]",
                    k.alerta && "text-ouro-700",
                  )}
                >
                  {k.valor}
                </div>
                <div className="text-[11px] leading-4 text-tinta-500">{k.nota}</div>
              </div>
            ))}
          </div>

          <div className="grid gap-2 sm:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
            <div className="rounded-[10px] border border-borda bg-branco px-3 py-2.5">
              <div className="text-[9px] font-semibold tracking-[0.1em] text-ouro-700">
                IMPORTÂNCIA × CRITICIDADE
              </div>
              <div className="mt-2 grid grid-cols-[20px_repeat(3,minmax(0,1fr))] gap-1 text-center text-[11px] leading-6 tabular-nums">
                <span />
                <span className="text-tinta-500">X</span>
                <span className="text-tinta-500">Y</span>
                <span className="text-tinta-500">Z</span>
                {MATRIZ.map((linha) => [
                  <span
                    key={linha.classe}
                    className={cn("rounded-[5px] font-semibold", linha.selo)}
                  >
                    {linha.classe}
                  </span>,
                  ...linha.celulas.map((c, i) => (
                    <span key={`${linha.classe}${i}`} className={cn("rounded-[5px]", c.cor)}>
                      {c.n}
                    </span>
                  )),
                ])}
              </div>
              <div className="mt-2 text-[10px] text-tinta-500">ABC por consumo · XYZ declarado</div>
            </div>

            <div className="rounded-[10px] border border-borda bg-branco px-3 py-2.5">
              <div className="text-[9px] font-semibold tracking-[0.1em] text-ouro-700">
                O QUE AVALIAR PRIMEIRO
              </div>
              <ul className="m-0 mt-1.5 flex list-none flex-col p-0">
                {FILA.map((item, i) => (
                  <li
                    key={item.nome}
                    className={cn(
                      "flex items-center gap-2 py-1.5",
                      i < FILA.length - 1 && "border-b border-borda",
                    )}
                  >
                    <span
                      className={cn(
                        "grid size-5 flex-none place-items-center rounded-[5px] text-[10px] font-semibold",
                        SELO_CLASSE[item.classe],
                      )}
                    >
                      {item.classe}
                    </span>
                    <span className="min-w-0 flex-1 text-[11px] leading-[14px]">
                      <b className="font-semibold">{item.nome}</b>
                      <br />
                      <span className="font-mono text-tinta-500">{item.codigo}</span>
                    </span>
                    <span
                      className={cn(
                        "rounded-pill px-2 py-0.5 text-[10px] font-semibold whitespace-nowrap",
                        item.cor,
                      )}
                    >
                      {item.selo}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </figure>
      <p className="m-0 text-right text-xs text-verde-100">
        Dados fictícios para apresentar a proposta do produto.
      </p>
    </div>
  );
}
