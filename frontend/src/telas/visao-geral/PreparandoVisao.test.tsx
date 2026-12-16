import { describe, expect, it } from "vitest";

import { TRECHOS, trechoAtual } from "./PreparandoVisao";

describe("trilha do preparo da Visão geral", () => {
  it("o primeiro trecho fecha cedo e os outros vão fechando pela estimativa", () => {
    expect(trechoAtual(0, 100)).toBe(0);
    expect(trechoAtual(10, 100)).toBe(1);
    expect(trechoAtual(45, 100)).toBe(2);
    expect(trechoAtual(80, 100)).toBe(3);
  });

  it("passou da estimativa: fica no último trecho até a tela ficar pronta", () => {
    expect(trechoAtual(500, 100)).toBe(TRECHOS.length - 1);
  });

  it("estimativa zero ou tempo negativo não quebram", () => {
    expect(trechoAtual(5, 0)).toBe(TRECHOS.length - 1);
    expect(trechoAtual(-3, 100)).toBe(0);
  });
});
