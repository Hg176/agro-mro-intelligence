import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { marcarAula, obterAcademia, obterVideoAula } from "@/api/academia";
import { analisarMaterial } from "@/api/analiseMaterial";
import { obterArmazenamento } from "@/api/armazenamento";
import { obterCasosControle } from "@/api/casosControle";
import { obterFichaMaterial } from "@/api/fichaMaterial";
import { buscarPosicoes } from "@/api/busca";
import { listarGruposPadrao, listarUnidades } from "@/api/cadastros";
import { obterConta } from "@/api/conta";
import { obterColunas, obterPainelImportacao, obterProgresso } from "@/api/importacao";
import { chaves } from "@/api/chaves";
import { criarMaterial, listarMateriais, type ParametrosMateriais } from "@/api/materiais";
import {
  marcarNotificacaoLida,
  marcarTodasLidas,
  obterNotificacoes,
  obterPreferenciasNotificacao,
  salvarPreferenciasNotificacao,
} from "@/api/notificacoes";
import { obterImpacto, obterNivelServico, obterPreviaAdocao } from "@/api/nivelServico";
import { obterPlanejamento } from "@/api/planejamento";
import { assinarPlano, cancelarAssinatura, obterPlano } from "@/api/plano";
import { obterRegras } from "@/api/regras";
import { obterSaudeDados } from "@/api/saudeDados";
import { obterOpcoesEntrar, obterSessao } from "@/api/sessao";
import { obterChamado, obterSuporte } from "@/api/suporte";
import type { Decimal, FiltroPlanejamento, NovoMaterial, OpcoesAnalise } from "@/api/tipos";
import { calculando, obterVisaoGeral } from "@/api/visaoGeral";

/** GET /me. Usado pelo ProvedorSessao (F1-4); as telas leem a sessão por useSessao(). */
export function useConsultaSessao() {
  return useQuery({
    queryKey: chaves.sessao,
    queryFn: ({ signal }) => obterSessao(signal),
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/** GET /conta (tela Minha conta). */
export function useConta() {
  return useQuery({ queryKey: chaves.conta, queryFn: ({ signal }) => obterConta(signal) });
}

/** GET /plano (tela Seu plano). */
export function usePlano() {
  return useQuery({ queryKey: chaves.plano, queryFn: ({ signal }) => obterPlano(signal) });
}

/**
 * GET /notificacoes (sino). Confere de 2 em 2 minutos e ao voltar para a aba: o aviso nasce no
 * backend depois de um cálculo ou de um pagamento, sem a tela pedir.
 */
export function useNotificacoes() {
  return useQuery({
    queryKey: chaves.notificacoes,
    queryFn: ({ signal }) => obterNotificacoes(signal),
    refetchInterval: 2 * 60_000,
    refetchOnWindowFocus: true,
    retry: false,
  });
}

/** Marca um aviso (id) ou todos (sem id) como lidos; a resposta já é a lista nova. */
export function useMarcarLidas() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (id?: string) => (id ? marcarNotificacaoLida(id) : marcarTodasLidas()),
    onSuccess: (r) => cliente.setQueryData(chaves.notificacoes, r),
  });
}

export function usePreferenciasNotificacao() {
  return useQuery({
    queryKey: chaves.preferenciasNotificacao,
    queryFn: ({ signal }) => obterPreferenciasNotificacao(signal),
  });
}

export function useSalvarPreferenciasNotificacao() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (casos: Record<string, boolean>) => salvarPreferenciasNotificacao(casos),
    onSuccess: (r) => cliente.setQueryData(chaves.preferenciasNotificacao, r),
  });
}

/** GET /academia (lista de aulas e progresso). */
export function useAcademia() {
  return useQuery({ queryKey: chaves.academia, queryFn: ({ signal }) => obterAcademia(signal) });
}

/**
 * Endereço assinado do player. Pedido uma vez ao abrir a aula: sem cache depois que a página
 * fecha e sem renovar em segundo plano, para o vídeo não recarregar no meio.
 */
