/** Regras e letras sem o mock (produção): cortes à vista, sem salvar. */
import { screen, within } from "@testing-library/react";

import type * as Config from "@/config/telasSemBackend";
import { reiniciarRegras } from "@/mocks/handlers/regras";
import { renderizarApp } from "../../../tests/utils/renderizar";

vi.mock("@/config/telasSemBackend", async (original) => ({
  ...(await original<typeof Config>()),
  edicaoDeRegrasDisponivel: () => false,
}));

beforeEach(() => reiniciarRegras());

it("mostra os cortes só para leitura, sem o botão de salvar", async () => {
  renderizarApp("/app/regras");
  await screen.findByRole("heading", { level: 2, name: "ABC por consumo" });
  const painel = screen.getByRole("tabpanel");
  expect(within(painel).getByLabelText("Classe A até")).toHaveAttribute("readonly");
  expect(within(painel).queryByRole("button", { name: "Salvar cortes" })).toBeNull();
  expect(painel).toHaveTextContent("Por enquanto, seu espaço usa os cortes do padrão Agro MRO.");
});
