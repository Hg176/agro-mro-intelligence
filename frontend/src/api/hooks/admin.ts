/** Consultas do painel da equipe. Ficam fora do hooks/index.ts: só o pedaço /admin do build usa. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import * as admin from "@/api/admin";
import { chaves } from "@/api/chaves";
import type { EstadoChamado } from "@/api/tipos";

const MINUTO = 60_000;

/** aguardando = o link foi pedido nesta aba: confere de 5 em 5 s se ele já foi aberto em outra. */
export function useAcessoPainel({ aguardando = false } = {}) {
  return useQuery({
    queryKey: chaves.acessoPainel,
    queryFn: ({ signal }) => admin.obterAcesso(signal),
    refetchInterval: ({ state }) => (aguardando && !state.data?.confirmado ? 5_000 : false),
    refetchOnWindowFocus: true,
    retry: false,
  });
}

export function useContadores() {
  return useQuery({
    queryKey: [...chaves.painel, "contadores"],
    queryFn: ({ signal }) => admin.obterContadores(signal),
    refetchInterval: 2 * MINUTO,
    refetchOnWindowFocus: true,
  });
}

export function useFilaDeChamados(estado: EstadoChamado, pagina: number) {
  return useQuery({
    queryKey: [...chaves.painel, "chamados", estado, pagina],
    queryFn: ({ signal }) => admin.listarChamados(estado, pagina)(signal),
    placeholderData: keepPreviousData,
    refetchInterval: 2 * MINUTO,
    refetchOnWindowFocus: true,
  });
}

export function useChamadoDaEquipe(id: string) {
  return useQuery({
    queryKey: chaves.chamadoDaEquipe(id),
    queryFn: ({ signal }) => admin.obterChamadoDaEquipe(id)(signal),
    refetchInterval: MINUTO,
    refetchOnWindowFocus: true,
  });
}

export function useClientes(p: admin.ParametrosClientes) {
  return useQuery({
    queryKey: [...chaves.painel, "clientes", p.busca, p.filtro, p.pagina],
    queryFn: ({ signal }) => admin.listarClientes(p)(signal),
    placeholderData: keepPreviousData,
  });
}

export function useCliente(id: string) {
  return useQuery({
    queryKey: chaves.clienteDoPainel(id),
    queryFn: ({ signal }) => admin.obterCliente(id)(signal),
  });
}

export function useCobrancaPainel() {
  return useQuery({
    queryKey: [...chaves.painel, "cobranca"],
    queryFn: ({ signal }) => admin.obterCobranca(signal),
  });
}

export function useSaudePainel() {
  return useQuery({
    queryKey: [...chaves.painel, "saude"],
    queryFn: ({ signal }) => admin.obterSaude(signal),
    refetchInterval: MINUTO,
    refetchOnWindowFocus: true,
  });
}

/** Online muda rápido: relê a cada minuto enquanto a tela está aberta. */
export function useUso() {
  return useQuery({
    queryKey: [...chaves.painel, "uso"],
    queryFn: ({ signal }) => admin.obterUso(signal),
    refetchInterval: MINUTO,
  });
}

export function useNumeros() {
  return useQuery({
    queryKey: [...chaves.painel, "numeros"],
    queryFn: ({ signal }) => admin.obterNumeros(signal),
  });
}

export function useRegistro(pagina: number) {
  return useQuery({
    queryKey: [...chaves.painel, "registro", pagina],
    queryFn: ({ signal }) => admin.listarRegistro(pagina)(signal),
    placeholderData: keepPreviousData,
  });
}

export function useNovidadesPublicadas() {
  return useQuery({
    queryKey: chaves.novidadesDoPainel,
    queryFn: ({ signal }) => admin.listarNovidades(signal),
  });
}
