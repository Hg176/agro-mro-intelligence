/**
 * Painel da equipe (/admin). Backend: app/api/admin.py. Quem não é da equipe recebe 404 em tudo;
 * quem é, mas ainda não confirmou o acesso pelo link do e-mail, recebe 403 confirmar_acesso.
 * Tempo de espera, dias, percentual e prazo vêm prontos: a tela só mostra.
 */
import { ApiErro, request, type OpcoesRequest } from "@/api/cliente";
import type { DataHoraIso, DataIso, Decimal, EstadoChamado, EstadoPlano } from "@/api/tipos";

export type AcessoPainel = {
  confirmado: boolean;
  vale_ate: DataHoraIso | null;
  nome: string;
  /** Parte do endereço vem coberta ("h***@..."). */
  email: string;
  /** Sem envio de e-mail no servidor, não há como confirmar o acesso. */
  email_ligado: boolean;
};

export type ContadoresPainel = {
  chamados: number;
  clientes: number;
  cobranca: number;
  saude: number;
};

export type SituacaoAssinatura =
  "sem_assinatura" | "criando" | "aguardando_pagamento" | "em_dia" | "vencida" | "cancelada";

export type ContaCliente = {
  id: number;
  nome: string;
  email: string | null;
  plano: EstadoPlano;
  assinatura: SituacaoAssinatura;
  itens_usados: number;
  itens_limite: number;
  ultimo_acesso: DataHoraIso | null;
  ultima_importacao: DataHoraIso | null;
  criada_em: DataHoraIso;
  /** Quando a conta será apagada, se a pessoa pediu a exclusão. */
  exclusao_em: DataHoraIso | null;
  da_equipe: boolean;
};

export type SituacaoFatura = "pendente" | "paga" | "vencida" | "estornada";

export type DetalheCliente = ContaCliente & {
  assinatura_detalhe: {
    valor: Decimal;
    desde: DataIso | null;
    cancelada_em: DataHoraIso | null;
    ativa_ate: DataIso | null;
  } | null;
  faturas: {
    id: number;
    valor: Decimal;
    vencimento: DataIso;
    situacao: SituacaoFatura;
    paga_em: DataIso | null;
  }[];
  chamados: { id: number; titulo: string; estado: EstadoChamado; atualizado_em: DataHoraIso }[];
  acoes: { desbloquear: boolean; cancelar_exclusao: boolean };
};

export type FiltroClientes =
  "todos" | "demonstracao" | "ativo" | "somente_leitura" | "bloqueado" | "exclusao_pedida";

type Paginada<T> = { itens: T[]; pagina: number; paginas: number };

export type PaginaClientes = Paginada<ContaCliente> & { total: number };

export type ChamadoDaFila = {
  id: number;
  titulo: string;
  /** O nome do assunto, pronto para mostrar. */
  assunto: string;
  estado: EstadoChamado;
  conta_id: number;
  pessoa: string;
  plano: EstadoPlano;
  esperando_desde: DataHoraIso | null;
  /** "agora", "12 min", "3 h", "2 dias". null = ninguém espera. */
  espera: string | null;
  /** Assinante esperando há mais de 1 dia útil (a promessa de Seu plano). */
  fora_do_prazo: boolean;
  criado_em: DataHoraIso;
  atualizado_em: DataHoraIso;
};

export type PaginaChamados = Paginada<ChamadoDaFila> & { totais: Record<EstadoChamado, number> };

export type ChamadoDaEquipe = ChamadoDaFila & {
  email_da_pessoa: string;
  /** false = a conta está saindo: a pessoa não entra, só o e-mail chega. */
  pessoa_ativa: boolean;
  conta: ContaCliente;
  mensagens: { id: number; autor: "cliente" | "equipe"; texto: string; criada_em: DataHoraIso }[];
};

type LinhaCobranca = {
  conta_id: number;
  nome: string;
  email: string | null;
  valor: Decimal;
  em: DataIso;
  /** "hoje", "1 dia", "12 dias". */
  dias: string;
};

