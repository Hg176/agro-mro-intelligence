/**
 * Entrada do painel. A senha já foi conferida no login; aqui a pessoa prova que também tem o e-mail,
 * por um link que só vale neste navegador. Leis: Hick (uma ação por tela), Jakob (o mesmo desenho das
 * telas de senha e confirmação), Pico-fim (o link abre direto na fila).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Navigate, Outlet, useLocation, useNavigate } from "react-router";

import {
  aoFecharPainel,
  codigoDoDetalhe,
  confirmarAcesso,
  pedirLinkDeAcesso,
  type AcessoPainel,
} from "@/api/admin";
import { chaves } from "@/api/chaves";
import { ApiErro } from "@/api/cliente";
import { useAcessoPainel } from "@/api/hooks/admin";
import { Botao } from "@/componentes/Botao";
import { CarregandoPagina } from "@/componentes/CarregandoPagina";
import { ErroDaTela } from "@/componentes/ErroDaTela";
import { ComTitulo } from "@/rotas/TituloDaAba";
import { useSairAoExpirar } from "@/sessao/useSairAoExpirar";
import { CascaConta } from "@/telas/conta/CascaConta";
import { tokenDoFragmento } from "@/telas/conta/TelaRedefinirSenha";
import { CascaPainel } from "@/telas/painel/CascaPainel";
import { NaoEncontrada } from "@/telas/provisorias";

const FILA = "/admin/chamados";
const CASCA = {
  rotulo: "PAINEL DA EQUIPE",
  voltar: { para: "/app/visao-geral", texto: "Voltar ao sistema" },
};

function mensagem(erro: unknown): string | null {
  if (!erro) return null;
  return erro instanceof ApiErro ? erro.mensagem : "Algo deu errado. Tente de novo.";
}

function Alerta({ children }: { children: string | null }) {
  return children ? (
    <p role="alert" className="m-0 text-corpo-m text-status-ruptura-texto">
      {children}
    </p>
  ) : null;
}

function PedirLink({ email, aoPedir }: { email?: AcessoPainel["email"]; aoPedir?: () => void }) {
  const pedir = useMutation({ mutationFn: pedirLinkDeAcesso, onSuccess: aoPedir });
  return (
    <div className="flex flex-col gap-4">
      {pedir.data && (
        <p role="status" className="m-0 rounded-lg bg-verde-100 p-4 text-corpo-m text-tinta-900">
          Link enviado para <b>{pedir.data.email}</b>. Ele vale {pedir.data.minutos} minutos e
          funciona uma vez. Abra neste mesmo navegador.
        </p>
      )}
      <Alerta>{mensagem(pedir.error)}</Alerta>
      <Botao
        size="grande"
        variant={pedir.data ? "secundario" : "default"}
        disabled={pedir.isPending}
        aria-busy={pedir.isPending || undefined}
        onClick={() => pedir.mutate()}
      >
        {pedir.isPending
          ? "Enviando…"
          : pedir.data
            ? "Enviar outro link"
            : email
              ? `Enviar link para ${email}`
              : "Enviar outro link"}
      </Botao>
    </div>
  );
}

function ConfirmeQueEVoce({ acesso, aoPedir }: { acesso: AcessoPainel; aoPedir: () => void }) {
  return (
    <ComTitulo titulo="Confirmar acesso ao painel">
      <CascaConta
        {...CASCA}
        titulo="Confirme que é você"
        descricao="O painel mostra dados de clientes. Por isso, além da senha, pedimos uma confirmação pelo seu e-mail. Depois ele fica aberto por 12 horas neste navegador."
      >
        {acesso.email_ligado ? (
          <PedirLink email={acesso.email} aoPedir={aoPedir} />
        ) : (
          <Alerta>
            O envio de e-mail está desligado neste servidor, então não dá para confirmar o acesso.
          </Alerta>
        )}
      </CascaConta>
    </ComTitulo>
  );
}

/** Sem sessão → Entrar; fora da equipe → 404; falta confirmar → pede o link; senão, o painel. */
export function GuardaPainel() {
  const local = useLocation();
  const cliente = useQueryClient();
  const [aguardando, setAguardando] = useState(false);
  const consulta = useAcessoPainel({ aguardando });
  useSairAoExpirar(`${local.pathname}${local.search}`);

  // O acesso venceu (12 h) no meio do uso: nada de cliente continua na memória.
  useEffect(
    () =>
      aoFecharPainel(() => {
        setAguardando(false);
        void cliente.invalidateQueries({ queryKey: chaves.acessoPainel });
      }),
    [cliente],
  );
  const fechado = consulta.data?.confirmado === false;
  useEffect(() => {
    if (fechado) cliente.removeQueries({ queryKey: chaves.painel });
  }, [fechado, cliente]);

  if (consulta.data?.confirmado) {
    return (
      <CascaPainel acesso={consulta.data}>
        <Outlet />
      </CascaPainel>
    );
  }
  if (consulta.data) {
    return <ConfirmeQueEVoce acesso={consulta.data} aoPedir={() => setAguardando(true)} />;
  }
  if (consulta.isError) {
    if (consulta.error instanceof ApiErro && consulta.error.status === 404) {
      return (
        <ComTitulo titulo="Página não encontrada">
          <NaoEncontrada dentroDoApp={false} />
        </ComTitulo>
      );
    }
    // 401: useSairAoExpirar já está levando para Entrar.
    if (consulta.error instanceof ApiErro && consulta.error.sessaoExpirada) return null;
    return (
      <main className="mx-auto max-w-3xl p-esp-24">
        <ErroDaTela
          titulo="Não foi possível abrir o painel."
          erro={consulta.error}
          aoTentarDeNovo={() => void consulta.refetch()}
        />
      </main>
    );
  }
  return <CarregandoPagina />;
}

