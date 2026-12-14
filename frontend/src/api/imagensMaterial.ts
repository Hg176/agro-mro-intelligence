import { request } from "@/api/cliente";
import type { ImagemMaterial } from "@/api/tipos";

/**
 * Fotos do material: até 3 por posição, a de position 1 é a capa
 * (backend/app/api/material_images.py). O backend decide tipo real, tamanho e megapixels;
 * a validação do front só avisa cedo. Escrita incerta não tem retry automático: se falhar,
 * a tela mostra o erro e o usuário envia de novo.
 */

const TIMEOUT_ENVIO_MS = 60_000;

function formulario(arquivo: File): FormData {
  const dados = new FormData();
  dados.append("file", arquivo, arquivo.name);
  return dados;
}

export function listarImagens(materialId: number, sinal?: AbortSignal): Promise<ImagemMaterial[]> {
  return request<ImagemMaterial[]>(`/materials/${materialId}/images`, { sinal });
}

export function enviarImagem(materialId: number, arquivo: File): Promise<ImagemMaterial> {
  return request<ImagemMaterial>(`/materials/${materialId}/images`, {
    metodo: "POST",
    corpo: formulario(arquivo),
    timeoutMs: TIMEOUT_ENVIO_MS,
  });
}

export function trocarImagem(
  materialId: number,
  imagemId: number,
  arquivo: File,
): Promise<ImagemMaterial> {
  return request<ImagemMaterial>(`/materials/${materialId}/images/${imagemId}/file`, {
    metodo: "PUT",
    corpo: formulario(arquivo),
    timeoutMs: TIMEOUT_ENVIO_MS,
  });
}

/** A primeira da lista vira a capa. */
export function reordenarImagens(materialId: number, ids: number[]): Promise<ImagemMaterial[]> {
  return request<ImagemMaterial[]>(`/materials/${materialId}/images/order`, {
    metodo: "PUT",
    corpo: { image_ids: ids },
  });
}

export function removerImagem(materialId: number, imagemId: number): Promise<void> {
  return request<void>(`/materials/${materialId}/images/${imagemId}`, { metodo: "DELETE" });
}