export function useVideoAula(slug: string) {
  return useQuery({
    queryKey: chaves.videoAula(slug),
    queryFn: ({ signal }) => obterVideoAula(slug, signal),
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
}

export function useMarcarAula(slug: string) {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (concluida: boolean) => marcarAula(slug, concluida),
    onSuccess: (r) => cliente.setQueryData(chaves.academia, r),
  });
}

/** Assinar: o front só leva o navegador para a página do Asaas; o plano muda pelo webhook. */
export function useAssinarPlano() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (documento: string) => assinarPlano(documento),
    onSettled: () => cliente.invalidateQueries({ queryKey: chaves.plano }),
  });
}

export function useCancelarAssinatura() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: () => cancelarAssinatura(),
    onSettled: async () => {
      await cliente.invalidateQueries({ queryKey: chaves.plano });
      await cliente.invalidateQueries({ queryKey: chaves.sessao });
    },
  });
}

/** GET /sessao/opcoes (tela Entrar). Falhou: trata como tudo desligado (só e-mail e senha). */
export function useOpcoesEntrar() {
  return useQuery({
    queryKey: chaves.opcoesEntrar,
    queryFn: ({ signal }) => obterOpcoesEntrar(signal),
    staleTime: 10 * 60_000,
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

/** Intervalo entre consultas enquanto a Visão geral é calculada no backend (202). */
export const INTERVALO_VISAO_CALCULANDO_MS = 3000;

/** Visão geral: enquanto a API disser "calculando", consulta de novo (leitura; pode repetir). */
export function useVisaoGeral() {
  return useQuery({
    queryKey: chaves.visaoGeral,
    queryFn: ({ signal }) => obterVisaoGeral(signal),
    refetchInterval: (consulta) =>
      consulta.state.data && calculando(consulta.state.data)
        ? INTERVALO_VISAO_CALCULANDO_MS
        : false,
  });
}

/** Intervalo entre consultas de Materiais enquanto as métricas estão indisponíveis. */
export const INTERVALO_MATERIAIS_SEM_METRICAS_MS = 5000;

/**
 * Materiais. Métricas indisponíveis (no backend: a leitura ainda está sendo calculada; o
 * catálogo vem sem elas) → consulta de novo até chegarem.
 */
export function useMateriais(parametros: ParametrosMateriais) {
  return useQuery({
    queryKey: chaves.materiais(parametros),
    queryFn: ({ signal }) => listarMateriais(parametros, signal),
    placeholderData: keepPreviousData,
    refetchInterval: (consulta) =>
      consulta.state.data?.metricas.estado === "indisponivel"
        ? INTERVALO_MATERIAIS_SEM_METRICAS_MS
        : false,
  });
}

/**
 * Listas do cadastro: só buscam quando o formulário abre (`ligado`) e, como mudam pouco,
 * ficam 30 min sem buscar de novo.
 */
export function useUnidades(ligado = true) {
  return useQuery({
    queryKey: chaves.unidades,
    queryFn: ({ signal }) => listarUnidades(signal),
    staleTime: 30 * 60_000,
    enabled: ligado,
  });
}

export function useGruposPadrao(ligado = true) {
  return useQuery({
    queryKey: chaves.gruposPadrao,
    queryFn: ({ signal }) => listarGruposPadrao(signal),
    staleTime: 30 * 60_000,
    enabled: ligado,
  });
}

export function useCriarMaterial() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: (material: NovoMaterial) => criarMaterial(material),
    onSuccess: () => cliente.invalidateQueries({ queryKey: chaves.todosMateriais }),
  });
}

/** Importar dados: conclusão, abas e histórico. */
export function usePainelImportacao() {
  return useQuery({
    queryKey: chaves.importacao,
    queryFn: ({ signal }) => obterPainelImportacao(signal),
  });
}

/** Colunas reconhecidas do arquivo enviado (o mapeamento lembrado vem daqui). */
export function useColunasDoArquivo(arquivoId: string | null) {
  return useQuery({
    queryKey: chaves.colunasDoArquivo(arquivoId ?? ""),
    queryFn: ({ signal }) => obterColunas(arquivoId ?? "", signal),
    enabled: arquivoId !== null,
    staleTime: Infinity,
  });
}

/** Intervalo entre leituras do progresso da gravação. */
export const INTERVALO_PROGRESSO_MS = 400;

