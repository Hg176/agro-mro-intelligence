import { recursos } from "@/config/recursos";
import { telasDoMenu, tituloDaAba } from "@/rotas/mapa";

describe("mapa das telas", () => {
  it("a chave recursos.matrizTmer tira a TMER do menu sem apagar o resto", () => {
    const ligada = telasDoMenu({ ...recursos, matrizTmer: true }).map((t) => t.caminho);
    const desligada = telasDoMenu({ ...recursos, matrizTmer: false }).map((t) => t.caminho);
    expect(ligada).toContain("/app/tmer");
    expect(desligada).not.toContain("/app/tmer");
    expect(desligada).toHaveLength(ligada.length - 1);
  });

  it("menu na ordem do design", () => {
    expect(telasDoMenu({ ...recursos, matrizTmer: true }).map((t) => t.titulo)).toEqual([
      "Visão geral",
      "Materiais",
      "Planejamento",
      "Importar dados",
      "Saúde dos dados",
      "Regras e letras",
      "Tipos de movimento",
      "Nível de serviço",
      "Matriz TMER",
      "Casos de controle",
      "Academia",
      "Suporte",
    ]);
  });

  it("título da aba", () => {
    expect(tituloDaAba("Visão geral")).toBe("Visão geral · Agro MRO Intelligence");
  });
});
