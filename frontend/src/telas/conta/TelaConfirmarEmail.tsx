/**
 * Confirmar e-mail novo (/confirmar-email#token=...), aberta pelo link enviado ao e-mail NOVO
 * depois de "Trocar e-mail" na tela Minha conta.
 * - O token vem no fragmento (#), como no Redefinir senha: não vai para log nem Referer. A tela
 *   guarda o token em memória e tira o fragmento da barra de endereço na hora.
 * - Confirma sozinha ao abrir (POST /conta/email/confirmar, pública: o link pode abrir em outro
 *   aparelho, sem sessão). Deu certo: "E-mail trocado"; vencido ou usado: pedir de novo.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { chaves } from "@/api/chaves";
import { ApiErro } from "@/api/cliente";
import { confirmarTrocaDeEmail } from "@/api/conta";
import { Botao } from "@/componentes/Botao";

import { CascaConta } from "./CascaConta";
import { tokenDoFragmento } from "./TelaRedefinirSenha";

type Estado = "confirmando" | "feito" | "invalido" | "erro";

export default function TelaConfirmarEmail() {
  const local = useLocation();
  const navegar = useNavigate();
  const cliente = useQueryClient();
  const [token] = useState(() => tokenDoFragmento(local.hash));
  const [estado, setEstado] = useState<Estado>(token ? "confirmando" : "invalido");

  useEffect(() => {
    if (local.hash)
      void navegar({ pathname: local.pathname, search: local.search }, { replace: true });
  }, [local.hash, local.pathname, local.search, navegar]);

  useEffect(() => {
    if (!token) return;
    let ativo = true;
    confirmarTrocaDeEmail(token)
      .then(() => {
        if (!ativo) return;
        setEstado("feito");
        void cliente.invalidateQueries({ queryKey: chaves.sessao });
        void cliente.invalidateQueries({ queryKey: chaves.conta });
      })
      .catch((e: unknown) => {
        if (!ativo) return;
        const codigo =
          e instanceof ApiErro ? (e.detalhe as { code?: unknown } | null)?.code : undefined;
        setEstado(codigo === "link_invalido" ? "invalido" : "erro");
      });
    return () => {
      ativo = false;
    };
  }, [token, cliente]);

  if (estado === "confirmando") {
    return (
      <CascaConta rotulo="E-MAIL NOVO" titulo="Confirmando o e-mail novo" descricao={null}>
        <p role="status" className="m-0 text-corpo-m text-tinta-600">
          Conferindo o link…
        </p>
      </CascaConta>
    );
  }

  if (estado === "feito") {
    return (
      <CascaConta
        rotulo="E-MAIL NOVO"
        titulo="E-mail trocado"
        descricao="Daqui em diante, entre com o e-mail novo. Avisamos o e-mail antigo da troca."
      >
        <Botao asChild size="grande" className="h-14 w-full text-base">
          <Link to="/app/conta">Ir para Minha conta</Link>
        </Botao>
      </CascaConta>
    );
  }

  return (
    <CascaConta
      rotulo="E-MAIL NOVO"
      titulo={estado === "invalido" ? "Este link não vale mais" : "Não foi possível confirmar"}
      descricao={
        estado === "invalido"
          ? "O link venceu (ele vale 24 horas), já foi usado ou uma troca mais nova foi pedida. Peça a troca de novo na tela Minha conta."
          : "Confira sua internet e abra o link do e-mail de novo."
      }
    >
      <Botao asChild size="grande" className="h-14 w-full text-base">
        <Link to="/app/conta">Ir para Minha conta</Link>
      </Botao>
    </CascaConta>
  );
}
