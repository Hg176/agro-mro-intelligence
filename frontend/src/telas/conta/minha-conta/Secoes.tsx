/**
 * Partes da tela Minha conta que abrem um formulário próprio (troca de e-mail, troca de senha,
 * excluir conta). Cada uma manda a escrita uma vez: sem retry automático (escrita incerta
 * mostra "não sabemos se salvou").
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, CircleAlert, CircleCheck, Circle } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";

import { chaves } from "@/api/chaves";
import {
  cancelarTrocaDeEmail,
  excluirConta,
  pedirTrocaDeEmail,
  trocarSenha,
  type DadosConta,
} from "@/api/conta";
import { Botao } from "@/componentes/Botao";
import { Campo, CampoSenha } from "@/componentes/Campo";
import { Janela } from "@/componentes/Janela";
import { dataComHora } from "@/lib/formato";
import { cn } from "@/lib/utils";

import { codigoDoErro, mensagemDeEscrita, SENHA_MAXIMO, SENHA_MINIMO } from "./textos";

export function Aviso({ tipo, children }: { tipo: "ok" | "erro"; children: ReactNode }) {
  const Icone = tipo === "ok" ? CircleCheck : CircleAlert;
  return (
    <p
      role={tipo === "ok" ? "status" : "alert"}
      className={cn(
        "m-0 flex items-start gap-2 rounded-lg px-4 py-3 text-corpo-m",
        tipo === "ok"
          ? "bg-verde-50 text-verde-800"
          : "bg-status-ruptura-bg text-status-ruptura-texto",
      )}
    >
      <Icone aria-hidden="true" className="mt-0.5 size-5 flex-none" />
      <span>{children}</span>
    </p>
  );
}

/* ------------------------------------------------------------------------------------------
 * E-mail de acesso
 * ---------------------------------------------------------------------------------------- */

