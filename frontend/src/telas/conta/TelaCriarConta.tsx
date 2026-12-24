/**
 * Criar conta (/criar-conta): cadastro aberto com espaço de demonstração (10/12/2026).
 * - Só abre quando o backend diz (GET /sessao/opcoes → cadastro). Fechado: explica e manda para
 *   Entrar.
 * - Nome, e-mail, senha (8 a 128) e o aceite dos Termos de uso e da Política de privacidade
 *   (obrigatório; vai a versão publicada, opcoes.termos_versao). POST /cadastro responde igual
 *   exista conta ou não; a tela mostra "confira seu e-mail".
 * - "Criar conta com Google" só depois do aceite (a ida leva a versão aceita).
 * - O que a demonstração inclui fica escrito antes do botão (sem surpresa depois): até 10 itens
 *   do MD, sem prazo, apagada depois de 180 dias sem entrar.
 * Leis de UX: Hick (um caminho principal), Proximidade (erro colado ao campo), Postel (e-mail com
 * espaços aceito), Tesler (o backend cria o espaço sozinho), Peak-end (confirmação diz o próximo
 * passo).
 */
import { CircleAlert, MailCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";

import { ApiErro } from "@/api/cliente";
import { useOpcoesEntrar } from "@/api/hooks";
import { linkCriarContaComGoogle, pedirCadastro } from "@/api/sessao";
import { Botao, variantesBotao } from "@/componentes/Botao";
import { Campo, CampoSenha } from "@/componentes/Campo";
import { LogoGoogle } from "@/componentes/LogoGoogle";
import { useContarVisita } from "@/lib/contarUso";
import { cn } from "@/lib/utils";

import { CascaConta } from "./CascaConta";

const MINIMO = 8;
const MAXIMO = 128;
const FRASE_TERMOS = "Os termos foram atualizados. Recarregue a página, leia e aceite de novo.";

type Erros = Partial<Record<"nome" | "email" | "senha" | "termos" | "geral", string>>;

function codigoDoDetalhe(e: unknown): string | null {
  if (!(e instanceof ApiErro)) return null;
  const detalhe = e.detalhe as { code?: unknown } | null;
  return typeof detalhe?.code === "string" ? detalhe.code : null;
}

export default function TelaCriarConta() {
  useContarVisita("criar_conta");
  const consulta = useOpcoesEntrar();
  const [busca] = useSearchParams();
  const opcoes = consulta.data;

  if (consulta.isPending) {
    return (
      <CascaConta rotulo="CRIAR CONTA" titulo="Criar conta grátis" descricao={null}>
        <p role="status" className="m-0 text-corpo-m text-tinta-600">
          Carregando…
        </p>
      </CascaConta>
    );
  }

  if (!opcoes?.cadastro || !opcoes.termos_versao) {
    return (
      <CascaConta
        rotulo="CRIAR CONTA"
        titulo="Cadastro ainda fechado"
        descricao="O cadastro aberto ainda não começou. Se você já tem conta, entre por aqui."
      >
        <Botao asChild size="grande" className="h-14 w-full text-base">
          <Link to="/entrar">Ir para Entrar</Link>
        </Botao>
      </CascaConta>
    );
  }

  return (
    <Formulario
      termos={opcoes.termos_versao}
      google={opcoes.google}
      termosVelhos={busca.get("erro") === "termos_desatualizados"}
    />
  );
}

function Formulario({
  termos,
  google,
  termosVelhos,
}: {
  termos: string;
  google: boolean;
  termosVelhos: boolean;
}) {
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [aceite, setAceite] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erros, setErros] = useState<Erros>(termosVelhos ? { geral: FRASE_TERMOS } : {});
  const [confirmacao, setConfirmacao] = useState<string | null>(null);

  async function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (enviando) return;
    const novos: Erros = {};
    if (nome.trim().length < 2) novos.nome = "Informe seu nome.";
    if (!email.trim().includes("@")) novos.email = "Digite seu e-mail.";
    if (senha.length < MINIMO || senha.length > MAXIMO)
      novos.senha = `A senha precisa ter de ${MINIMO} a ${MAXIMO} caracteres.`;
    if (!aceite) novos.termos = "Para criar a conta, aceite os termos e a política de privacidade.";
    setErros(novos);
    if (Object.keys(novos).length) return;
    setEnviando(true);
    try {
      const resposta = await pedirCadastro({
        nome: nome.trim(),
        email: email.trim(),
        senha,
        termos,
      });
      setConfirmacao(resposta.message);
    } catch (e) {
      const codigo = codigoDoDetalhe(e);
      const mensagem = e instanceof ApiErro ? e.mensagem : "Algo deu errado. Tente de novo.";
      if (codigo === "nome_invalido") setErros({ nome: mensagem });
      else if (codigo === "email_invalido") setErros({ email: mensagem });
      else if (codigo === "senha_invalida") setErros({ senha: mensagem });
      else if (codigo === "termos_desatualizados") setErros({ geral: FRASE_TERMOS });
      else if (e instanceof ApiErro && e.codigo === "nao_encontrado")
        setErros({ geral: "O cadastro não está aberto agora. Tente mais tarde." });
      else setErros({ geral: mensagem });
    } finally {
      setEnviando(false);
    }
  }

  if (confirmacao) {
    return (
      <CascaConta rotulo="CONFIRA SEU E-MAIL" titulo="Falta um passo" descricao={null}>
        <div role="status" className="flex items-start gap-3 rounded-lg bg-verde-50 p-4">
          <MailCheck aria-hidden="true" className="mt-0.5 size-5 flex-none text-verde-700" />
          <p className="m-0 text-corpo-m text-tinta-700">{confirmacao}</p>
        </div>
        <Botao asChild variant="secundario" size="grande" className="mt-8 h-14 w-full text-base">
          <Link to="/entrar">Ir para Entrar</Link>
        </Botao>
      </CascaConta>
    );
  }

  return (
    <CascaConta
      rotulo="CRIAR CONTA"
      titulo="Criar conta grátis"
      descricao="Você ganha um espaço de demonstração só seu: até 10 itens do MD, sem prazo para usar. Se ficar 180 dias sem entrar, ele é apagado (avisamos por e-mail antes)."
    >
      {erros.geral && (
        <p
          role="alert"
          className="mb-5 flex items-start gap-1.5 text-corpo-s text-status-ruptura-texto"
        >
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 flex-none" />
          {erros.geral}
        </p>
      )}
      <form
        onSubmit={(e) => void enviar(e)}
        noValidate
        aria-busy={enviando}
        className="flex flex-col gap-5"
      >
        <Campo
          rotulo="Nome"
          name="nome"
          autoComplete="name"
          required
          maxLength={120}
          value={nome}
          onChange={(e) => setNome(e.target.value)}
          erro={erros.nome}
        />
        <Campo
          rotulo="E-mail"
          type="email"
          name="email"
          autoComplete="email"
          inputMode="email"
          placeholder="voce@empresa.com.br"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          erro={erros.email}
        />
        <CampoSenha
          rotulo="Senha"
          name="senha"
          autoComplete="new-password"
          required
          value={senha}
          onChange={(e) => setSenha(e.target.value)}
          erro={erros.senha}
          ajuda={
            erros.senha ? undefined : `De ${MINIMO} a ${MAXIMO} caracteres. Pode ser uma frase.`
          }
        />
        <div className="flex flex-col gap-1.5">
          <label className="flex min-h-11 cursor-pointer items-start gap-3 text-corpo-m text-tinta-600">
            <input
              type="checkbox"
              checked={aceite}
              onChange={(e) => setAceite(e.target.checked)}
              aria-invalid={erros.termos ? true : undefined}
              aria-describedby={erros.termos ? "erro-termos" : undefined}
              className="mt-0.5 size-[22px] flex-none accent-verde-700"
            />
            <span>
              Li e aceito os{" "}
              <Link to="/termos" target="_blank" className="font-semibold text-verde-700">
                Termos de uso
              </Link>{" "}
              e a{" "}
              <Link to="/privacidade" target="_blank" className="font-semibold text-verde-700">
                Política de privacidade
              </Link>
              .
            </span>
          </label>
          {erros.termos && (
            <p id="erro-termos" className="m-0 text-corpo-s font-medium text-status-ruptura-texto">
              {erros.termos}
            </p>
          )}
        </div>
        <Botao type="submit" size="grande" disabled={enviando} className="h-14 text-base">
          {enviando ? "Criando…" : "Criar conta"}
        </Botao>
      </form>

      {google && (
        <>
          <div
            role="separator"
            aria-label="ou"
            className="my-6 flex items-center gap-4 text-[13px] text-tinta-500"
          >
            <span className="h-px flex-1 bg-borda" />
            ou
            <span className="h-px flex-1 bg-borda" />
          </div>
          {aceite ? (
            <a
              href={linkCriarContaComGoogle(termos)}
              className={cn(
                variantesBotao({ variant: "secundario" }),
                "h-[52px] w-full gap-3 no-underline",
              )}
            >
              <LogoGoogle />
              Criar conta com Google
            </a>
          ) : (
            <>
              <Botao
                type="button"
                variant="secundario"
                disabled
                aria-describedby="dica-google"
                className="h-[52px] w-full gap-3"
              >
                <LogoGoogle />
                Criar conta com Google
              </Botao>
              <p id="dica-google" className="mt-2 mb-0 text-center text-corpo-s text-tinta-500">
                Aceite os termos acima para usar o Google.
              </p>
            </>
          )}
        </>
      )}
    </CascaConta>
  );
}
