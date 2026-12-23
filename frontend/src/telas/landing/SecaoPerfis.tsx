/**
 * "Onde seu estoque MRO pode melhorar?" (HTML do Sander, 21/12/2026): a mesma posição lida por
 * quatro perfis. Valores fixos do exemplo dele (sem motor, sem conta no front).
 * Leis de UX: Hick (4 opções), Proximidade (a leitura colada à tabela), Von Restorff (linha
 * escolhida destacada).
 */
import { Check } from "lucide-react";
import { useState } from "react";

import { variantesBotao } from "@/componentes/Botao";
import { cn } from "@/lib/utils";

import { BarraTempo, useAutoAvanco } from "./AutoAvanco";
import { Revelar } from "./Revelar";

const PERFIS = [
  {
    nome: "Motor Agro MRO",
    es: "3",
    pp: "3",
    em: "6",
    leitura: "Dentro dos limites",
    alerta: false,
    explicacao:
      "O saldo de 5 unidades está entre o ponto de pedido de 3 e o máximo de 6. Esta é a leitura do Motor Agro MRO neste exemplo.",
  },
  {
    nome: "Conservador",
    es: "2",
    pp: "3",
    em: "5",
    leitura: "Dentro dos limites",
    alerta: false,
    explicacao:
      "O saldo de 5 unidades coincide com o máximo de 5 no perfil Conservador. Compare com as outras leituras antes de escolher uma política.",
  },
  {
    nome: "Maior proteção",
    es: "3",
    pp: "4",
    em: "7",
    leitura: "Dentro dos limites",
    alerta: false,
    explicacao:
      "Com maior proteção, o ponto de pedido é 4 e o máximo é 7. O mesmo saldo de 5 unidades permanece dentro desses limites.",
  },
  {
    nome: "Com risco",
    es: "1",
    pp: "2",
    em: "3",
    leitura: "Acima do máximo",
    alerta: true,
    explicacao:
      "O máximo deste perfil é 3 unidades. O mesmo saldo de 5 unidades fica 2 acima desse limite. A mudança de leitura depende do cenário escolhido.",
  },
] as const;

const BENEFICIOS = [
  "Identifique o que precisa de atenção.",
  "Teste alternativas com o histórico do item.",
  "Decida com o contexto de cada local.",
];

