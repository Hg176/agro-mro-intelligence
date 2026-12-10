/** Passo Concluído: aviso das linhas ignoradas na demonstração (regra do Sander, 10/12/2026). */
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";

import type { ResumoCarga } from "@/api/tipos";

import { PassoConcluido } from "./PassoConcluido";

const BASE: ResumoCarga = {
  posicoes: 10,
  locais: 1,
  nomes_locais: ["1001"],
  valor_estoque: null,
  sem_preco: 0,
};

function mostrar(resumo: ResumoCarga) {
  render(
    <MemoryRouter>
      <PassoConcluido dataset="movements" resumo={resumo} aoImportarMovimentos={null} />
    </MemoryRouter>,
  );
}

describe("PassoConcluido", () => {
  it("avisa quantas linhas ficaram fora da demonstração", () => {
    mostrar({ ...BASE, ignoradas_demonstracao: 98000 });
    expect(screen.getByRole("note")).toHaveTextContent(
      "98.000 linhas de itens fora da sua demonstração foram ignoradas.",
    );
  });

  it("sem linhas ignoradas, não mostra o aviso", () => {
    mostrar(BASE);
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });
});
