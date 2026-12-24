/**
 * Moldura das telas de conta sem sessão (Esqueci a senha, Redefinir senha): marca no topo,
 * um cartão central e "Voltar para Entrar". Mesma paleta da tela Entrar; sem o painel lateral
 * (uma tarefa só por tela: lei de Hick).
 */
import { ChevronLeft, Leaf } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

export function CascaConta({
  rotulo,
  titulo,
  descricao,
  voltar = { para: "/entrar", texto: "Voltar para Entrar" },
  children,
}: {
  rotulo: string;
  titulo: string;
  descricao: ReactNode;
  voltar?: { para: string; texto: string };
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-screen flex-col bg-verde-50 px-esp-24 py-8 text-tinta-900">
      <div className="mx-auto flex w-full max-w-[480px] items-center justify-between">
        <Link
          to="/"
          className="flex items-center gap-3 text-tinta-900 no-underline"
          aria-label="Agro MRO Intelligence, voltar ao site"
        >
          <span className="grid size-10 place-items-center rounded-[11px] bg-ouro-500">
            <Leaf aria-hidden="true" className="size-5 text-verde-950" />
          </span>
          <span className="text-[17px] font-semibold">Agro MRO</span>
        </Link>
        <Link
          to={voltar.para}
          className="inline-flex min-h-11 items-center gap-1.5 text-sm text-tinta-600 no-underline hover:text-tinta-900"
        >
          <ChevronLeft aria-hidden="true" className="size-4" />
          {voltar.texto}
        </Link>
      </div>
      <main className="mx-auto mt-10 w-full max-w-[480px] rounded-2xl border border-borda bg-branco p-esp-24 sm:p-10">
        <p className="text-rotulo tracking-[0.1em] text-ouro-700">{rotulo}</p>
        <h1 className="mt-3 font-display text-titulo-pagina">{titulo}</h1>
        <div className="mt-2 text-corpo-m text-tinta-500">{descricao}</div>
        <div className="mt-8">{children}</div>
      </main>
    </div>
  );
}
