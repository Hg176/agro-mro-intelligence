/**
 * Para onde ir depois de entrar (?volta=). Só caminhos internos da área /app ou do painel da
 * equipe: começa com "/app/" ou "/admin/", sem "//" nem "\" (evita redirecionamento aberto para outro site, ex.: "//mal.com" ou
 * "/app/\\mal.com") e sem caractere de controle. Fora disso, a Visão geral.
 */
export const DESTINO_PADRAO = "/app/visao-geral";

function temControle(texto: string): boolean {
  return [...texto].some((c) => {
    const codigo = c.codePointAt(0) ?? 0;
    return codigo < 0x20 || codigo === 0x7f;
  });
}

export function voltaSegura(volta: string | null | undefined): string {
  if (!volta || !/^\/(?:app|admin)\//.test(volta)) return DESTINO_PADRAO;
  if (volta.includes("//") || volta.includes("\\") || temControle(volta)) return DESTINO_PADRAO;
  return volta;
}
