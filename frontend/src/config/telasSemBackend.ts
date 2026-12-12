/**
 * Telas que ainda só funcionam com o mock do dev: o backend não tem as rotas delas.
 * Sem o mock (build de produção, ou VITE_API_MODO=real no dev), elas mostram "Em preparação"
 * no lugar da tela, em vez do erro "Not found" da API. Nenhum dado de exemplo vai para
 * produção.
 * Quando a rota da tela entrar no backend (e em ROTAS_NO_BACKEND, no guarda do dev), tire a
 * tela desta lista.
 */
// Planejamento e Nível de serviço ganharam backend em 12/12/2026: a lista ficou vazia.
export const TELAS_SEM_BACKEND: readonly string[] = [];

type Ambiente = { DEV: boolean; VITE_API_MODO?: string; VITE_API_MOCK?: string };

/** O mesmo critério do main.tsx para ligar o mock: só no dev e fora do modo "real". */
export function mockLigado(env: Ambiente = import.meta.env): boolean {
  return env.DEV && env.VITE_API_MODO?.trim() !== "real" && env.VITE_API_MOCK !== "false";
}

/** A tela abre de verdade? Falso = mostrar "Em preparação". */
export function telaDisponivel(caminho: string, env: Ambiente = import.meta.env): boolean {
  return mockLigado(env) || !TELAS_SEM_BACKEND.includes(caminho);
}

/**
 * "Novo material" (POST /api/v1/materials, /unidades e /grupos-padrao) ainda não existe no
 * backend: o botão só aparece com o mock ligado.
 */
export function cadastroDeMaterialDisponivel(env: Ambiente = import.meta.env): boolean {
  return mockLigado(env);
}

/**
 * Regras e letras: o backend só lê (GET /api/v1/regras, cortes do padrão Agro MRO). Salvar e
 * restaurar cortes ainda não existem, então sem o mock a tela fica só leitura.
 */
export function edicaoDeRegrasDisponivel(env: Ambiente = import.meta.env): boolean {
  return mockLigado(env);
}
