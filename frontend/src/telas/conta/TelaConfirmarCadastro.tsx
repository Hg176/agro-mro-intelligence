/**
 * Confirmar cadastro (/confirmar-cadastro#token=...), aberta pelo link do e-mail.
 * - O token vem no FRAGMENTO (#), como no "redefinir senha": não vai ao servidor no GET da página
 *   nem aparece em log. A tela guarda o token em memória e tira o fragmento da barra na hora.
 * - Primeiro confere o link (POST /cadastro/conferir). A conta só é criada no clique em
 *   "Começar minha demonstração" (POST /cadastro/confirmar): leitores automáticos de link (antivírus
 *   do e-mail) abrem a página, mas não clicam.
 * - Deu certo: o backend já abriu a sessão no espaço de demonstração; a tela limpa o cache e vai
 *   para a Visão geral. 409 conta_existente: manda entrar.
 * Leis de UX: Hick (um botão), Peak-end (entra direto no produto), Doherty (estado "Criando…").
 */
import { useQueryClient } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { ApiErro } from "@/api/cliente";
import { confirmarCadastro, conferirLinkDeCadastro } from "@/api/sessao";
import { Botao } from "@/componentes/Botao";

import { CascaConta } from "./CascaConta";
import { tokenDoFragmento } from "./TelaRedefinirSenha";

type Estado = "conferindo" | "valido" | "invalido" | "existe" | "erro";

function codigoDoDetalhe(e: unknown): string | null {
  if (!(e instanceof ApiErro)) return null;
  const detalhe = e.detalhe as { code?: unknown } | null;
  return typeof detalhe?.code === "string" ? detalhe.code : null;
}

export default function TelaConfirmarCadastro() {
  const local = useLocation();
  const navegar = useNavigate();
  const cliente = useQueryClient();
  const [token] = useState(() => tokenDoFragmento(local.hash));
  const [estado, setEstado] = useState<Estado>(token ? "conferindo" : "invalido");
  const [criando, setCriando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    if (local.hash)
      void navegar({ pathname: local.pathname, search: local.search }, { replace: true });
  }, [local.hash, local.pathname, local.search, navegar]);

  useEffect(() => {
    if (!token) return;
    let ativo = true;
    conferirLinkDeCadastro(token)
      .then(() => ativo && setEstado("valido"))
      .catch((e: unknown) => {
        if (ativo) setEstado(codigoDoDetalhe(e) === "link_invalido" ? "invalido" : "erro");
      });
    return () => {
      ativo = false;
    };
  }, [token]);

  async function comecar() {
    if (criando || !token) return;
    setCriando(true);
    setErro(null);
    try {
      await confirmarCadastro(token);
      // A sessão nova manda: nada do cache anterior sobrevive.
      cliente.removeQueries();
      void navegar("/app/visao-geral", { replace: true });
    } catch (e) {
      const codigo = codigoDoDetalhe(e);
      if (codigo === "link_invalido") setEstado("invalido");
      else if (codigo === "conta_existente") setEstado("existe");
      else setErro(e instanceof ApiErro ? e.mensagem : "Algo deu errado. Tente de novo.");
      setCriando(false);
    }
  }

  if (estado === "conferindo") {
    return (
      <CascaConta rotulo="CONFIRMAR CADASTRO" titulo="Confirmar cadastro" descricao={null}>
        <p role="status" className="m-0 text-corpo-m text-tinta-600">
          Conferindo o link…
        </p>
      </CascaConta>
    );
  }

  if (estado === "existe") {
    return (
      <CascaConta
        rotulo="CONFIRMAR CADASTRO"
        titulo="Você já tem uma conta"
        descricao="Já existe uma conta com este e-mail. Entre com ela ou use “Esqueci a senha”."
      >
        <Botao asChild size="grande" className="h-14 w-full text-base">
          <Link to="/entrar">Ir para Entrar</Link>
        </Botao>
      </CascaConta>
    );
  }

  if (estado === "invalido" || estado === "erro") {
    return (
      <CascaConta
        rotulo="CONFIRMAR CADASTRO"
        titulo={estado === "invalido" ? "Este link não vale mais" : "Não foi possível abrir o link"}
        descricao={
          estado === "invalido"
            ? "O link venceu (ele vale 24 horas) ou já foi usado. Se a conta já foi criada, é só entrar; se não, faça o cadastro de novo."
            : "Confira sua internet e abra o link do e-mail de novo."
        }
      >
        <div className="flex flex-col gap-3">
          <Botao asChild size="grande" className="h-14 w-full text-base">
            <Link to="/entrar">Ir para Entrar</Link>
          </Botao>
          {estado === "invalido" && (
            <Botao asChild variant="secundario" size="grande" className="h-14 w-full text-base">
              <Link to="/criar-conta">Fazer o cadastro de novo</Link>
            </Botao>
          )}
        </div>
      </CascaConta>
    );
  }

  return (
    <CascaConta
      rotulo="CONFIRMAR CADASTRO"
      titulo="E-mail confirmado"
      descricao="Tudo pronto para criar sua conta e o seu espaço de demonstração."
    >
      {erro && (
        <p
          role="alert"
          className="mb-5 flex items-start gap-1.5 text-corpo-s text-status-ruptura-texto"
        >
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 flex-none" />
          {erro}
        </p>
      )}
      <Botao
        type="button"
        size="grande"
        disabled={criando}
        onClick={() => void comecar()}
        className="h-14 w-full text-base"
      >
        {criando ? "Criando…" : "Começar minha demonstração"}
      </Botao>
    </CascaConta>
  );
}