export type CobrancaPainel = {
  vencidas: (LinhaCobranca & { fatura_id: number })[];
  total_vencido: Decimal;
  perto_de_vencer: (LinhaCobranca & { tipo: "renovacao" | "fim_do_periodo" })[];
  janela_dias: number;
  assinaturas_ativas: number;
  ligada: boolean;
  /** Ambiente de testes do Asaas: o dinheiro não é de verdade. */
  de_teste: boolean;
};

export type EstadoSaude = "ok" | "atencao" | "sem_informacao";
type ParteSaude = { estado: EstadoSaude; frase: string };
type FalhaSaude = { em: DataHoraIso | null; erro: string | null };

export type SaudePainel = {
  email: ParteSaude & {
    na_fila: number;
    falhas_7_dias: number;
    ultimas_falhas: (FalhaSaude & { id: number; tipo: string })[];
  };
  calculo: ParteSaude & {
    na_fila: number;
    calculando: number;
    falhas: number;
    ultimas_falhas: (FalhaSaude & { conta_id: number; nome: string })[];
  };
  backup: ParteSaude & { em: DataHoraIso | null; fora_do_servidor: boolean | null };
  disco: ParteSaude & {
    livre_gb: Decimal | null;
    total_gb: Decimal | null;
    fracao_usada: Decimal | null;
  };
  atencao: number;
  sem_informacao: number;
};

export type NumerosPainel = {
  /** Mais novo primeiro. */
  meses: {
    mes: string;
    contas_novas: number;
    viraram_assinatura: number;
    cancelamentos: number;
  }[];
  periodo: {
    contas_novas: number;
    viraram_assinatura: number;
    /** null = nenhuma conta nova no período: não há o que dividir. */
    percentual: Decimal | null;
    cancelamentos: number;
  };
  hoje: {
    contas: number;
    demonstracao: number;
    ativo: number;
    somente_leitura: number;
    bloqueado: number;
    assinaturas_ativas: number;
    valor_mensal: Decimal;
  };
};

/** Tela Uso (GET /admin/uso). Tudo dos últimos 30 dias, menos "online" (últimos 10 minutos). */
export type UsoPainel = {
  online: {
    total: number;
    minutos: number;
    /** Até 50; a sessão mais recente de cada pessoa. conta_id null = ainda não escolheu o espaço. */
    pessoas: {
      conta_id: number | null;
      nome: string;
      plano: EstadoPlano | null;
      visto_em: DataHoraIso;
      visto_ha: string;
    }[];
  };
  ativos: { hoje: number; dias_7: number; dias_30: number };
  /** Do mais antigo ao de hoje, com zeros. */
  por_dia: { dia: DataIso; ativos: number }[];
  /** Mais aberta primeiro. fracao = parte do total de aberturas ("0" a "1"). */
  telas: { tela: string; nome: string; aberturas: number; fracao: Decimal }[];
  pararam: {
    total: number;
    dias: number;
    itens: {
      conta_id: number;
      nome: string;
      email: string | null;
      plano: EstadoPlano;
      ultimo_acesso: DataHoraIso;
      parado_ha: string;
    }[];
  };
  funil: {
    visitas_landing: number;
    visitas_criar_conta: number;
    contas_novas: number;
    assinaram: number;
  };
  janela_dias: number;
  desde: DataIso;
};

export type AcaoEquipe =
  | "entrou"
  | "saiu"
  | "viu_chamados"
  | "viu_chamado"
  | "respondeu_chamado"
  | "resolveu_chamado"
  | "viu_clientes"
  | "viu_cliente"
  | "desbloqueou_conta"
  | "cancelou_exclusao"
  | "viu_cobranca"
  | "publicou_novidade"
  | "removeu_novidade"
  | "viu_uso";

export type PaginaRegistro = Paginada<{
  id: number;
  quem: string;
  acao: AcaoEquipe;
  conta_id: number | null;
  /** null = a ação não é de uma conta, ou a conta já foi apagada. */
  conta_nome: string | null;
  item_id: number | null;
  em: DataHoraIso;
}> & { total: number };

