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
  it("pedidos em aberto: pedidos, posições, valor e atrasados vindos da API", () => {
    render(
      <MemoryRouter>
        <PassoConcluido
          dataset="pipeline"
          resumo={{
            ...BASE,
            posicoes: 2,
            pedidos: 3,
            valor_pedidos: "1250" as ResumoCarga["valor_estoque"],
            pedidos_sem_valor: 1,
            pedidos_atrasados: 0,
            ignoradas_sem_md: 2,
          }}
          aoImportarMovimentos={null}
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole("heading", { name: "3 pedidos em 2 posições" })).toBeInTheDocument();
    expect(screen.getByText("0 atrasados")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(
      "2 linhas de itens que não estão nos dados mestres foram ignoradas.",
    );
    expect(screen.getByText(/não entram no saldo nem no cálculo/)).toBeInTheDocument();
  });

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
