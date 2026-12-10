/**
 * Chaves de recurso: tiram uma tela ou um link do produto sem apagar o código.
 * - matrizTmer: o Sander indicou em 02/11/2026 que a TMER deve sair (confirmar antes de apagar).
 *   Ligada enquanto a decisão não sai.
 * - Tela Entrar (Login.dc.html): os links abaixo existem no desenho, mas o recurso ainda não
 *   existe no backend (fora do passo de login de 01/12/2026). Desligados até existirem; os
 *   textos finais dependem do Hugo e do Sander. "Esqueci a senha", "Entrar com Google" e "Criar
 *   conta grátis" saíram daqui (10/12/2026): quem liga é o backend (GET /api/v1/sessao/opcoes).
 *   linkPorEmail ("Receber link de acesso por e-mail"), demonstracaoPublica ("explore a
 *   demonstração" com dados de exemplo, sem conta).
 */
export const recursos = {
  matrizTmer: true,
  linkPorEmail: false,
  demonstracaoPublica: false,
} as const;

export type Recurso = keyof typeof recursos;
