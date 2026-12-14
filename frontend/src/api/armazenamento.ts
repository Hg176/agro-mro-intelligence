/**
 * Espaço usado pelo espaço de trabalho (fotos + planilhas guardadas), contra o limite do plano.
 * GET /api/v1/armazenamento (backend/app/api/armazenamento.py). Os números e os textos
 * ("8,2 GB", "10 GB") vêm prontos do backend; o front só mostra.
 */
import { request } from "@/api/cliente";
import type { UsoArmazenamento } from "@/api/tipos";

export function obterArmazenamento(sinal?: AbortSignal): Promise<UsoArmazenamento> {
  return request<UsoArmazenamento>("/armazenamento", { sinal });
}
