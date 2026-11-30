import type { Decimal } from "@/api/tipos";
import { abaixoDoEixo, alturaNoGrafico } from "@/lib/grafico";

describe("geometria do gráfico", () => {
  it("altura aceita negativo e recusa texto fora do formato", () => {
    expect(alturaNoGrafico("-2" as Decimal)).toBe(-2);
    expect(alturaNoGrafico("1e3" as Decimal)).toBeNull();
    expect(alturaNoGrafico(null)).toBeNull();
  });

  it("saída desenhada para baixo do eixo", () => {
    expect(abaixoDoEixo("4" as Decimal)).toBe(-4);
    expect(abaixoDoEixo(null)).toBeNull();
  });
});
