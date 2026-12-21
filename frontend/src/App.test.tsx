import { render, screen } from "@testing-library/react";

import App from "@/App";

describe("App", () => {
  it("abre a landing na raiz", async () => {
    render(<App />);
    expect(
      await screen.findByRole("heading", { level: 1, name: /Cansado de planejar estoques/ }),
    ).toBeInTheDocument();
  });
});
