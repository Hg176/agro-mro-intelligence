import { request } from "@/api/cliente";
import type { FichaMaterial } from "@/api/tipos";

/**
 * GET /api/v1/materials/{id}/sheet — ficha técnica de uma posição (só leitura).
 * Termômetro, meses, indicadores, situação e frase vêm prontos do backend
 * (backend/app/services/ficha_material.py); a tela só mostra.
 */
export function obterFichaMaterial(
  materialId: number,
  sinal?: AbortSignal,
): Promise<FichaMaterial> {
  return request<FichaMaterial>(`/materials/${materialId}/sheet`, { sinal });
}