export function SecaoPerfis() {
  const [escolhido, setEscolhido] = useState(0);
  const { marcarArea, marcarPainel, ...auto } = useAutoAvanco(
    escolhido,
    PERFIS.length,
    setEscolhido,
  );
  return (
    <section
      id="oportunidades"
      aria-labelledby="perfis-t"
      className="scroll-mt-20 border-y border-borda bg-verde-50"
    >
      <div className="mx-auto grid max-w-[1280px] grid-cols-1 items-center gap-12 px-6 py-20 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:px-20">
        <Revelar>
          <p className="m-0 text-rotulo text-ouro-700">CHEGA DE PROMESSAS. VEJA NA PRÁTICA.</p>
          <h2
            id="perfis-t"
            className="m-0 mt-3 font-display text-[32px] leading-[40px] font-bold tracking-[-0.025em] sm:text-display-l sm:leading-[52px]"
          >
            Onde seu estoque MRO <span className="block text-tinta-600">pode melhorar?</span>
          </h2>
          <p className="m-0 mt-4 max-w-[520px] text-corpo-m text-tinta-600">
            O mesmo material pode pedir decisões diferentes. Compare os cenários e entenda como cada
            escolha muda os parâmetros de reposição.
          </p>
          <ul className="m-0 mt-6 flex list-none flex-col gap-2 p-0 text-corpo-s text-tinta-900">
            {BENEFICIOS.map((b) => (
              <li key={b} className="flex items-center gap-2.5">
                <Check aria-hidden="true" className="size-4 text-verde-700" />
                {b}
              </li>
            ))}
          </ul>
          <a href="#como-funciona" className={cn(variantesBotao({ size: "grande" }), "mt-8")}>
            Veja como funciona
          </a>
        </Revelar>

        <Revelar atraso={150} className="min-w-0">
          <div ref={marcarArea}>
            <figure
              aria-label="Uma posição de estoque, quatro leituras (exemplo ilustrativo)"
              className="m-0 overflow-hidden rounded-xl border border-borda bg-branco"
            >
              <div className="bg-verde-900 px-6 py-5 text-branco">
                <p className="m-0 text-rotulo text-verde-300">
                  UMA POSIÇÃO DE ESTOQUE · QUATRO LEITURAS
                </p>
                <p className="m-0 mt-2 font-display text-titulo-m">
                  O mesmo saldo. Novas perspectivas.
                </p>
                <div className="mt-3 flex flex-wrap gap-x-8 gap-y-1 text-corpo-s text-verde-100">
                  <span>
                    Saldo oficial{" "}
                    <b className="ml-1 font-display text-lg font-bold text-ouro-300">5 un</b>
                  </span>
                  <span>
                    Nível de serviço simulado{" "}
                    <b className="ml-1 font-display text-lg font-bold text-ouro-300">95%</b>
                  </span>
                </div>
              </div>
              <div className="p-5">
                <p className="m-0 text-corpo-s text-tinta-600">
                  Selecione um perfil e compare os parâmetros.
                </p>
                <div className="relative mt-3 overflow-x-auto">
                  <table className="w-full border-collapse text-corpo-s tabular-nums">
                    <thead>
                      <tr className="text-left text-xs text-tinta-500">
                        <th scope="col" className="px-3 py-2 font-medium">
                          Perfil
                        </th>
                        <th scope="col" className="px-3 py-2 text-center font-medium">
                          <abbr title="Estoque de segurança">ES</abbr>
                        </th>
                        <th scope="col" className="px-3 py-2 text-center font-medium">
                          <abbr title="Ponto de pedido">PP</abbr>
                        </th>
                        <th scope="col" className="px-3 py-2 text-center font-medium">
                          <abbr title="Estoque máximo">EM</abbr>
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Leitura do saldo
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {PERFIS.map((p, i) => {
                        const ativo = escolhido === i;
                        return (
                          <tr
                            key={p.nome}
                            className={cn(
                              "border-t border-borda transition-colors duration-300 motion-reduce:transition-none",
                              ativo ? "bg-verde-50 shadow-[inset_3px_0_0_var(--verde-700)]" : "",
                            )}
                          >
                            <th scope="row" className="px-3 py-1 text-left font-normal">
                              <button
                                type="button"
                                aria-pressed={ativo}
                                onClick={() => auto.escolher(i)}
                                className={cn(
                                  "relative min-h-11 cursor-pointer bg-transparent text-left font-semibold text-verde-800 underline decoration-verde-100 underline-offset-4 hover:decoration-verde-700",
                                  ativo && "decoration-verde-700",
                                )}
                              >
                                {p.nome}
                                {ativo && auto.ligado && (
                                  <BarraTempo
                                    key={escolhido}
                                    duracaoMs={auto.duracaoMs}
                                    rodando={auto.rodando}
                                    aoTerminar={auto.avancar}
                                    className="inset-x-0 bottom-0.5 h-0.5 bg-verde-100"
                                  />
                                )}
                              </button>
                            </th>
                            <td className="px-3 text-center text-[15px]">{p.es}</td>
                            <td className="px-3 text-center text-[15px]">{p.pp}</td>
                            <td className="px-3 text-center text-[15px]">{p.em}</td>
                            <td className="px-3">
                              <span
                                className={cn(
                                  "inline-block rounded-sm px-2 py-1 text-xs whitespace-nowrap",
                                  p.alerta
                                    ? "bg-status-alerta-bg text-status-alerta-texto"
                                    : "bg-verde-50 text-verde-700",
                                )}
                              >
                                {p.leitura}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <p
                  key={escolhido}
                  ref={marcarPainel}
                  aria-live="polite"
                  className="m-0 mt-4 border-l-2 border-verde-700 pl-4 text-corpo-s text-tinta-900 motion-safe:animate-aparecer"
                >
                  {(PERFIS[escolhido] ?? PERFIS[0]).explicacao}
                </p>
                <p className="m-0 mt-4 text-[11px] leading-4 text-tinta-500">
                  Exemplo ilustrativo. ES = estoque de segurança; PP = ponto de pedido; EM = estoque
                  máximo. Valores em unidades, sem execução do motor nesta prévia.
                </p>
              </div>
            </figure>
          </div>
        </Revelar>
      </div>
    </section>
  );
}
