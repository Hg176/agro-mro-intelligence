/**
 * Upload nos testes (jsdom + fetch do Node): o File/FormData do jsdom não atravessam o fetch
 * do Node (sem .stream(), nome perdido). Mesmo arranjo de TelaImportar.test.tsx: File do
 * node:buffer e o FormData do próprio Node no lugar do global.
 */
import { File as FileNode } from "node:buffer";
import { afterAll, beforeAll, vi } from "vitest";

export function arquivoDeTeste(nome: string, tipo: string, bytes = 10): File {
  return new FileNode([new Uint8Array(bytes)], nome, { type: tipo }) as unknown as File;
}

/** Chame no topo do arquivo de teste. */
export function usarFormDataDoNode(): void {
  beforeAll(async () => {
    const FormDataNode = (await new Response(new URLSearchParams("a=1")).formData())
      .constructor as typeof FormData;
    vi.stubGlobal("FormData", FormDataNode);
  });
  afterAll(() => {
    vi.unstubAllGlobals();
  });
}
