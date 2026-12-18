/**
 * Contagem dos números do resumo (NumeroAnimado): quadros intermediários de um texto JÁ formatado
 * pela API, só para a animação de entrada. Fica em src/lib, como grafico.ts, porque converte texto
 * em número; telas e componentes não convertem. Com t = 1 devolve o texto original, sem conta.
 */
const NUMERO = /\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?/g;
export type Pedaco = { texto: string } | { valor: number; casas: number; milhar: boolean };

export function separar(texto: string): Pedaco[] {
  const pedacos: Pedaco[] = [];
  let fim = 0;
  for (const m of texto.matchAll(NUMERO)) {
    if (m.index > fim) pedacos.push({ texto: texto.slice(fim, m.index) });
    const [inteiro = "", decimais = ""] = m[0].split(",");
    pedacos.push({
      valor: Number(`${inteiro.replaceAll(".", "")}.${decimais || "0"}`),
      casas: decimais.length,
      milhar: inteiro.includes("."),
    });
    fim = m.index + m[0].length;
  }
  if (fim < texto.length) pedacos.push({ texto: texto.slice(fim) });
  return pedacos;
}

export function escrever(pedacos: Pedaco[], t: number): string {
  return pedacos
    .map((p) => {
      if ("texto" in p) return p.texto;
      return (p.valor * t).toLocaleString("pt-BR", {
        minimumFractionDigits: p.casas,
        maximumFractionDigits: p.casas,
        useGrouping: p.milhar,
      });
    })
    .join("");
}
