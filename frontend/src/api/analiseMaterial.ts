import { request } from "@/api/cliente";
import type { AnaliseMaterial, OpcoesAnalise } from "@/api/tipos";

/**
 * POST /api/v1/materials/{id}/analysis — leitura dos 4 perfis, da Trilha e da física.
 * POST porque leva opções no corpo; não grava nada (backend/app/api/materials.py).
 * Trocar de perfil não chama de novo: os 4 vêm juntos. Trocar NS ou recorte chama.
 */
export function analisarMaterial(
  materialId: number,
  opcoes: OpcoesAnalise,
  sinal?: AbortSignal,
): Promise<AnaliseMaterial> {
  const corpo: Record<string, string> = {};
  if (opcoes.service_level !== null) corpo.service_level = opcoes.service_level;
  if (opcoes.visual_start !== null) corpo.visual_start = opcoes.visual_start;
  if (opcoes.visual_end !== null) corpo.visual_end = opcoes.visual_end;
  return request<AnaliseMaterial>(`/materials/${materialId}/analysis`, {
    metodo: "POST",
    corpo,
    sinal,
  });
}
