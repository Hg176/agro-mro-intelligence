import { describe, expect, it } from "vitest";

import { fracaoDaBarra } from "./PreparandoVisao";

describe("barra do preparo da Visão geral", () => {
  it("anda desde o começo, desacelera e chega a 90% na estimativa", () => {
    expect(fracaoDaBarra(0, 100)).toBeCloseTo(0.04);
    expect(fracaoDaBarra(50, 100)).toBeGreaterThan(0.6);
    expect(fracaoDaBarra(100, 100)).toBeCloseTo(0.9);
  });

  it("passou da estimativa: sobe devagar e nunca chega ao fim", () => {
    const depois = [110, 150, 300, 3000].map((t) => fracaoDaBarra(t, 100));
    depois.reduce((a, b) => (expect(b).toBeGreaterThanOrEqual(a), b));
    expect(Math.max(...depois)).toBeLessThan(0.97 + 1e-9);
  });

  it("sempre crescente e dentro da barra, mesmo com estimativa zero", () => {
    let antes = -1;
    for (let t = 0; t <= 400; t += 5) {
      const f = fracaoDaBarra(t, 120);
      expect(f).toBeGreaterThanOrEqual(antes);
      expect(f).toBeLessThan(1);
      antes = f;
    }
    expect(fracaoDaBarra(5, 0)).toBeLessThan(1);
  });
});
