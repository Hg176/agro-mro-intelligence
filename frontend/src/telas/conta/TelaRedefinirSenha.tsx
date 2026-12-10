/**
 * Redefinir senha (/redefinir-senha#token=...), aberta pelo link do e-mail.
 * - O token vem no FRAGMENTO (#): o navegador não manda o fragmento ao servidor, então ele não
 *   aparece em log nem no Referer. A tela guarda o token em memória e tira o fragmento da barra
 *   de endereço na hora (replace), antes de qualquer chamada.
 * - Primeiro confere o link (POST /senha/conferir): vencido ou usado mostra "peça um link novo"
 *   antes de a pessoa digitar a senha.
 * - Senha nova + confirmação (de 8 a 128; as duas iguais). POST /senha/redefinir; deu certo:
 *   /entrar?aviso=senha_alterada (todas as sessões foram encerradas pelo backend).
 * Leis de UX: Postel (aceita frase com espaços), Proximidade (erro colado ao campo), Peak-end
 * (sai daqui com a confirmação na tela Entrar).
 */
import { CircleAlert } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { ApiErro } from "@/api/cliente";
import { conferirLinkDeSenha, redefinirSenha } from "@/api/sessao";
import { Botao } from "@/componentes/Botao";
import { CampoSenha } from "@/componentes/Campo";

import { CascaConta } from "./CascaConta";

const MINIMO = 8;
const MAXIMO = 128;

export function tokenDoFragmento(fragmento: string): string | null {
  const valor = new URLSearchParams(fragmento.replace(/^#/, "")).get("token");
  return valor && /^[A-Za-z0-9_-]{20,200}$/.test(valor) ? valor : null;
}

function codigoDoDetalhe(e: unknown): string | null {
  if (!(e instanceof ApiErro)) return null;
  const detalhe = e.detalhe as { code?: unknown } | null;
  return typeof detalhe?.code === "string" ? detalhe.code : null;
}

type Estado = "conferindo" | "valido" | "invalido" | "erro";

export default function TelaRedefinirSenha() {
  const local = useLocation();
  const navegar = useNavigate();
  // Lido uma vez só; depois o fragmento some da barra de endereço.
  const [token] = useState(() => tokenDoFragmento(local.hash));
  const [estado, setEstado] = useState<Estado>(token ? "conferindo" : "invalido");

  useEffect(() => {
    if (local.hash)
      void navegar({ pathname: local.pathname, search: local.search }, { replace: true });
  }, [local.hash, local.pathname, local.search, navegar]);

  useEffect(() => {
    if (!token) return;
    let ativo = true;
    conferirLinkDeSenha(token)
      .then(() => ativo && setEstado("valido"))
      .catch((e: unknown) => {
        if (ativo) setEstado(codigoDoDetalhe(e) === "link_invalido" ? "invalido" : "erro");
      });
    return () => {
      ativo = false;
    };
  }, [token]);

  if (estado === "conferindo") {
    return (
      <CascaConta rotulo="NOVA SENHA" titulo="Criar senha nova" descricao={null}>
        <p role="status" className="m-0 text-corpo-m text-tinta-600">
          Conferindo o link…
        </p>
      </CascaConta>
    );
  }

  if (estado === "invalido" || estado === "erro") {
    return (
      <CascaConta
        rotulo="NOVA SENHA"
        titulo={estado === "invalido" ? "Este link não vale mais" : "Não foi possível abrir o link"}
        descricao={
          estado === "invalido"
            ? "O link venceu (ele vale 30 minutos), já foi usado ou um link mais novo foi pedido. Peça outro: leva um minuto."
            : "Confira sua internet e abra o link do e-mail de novo."
        }
      >
        <Botao asChild size="grande" className="h-14 w-full text-base">
          <Link to="/esqueci-senha">Pedir link novo</Link>
        </Botao>
      </CascaConta>
    );
  }

  return <Formulario token={token as string} aoInvalidar={() => setEstado("invalido")} />;
}

function Formulario({ token, aoInvalidar }: { token: string; aoInvalidar: () => void }) {
  const navegar = useNavigate();
  const [senha, setSenha] = useState("");
  const [confirmacao, setConfirmacao] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erroSenha, setErroSenha] = useState<string | null>(null);
  const [erroConfirmacao, setErroConfirmacao] = useState<string | null>(null);
  const [erroGeral, setErroGeral] = useState<string | null>(null);

  async function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (enviando) return;
    setErroGeral(null);
    const tamanhoOk = senha.length >= MINIMO && senha.length <= MAXIMO;
    setErroSenha(tamanhoOk ? null : `A senha precisa ter de ${MINIMO} a ${MAXIMO} caracteres.`);
    setErroConfirmacao(
      tamanhoOk && senha !== confirmacao ? "As duas senhas não são iguais." : null,
    );
    if (!tamanhoOk || senha !== confirmacao) return;
    setEnviando(true);
    try {
      await redefinirSenha(token, senha);
      void navegar("/entrar?aviso=senha_alterada", { replace: true });
    } catch (e) {
      const codigo = codigoDoDetalhe(e);
      if (codigo === "link_invalido") aoInvalidar();
      else if (codigo === "senha_invalida") setErroSenha((e as ApiErro).mensagem);
      else setErroGeral(e instanceof ApiErro ? e.mensagem : "Algo deu errado. Tente de novo.");
      setEnviando(false);
    }
  }

  return (
    <CascaConta
      rotulo="NOVA SENHA"
      titulo="Criar senha nova"
      descricao="Depois de salvar, todos os aparelhos conectados saem da conta e você entra de novo com a senha nova."
    >
      <form
        onSubmit={(e) => void enviar(e)}
        noValidate
        aria-busy={enviando}
        className="flex flex-col gap-5"
      >
        <CampoSenha
          rotulo="Senha nova"
          name="nova-senha"
          autoComplete="new-password"
          required
          value={senha}
          onChange={(e) => setSenha(e.target.value)}
          erro={erroSenha}
          ajuda="De 8 a 128 caracteres. Uma frase fácil de lembrar é melhor que uma senha curta."
        />
        <CampoSenha
          rotulo="Repita a senha nova"
          name="confirmar-senha"
          autoComplete="new-password"
          required
          value={confirmacao}
          onChange={(e) => setConfirmacao(e.target.value)}
          erro={erroConfirmacao}
        />
        {erroGeral && (
          <p
            role="alert"
            className="m-0 flex items-start gap-1.5 text-corpo-s text-status-ruptura-texto"
          >
            <CircleAlert aria-hidden="true" className="mt-0.5 size-4 flex-none" />
            {erroGeral}
          </p>
        )}
        <Botao type="submit" size="grande" disabled={enviando} className="h-14 text-base">
          {enviando ? "Salvando…" : "Salvar senha nova"}
        </Botao>
      </form>
    </CascaConta>
  );
}
