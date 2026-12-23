/**
 * Academia: aulas em vídeo e o progresso da pessoa. Quem decide se a aula abre (plano e vídeo
 * publicado) é o backend, que também assina o endereço do player.
 */
import { request } from "@/api/cliente";
import type { Academia, VideoAula } from "@/api/tipos";

const rota = (slug: string) => `/academia/${encodeURIComponent(slug)}`;

/** GET /api/v1/academia — trilhas, aulas e progresso. */
export function obterAcademia(sinal?: AbortSignal): Promise<Academia> {
  return request<Academia>("/academia", { sinal });
}

/** GET /api/v1/academia/{slug}/video — endereço assinado do player. */
export function obterVideoAula(slug: string, sinal?: AbortSignal): Promise<VideoAula> {
  return request<VideoAula>(`${rota(slug)}/video`, { sinal });
}

/** PUT ou DELETE /api/v1/academia/{slug}/conclusao — marca ou desmarca a aula. */
export function marcarAula(slug: string, concluida: boolean): Promise<Academia> {
  return request<Academia>(`${rota(slug)}/conclusao`, { metodo: concluida ? "PUT" : "DELETE" });
}
