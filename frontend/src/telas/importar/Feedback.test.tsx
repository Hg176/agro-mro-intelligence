/** Feedback visual da importação: envio animado (planilha, barra, linhas), "Lendo a planilha…" e etapas da confirmação. */
import { act, render, screen, within } from "@testing-library/react";

import {
  Carregando,
  DEMORANDO_MS,
  EtapasConfirmacao,
  ProgressoEnvio,
  SEM_SINAL_MS,
} from "./Feedback";

describe("ProgressoEnvio", () => {
  afterEach(() => vi.useRealTimers());

  it("mostra a % real do envio numa barra acessível", () => {
    render(<ProgressoEnvio fracao={0.43} />);
    const barra = screen.getByRole("progressbar", { name: "Envio da planilha" });
    expect(barra).toHaveAttribute("aria-valuenow", "43");
    expect(screen.getByRole("status")).toHaveTextContent("Enviando a planilha…");
    expect(screen.getByText("43%")).toBeInTheDocument();
  });

  it("com o arquivo todo enviado: Lendo N linhas…, barra correndo sem %", () => {
    render(
      <ProgressoEnvio
        fracao={1}
        linhas={49_264}
        arquivo={{ nome: "Movimentos.xlsx", tamanho: 2 * 1024 * 1024 }}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Lendo cerca de 49.300 linhas…");
    const barra = screen.getByRole("progressbar", { name: "Leitura da planilha" });
    expect(barra).not.toHaveAttribute("aria-valuenow");
    expect(barra).toHaveAttribute("aria-valuetext", "Lendo cerca de 49.300 linhas…");
    expect(screen.queryByText(/%$/)).not.toBeInTheDocument();
    expect(screen.getByText(/Movimentos\.xlsx/)).toBeInTheDocument();
  });

  it("sem nenhum sinal de % (rede local, service worker): passa a Lendo… e avisa se demorar", () => {
    vi.useFakeTimers();
    render(<ProgressoEnvio fracao={0} linhas={null} />);
    expect(screen.getByRole("status")).toHaveTextContent("Enviando a planilha…");
    act(() => vi.advanceTimersByTime(SEM_SINAL_MS));
    expect(screen.getByRole("status")).toHaveTextContent("Lendo a planilha…");
    expect(screen.queryByText(/levam alguns segundos/)).not.toBeInTheDocument();
    act(() => vi.advanceTimersByTime(DEMORANDO_MS));
    expect(screen.getByText("Planilhas grandes levam alguns segundos.")).toBeInTheDocument();
  });

  it("tudo que se move fica atrás de motion-safe (reduzir movimento)", () => {
    const { container, rerender } = render(<ProgressoEnvio fracao={0} />);
    rerender(<ProgressoEnvio fracao={1} />);
    const animados = [...container.querySelectorAll("[class*='animate-']")];
    expect(animados.length).toBeGreaterThan(0);
    for (const el of animados) expect(el.className).not.toMatch(/(^|\s)animate-/);
  });
});

describe("Carregando", () => {
  it("nunca é um indicador sem texto; a animação só existe com motion-safe", () => {
    const { container } = render(<Carregando />);
    expect(screen.getByRole("status")).toHaveTextContent("Lendo a planilha…");
    const animados = [...container.querySelectorAll("[class*='animate-']")];
    expect(animados.length).toBeGreaterThan(0);
    for (const el of animados) {
      // prefers-reduced-motion: toda animação vem atrás de motion-safe:.
      expect(el.className).not.toMatch(/(^|\s)animate-/);
    }
  });
});

describe("EtapasConfirmacao", () => {
  const etapas = () =>
    within(screen.getByRole("list", { name: "Etapas da confirmação" })).getAllByRole("listitem");

  it("validando: a 1ª etapa em andamento, com o número de linhas", () => {
    render(<EtapasConfirmacao fase="validando" linhas={818} dataset="master_data" />);
    const [validar, gravar, pronto] = etapas();
    expect(validar).toHaveTextContent("Validando 818 linhas… (em andamento)");
    expect(validar).toHaveAttribute("aria-current", "step");
    expect(gravar).toHaveTextContent("Gravando 818 posições (a seguir)");
    expect(pronto).toHaveTextContent("Pronto (a seguir)");
  });

  it("gravando movimentos e pronto", () => {
    const { rerender } = render(
      <EtapasConfirmacao fase="gravando" linhas={4312} dataset="movements" />,
    );
    expect(etapas()[0]).toHaveTextContent("(concluída)");
    expect(etapas()[1]).toHaveTextContent("Gravando 4.312 movimentos… (em andamento)");
    rerender(<EtapasConfirmacao fase="pronto" linhas={4312} dataset="movements" />);
    expect(etapas().map((e) => e.textContent)).toEqual([
      "Validando 4.312 linhas (concluída)",
      "Gravando 4.312 movimentos (concluída)",
      "Pronto (concluída)",
    ]);
  });

  it("erro na validação ou gravação incerta marcam a etapa como não concluída", () => {
    const { rerender } = render(
      <EtapasConfirmacao fase="erro_validacao" linhas={10} dataset="master_data" />,
    );
    expect(etapas()[0]).toHaveTextContent("(não concluída)");
    rerender(<EtapasConfirmacao fase="erro_gravacao" linhas={10} dataset="master_data" />);
    expect(etapas()[1]).toHaveTextContent("(não concluída)");
  });
});
