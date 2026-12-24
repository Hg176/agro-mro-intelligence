/** Registro: quem da equipe abriu ou mudou o quê. Guardado por 1 ano; ninguém apaga pela tela. */
import { ScrollText } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { AcaoEquipe, PaginaRegistro } from "@/api/admin";
import { useRegistro } from "@/api/hooks/admin";
import { EstadoVazio } from "@/componentes/EstadoVazio";
import { dataComHora } from "@/lib/formato";
import { Cabecalho, Cartao, Consultada, LinkCliente, Linhas, Paginas } from "@/telas/painel/comum";

type Item = PaginaRegistro["itens"][number];

const ACOES: Record<AcaoEquipe, (r: Item) => string> = {
  entrou: () => "abriu o painel",
  saiu: () => "fechou o painel",
  viu_chamados: () => "viu a fila de chamados",
  viu_chamado: (r) => `leu o chamado ${r.item_id}`,
  respondeu_chamado: (r) => `respondeu o chamado ${r.item_id}`,
  resolveu_chamado: (r) => `resolveu o chamado ${r.item_id}`,
  viu_clientes: () => "viu a lista de clientes",
  viu_cliente: () => "abriu a ficha",
  desbloqueou_conta: () => "desbloqueou a conta",
  cancelou_exclusao: () => "cancelou a exclusão",
  viu_cobranca: () => "viu a cobrança",
  publicou_novidade: (r) => `publicou a novidade ${r.item_id}`,
  removeu_novidade: (r) => `tirou do sino a novidade ${r.item_id}`,
  viu_uso: () => "viu o uso do sistema",
};

function deQuem(r: Item): ReactNode {
  if (r.conta_id === null) return null;
  if (r.conta_nome === null) return ` (conta ${r.conta_id}, já apagada)`;
  return (
    <>
      {" de "}
      <LinkCliente id={r.conta_id} nome={r.conta_nome} />
    </>
  );
}

export function TelaRegistro() {
  const [pagina, setPagina] = useState(1);
  return (
    <>
      <Cabecalho
        titulo="Registro"
        contexto="Quem da equipe abriu ou mudou o quê. Fica guardado por 1 ano."
      />
      <Consultada consulta={useRegistro(pagina)} oQue="o registro">
        {(dados) =>
          dados.itens.length === 0 ? (
            <EstadoVazio icone={ScrollText} titulo="Nada registrado ainda" />
          ) : (
            <>
              <Cartao titulo="Últimas ações" apoio="Da mais nova para a mais antiga.">
                <Linhas rotulo="Registro">
                  {dados.itens.map((r) => (
                    <li key={r.id} className="py-3 text-corpo-m text-tinta-900">
                      <b className="font-semibold">{r.quem}</b> {ACOES[r.acao](r)}
                      {deQuem(r)}
                      <span className="block text-corpo-s text-tinta-600">{dataComHora(r.em)}</span>
                    </li>
                  ))}
                </Linhas>
              </Cartao>
              <Paginas pagina={dados.pagina} paginas={dados.paginas} aoMudar={setPagina} />
            </>
          )
        }
      </Consultada>
    </>
  );
}