/** /admin/confirmar#token=...: o link do e-mail. O token some do endereço na hora. */
export function TelaConfirmarAcesso() {
  const local = useLocation();
  const navegar = useNavigate();
  const cliente = useQueryClient();
  const [token] = useState(() => tokenDoFragmento(local.hash));
  const usado = useRef(false);
  useSairAoExpirar(FILA);
  const confirmar = useMutation({
    mutationFn: confirmarAcesso,
    onSuccess: () => {
      cliente.removeQueries({ queryKey: chaves.acessoPainel });
      void navegar(FILA, { replace: true });
    },
  });
  const { mutate } = confirmar;

  useEffect(() => {
    // Sem token (link cortado) quem limpa o endereço é o Navigate abaixo: os dois juntos deixavam a
    // página em branco.
    if (token && local.hash) void navegar(local.pathname, { replace: true });
  }, [token, local.hash, local.pathname, navegar]);

  useEffect(() => {
    // Uma vez só: o link funciona uma vez.
    if (!token || usado.current) return;
    usado.current = true;
    mutate(token);
  }, [token, mutate]);

  if (!token) return <Navigate to={FILA} replace />;
  const { error } = confirmar;
  if (!error) {
    return (
      <CascaConta {...CASCA} titulo="Abrindo o painel" descricao={null}>
        <p role="status" className="m-0 text-corpo-m text-tinta-600">
          Conferindo o link…
        </p>
      </CascaConta>
    );
  }
  if (error instanceof ApiErro && error.sessaoExpirada) return null;
  if (error instanceof ApiErro && error.status === 404)
    return <NaoEncontrada dentroDoApp={false} />;
  return (
    <CascaConta
      {...CASCA}
      titulo={
        codigoDoDetalhe(error) === "outro_navegador"
          ? "Abra no mesmo navegador"
          : "Não foi possível abrir"
      }
      descricao={<span role="alert">{mensagem(error)}</span>}
    >
      <PedirLink />
    </CascaConta>
  );
}
