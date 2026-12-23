/**
 * Minha conta (Conta.dc.html). GET /api/v1/conta + a sessão (GET /me) para o plano.
 * - Nome e nome do espaço: editados no lugar; a barra "Salvar alterações" só aparece quando
 *   algo muda (lei de Zeigarnik). O nome do espaço só para quem pode gerenciar o espaço.
 * - E-mail, senha e exclusão abrem o próprio formulário e pedem a senha atual.
 * - Aparelhos conectados: um por linha ("Chrome no Windows", último uso), "Sair" em cada um e
 *   "Sair de todos os outros". O modelo exato do aparelho não vem do navegador.
 * - Privacidade (LGPD): cópia dos dados (.zip, só o dono) e excluir conta. Excluir fica no fim,
 *   longe das ações comuns (Fitts), e só libera com a senha e a palavra EXCLUIR.
 * - Avisos no sino: quais alertas de Casos de controle avisam esta pessoa (AvisosSino).
 * Sem avisos por e-mail por enquanto (decisão do Hugo, 23/12/2026: só o sino).
 * Toda escrita vai uma vez só; 5xx/rede mostram "não sabemos se salvou" (sem retry).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, LogOut, Monitor, Smartphone, Trash2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router";

import { chaves } from "@/api/chaves";
import { ApiErro } from "@/api/cliente";
import {
  alterarNome,
  baixarCopiaDosDados,
  encerrarOutrasSessoes,
  encerrarSessao,
  type AparelhoConectado,
  type DadosConta,
} from "@/api/conta";
import { useConta } from "@/api/hooks";
import { BarraSalvar } from "@/componentes/BarraSalvar";
import { Botao } from "@/componentes/Botao";
import { CabecalhoPagina } from "@/componentes/CabecalhoPagina";
import { Campo } from "@/componentes/Campo";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { Esqueleto } from "@/componentes/Esqueleto";
import { dataComHora, dataDoInstante, inteiro } from "@/lib/formato";
import { salvarArquivo } from "@/lib/salvarArquivo";
import { useSessao } from "@/sessao/contexto";

import { AvisosSino } from "./AvisosSino";
import { Aviso, BlocoEmail, JanelaExcluir, SecaoSenha } from "./Secoes";
import { mensagemDeEscrita, SECOES } from "./textos";

const normalizar = (t: string) => t.trim().replace(/\s+/g, " ");

export default function TelaConta() {
  const consulta = useConta();
  return (
    <>
      <CabecalhoPagina
        rotulo="Conta"
        titulo="Minha conta"
        contexto="Seus dados de acesso, a senha e o que fazer com os seus dados."
      />
      {consulta.isPending ? (
        <div role="status" aria-label="Carregando a conta" className="flex flex-col gap-6">
          <Esqueleto className="h-[112px] w-full rounded-2xl" />
          <Esqueleto className="h-[420px] w-full rounded-2xl" />
        </div>
      ) : consulta.isError ? (
        <ErroDaTela
          titulo="Não foi possível carregar a sua conta."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      ) : (
        <Conteudo conta={consulta.data} />
      )}
    </>
  );
}

function Secao({
  id,
  titulo,
  descricao,
  children,
}: {
  id: string;
  titulo: string;
  descricao?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-titulo`}
      className="scroll-mt-8 rounded-2xl border border-borda bg-branco p-esp-24"
    >
      <h2 id={`${id}-titulo`} className="m-0 font-display text-titulo-m text-tinta-900">
        {titulo}
      </h2>
      {descricao && <p className="m-0 mt-1 text-corpo-m text-tinta-500">{descricao}</p>}
      <div className="mt-5 flex flex-col gap-5">{children}</div>
    </section>
  );
}

const CELULAR = /iPhone|iPad|Android/;

function ListaDeAparelhos({ aparelhos }: { aparelhos: AparelhoConectado[] }) {
  const cliente = useQueryClient();
  const sair = useMutation({
    mutationFn: (id: number) => encerrarSessao(id),
    // 404 (já tinha saído) também atualiza a lista: o aparelho some de qualquer jeito.
    onSettled: () => cliente.invalidateQueries({ queryKey: chaves.conta }),
  });
  return (
    <>
      <ul className="m-0 flex list-none flex-col divide-y divide-borda rounded-xl border border-borda p-0">
        {aparelhos.map((a) => {
          const nome = a.nome ?? "Aparelho não identificado";
          const Icone = a.nome !== null && CELULAR.test(a.nome) ? Smartphone : Monitor;
          return (
            <li key={a.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
              <Icone aria-hidden="true" className="size-5 shrink-0 text-tinta-500" />
              <div className="min-w-0 flex-1">
                <p className="m-0 text-corpo-m font-medium text-tinta-900">
                  {nome}
                  {a.atual && (
                    <span className="ml-2 rounded-full bg-verde-50 px-2 py-0.5 text-corpo-s font-medium text-verde-800">
                      Este aparelho
                    </span>
                  )}
                </p>
                <p className="m-0 mt-0.5 text-corpo-s text-tinta-500">
                  {a.atual
                    ? `Entrou em ${dataDoInstante(a.entrou_em)}`
                    : `Último uso: ${dataComHora(a.ultimo_uso_em)} · entrou em ${dataDoInstante(a.entrou_em)}`}
                </p>
              </div>
              {!a.atual && (
                <Botao
                  variant="fantasma"
                  aria-label={`Sair do aparelho ${nome}`}
                  disabled={sair.isPending}
                  onClick={() => sair.mutate(a.id)}
                >
                  {sair.isPending && sair.variables === a.id ? "Saindo…" : "Sair"}
                </Botao>
              )}
            </li>
          );
        })}
      </ul>
      {sair.isError && <Aviso tipo="erro">{mensagemDeEscrita(sair.error)}</Aviso>}
    </>
  );
}

function Conteudo({ conta }: { conta: DadosConta }) {
  const sessao = useSessao();
  // Link com #parte (ex.: "Escolher quais alertas avisam", no sino): rola até a parte.
  const { hash } = useLocation();
  useEffect(() => {
    if (hash) document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView?.();
  }, [hash]);
  const cliente = useQueryClient();
  const [nome, setNome] = useState(conta.nome);
  const [erroNome, setErroNome] = useState<string | null>(null);
  const [erroSalvar, setErroSalvar] = useState<string | null>(null);
  const [salvo, setSalvo] = useState(false);
  const [excluirAberta, setExcluirAberta] = useState(false);

  // A conta recarregou com outro valor (salvou, ou outra aba mudou): o rascunho volta ao que
  // está gravado. Ajuste durante a renderização (sem efeito), como manda a doc do React.
  const [gravado, setGravado] = useState(conta.nome);
  if (gravado !== conta.nome) {
    setGravado(conta.nome);
    setNome(conta.nome);
  }

  const mudouNome = normalizar(nome) !== conta.nome;
  const alteracoes = mudouNome ? 1 : 0;

  const salvar = useMutation({
    mutationFn: async () => {
      if (mudouNome) await alterarNome(normalizar(nome));
    },
    onSuccess: () => setSalvo(true),
    onError: (e) => {
      const codigo =
        e instanceof ApiErro ? ((e.detalhe as { code?: string } | null)?.code ?? null) : null;
      if (codigo === "nome_invalido") setErroNome(mensagemDeEscrita(e));
      else setErroSalvar(mensagemDeEscrita(e));
    },
    onSettled: async () => {
      await cliente.invalidateQueries({ queryKey: chaves.conta });
      await cliente.invalidateQueries({ queryKey: chaves.sessao });
    },
  });

  function aoSalvar() {
    if (salvar.isPending) return;
    setErroSalvar(null);
    setSalvo(false);
    const nomeOk = normalizar(nome).length >= 2;
    setErroNome(nomeOk ? null : "Escreva seu nome, com pelo menos 2 letras.");
    if (nomeOk) salvar.mutate();
  }

  function aoDescartar() {
    setNome(conta.nome);
    setErroNome(null);
    setErroSalvar(null);
  }

  const sessoes = useMutation({
    mutationFn: encerrarOutrasSessoes,
    onSettled: () => cliente.invalidateQueries({ queryKey: chaves.conta }),
  });
  const copia = useMutation({ mutationFn: baixarCopiaDosDados, onSuccess: salvarArquivo });

  const plano = sessao.plano;
  const uso =
    plano.itens_limite === null
      ? `${inteiro(plano.itens_usados)} itens`
      : `${inteiro(plano.itens_usados)} de ${inteiro(plano.itens_limite)} itens`;

  return (
    <>
      {/* Cartão de identidade: quem está conectado e o plano (leva à tela Seu plano). */}
      <div className="flex flex-wrap items-center gap-5 rounded-2xl border border-borda bg-branco p-esp-24">
        <span
          aria-hidden="true"
          className="grid size-16 place-items-center rounded-full bg-verde-700 font-display text-xl font-semibold text-branco"
        >
          {sessao.usuario.iniciais}
        </span>
        <div className="min-w-48 flex-1">
          <p className="m-0 truncate font-display text-titulo-m text-tinta-900">{conta.nome}</p>
          <p className="m-0 mt-1 truncate text-corpo-m text-tinta-600">{conta.email}</p>
        </div>
        <Link
          to="/app/plano"
          className="w-full rounded-xl bg-verde-50 px-4 py-3 text-verde-800 no-underline hover:bg-verde-100 sm:w-auto"
        >
          <span className="block text-rotulo uppercase text-ouro-700">
            {plano.estado === "demonstracao" ? "Demonstração" : "Plano Intelligence"}
          </span>
          <span className="mt-1 block text-corpo-m tabular-nums">{uso} →</span>
        </Link>
      </div>

      {salvo && alteracoes === 0 && <Aviso tipo="ok">Alterações salvas.</Aviso>}
      {erroSalvar && <Aviso tipo="erro">{erroSalvar}</Aviso>}

      <div className="grid gap-8 pb-24 lg:grid-cols-[220px_1fr]">
        <nav aria-label="Partes da conta" className="hidden lg:block">
          <ul className="sticky top-8 m-0 flex list-none flex-col gap-1 p-0">
            {SECOES.map((s) => (
              <li key={s.id}>
                <a
                  href={`#${s.id}`}
                  className="flex min-h-11 items-center rounded-lg px-3 text-corpo-m text-tinta-600 no-underline hover:bg-verde-50 hover:text-tinta-900"
                >
                  {s.titulo}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="flex min-w-0 flex-col gap-6">
          <Secao
            id="dados"
            titulo="Dados pessoais"
            descricao="Usados para entrar no sistema e nos avisos por e-mail."
          >
            <Campo
              rotulo="Nome completo"
              name="nome"
              autoComplete="name"
              maxLength={120}
              value={nome}
              onChange={(e) => {
                setSalvo(false);
                setNome(e.target.value);
              }}
              erro={erroNome}
            />
            <BlocoEmail conta={conta} />
          </Secao>

          <Secao id="senha" titulo="Senha">
            <SecaoSenha conta={conta} />
          </Secao>

          <Secao
            id="aparelhos"
            titulo="Aparelhos conectados"
            descricao="Esqueceu a conta aberta em outro computador ou celular? Saia de lá por aqui."
          >
            <ListaDeAparelhos aparelhos={conta.aparelhos} />
            {conta.outras_sessoes === 0 && (
              <p className="m-0 text-corpo-s text-tinta-500" role="status">
                Só este aparelho está conectado.
              </p>
            )}
            {conta.outras_sessoes > 1 && (
              <div>
                <Botao
                  variant="secundario"
                  disabled={sessoes.isPending}
                  onClick={() => sessoes.mutate()}
                >
                  <LogOut aria-hidden="true" />
                  {sessoes.isPending ? "Saindo…" : "Sair de todos os outros"}
                </Botao>
              </div>
            )}
            {sessoes.isError && <Aviso tipo="erro">{mensagemDeEscrita(sessoes.error)}</Aviso>}
          </Secao>

          <Secao
            id="avisos"
            titulo="Avisos no sino"
            descricao="Escolha os alertas de Casos de controle que aparecem no sino para você."
          >
            <AvisosSino />
          </Secao>

          <Secao
            id="privacidade"
            titulo="Privacidade (LGPD)"
            descricao="Os dados são seus. Você pode levar uma cópia ou pedir para apagar tudo."
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0 flex-[1_1_320px]">
                <p className="m-0 text-corpo-l font-semibold text-tinta-900">
                  Baixar uma cópia dos meus dados
                </p>
                <p className="m-0 mt-1 text-corpo-m text-tinta-600">
                  Cadastro, materiais, movimentos, pedidos, regras e histórico de decisões, em
                  planilhas (.zip).
                </p>
              </div>
              {conta.pode_exportar ? (
                <Botao
                  variant="secundario"
                  aria-busy={copia.isPending || undefined}
                  disabled={copia.isPending}
                  onClick={() => copia.mutate()}
                >
                  <Download aria-hidden="true" />
                  {copia.isPending ? "Preparando a cópia…" : "Baixar cópia"}
                </Botao>
              ) : (
                <p className="m-0 text-corpo-s text-tinta-500">
                  Só a pessoa dona do espaço baixa a cópia.
                </p>
              )}
            </div>
            {copia.isError && (
              <Aviso tipo="erro">
                {copia.error instanceof ApiErro
                  ? copia.error.mensagem
                  : "Não foi possível baixar a cópia. Tente de novo."}
              </Aviso>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-borda pt-5">
              <div className="min-w-0 flex-[1_1_320px]">
                <p className="m-0 text-corpo-l font-semibold text-status-ruptura-texto">
                  Excluir conta
                </p>
                <p className="m-0 mt-1 text-corpo-m text-tinta-600">
                  A conta é bloqueada na hora e tudo é apagado em {conta.exclusao.prazo_dias} dias.
                  Não dá para desfazer pela tela.
                </p>
              </div>
              {conta.exclusao.pode_excluir ? (
                <Botao variant="secundario" onClick={() => setExcluirAberta(true)}>
                  <Trash2 aria-hidden="true" className="text-status-ruptura-texto" />
                  Excluir conta
                </Botao>
              ) : (
                <p className="m-0 max-w-[360px] text-corpo-s text-tinta-500">
                  {conta.exclusao.motivo}
                </p>
              )}
            </div>
          </Secao>
        </div>
      </div>

      <JanelaExcluir
        aberta={excluirAberta}
        aoMudar={setExcluirAberta}
        conta={conta}
        posicoes={plano.itens_usados}
      />

      <BarraSalvar
        visivel={alteracoes > 0}
        salvando={salvar.isPending}
        aoSalvar={aoSalvar}
        aoDescartar={aoDescartar}
        texto={
          alteracoes === 1 ? "1 alteração sem salvar." : `${alteracoes} alterações sem salvar.`
        }
      />
    </>
  );
}
