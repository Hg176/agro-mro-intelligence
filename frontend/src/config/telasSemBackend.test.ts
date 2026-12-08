import { describe, expect, it } from "vitest";

import {
  cadastroDeMaterialDisponivel,
  edicaoDeRegrasDisponivel,
  mockLigado,
  telaDisponivel,
} from "./telasSemBackend";

const producao = { DEV: false };
const devMisto = { DEV: true };
const devReal = { DEV: true, VITE_API_MODO: "real" };
const devSemMock = { DEV: true, VITE_API_MOCK: "false" };

describe("telas sem backend", () => {
  it("o mock só fica ligado no dev, fora do modo real", () => {
    expect(mockLigado(producao)).toBe(false);
    expect(mockLigado(devMisto)).toBe(true);
    expect(mockLigado({ DEV: true, VITE_API_MODO: "mock" })).toBe(true);
    expect(mockLigado(devReal)).toBe(false);
    expect(mockLigado(devSemMock)).toBe(false);
  });

  it("em produção, Planejamento e Nível de serviço ficam em preparação", () => {
    for (const c of ["/app/planejamento", "/app/nivel-servico"]) {
      expect(telaDisponivel(c, producao)).toBe(false);
      expect(telaDisponivel(c, devReal)).toBe(false);
      expect(telaDisponivel(c, devMisto)).toBe(true);
    }
  });

  it("as telas com backend abrem em produção", () => {
    for (const c of ["/app/visao-geral", "/app/importar", "/app/materiais", "/app/regras"]) {
      expect(telaDisponivel(c, producao)).toBe(true);
    }
  });

  it("editar os cortes das regras só com o mock", () => {
    expect(edicaoDeRegrasDisponivel(producao)).toBe(false);
    expect(edicaoDeRegrasDisponivel(devMisto)).toBe(true);
  });

  it("o cadastro de material só aparece com o mock", () => {
    expect(cadastroDeMaterialDisponivel(producao)).toBe(false);
    expect(cadastroDeMaterialDisponivel(devReal)).toBe(false);
    expect(cadastroDeMaterialDisponivel(devMisto)).toBe(true);
  });
});