export type NovidadePublicada = {
  id: number;
  titulo: string;
  texto: string;
  link: string | null;
  publicada_em: DataHoraIso;
};

export type NovaNovidade = { titulo: string; texto: string; link: string | null };

/* ------------------------------------------------------------------------------------------ */

/** detail.code do erro ("confirmar_acesso", "outro_navegador"...). */
export function codigoDoDetalhe(erro: unknown): string | null {
  const codigo =
    erro instanceof ApiErro ? (erro.detalhe as { code?: unknown } | null)?.code : undefined;
  return typeof codigo === "string" ? codigo : null;
}

const ouvintes = new Set<() => void>();

/** Avisa quando o acesso ao painel venceu no meio do uso (12 h). Devolve como cancelar. */
export function aoFecharPainel(ouvinte: () => void): () => void {
  ouvintes.add(ouvinte);
  return () => void ouvintes.delete(ouvinte);
}

async function pedir<T>(caminho: string, opcoes?: OpcoesRequest): Promise<T> {
  try {
    return await request<T>(`/admin${caminho}`, opcoes);
  } catch (erro) {
    if (codigoDoDetalhe(erro) === "confirmar_acesso") for (const avisar of ouvintes) avisar();
    throw erro;
  }
}

const ler =
  <T>(caminho: string, parametros?: OpcoesRequest["parametros"]) =>
  (sinal?: AbortSignal) =>
    pedir<T>(caminho, { sinal, parametros });

const enviar = <T>(caminho: string, corpo?: unknown) =>
  pedir<T>(caminho, { metodo: "POST", corpo });

export const obterAcesso = ler<AcessoPainel>("/acesso");
export const pedirLinkDeAcesso = () => enviar<{ email: string; minutos: number }>("/acesso/link");
export const confirmarAcesso = (token: string) =>
  enviar<{ confirmado: true; vale_ate: DataHoraIso }>("/acesso/confirmar", { token });
export const sairDoPainel = () => pedir<void>("/acesso", { metodo: "DELETE" });

export const obterContadores = ler<ContadoresPainel>("/contadores");

export const listarChamados = (estado: EstadoChamado, pagina: number) =>
  ler<PaginaChamados>("/chamados", { estado, pagina });
export const obterChamadoDaEquipe = (id: string) => ler<ChamadoDaEquipe>(`/chamados/${id}`);
export const responderChamado = (id: number, mensagem: string) =>
  enviar<ChamadoDaEquipe>(`/chamados/${id}/respostas`, { mensagem });
export const resolverPelaEquipe = (id: number) =>
  enviar<ChamadoDaEquipe>(`/chamados/${id}/resolvido`);

export type ParametrosClientes = { busca: string; filtro: FiltroClientes; pagina: number };
export const listarClientes = (p: ParametrosClientes) => ler<PaginaClientes>("/clientes", p);
export const obterCliente = (id: string) => ler<DetalheCliente>(`/clientes/${id}`);
export const desbloquearConta = (id: number) =>
  enviar<DetalheCliente>(`/clientes/${id}/desbloquear`);
export const cancelarExclusao = (id: number) =>
  enviar<DetalheCliente>(`/clientes/${id}/cancelar-exclusao`);

export const obterCobranca = ler<CobrancaPainel>("/cobranca");
export const obterSaude = ler<SaudePainel>("/saude");
export const obterNumeros = ler<NumerosPainel>("/numeros");
export const obterUso = ler<UsoPainel>("/uso");
export const listarRegistro = (pagina: number) => ler<PaginaRegistro>("/registro", { pagina });

export const listarNovidades = ler<{ itens: NovidadePublicada[] }>("/novidades");
export const publicarNovidade = (nova: NovaNovidade) =>
  enviar<NovidadePublicada>("/novidades", nova);
export const removerNovidade = (id: number) =>
  pedir<void>(`/novidades/${id}`, { metodo: "DELETE" });
