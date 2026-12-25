/**
 * Contagem de uso para a tela Uso do painel da equipe (backend: app/api/uso.py).
 *
 * Só manda o nome da tela ou da página: sem cookie novo, sem identificador, sem a URL (que pode ter
 * o id de um material). Falha de rede ou de servidor é ignorada em silêncio: contar nunca atrapalha
 * o uso, e um 401 aqui não derruba a sessão (quem derruba é a tela, se for o caso).
 */
import { request } from "@/api/cliente";

/** Chave por tela do app. As mesmas de TELAS em backend/app/services/uso.py. */
const TELAS: Record<string, string> = {
  "visao-geral": "visao_geral",
  materiais: "materiais",
  planejamento: "planejamento",
  importar: "importar",
  "saude-dados": "saude_dados",
  regras: "regras",
  "tipos-movimento": "tipos_movimento",
  "nivel-servico": "nivel_servico",
  tmer: "tmer",
  "casos-controle": "casos_controle",
  academia: "academia",
  suporte: "suporte",
  plano: "plano",
  conta: "conta",
};

/** "/app/materiais/12/analise" → "analise_material". Caminho que não é tela conhecida → null. */
export function telaDoCaminho(caminho: string): string | null {
  const partes = caminho.replace(/\/+$/, "").split("/").slice(2); // tira "" e "app"
  const [primeira, segunda, terceira] = partes;
  if (primeira === undefined) return null;
  if (primeira === "materiais" && segunda !== undefined) {
    if (terceira === undefined) return "ficha_material";
    return terceira === "analise" && partes.length === 3 ? "analise_material" : null;
  }
  if (primeira === "academia" && segunda !== undefined) return partes.length === 2 ? "aula" : null;
  return partes.length === 1 ? (TELAS[primeira] ?? null) : null;
}

const TEMPO_MS = 5_000;

export function contarTela(tela: string): void {
  request<void>("/uso/tela", {
    metodo: "POST",
    corpo: { tela },
    timeoutMs: TEMPO_MS,
    ignorar401: true,
  }).catch(() => undefined);
}

export type PaginaContada = "landing" | "criar_conta";

export function contarVisita(pagina: PaginaContada): void {
  request<void>("/uso/visita", {
    metodo: "POST",
    corpo: { pagina },
    timeoutMs: TEMPO_MS,
    ignorar401: true,
  }).catch(() => undefined);
}

/** A aba está aberta e visível ("Online agora" do painel). Não renova a sessão no servidor. */
export function marcarPresenca(): void {
  request<void>("/uso/presenca", { metodo: "POST", timeoutMs: TEMPO_MS, ignorar401: true }).catch(
    () => undefined,
  );
}
