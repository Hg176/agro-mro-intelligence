/**
 * Esqueci a senha (/esqueci-senha). POST /api/v1/senha/esqueci.
 * - A resposta é a mesma exista o e-mail ou não: a tela mostra a frase do backend e não diz se
 *   a conta existe.
 * - 429 (muitos pedidos deste aparelho): a mensagem do backend.
 * - Recurso desligado no backend (404): explica e manda falar com o suporte.
 * Leis de UX: Hick (um campo, um botão), Postel (e-mail com espaços aceito), Peak-end (a
 * confirmação diz o que fazer a seguir: abrir o e-mail, olhar o spam, o prazo do link).
 */
import { CircleAlert, MailCheck } from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { ApiErro } from "@/api/cliente";
import { pedirNovaSenha } from "@/api/sessao";
import { Botao } from "@/componentes/Botao";
import { Campo } from "@/componentes/Campo";

import { CascaConta } from "./CascaConta";

export default function TelaEsqueciSenha() {
  const idErro = useId();
  const [email, setEmail] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [confirmacao, setConfirmacao] = useState<string | null>(null);

  async function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (enviando) return;
    const limpo = email.trim();
    if (!limpo.includes("@")) {
      setErro("Digite o e-mail da sua conta.");
      return;
    }
    setEnviando(true);
    setErro(null);
    try {
      const resposta = await pedirNovaSenha(limpo);
      setConfirmacao(resposta.message);
    } catch (e) {
      if (e instanceof ApiErro && e.codigo === "nao_encontrado") {
        setErro("A recuperação de senha não está disponível agora. Fale com o suporte.");
      } else {
        setErro(e instanceof ApiErro ? e.mensagem : "Algo deu errado. Tente de novo.");
      }
    } finally {
      setEnviando(false);
    }
  }

  if (confirmacao) {
    return (
      <CascaConta rotulo="CONFIRA SEU E-MAIL" titulo="Pedido recebido" descricao={null}>
        <div role="status" className="flex items-start gap-3 rounded-lg bg-verde-50 p-4">
          <MailCheck aria-hidden="true" className="mt-0.5 size-5 flex-none text-verde-700" />
          <p className="m-0 text-corpo-m text-tinta-700">{confirmacao}</p>
        </div>
        <Botao asChild size="grande" className="mt-8 h-14 w-full text-base">
          <Link to="/entrar">Ir para Entrar</Link>
        </Botao>
      </CascaConta>
    );
  }

  return (
    <CascaConta
      rotulo="RECUPERAR ACESSO"
      titulo="Esqueci a senha"
      descricao="Digite o e-mail da sua conta. Se ele estiver cadastrado, enviamos um link para criar uma senha nova."
    >
      <form
        onSubmit={(e) => void enviar(e)}
        noValidate
        aria-busy={enviando}
        className="flex flex-col gap-5"
      >
        <div className="flex flex-col gap-2">
          <Campo
            rotulo="E-mail"
            type="email"
            name="email"
            autoComplete="username"
            inputMode="email"
            placeholder="voce@empresa.com.br"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            aria-invalid={erro ? true : undefined}
            aria-describedby={erro ? idErro : undefined}
          />
          {erro && (
            <p
              id={idErro}
              role="alert"
              className="m-0 flex items-start gap-1.5 text-corpo-s text-status-ruptura-texto"
            >
              <CircleAlert aria-hidden="true" className="mt-0.5 size-4 flex-none" />
              {erro}
            </p>
          )}
        </div>
        <Botao type="submit" size="grande" disabled={enviando} className="h-14 text-base">
          {enviando ? "Enviando…" : "Enviar link"}
        </Botao>
      </form>
    </CascaConta>
  );
}
