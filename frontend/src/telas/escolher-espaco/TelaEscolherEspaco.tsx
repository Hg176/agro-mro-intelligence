/**
 * Escolher espaço (/escolher-espaco?volta=...): o usuário tem mais de um espaço e a sessão ainda
 * não tem um escolhido (ou ele quer trocar). Sem prancheta própria: segue a tela Entrar.
 * - Lista os espaços (GET /sessao/espacos) como botões grandes, com nome e papel; o atual vem
 *   marcado. Escolher → PUT /sessao/espaco → limpa o cache (nada do espaço anterior fica) → volta.
 * - Sem sessão (401) → /entrar?volta=...
 * Leis de UX: Hick (lista curta, sem filtro nem busca), Fitts (botões de 64 px), Jakob (seletor
 * de conta comum), Von Restorff (o espaço atual marcado).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Check, ChevronRight, LogOut } from "lucide-react";
import { Navigate, useNavigate, useSearchParams } from "react-router";

import { ApiErro } from "@/api/cliente";
import { encerrarSessao, escolherEspaco, listarEspacos } from "@/api/sessao";
import type { EspacoDoUsuario } from "@/api/tipos";
import { caminhoEntrar } from "@/sessao/useSairAoExpirar";
import { PAPEL_TEXTO } from "@/sessao/textos";

import { voltaSegura } from "../entrar/volta";

export default function TelaEscolherEspaco() {
  const [busca] = useSearchParams();
  const volta = voltaSegura(busca.get("volta"));
  const navegar = useNavigate();
  const cliente = useQueryClient();
  const consulta = useQuery({
    queryKey: ["sessao", "espacos"],
    queryFn: ({ signal }) => listarEspacos(signal),
    retry: false,
    staleTime: 0,
  });
  const escolha = useMutation({
    mutationFn: (espaco: EspacoDoUsuario) => escolherEspaco(espaco.id),
    onSuccess: () => {
      // Outro espaço: nada do cache anterior pode aparecer.
      cliente.removeQueries();
      void navegar(volta, { replace: true });
    },
  });

  if (consulta.error instanceof ApiErro && consulta.error.sessaoExpirada) {
    return <Navigate to={caminhoEntrar(volta)} replace />;
  }

  async function sair() {
    try {
      await encerrarSessao();
    } finally {
      cliente.clear();
      void navegar("/entrar", { replace: true });
    }
  }

  const espacos = consulta.data?.espacos ?? [];
  const atual = consulta.data?.espaco_atual_id ?? null;

  return (
    <main className="grid min-h-screen place-items-center bg-background px-esp-24 py-12 text-tinta-900">
      <div className="w-full max-w-[480px]">
        <p className="text-rotulo tracking-[0.1em] text-ouro-700">SEU ACESSO</p>
        <h1 className="mt-3 font-display text-titulo-pagina">Escolha um espaço</h1>
        <p className="mt-2 text-corpo-m text-tinta-500">
          {consulta.isPending
            ? "Carregando seus espaços…"
            : `Você tem acesso a ${espacos.length} ${espacos.length === 1 ? "espaço" : "espaços"}. Escolha em qual vai trabalhar agora.`}
        </p>

        {consulta.isError &&
          !(consulta.error instanceof ApiErro && consulta.error.sessaoExpirada) && (
            <div
              role="alert"
              className="mt-6 rounded-xl border border-status-ruptura bg-status-ruptura-bg p-4 text-status-ruptura-texto"
            >
              <p className="font-semibold">Não foi possível listar seus espaços.</p>
              <p className="mt-1 text-corpo-s">
                {consulta.error instanceof ApiErro ? consulta.error.mensagem : "Tente de novo."}
              </p>
              <button
                type="button"
                onClick={() => void consulta.refetch()}
                className="mt-3 inline-flex min-h-11 items-center rounded-lg border border-borda bg-branco px-4 font-semibold text-verde-800"
              >
                Tentar de novo
              </button>
            </div>
          )}

        {espacos.length > 0 && (
          <ul aria-label="Seus espaços" className="m-0 mt-8 flex list-none flex-col gap-3 p-0">
            {espacos.map((e) => {
              const eAtual = e.id === atual;
              return (
                <li key={e.id}>
                  <button
                    type="button"
                    disabled={escolha.isPending}
                    aria-current={eAtual ? "true" : undefined}
                    onClick={() => escolha.mutate(e)}
                    className="flex min-h-16 w-full cursor-pointer items-center gap-4 rounded-xl border border-borda bg-branco px-5 py-3 text-left hover:border-verde-700 hover:bg-verde-50 focus-visible:shadow-foco focus-visible:outline-none disabled:cursor-wait disabled:opacity-60 aria-[current=true]:border-verde-700"
                  >
                    <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-verde-50 text-verde-700">
                      <Building2 aria-hidden="true" className="size-5" />
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-base font-semibold">{e.nome}</span>
                      <span className="text-corpo-s text-tinta-600">
                        {PAPEL_TEXTO[e.papel]}
                        {eAtual && " · espaço atual"}
                      </span>
                    </span>
                    {eAtual ? (
                      <Check aria-hidden="true" className="size-5 text-verde-700" />
                    ) : (
                      <ChevronRight aria-hidden="true" className="size-5 text-tinta-500" />
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
        )}

        {escolha.isError && (
          <p role="alert" className="mt-4 text-corpo-s font-semibold text-status-ruptura-texto">
            {escolha.error instanceof ApiErro && escolha.error.status === 404
              ? "Você não tem mais acesso a esse espaço. Escolha outro."
              : escolha.error instanceof ApiErro
                ? escolha.error.mensagem
                : "Não foi possível trocar de espaço. Tente de novo."}
          </p>
        )}

        <button
          type="button"
          onClick={() => void sair()}
          className="mt-10 inline-flex min-h-11 cursor-pointer items-center gap-2 border-0 bg-transparent text-sm font-semibold text-tinta-600 hover:text-tinta-900"
        >
          <LogOut aria-hidden="true" className="size-4" />
          Sair e entrar com outra conta
        </button>
      </div>
    </main>
  );
}
