/** Fotos e ficha do material: a camada de API contra o mock (mesmas rotas do backend). */
import { ApiErro, request } from "@/api/cliente";
import { obterFichaMaterial } from "@/api/fichaMaterial";
import {
  enviarImagem,
  listarImagens,
  removerImagem,
  reordenarImagens,
  trocarImagem,
} from "@/api/imagensMaterial";
import type { PaginaMateriais } from "@/api/tipos";

import { arquivoDeTeste as arquivo, usarFormDataDoNode } from "../../tests/utils/upload";

usarFormDataDoNode();

async function erroDe(promessa: Promise<unknown>): Promise<ApiErro> {
  try {
    await promessa;
  } catch (e) {
    if (e instanceof ApiErro) return e;
    throw e;
  }
  throw new Error("esperava erro");
}

describe("fotos do material", () => {
  it("envia até 3, recusa a quarta com a mensagem do backend e lista em ordem", async () => {
    const primeira = await enviarImagem(2, arquivo("frente.jpg", "image/jpeg"));
    expect(primeira.position).toBe(1);
    await enviarImagem(2, arquivo("lado.png", "image/png"));
    await enviarImagem(2, arquivo("etiqueta.webp", "image/webp"));
    const erro = await erroDe(enviarImagem(2, arquivo("quarta.jpg", "image/jpeg")));
    expect(erro.status).toBe(409);
    expect(erro.mensagem).toBe("Este material já tem 3 fotos. Remova ou troque uma delas.");
    expect((await listarImagens(2)).map((f) => [f.position, f.original_name])).toEqual([
      [1, "frente.jpg"],
      [2, "lado.png"],
      [3, "etiqueta.webp"],
    ]);
  });

  it("413 e 415 chegam com o motivo em texto humano", async () => {
    const grande = await erroDe(
      enviarImagem(2, arquivo("g.jpg", "image/jpeg", 5 * 1024 * 1024 + 1)),
    );
    expect([grande.status, grande.mensagem]).toEqual([
      413,
      "A imagem tem mais de 5 MB. Reduza o tamanho e envie de novo.",
    ]);
    const texto = await erroDe(enviarImagem(2, arquivo("nota.txt", "text/plain")));
    expect([texto.status, texto.mensagem]).toEqual([
      415,
      "Esse arquivo não é uma imagem JPG, PNG ou WebP. Escolha outra imagem.",
    ]);
  });

  it("reordenar muda a capa do cartão em Materiais; trocar muda a versão; remover recompacta", async () => {
    const [a, b] = await listarImagens(1);
    const capaAntes = async () =>
      (await request<PaginaMateriais>("/materiais", { parametros: { q: "000000123456" } })).itens[0]
        ?.capa;
    expect((await capaAntes())?.image_id).toBe(a!.id);

    await reordenarImagens(1, [b!.id, a!.id]);
    expect((await capaAntes())?.image_id).toBe(b!.id);

    const trocada = await trocarImagem(1, a!.id, arquivo("nova.png", "image/png"));
    expect(trocada.position).toBe(2);
    expect(trocada.url).not.toBe(a!.url);

    await removerImagem(1, b!.id);
    const resto = await listarImagens(1);
    expect(resto.map((f) => [f.id, f.position])).toEqual([[a!.id, 1]]);
    expect((await capaAntes())?.image_id).toBe(a!.id);
  });

  it("a URL da foto é a rota da API (o <img src> passa pela conferência do espaço)", async () => {
    const [capa] = await listarImagens(1);
    expect(capa!.thumb_url).toMatch(/^\/api\/v1\/materials\/1\/images\//);
    const resposta = await fetch(new URL(capa!.thumb_url, window.location.origin));
    expect(resposta.ok).toBe(true);
    expect((await resposta.arrayBuffer()).byteLength).toBeGreaterThan(0);
  });

  it("ficha: fotos dentro da resposta e 404 fora do catálogo", async () => {
    const ficha = await obterFichaMaterial(1);
    expect(ficha.images).toHaveLength(2);
    expect(ficha.physical.turnover.value).toBe("21.26");
    const erro = await erroDe(obterFichaMaterial(9999));
    expect(erro.status).toBe(404);
  });
});
