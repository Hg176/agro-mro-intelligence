/**
 * Respostas rápidas: as dúvidas mais prováveis, cada uma com o link da tela que resolve (Pareto).
 * Os textos descrevem o que o sistema já faz; mudou a regra, mude aqui.
 */
import { ChevronDown, ChevronRight } from "lucide-react";
import { Link } from "react-router";

import { useSessao } from "@/sessao/contexto";

type Resposta = { pergunta: string; texto: string; link: string; rotulo: string };

const RESPOSTAS: Resposta[] = [
  {
    pergunta: "Por onde começo a importar?",
    texto:
      "Primeiro os Dados mestres, depois os Movimentos. Aceitamos .xlsx, .csv e .txt de até 15 MB, e nada é gravado antes de você conferir a prévia e confirmar.",
    link: "/app/importar",
    rotulo: "Abrir Importar dados",
  },
  {
    pergunta: "Por que alguns números aparecem como NC?",
    texto:
      "NC é “não calculável”: faltou um dado para a conta, e o sistema mostra isso em vez de inventar um zero. A Saúde dos dados lista o que falta em cada posição.",
    link: "/app/saude-dados",
    rotulo: "Ver o que falta",
  },
  {
    pergunta: "Importei agora e a Visão geral ainda não mudou. E então?",
    texto:
      "Depois de cada importação o cálculo roda em segundo plano. Com muitas posições, pode levar alguns minutos. A tela se atualiza quando ele termina.",
    link: "/app/visao-geral",
    rotulo: "Abrir a Visão geral",
  },
  {
    pergunta: "O sistema muda alguma coisa no meu ERP?",
    texto:
      "Não. Você valida as propostas no Planejamento, baixa o Excel de mudanças e aplica no seu ERP.",
    link: "/app/planejamento",
    rotulo: "Abrir o Planejamento",
  },
  {
    pergunta: "Por que minha conta está só para consulta?",
    texto:
      "Isso acontece quando há fatura vencida ou a assinatura terminou. Seus dados continuam guardados, e a edição volta quando o pagamento é confirmado.",
    link: "/app/plano",
    rotulo: "Ver Seu plano",
  },
  {
    pergunta: "Como troco a senha ou baixo meus dados?",
    texto:
      "Em Minha conta você troca a senha, vê os aparelhos conectados e baixa uma cópia dos seus dados.",
    link: "/app/conta",
    rotulo: "Abrir Minha conta",
  },
];

/** Conta bloqueada só abre estas telas: as outras respostas levariam a um link que não abre. */
const COM_A_CONTA_BLOQUEADA = ["/app/plano", "/app/conta"];

export function RespostasRapidas() {
  const { plano } = useSessao();
  const lista =
    plano.estado === "bloqueado"
      ? RESPOSTAS.filter((r) => COM_A_CONTA_BLOQUEADA.includes(r.link))
      : RESPOSTAS;
  return (
    <section aria-labelledby="t-respostas">
      <h2 id="t-respostas" className="m-0 font-display text-titulo-secao text-tinta-900">
        Respostas rápidas
      </h2>
      <div className="mt-3 grid grid-cols-1 items-start gap-3 lg:grid-cols-2">
        {lista.map((r) => (
          <details key={r.pergunta} className="group rounded-xl border border-borda bg-branco">
            <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 rounded-xl px-5 py-3 text-corpo-m font-semibold text-tinta-900 hover:bg-verde-50 [&::-webkit-details-marker]:hidden">
              <span className="min-w-0 flex-1">{r.pergunta}</span>
              <ChevronDown
                aria-hidden="true"
                className="size-5 shrink-0 text-tinta-500 group-open:rotate-180 motion-safe:transition-transform"
              />
            </summary>
            <div className="px-5 pb-3">
              <p className="m-0 text-corpo-m text-tinta-600">{r.texto}</p>
              <Link
                to={r.link}
                className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-verde-700 hover:underline"
              >
                {r.rotulo}
                <ChevronRight aria-hidden="true" className="size-4" />
              </Link>
            </div>
          </details>
        ))}
      </div>
    </section>
  );
}