export function BlocoEmail({ conta }: { conta: DadosConta }) {
  const cliente = useQueryClient();
  const [aberto, setAberto] = useState(false);
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [erroEmail, setErroEmail] = useState<string | null>(null);
  const [erroSenha, setErroSenha] = useState<string | null>(null);
  const [erroGeral, setErroGeral] = useState<string | null>(null);

  const pedir = useMutation({
    mutationFn: () => pedirTrocaDeEmail(email.trim(), senha),
    onSuccess: async () => {
      setAberto(false);
      setEmail("");
      setSenha("");
      await cliente.invalidateQueries({ queryKey: chaves.conta });
    },
    onError: (e) => {
      const codigo = codigoDoErro(e);
      if (codigo === "email_invalido" || codigo === "email_igual")
        setErroEmail(mensagemDeEscrita(e));
      else if (codigo === "senha_atual_incorreta") setErroSenha(mensagemDeEscrita(e));
      else setErroGeral(mensagemDeEscrita(e));
    },
  });
  const desistir = useMutation({
    mutationFn: cancelarTrocaDeEmail,
    onSettled: () => cliente.invalidateQueries({ queryKey: chaves.conta }),
  });

  function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (pedir.isPending) return;
    setErroEmail(null);
    setErroSenha(null);
    setErroGeral(null);
    const valido = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim());
    if (!valido) setErroEmail("Confira o e-mail: falta o @ ou o domínio (ex.: voce@empresa.com).");
    if (!senha) setErroSenha("Digite a sua senha atual.");
    if (valido && senha) pedir.mutate();
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="m-0 text-corpo-s font-medium text-tinta-600">E-mail de acesso</p>
          <p className="m-0 mt-1 text-corpo-l text-tinta-900">{conta.email}</p>
        </div>
        {conta.troca_email_disponivel && !aberto && (
          <Botao variant="secundario" onClick={() => setAberto(true)}>
            Trocar e-mail
          </Botao>
        )}
      </div>

      {!conta.troca_email_disponivel && (
        <p className="m-0 text-corpo-s text-tinta-500">
          Para trocar o e-mail de acesso,{" "}
          <Link to="/app/suporte" className="font-semibold text-verde-700">
            fale com o suporte
          </Link>
          .
        </p>
      )}

      {conta.email_pendente && !aberto && (
        <div className="flex flex-col gap-2 rounded-lg bg-status-alerta-bg px-4 py-3">
          <p className="m-0 text-corpo-m text-status-alerta-texto">
            Enviamos um link para <strong>{conta.email_pendente.email}</strong>. Até você clicar
            nele, continue entrando com {conta.email}. O link vale até{" "}
            {dataComHora(conta.email_pendente.expira_em)}.
          </p>
          <div>
            <Botao
              variant="fantasma"
              onClick={() => desistir.mutate()}
              disabled={desistir.isPending}
            >
              Desistir da troca
            </Botao>
          </div>
        </div>
      )}

      {aberto && (
        <form
          onSubmit={enviar}
          noValidate
          aria-label="Trocar e-mail"
          aria-busy={pedir.isPending}
          className="flex flex-col gap-4 rounded-xl border border-borda p-5"
        >
          <p className="m-0 text-corpo-m text-tinta-600">
            Trocar o e-mail pede a sua senha e um clique no link que vamos mandar para o e-mail
            novo.
          </p>
          <Campo
            rotulo="E-mail novo"
            type="email"
            name="email-novo"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            erro={erroEmail}
          />
          <CampoSenha
            rotulo="Sua senha atual"
            name="senha-atual-email"
            autoComplete="current-password"
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
            erro={erroSenha}
          />
          {erroGeral && <Aviso tipo="erro">{erroGeral}</Aviso>}
          <div className="flex flex-wrap gap-3">
            <Botao type="submit" disabled={pedir.isPending}>
              {pedir.isPending ? "Enviando…" : "Enviar link de confirmação"}
            </Botao>
            <Botao
              type="button"
              variant="fantasma"
              onClick={() => {
                setAberto(false);
                setErroEmail(null);
                setErroSenha(null);
                setErroGeral(null);
              }}
            >
              Cancelar
            </Botao>
          </div>
        </form>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------
 * Senha
 * ---------------------------------------------------------------------------------------- */

function Regra({ ok, children }: { ok: boolean; children: ReactNode }) {
  const Icone = ok ? Check : Circle;
  return (
    <li className={cn("flex items-center gap-2", ok ? "text-verde-700" : "text-tinta-500")}>
      <Icone aria-hidden="true" className="size-4 flex-none" />
      <span>
        {children}
        <span className="sr-only">{ok ? " (atendida)" : " (falta)"}</span>
      </span>
    </li>
  );
}

export function SecaoSenha({ conta }: { conta: DadosConta }) {
  const cliente = useQueryClient();
  const [aberto, setAberto] = useState(false);
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [repetida, setRepetida] = useState("");
  const [erroAtual, setErroAtual] = useState<string | null>(null);
  const [erroGeral, setErroGeral] = useState<string | null>(null);
  const [feito, setFeito] = useState<string | null>(null);

  const tamanhoOk = nova.length >= SENHA_MINIMO && nova.length <= SENHA_MAXIMO;
  const iguais = nova.length > 0 && nova === repetida;

  const salvar = useMutation({
    mutationFn: () => trocarSenha(atual, nova),
    onSuccess: async (r) => {
      setAberto(false);
      setAtual("");
      setNova("");
      setRepetida("");
      setFeito(
        r.outras_sessoes_encerradas > 0
          ? `Senha alterada. ${r.outras_sessoes_encerradas === 1 ? "O outro aparelho saiu" : `Os outros ${r.outras_sessoes_encerradas} aparelhos saíram`} da conta.`
          : "Senha alterada.",
      );
      await cliente.invalidateQueries({ queryKey: chaves.conta });
    },
    onError: (e) => {
      if (codigoDoErro(e) === "senha_atual_incorreta") setErroAtual(mensagemDeEscrita(e));
      else setErroGeral(mensagemDeEscrita(e));
    },
  });

  function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (salvar.isPending) return;
    setErroAtual(atual ? null : "Digite a sua senha atual.");
    setErroGeral(null);
    if (!atual) return;
    if (!tamanhoOk || !iguais) {
      setErroGeral("A senha nova ainda não atende às regras abaixo.");
      return;
    }
    salvar.mutate();
  }

  return (
    <div className="flex flex-col gap-3">
      {feito && <Aviso tipo="ok">{feito}</Aviso>}
      {!aberto && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="m-0 text-corpo-m text-tinta-600">
            Ao trocar, os outros aparelhos saem da conta. Este continua conectado.
          </p>
          <Botao
            variant="secundario"
            onClick={() => {
              setFeito(null);
              setAberto(true);
            }}
          >
            Alterar senha
          </Botao>
        </div>
      )}
      {conta.google_ligado && (
        <p className="m-0 text-corpo-s text-tinta-500">
          Você também entra com o Google. Se nunca criou uma senha, crie pelo{" "}
          <Link to="/esqueci-senha" className="text-verde-700 underline">
            Esqueci a senha
          </Link>
          .
        </p>
      )}
      {aberto && (
        <form
          onSubmit={enviar}
          noValidate
          aria-label="Alterar senha"
          aria-busy={salvar.isPending}
          className="flex flex-col gap-4 rounded-xl border border-borda p-5"
        >
          <CampoSenha
            rotulo="Senha atual"
            name="senha-atual"
            autoComplete="current-password"
            value={atual}
            onChange={(e) => setAtual(e.target.value)}
            erro={erroAtual}
          />
          <CampoSenha
            rotulo="Nova senha"
            name="nova-senha"
            autoComplete="new-password"
            value={nova}
            onChange={(e) => setNova(e.target.value)}
          />
          <CampoSenha
            rotulo="Repita a nova senha"
            name="repetir-senha"
            autoComplete="new-password"
            value={repetida}
            onChange={(e) => setRepetida(e.target.value)}
          />
          <ul
            aria-label="Regras da senha nova"
            className="m-0 flex list-none flex-col gap-1.5 p-0 text-corpo-s"
          >
            <Regra ok={tamanhoOk}>
              De {SENHA_MINIMO} a {SENHA_MAXIMO} caracteres (uma frase fácil de lembrar vale)
            </Regra>
            <Regra ok={iguais}>As duas senhas novas iguais</Regra>
          </ul>
          {erroGeral && <Aviso tipo="erro">{erroGeral}</Aviso>}
          <div className="flex flex-wrap gap-3">
            <Botao type="submit" disabled={salvar.isPending}>
              {salvar.isPending ? "Salvando…" : "Salvar nova senha"}
            </Botao>
            <Botao
              type="button"
              variant="fantasma"
              onClick={() => {
                setAberto(false);
                setErroAtual(null);
                setErroGeral(null);
              }}
            >
              Cancelar
            </Botao>
          </div>
        </form>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------
 * Excluir conta
 * ---------------------------------------------------------------------------------------- */

export function JanelaExcluir({
  aberta,
  aoMudar,
  conta,
  posicoes,
}: {
  aberta: boolean;
  aoMudar: (aberta: boolean) => void;
  conta: DadosConta;
  posicoes: number;
}) {
  const navegar = useNavigate();
  const cliente = useQueryClient();
  const [palavra, setPalavra] = useState("");
  const [senha, setSenha] = useState("");
  const [erroSenha, setErroSenha] = useState<string | null>(null);
  const [erroGeral, setErroGeral] = useState<string | null>(null);
  const liberado = palavra === "EXCLUIR" && senha.length > 0;

  const excluir = useMutation({
    mutationFn: () => excluirConta(senha, palavra),
    onSuccess: () => {
      cliente.clear();
      void navegar("/entrar?aviso=conta_excluida", { replace: true });
    },
    onError: (e) => {
      if (codigoDoErro(e) === "senha_atual_incorreta") setErroSenha(mensagemDeEscrita(e));
      else setErroGeral(mensagemDeEscrita(e));
    },
  });

  const mudar = (aberto: boolean) => {
    if (excluir.isPending) return;
    if (!aberto) {
      setPalavra("");
      setSenha("");
      setErroSenha(null);
      setErroGeral(null);
    }
    aoMudar(aberto);
  };

  return (
    <Janela
      aberta={aberta}
      aoMudar={mudar}
      rotulo="Privacidade"
      titulo="Excluir conta"
      descricao={
        <>
          Isso apaga os <strong>{posicoes.toLocaleString("pt-BR")} itens</strong>, os movimentos, as
          regras e os casos de planejamento da sua conta. A conta fica bloqueada agora e tudo é
          apagado em {conta.exclusao.prazo_dias} dias. Não dá para desfazer pela tela.
        </>
      }
      rodape={
        <>
          <Botao variant="secundario" onClick={() => mudar(false)} disabled={excluir.isPending}>
            Manter minha conta
          </Botao>
          <Botao
            variant="perigo"
            disabled={!liberado || excluir.isPending}
            onClick={() => {
              setErroSenha(null);
              setErroGeral(null);
              excluir.mutate();
            }}
          >
            {excluir.isPending ? "Excluindo…" : "Excluir definitivamente"}
          </Botao>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <CampoSenha
          rotulo="Sua senha atual"
          name="senha-excluir"
          autoComplete="current-password"
          value={senha}
          onChange={(e) => setSenha(e.target.value)}
          erro={erroSenha}
        />
        <Campo
          rotulo="Para confirmar, escreva EXCLUIR"
          name="palavra-excluir"
          autoComplete="off"
          spellCheck={false}
          value={palavra}
          onChange={(e) => setPalavra(e.target.value)}
        />
        {erroGeral && <Aviso tipo="erro">{erroGeral}</Aviso>}
      </div>
    </Janela>
  );
}
