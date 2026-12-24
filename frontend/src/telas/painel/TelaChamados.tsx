/**
 * Fila de atendimento: quem espera há mais tempo vem primeiro. Leis: Zeigarnik (a fila mostra o que
 * falta), Hick (três listas), Von Restorff (só o que passou do prazo ganha selo vermelho).
 */
import { ChevronRight, Clock, Inbox, TriangleAlert } from "lucide-react";
import { Link, useSearchParams } from "react-router";

import type { ChamadoDaFila, PaginaChamados } from "@/api/admin";
import { useFilaDeChamados } from "@/api/hooks/admin";
import type { EstadoChamado } from "@/api/tipos";
import { variantesBotao } from "@/componentes/Botao";
import { ChipFiltro } from "@/componentes/ChipFiltro";
import { EstadoVazio } from "@/componentes/EstadoVazio";
import { Destaque, FaixaConclusao } from "@/componentes/FaixaConclusao";
import { dataComHora, inteiro } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { Cabecalho, Consultada, lerPagina, nomeDoPlano, Paginas, Selo } from "@/telas/painel/comum";

const LISTAS: readonly { estado: EstadoChamado; rotulo: string; vazio: string }[] = [
  { estado: "aberto", rotulo: "Esperando resposta", vazio: "Ninguém espera resposta" },
  { estado: "respondido", rotulo: "Respondidos", vazio: "Nenhum chamado respondido em aberto" },
  { estado: "resolvido", rotulo: "Resolvidos", vazio: "Nenhum chamado resolvido ainda" },
];

const linkChamado = (id: number) => `/admin/chamados/${id}`;

/** "agora" vira frase; o resto já é uma medida ("2 dias"). */
const haQuanto = (espera: string) => (espera === "agora" ? "há menos de 1 min" : `há ${espera}`);

function Frase({ dados, primeiro }: { dados: PaginaChamados; primeiro?: ChamadoDaFila }) {
  const n = dados.totais.aberto;
  if (n === 0) return <>Ninguém espera resposta agora.</>;
  return (
    <>
      <Destaque>
        {inteiro(n)} {n === 1 ? "chamado espera" : "chamados esperam"} resposta
      </Destaque>
      {primeiro?.espera && (
        <>
          . {n === 1 ? "Está" : "O mais antigo está"} na fila{" "}
          <Destaque>{haQuanto(primeiro.espera)}</Destaque>
        </>
      )}
      .
    </>
  );
}

function Linha({ c }: { c: ChamadoDaFila }) {
  return (
    <li className="border-t border-borda first:border-t-0">
      <Link
        to={linkChamado(c.id)}
        className="flex items-center gap-3 px-5 py-4 no-underline hover:bg-verde-50 sm:px-esp-24"
      >
        <span className="flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:items-center sm:gap-6">
          <span className="min-w-0 flex-1">
            <span className="block text-corpo-m font-semibold [overflow-wrap:anywhere] text-tinta-900">
              {c.titulo}
            </span>
            <span className="mt-1 block text-corpo-s text-tinta-600">
              {c.pessoa} · {nomeDoPlano(c.plano)} · {c.assunto}
            </span>
          </span>
          <span className="flex flex-wrap items-center gap-2">
            {c.fora_do_prazo && (
              <Selo icone={TriangleAlert} tom="ruim" texto="Passou de 1 dia útil" />
            )}
            {c.espera ? (
              <Selo
                icone={Clock}
                tom={c.fora_do_prazo ? "neutro" : "aviso"}
                texto={`Espera ${haQuanto(c.espera)}`}
              />
            ) : (
              <span className="text-corpo-s text-tinta-500">{dataComHora(c.atualizado_em)}</span>
            )}
          </span>
        </span>
        <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-tinta-500" />
      </Link>
    </li>
  );
}

export function TelaChamados() {
  const [busca, setBusca] = useSearchParams();
  const lista = LISTAS.find((l) => l.estado === busca.get("lista")) ?? LISTAS[0]!;
  const consulta = useFilaDeChamados(lista.estado, lerPagina(busca.get("pagina")));
  return (
    <>
      <Cabecalho titulo="Chamados" contexto="Quem espera há mais tempo vem primeiro." />
      <Consultada consulta={consulta} oQue="os chamados">
        {(dados) => {
          const primeiro = lista.estado === "aberto" ? dados.itens[0] : undefined;
          return (
            <>
              <FaixaConclusao
                frase={<Frase dados={dados} primeiro={primeiro} />}
                acao={
                  primeiro && (
                    <Link
                      to={linkChamado(primeiro.id)}
                      className={cn(variantesBotao({ variant: "secundario" }), "no-underline")}
                    >
                      Atender o próximo
                    </Link>
                  )
                }
              />
              <div role="group" aria-label="Listas de chamados" className="flex flex-wrap gap-2">
                {LISTAS.map((l) => (
                  <ChipFiltro
                    key={l.estado}
                    rotulo={l.rotulo}
                    contagem={dados.totais[l.estado]}
                    ativo={l === lista}
                    aoAlternar={() => setBusca(l === LISTAS[0] ? {} : { lista: l.estado })}
                  />
                ))}
              </div>
              {dados.itens.length === 0 ? (
                <EstadoVazio icone={Inbox} titulo={lista.vazio} />
              ) : (
                <ul
                  aria-label={lista.rotulo}
                  aria-busy={consulta.isPlaceholderData || undefined}
                  className="m-0 list-none overflow-hidden rounded-xl border border-borda bg-branco p-0"
                >
                  {dados.itens.map((c) => (
                    <Linha key={c.id} c={c} />
                  ))}
                </ul>
              )}
              <Paginas
                pagina={dados.pagina}
                paginas={dados.paginas}
                aoMudar={(p) => setBusca({ lista: lista.estado, pagina: String(p) })}
              />
            </>
          );
        }}
      </Consultada>
    </>
  );
}