/**
 * Progresso real da gravação: lê de novo enquanto o backend disser "gravando". Leitura
 * (GET), então pode repetir; a escrita (confirmar) nunca repete.
 */
export function useProgressoCarga(cargaId: string | null) {
  return useQuery({
    queryKey: chaves.progressoCarga(cargaId ?? ""),
    queryFn: ({ signal }) => obterProgresso(cargaId ?? "", signal),
    enabled: cargaId !== null,
    refetchInterval: (consulta) =>
      consulta.state.data?.estado === "gravando" || consulta.state.data === undefined
        ? INTERVALO_PROGRESSO_MS
        : false,
  });
}

/** Planejamento: a API aplica o filtro; ao trocar, o anterior fica na tela até chegar o novo. */
export function usePlanejamento(filtro: FiltroPlanejamento) {
  return useQuery({
    queryKey: chaves.planejamento(filtro),
    queryFn: ({ signal }) => obterPlanejamento(filtro, signal),
    placeholderData: keepPreviousData,
  });
}

/** Regras e letras: cortes do espaço, padrão e o que a API calcula com eles. */
export function useRegras() {
  return useQuery({ queryKey: chaves.regras, queryFn: ({ signal }) => obterRegras(signal) });
}

/**
 * Saúde dos dados. Lê a mesma leitura da Visão geral: enquanto ela é calculada (202), consulta
 * de novo sozinha.
 */
export function useSaudeDados() {
  return useQuery({
    queryKey: chaves.saudeDados,
    queryFn: ({ signal }) => obterSaudeDados(signal),
    refetchInterval: (consulta) =>
      consulta.state.data && calculando(consulta.state.data)
        ? INTERVALO_VISAO_CALCULANDO_MS
        : false,
  });
}

/** Casos de controle: os 8 alertas, a ação de cada um e as contagens. */
export function useCasosControle() {
  return useQuery({
    queryKey: chaves.casosControle,
    queryFn: ({ signal }) => obterCasosControle(signal),
  });
}

/** Nível de serviço: os 75 casos e a origem da matriz. */
export function useNivelServico() {
  return useQuery({
    queryKey: chaves.nivelServico,
    queryFn: ({ signal }) => obterNivelServico(signal),
  });
}

/** Impacto da meta digitada (só quando o formato está certo). Leitura: nada é gravado. */
export function useImpactoMeta(caso: string, meta: Decimal | null) {
  return useQuery({
    queryKey: chaves.impactoMeta(caso, meta ?? ""),
    queryFn: ({ signal }) => obterImpacto(caso, meta as Decimal, signal),
    enabled: meta !== null,
    staleTime: 60_000,
  });
}

/** Prévia da adoção da V3: só busca quando o bloco "Confira a adoção" abre. */
export function usePreviaAdocaoV3(aberta: boolean) {
  return useQuery({
    queryKey: chaves.adocaoV3,
    queryFn: ({ signal }) => obterPreviaAdocao(signal),
    enabled: aberta,
    staleTime: 0,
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

/** Ficha do material (só leitura). Depois de mexer nas fotos, invalide ficha e Materiais. */
export function useFichaMaterial(materialId: number | null) {
  return useQuery({
    queryKey: chaves.fichaMaterial(materialId ?? 0),
    queryFn: ({ signal }) => obterFichaMaterial(materialId ?? 0, signal),
    enabled: materialId !== null,
  });
}

/** Espaço usado (fotos + planilhas). Depois de enviar ou remover foto, invalide. */
export function useArmazenamento() {
  return useQuery({
    queryKey: chaves.armazenamento,
    queryFn: ({ signal }) => obterArmazenamento(signal),
    staleTime: 60_000,
  });
}

/** Chamados da pessoa e os assuntos do formulário. */
export function useSuporte() {
  return useQuery({ queryKey: chaves.suporte, queryFn: ({ signal }) => obterSuporte(signal) });
}

/** Uma conversa. Confere de minuto em minuto: a resposta da equipe chega sem a tela pedir. */
export function useChamado(id: string) {
  return useQuery({
    queryKey: chaves.chamado(id),
    queryFn: ({ signal }) => obterChamado(id, signal),
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
}
