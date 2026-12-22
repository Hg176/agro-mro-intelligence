/**
 * "Como funciona": a jornada em 5 etapas do HTML do Sander (21/12/2026). Cada etapa abre a
 * orientação e um exemplo ilustrativo. Nada aqui chama a API ou calcula.
 * Leis de UX: Conectividade uniforme (etapas ligadas por linha), Zeigarnik (etapa atual em
 * destaque), Proximidade (orientação logo abaixo do mapa).
 */
import {
  Check,
  ClipboardCheck,
  FileOutput,
  Search,
  SlidersHorizontal,
  Sparkles,
  Upload,
  type LucideIcon,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

import { BarraTempo, useAutoAvanco } from "./AutoAvanco";
import { Revelar } from "./Revelar";

function LinhaExemplo({ titulo, nota }: { titulo: string; nota: string }) {
  return (
    <li className="flex items-center justify-between rounded-sm border border-borda bg-branco px-3 py-2.5 text-corpo-s">
      <span>{titulo}</span>
      <span className="text-[11px] text-tinta-500">{nota}</span>
    </li>
  );
}

type Etapa = {
  icone: LucideIcon;
  titulo: string;
  resumo: string;
  orientacao: string;
  texto: string;
  conferir: string;
  exemplo: ReactNode;
};

const ETAPAS: Etapa[] = [
  {
    icone: Upload,
    titulo: "Carregue suas planilhas",
    resumo: "Dados Mestres, Movimentos e, quando houver, Pedidos em Aberto.",
    orientacao: "Organize o ponto de partida",
    texto:
      "Comece pelos Dados Mestres e depois envie os Movimentos. Pedidos em Aberto complementam a análise. Confira o mapeamento das colunas e a prévia de cada carga.",
    conferir: "Confira a prévia antes de confirmar.",
    exemplo: (
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        <LinhaExemplo titulo="Dados Mestres" nota="01" />
        <LinhaExemplo titulo="Movimentos" nota="02" />
        <LinhaExemplo titulo="Pedidos em Aberto" nota="Opcional" />
      </ul>
    ),
  },
  {
    icone: ClipboardCheck,
    titulo: "Corrija as pendências",
    resumo: "Veja o que falta e quais análises dependem da correção.",
    orientacao: "Entenda o que impede o cálculo",
    texto:
      "A Saúde dos Dados aponta campos ausentes e os indicadores afetados. No exemplo, um sensor está sem preço médio. Revise o campo e reimporte a planilha corrigida.",
    conferir: "Valide a informação na fonte antes de preencher.",
    exemplo: (
      <div className="rounded-sm border border-borda bg-branco p-3 text-corpo-s">
        <p className="m-0 text-[11px] font-semibold tracking-[0.1em] text-ouro-700">
          SAÚDE DOS DADOS · EXEMPLO
        </p>
        <p className="m-0 mt-2 flex items-center justify-between gap-2">
          <b className="font-semibold">Sensor</b>
          <span className="rounded-pill bg-status-alerta-bg px-2 py-0.5 text-xs text-status-alerta-texto">
            Preço médio ausente
          </span>
        </p>
        <p className="m-0 mt-1 text-xs text-tinta-600">Revisar o preço na fonte e reimportar.</p>
      </div>
    ),
  },
  {
    icone: Search,
    titulo: "Encontre a prioridade",
    resumo: "Dos sinais da visão geral à lista de materiais por local.",
    orientacao: "Escolha por onde começar",
    texto:
      "Use os sinais da Visão Geral para revisar saldo negativo, reposição indicada ou posições acima do máximo. Aprofunde a análise do material e do local antes de decidir.",
    conferir: "Abra a ficha e confira o contexto do sinal.",
    exemplo: (
      <ul className="m-0 flex list-none flex-wrap gap-2 p-0 text-xs font-semibold">
        <li className="rounded-pill bg-status-ruptura-bg px-3 py-1.5 text-status-ruptura-texto">
          Saldo negativo
        </li>
        <li className="rounded-pill bg-status-alerta-bg px-3 py-1.5 text-status-alerta-texto">
          Reposição indicada
        </li>
        <li className="rounded-pill bg-status-parado-bg px-3 py-1.5 text-status-parado">
          Acima do máximo
        </li>
      </ul>
    ),
  },
  {
    icone: SlidersHorizontal,
    titulo: "Abra a ficha e simule",
    resumo: "Compare parâmetros e perfis com o histórico do próprio item.",
    orientacao: "Explore uma alternativa com contexto",
    texto:
      "Na ficha, consulte histórico, fotos, parâmetros e pedidos em aberto. Teste outro nível de serviço e compare os perfis. Pedidos ficam visíveis sem serem somados ao saldo.",
    conferir: "Compare os resultados e registre suas premissas.",
    exemplo: (
      <div className="rounded-sm border border-borda bg-branco p-3">
        <p className="m-0 text-[11px] font-semibold tracking-[0.1em] text-ouro-700">
          FICHA DO MATERIAL · EXEMPLO
        </p>
        <div className="mt-2 grid grid-cols-2 gap-2 tabular-nums">
          <div>
            <div className="text-xs text-tinta-500">Saldo</div>
            <div className="font-display text-xl font-bold">2 un</div>
          </div>
          <div>
            <div className="text-xs text-tinta-500">Pedidos em aberto</div>
            <div className="font-display text-xl font-bold">30 un</div>
          </div>
        </div>
        <p className="m-0 mt-2 text-xs text-tinta-600">
          Saldo e pedidos apresentados separadamente.
        </p>
      </div>
    ),
  },
  {
    icone: FileOutput,
    titulo: "Valide e exporte",
    resumo: "Justifique a escolha e leve os valores propostos para o Excel.",
    orientacao: "Transforme a análise em uma proposta",
    texto:
      "Leve o cenário escolhido ao Planejamento, registre sua justificativa e exporte os valores atuais e propostos. A aplicação da mudança no ERP acontece em uma etapa posterior.",
    conferir: "Revise e aprove a proposta antes de aplicá-la.",
    exemplo: (
      <table className="w-full border-collapse rounded-sm bg-branco text-corpo-s tabular-nums">
        <caption className="pb-2 text-left text-[11px] font-semibold tracking-[0.1em] text-ouro-700">
          PROPOSTA ILUSTRATIVA · UNIDADES
        </caption>
        <thead>
          <tr className="text-left text-xs text-tinta-500">
            <th scope="col" className="px-3 py-1.5 font-medium">
              Parâmetro
            </th>
            <th scope="col" className="px-3 py-1.5 text-right font-medium">
              Atual
            </th>
            <th scope="col" className="px-3 py-1.5 text-right font-medium">
              Proposto
            </th>
          </tr>
        </thead>
        <tbody>
          {[
            ["Segurança", "3", "6"],
            ["Ponto de pedido", "10", "13"],
            ["Máximo", "13", "19"],
          ].map(([nome, atual, proposto]) => (
            <tr key={nome} className="border-t border-borda">
              <th scope="row" className="px-3 py-1.5 text-left font-normal">
                {nome}
              </th>
              <td className="px-3 text-right text-tinta-600">{atual}</td>
              <td className="px-3 text-right font-semibold text-verde-700">{proposto}</td>
            </tr>
          ))}
        </tbody>
      </table>
    ),
  },
];

export function SecaoJornada() {
  const [atual, setAtual] = useState(0);
  const { marcarArea, marcarPainel, ...auto } = useAutoAvanco(atual, ETAPAS.length, setAtual);
  const etapa = ETAPAS[atual] ?? ETAPAS[0]!;
  return (
    <section
      id="como-funciona"
      aria-labelledby="como-t"
      className="mx-auto max-w-[1280px] scroll-mt-20 px-6 py-20 lg:px-20"
    >
      <Revelar className="grid items-end gap-6 lg:grid-cols-2">
        <div>
          <p className="m-0 text-rotulo text-ouro-700">COMO FUNCIONA</p>
          <h2
            id="como-t"
            className="m-0 mt-3 font-display text-[32px] leading-[40px] font-bold tracking-[-0.025em] sm:text-display-l sm:leading-[52px]"
          >
            Uma trilha guiada. <span className="block text-tinta-600">A decisão continua sua.</span>
          </h2>
        </div>
        <p className="m-0 max-w-[520px] text-corpo-m text-tinta-600">
          Do primeiro arquivo à proposta de reposição. Explore cada etapa e veja como transformar
          dados em uma decisão fundamentada.
        </p>
      </Revelar>

      <div ref={marcarArea}>
        <Revelar atraso={100} className="mt-10 rounded-xl bg-verde-900 px-6 pt-5 text-branco">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-verde-300">
            <span className="flex items-center gap-2 font-semibold tracking-[0.13em]">
              <span aria-hidden="true" className="size-1.5 rounded-full bg-ouro-300" />
              SUA JORNADA DE PLANEJAMENTO
            </span>
            <span>Selecione uma etapa</span>
          </div>
          <ol className="relative m-0 mt-6 grid list-none gap-2 p-0 md:grid-cols-5 md:gap-4">
            <span
              aria-hidden="true"
              className="absolute top-[22px] right-[10%] left-[10%] hidden border-t border-dashed border-verde-300/40 md:block"
            />
            {ETAPAS.map((e, i) => {
              const ativa = i === atual;
              const Icone = e.icone;
              return (
                <li key={e.titulo} className="relative">
                  <button
                    type="button"
                    aria-expanded={ativa}
                    aria-controls="jornada-detalhe"
                    onClick={() => auto.escolher(i)}
                    className="group relative flex w-full cursor-pointer items-start gap-4 rounded-lg bg-transparent p-2 text-left text-branco md:flex-col md:gap-0 md:pb-5"
                  >
                    <span
                      className={cn(
                        "grid size-11 flex-none place-items-center rounded-lg border text-xs font-semibold transition-all duration-300 motion-reduce:transition-none md:mb-4",
                        ativa
                          ? "scale-105 border-ouro-300 bg-ouro-300 text-verde-950"
                          : "border-verde-300/60 bg-verde-800 group-hover:border-ouro-300/70",
                      )}
                    >
                      {ativa ? <Icone aria-hidden="true" className="size-[18px]" /> : `0${i + 1}`}
                    </span>
                    <span>
                      <span
                        className={cn(
                          "block text-[14px] leading-5 font-semibold transition-colors",
                          ativa && "text-ouro-300",
                        )}
                      >
                        {e.titulo}
                      </span>
                      <span className="mt-1.5 block max-w-[200px] text-xs leading-[18px] text-verde-100/80">
                        {e.resumo}
                      </span>
                    </span>
                    {ativa && auto.ligado && (
                      <BarraTempo
                        key={atual}
                        duracaoMs={auto.duracaoMs}
                        rodando={auto.rodando}
                        aoTerminar={auto.avancar}
                        cor="bg-ouro-300"
                        className="inset-x-2 bottom-1 h-0.5 bg-verde-800"
                      />
                    )}
                  </button>
                </li>
              );
            })}
          </ol>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3 border-t border-verde-800 py-4 text-xs text-verde-100">
            <span className="flex items-center gap-3">
              <span className="grid size-8 place-items-center rounded-full border border-verde-300/40">
                <Sparkles aria-hidden="true" className="size-4 text-ouro-300" />
              </span>
              <span>
                <b className="block font-semibold text-branco">Assistente de análise</b>
                Conceito de apoio por IA
              </span>
            </span>
            <span>Contexto para entender. Critério para decidir.</span>
          </div>
        </Revelar>

        <div
          id="jornada-detalhe"
          ref={marcarPainel}
          key={atual}
          className="mt-4 grid gap-6 rounded-xl border border-borda bg-creme-100 p-6 motion-safe:animate-entrada md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]"
        >
          <div>
            <p className="m-0 text-[11px] font-semibold tracking-[0.1em] text-ouro-700">
              ETAPA 0{atual + 1} · ORIENTAÇÃO
            </p>
            <h3 className="m-0 mt-2 font-display text-titulo-s font-bold">{etapa.orientacao}</h3>
            <p className="m-0 mt-2 text-corpo-s text-tinta-600">{etapa.texto}</p>
            <p className="m-0 mt-3 flex items-center gap-2 text-corpo-s font-semibold text-verde-800">
              <Check aria-hidden="true" className="size-4 text-verde-700" />
              {etapa.conferir}
            </p>
          </div>
          <div>{etapa.exemplo}</div>
        </div>
      </div>
      <p className="m-0 mt-3 text-[11px] leading-4 text-tinta-600">
        Demonstração interativa com orientações e dados ilustrativos. O assistente desta prévia não
        está conectado a uma IA. A disponibilidade das análises depende da base e dos parâmetros.
        Simular não altera o ERP.
      </p>
    </section>
  );
}
