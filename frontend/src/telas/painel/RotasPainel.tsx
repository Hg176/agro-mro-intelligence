/** Rotas do painel da equipe (/admin). Um pedaço só do build, que o cliente nunca baixa. */
import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router";

import { ComTitulo } from "@/rotas/TituloDaAba";
import { GuardaPainel, TelaConfirmarAcesso } from "@/telas/painel/Acesso";
import { TelaChamado } from "@/telas/painel/TelaChamado";
import { TelaChamados } from "@/telas/painel/TelaChamados";
import { TelaCliente } from "@/telas/painel/TelaCliente";
import { TelaClientes } from "@/telas/painel/TelaClientes";
import { TelaCobranca } from "@/telas/painel/TelaCobranca";
import { TelaNovidades } from "@/telas/painel/TelaNovidades";
import { TelaNumeros } from "@/telas/painel/TelaNumeros";
import { TelaRegistro } from "@/telas/painel/TelaRegistro";
import { TelaSaude } from "@/telas/painel/TelaSaude";
import { TelaUso } from "@/telas/painel/TelaUso";
import { NaoEncontrada } from "@/telas/provisorias";

const TELAS: readonly [caminho: string, titulo: string, tela: ReactNode][] = [
  ["chamados", "Chamados", <TelaChamados />],
  ["chamados/:id", "Chamado", <TelaChamado />],
  ["clientes", "Clientes", <TelaClientes />],
  ["clientes/:id", "Cliente", <TelaCliente />],
  ["cobranca", "Cobrança", <TelaCobranca />],
  ["saude", "Saúde do sistema", <TelaSaude />],
  ["numeros", "Números do negócio", <TelaNumeros />],
  ["uso", "Uso do sistema", <TelaUso />],
  ["novidades", "Novidades", <TelaNovidades />],
  ["registro", "Registro", <TelaRegistro />],
  ["*", "Página não encontrada", <NaoEncontrada dentroDoApp />],
];

export default function RotasPainel() {
  return (
    <Routes>
      <Route
        path="confirmar"
        element={
          <ComTitulo titulo="Abrir o painel da equipe">
            <TelaConfirmarAcesso />
          </ComTitulo>
        }
      />
      {/* Fora da guarda: quem abre /admin sem sessão volta do login para a fila, não para o sistema. */}
      <Route index element={<Navigate to="/admin/chamados" replace />} />
      <Route element={<GuardaPainel />}>
        {TELAS.map(([caminho, titulo, tela]) => (
          <Route
            key={caminho}
            path={caminho}
            element={<ComTitulo titulo={`${titulo} · Painel`}>{tela}</ComTitulo>}
          />
        ))}
      </Route>
    </Routes>
  );
}
