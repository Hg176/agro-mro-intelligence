import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { analisarMaterial } from "@/api/analiseMaterial";
import { buscarPosicoes } from "@/api/busca";
import { chaves } from "@/api/chaves";
import { criarMaterial, listarMateriais, type ParametrosMateriais } from "@/api/materiais";
import { obterSessao } from "@/api/sessao";
import type { NovoMaterial, OpcoesAnalise } from "@/api/tipos";
import { obterVisaoGeral } from "@/api/visaoGeral";

/** GET /me. Usado pelo ProvedorSessao (F1-4); as telas leem a sessão por useSessao(). */
export function useConsultaSessao() {
  return useQuery({
    queryKey: chaves.sessao,
    queryFn: ({ signal }) => obterSessao(signal),
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function useBuscaPosicoes(q: string) {
  return useQuery({
    queryKey: chaves.busca(q),
    queryFn: ({ signal }) => buscarPosicoes(q, signal),
    placeholderData: keepPreviousData,
  });
}

export function useVisaoGeral() {
  return useQuery({
    queryKey: chaves.visaoGeral,
    queryFn: ({ signal }) => obterVisaoGeral(signal),
  });
}

export function useMateriais(parametros: ParametrosMateriais) {
  return useQuery({
    queryKey: chaves.materiais(parametros),
    queryFn: ({ signal }) => listarMateriais(parametros, signal),
    placeholderData: keepPreviousData,
  });
}

export function useCriarMaterial() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (material: NovoMaterial) => criarMaterial(material),
    onSuccess: () => cliente.invalidateQueries({ queryKey: chaves.todosMateriais }),
  });
}

/**
 * Análise do material. Mantém a resposta anterior na tela enquanto a nova chega (troca de NS
 * ou de recorte), para o gráfico não piscar. Trocar de perfil não passa por aqui.
 */
export function useAnaliseMaterial(materialId: number | null, opcoes: OpcoesAnalise) {
  return useQuery({
    queryKey: chaves.analiseMaterial(materialId ?? 0, opcoes),
    queryFn: ({ signal }) => analisarMaterial(materialId ?? 0, opcoes, signal),
    placeholderData: keepPreviousData,
    enabled: materialId !== null,
  });
}
