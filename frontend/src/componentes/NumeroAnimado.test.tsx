import { render, screen } from "@testing-library/react";

import { NumeroAnimado } from "@/componentes/NumeroAnimado";
import { escrever, separar } from "@/lib/contagem";

describe("NumeroAnimado", () => {
  it("no fim da contagem o texto é igual ao da API", () => {
    for (const texto of ["R$ 2,4 mi", "156 · 520", "R$ 1.234.567,89", "23", "17% do valor", "—"]) {
      expect(escrever(separar(texto), 1)).toBe(texto);
    }
  });

  it("no meio da contagem mantém casas decimais, milhar e o texto em volta", () => {
    expect(escrever(separar("R$ 2,4 mi"), 0.5)).toBe("R$ 1,2 mi");
    expect(escrever(separar("1.000 itens"), 0.5)).toBe("500 itens");
    expect(escrever(separar("156 · 520"), 0)).toBe("0 · 0");
  });

  it("sem animação (reduzir movimento ou jsdom) mostra o valor final direto", () => {
    render(<NumeroAnimado texto="R$ 412 mil" />);
    expect(screen.getByText("R$ 412 mil")).toBeInTheDocument();
  });
});
