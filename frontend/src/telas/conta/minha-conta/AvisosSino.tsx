/**
 * Minha conta › Avisos no sino: quais alertas de Casos de controle avisam esta pessoa.
 * Cada caixa grava na hora (uma escrita por toque, sem barra de salvar: lei de Fitts, um toque só).
 * Ligado é o padrão. Desligar aqui vale só para você; a tela Casos de controle segue igual.
 * Avisos do plano e novidades do Agro MRO sempre aparecem (não há o que desligar).
 */
import { useQueryClient } from "@tanstack/react-query";

import { chaves } from "@/api/chaves";
import { usePreferenciasNotificacao, useSalvarPreferenciasNotificacao } from "@/api/hooks";
import { Esqueleto } from "@/componentes/Esqueleto";

import { Aviso } from "./Secoes";
import { mensagemDeEscrita } from "./textos";

export function AvisosSino() {
  const consulta = usePreferenciasNotificacao();
  const salvar = useSalvarPreferenciasNotificacao();
  const cliente = useQueryClient();

  if (consulta.isPending) {
    return (
      <div role="status" aria-label="Carregando os avisos">
        <Esqueleto className="h-40 w-full rounded-xl" />
      </div>
    );
  }
  if (consulta.isError) {
    return <Aviso tipo="erro">Não foi possível carregar os avisos. Atualize a página.</Aviso>;
  }
  return (
    <>
      <fieldset className="m-0 flex flex-col gap-1 border-0 p-0">
        <legend className="mb-2 p-0 text-corpo-m font-semibold text-tinta-900">
          Me avisar quando entrarem posições novas em:
        </legend>
        {consulta.data.casos.map((c) => (
          <label
            key={c.codigo}
            className="flex min-h-11 cursor-pointer items-center gap-3 text-corpo-m text-tinta-900"
          >
            <input
              type="checkbox"
              checked={c.ligado}
              disabled={salvar.isPending}
              onChange={(e) =>
                salvar.mutate(
                  { [c.codigo]: e.target.checked },
                  // Não sabemos se gravou: relê o que está no backend em vez de supor.
                  {
                    onError: () =>
                      void cliente.invalidateQueries({ queryKey: chaves.preferenciasNotificacao }),
                  },
                )
              }
              className="size-[22px] accent-verde-700"
            />
            {c.nome}
          </label>
        ))}
      </fieldset>
      <p className="m-0 text-corpo-s text-tinta-500">
        Os avisos de fatura, de vencimento da assinatura e as novidades do Agro MRO sempre aparecem
        no sino.
      </p>
      {salvar.isError && <Aviso tipo="erro">{mensagemDeEscrita(salvar.error)}</Aviso>}
    </>
  );
}
