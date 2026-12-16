/** Tempo de espera das chamadas pesadas da importação (teste de carga de 16/12/2026). */
import { http, HttpResponse } from "msw";

import {
  confirmarImportacao,
  corrigirLinha,
  gerarPrevia,
  TIMEOUT_TRABALHO_PESADO_MS,
} from "@/api/importacao";
import { TIMEOUT_PADRAO_MS } from "@/api/cliente";
import { servidorMock } from "@/mocks/servidor";

const rota = (caminho: string) => `${location.origin}/api/v1${caminho}`;

describe("importação: prévia, correção e confirmação esperam o trabalho pesado da API", () => {
  beforeEach(() => {
    servidorMock.use(
      http.post(rota("/importacao/arquivos/:id/previa"), () => HttpResponse.json({})),
      http.put(rota("/importacao/arquivos/:id/correcoes"), () => HttpResponse.json({})),
      http.post(rota("/importacao/arquivos/:id/confirmar"), () =>
        HttpResponse.json({ carga_id: "c1" }, { status: 202 }),
      ),
    );
  });

  it("usam 90 s, não os 20 s padrão (a API espera até 20 s na fila e depois grava)", async () => {
    expect(TIMEOUT_TRABALHO_PESADO_MS).toBe(90_000);
    expect(TIMEOUT_TRABALHO_PESADO_MS).toBeGreaterThan(TIMEOUT_PADRAO_MS + 20_000);
    const espia = vi.spyOn(globalThis, "setTimeout");
    await gerarPrevia("a1", {}, false);
    await corrigirLinha("a1", { linha: 2, campo: "code", valor: "1" });
    await confirmarImportacao("a1", "append");
    const tempos = espia.mock.calls.map((c) => c[1]);
    expect(tempos.filter((t) => t === TIMEOUT_TRABALHO_PESADO_MS)).toHaveLength(3);
    espia.mockRestore();
  });
});
