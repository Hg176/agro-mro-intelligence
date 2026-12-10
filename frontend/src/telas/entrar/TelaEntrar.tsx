/**
 * Entrar (/entrar), F1-17: Login.dc.html e LoginErro.dc.html.
 * - E-mail, senha com olho (aria-pressed), "Manter conectado neste computador", Entrar.
 *   Enter envia; o botão mostra "Entrando…" e não aceita duplo envio.
 * - 401: os dois campos com borda de erro e a frase do design, ligada por aria-describedby;
 *   o foco volta para o e-mail. 429: a mensagem do backend. Rede/5xx: a mensagem do cliente.
 * - Depois de entrar: espaço já escolhido → ?volta (só /app/...) ou Visão geral; senão
 *   /escolher-espaco?volta=...
 * - Já logado abrindo /entrar → direto para a Visão geral (ou ?volta).
 * - "Esqueci a senha" e "Entrar com Google" aparecem só quando o backend diz que estão ligados
 *   (GET /sessao/opcoes). O Google é navegação de página inteira (link), não fetch; a volta do
 *   Google com erro chega como ?erro=google_<codigo> e vira a frase de ERROS_GOOGLE.
 * - ?aviso=senha_alterada (depois de redefinir a senha): aviso verde acima do formulário.
 * - Links ainda sem recurso no backend ficam atrás de chaves em config/recursos.ts.
 * Abaixo de 1024 px o formulário vem antes do painel da marca (no celular, entrar sem rolar).
 * Leis de UX: Hick (um caminho principal), Fitts (alvos de 44–56 px), Proximidade (erro colado
 * ao campo), Jakob (formulário de login comum), Postel (e-mail com espaços e maiúsculas aceito).
 */
import { useQueryClient } from "@tanstack/react-query";
import { CircleCheck, ChevronLeft, CircleAlert, Leaf, Lock } from "lucide-react";
import { useId, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";

import { ApiErro } from "@/api/cliente";
import { useConsultaSessao, useOpcoesEntrar } from "@/api/hooks";
import { entrar, linkEntrarComGoogle } from "@/api/sessao";
import { Botao, variantesBotao } from "@/componentes/Botao";
import { Campo, CampoSenha } from "@/componentes/Campo";
import { recursos } from "@/config/recursos";
import { cn } from "@/lib/utils";

import { voltaSegura } from "./volta";

const FRASE_CREDENCIAIS = "E-mail ou senha não conferem. Confira os dois e tente de novo.";

type Erro = { tipo: "credenciais" | "outro"; texto: string } | null;

/** Frases da volta do Google com erro (backend app/api/google.py). */
export const ERROS_GOOGLE: Record<string, string> = {
  sem_conta:
    "Não encontramos uma conta com o e-mail desta conta Google. Entre com e-mail e senha ou fale com quem te convidou.",
  email_nao_verificado:
    "O Google não confirmou este e-mail. Use outra conta Google ou entre com e-mail e senha.",
  outra_conta_google:
    "Sua conta já está ligada a outra conta Google. Entre com ela ou com e-mail e senha.",
  sem_acesso: "Esta conta não tem acesso a nenhum espaço. Fale com quem te convidou.",
  cancelado: "Você cancelou a entrada com o Google. Tente de novo quando quiser.",
};
const ERRO_GOOGLE_PADRAO =
  "Não foi possível entrar com o Google agora. Tente de novo ou entre com e-mail e senha.";

export function fraseErroGoogle(erro: string | null): string | null {
  if (!erro?.startsWith("google_")) return null;
  return ERROS_GOOGLE[erro.slice("google_".length)] ?? ERRO_GOOGLE_PADRAO;
}

/** Logo do Google (as quatro cores da marca), como pede o guia de identidade do botão. */
function LogoGoogle() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="size-5">
      <path
        fill="var(--marca-google-amarelo)"
        d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"
      />
      <path
        fill="var(--marca-google-vermelho)"
        d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"
      />
      <path
        fill="var(--marca-google-verde)"
        d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"
      />
      <path
        fill="var(--marca-google-azul)"
        d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"
      />
    </svg>
  );
}

const NUMEROS = [
  { valor: "14", rotulo: "indicadores essenciais" },
  { valor: "12", rotulo: "meses de histórico" },
  { valor: "100%", rotulo: "das contas rastreáveis" },
];

export default function TelaEntrar() {
  const [busca] = useSearchParams();
  const volta = voltaSegura(busca.get("volta"));
  const sessao = useConsultaSessao();

  // Já logado: não mostra o formulário. Sem sessão (401) ou outro erro: mostra.
  if (sessao.data) return <Navigate to={volta} replace />;
  if (sessao.isPending) {
    return (
      <p role="status" className="p-esp-24 text-corpo-m text-tinta-600">
        Carregando…
      </p>
    );
  }
  return (
    <Formulario
      volta={volta}
      erroGoogle={fraseErroGoogle(busca.get("erro"))}
      senhaAlterada={busca.get("aviso") === "senha_alterada"}
    />
  );
}

function Formulario({
  volta,
  erroGoogle,
  senhaAlterada,
}: {
  volta: string;
  erroGoogle: string | null;
  senhaAlterada: boolean;
}) {
  const opcoes = useOpcoesEntrar().data;
  const navegar = useNavigate();
  const cliente = useQueryClient();
  const idErro = useId();
  const campoEmail = useRef<HTMLInputElement>(null);
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [manter, setManter] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<Erro>(erroGoogle ? { tipo: "outro", texto: erroGoogle } : null);

  async function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (enviando) return;
    setEnviando(true);
    setErro(null);
    try {
      const resposta = await entrar(email.trim(), senha, manter);
      // A sessão nova manda: nada do cache anterior (outro usuário, outro espaço) sobrevive.
      cliente.removeQueries();
      void navegar(
        resposta.espaco_atual_id !== null
          ? volta
          : `/escolher-espaco?volta=${encodeURIComponent(volta)}`,
        { replace: true },
      );
    } catch (e) {
      if (e instanceof ApiErro && e.codigo === "credenciais_invalidas") {
        setErro({ tipo: "credenciais", texto: FRASE_CREDENCIAIS });
        setSenha("");
        campoEmail.current?.focus();
      } else {
        setErro({
          tipo: "outro",
          texto: e instanceof ApiErro ? e.mensagem : "Algo deu errado. Tente de novo.",
        });
      }
      setEnviando(false);
    }
  }

  const camposComErro = erro?.tipo === "credenciais";
  const descricao = erro ? idErro : undefined;

  return (
    <div className="flex min-h-screen flex-wrap bg-branco text-tinta-900">
      <aside className="relative flex flex-[1_1_560px] flex-col gap-12 overflow-hidden bg-verde-900 px-esp-24 py-12 text-branco sm:px-20">
        <svg
          aria-hidden="true"
          viewBox="0 0 800 900"
          preserveAspectRatio="none"
          className="pointer-events-none absolute inset-0 size-full"
          fill="none"
          stroke="var(--ouro-500)"
          strokeOpacity="0.09"
          strokeWidth="1.5"
        >
          {[40, 120, 210, 300, 400, 500, 600, 700, 800, 880].map((y) => (
            <path
              key={y}
              d={`M0 ${y} C180 ${y - 30} 340 ${y + 35} 520 ${y} S720 ${y - 35} 800 ${y - 5}`}
            />
          ))}
        </svg>
        <Link
          to="/"
          className="relative flex items-center gap-3 self-start text-branco no-underline"
          aria-label="Agro MRO Intelligence, voltar ao site"
        >
          <span className="grid size-10 place-items-center rounded-[11px] bg-ouro-500">
            <Leaf aria-hidden="true" className="size-5 text-verde-950" />
          </span>
          <span className="flex flex-col leading-none">
            <span className="text-[17px] font-semibold">Agro MRO</span>
            <span className="mt-1 text-[9px] font-semibold tracking-[0.24em] text-ouro-300">
              INTELLIGENCE
            </span>
          </span>
        </Link>
        <div className="relative flex flex-1 flex-col justify-center">
          <p className="text-rotulo tracking-[0.1em] text-ouro-300">INTELIGÊNCIA PARA MATERIAIS</p>
          <p className="mt-5 max-w-[640px] font-display text-[34px] leading-10 font-extrabold tracking-[-0.03em] sm:text-[44px] sm:leading-[50px]">
            Seu estoque tem uma história. Nós ajudamos a{" "}
            <span className="text-ouro-300">entendê-la.</span>
          </p>
          <p className="mt-5 max-w-[560px] text-lg text-verde-100">
            Transforme movimentações em decisões claras, parâmetros explicáveis e evolução
            profissional.
          </p>
        </div>
        <dl className="relative m-0 grid grid-cols-3 gap-4 rounded-xl border border-verde-300/30 bg-branco/5 px-6 py-5">
          {NUMEROS.map((n, i) => (
            <div
              key={n.rotulo}
              className={cn(
                "flex flex-col-reverse gap-0.5",
                i > 0 && "border-l border-verde-300/30 pl-4",
              )}
            >
              <dt className="text-corpo-s text-verde-100">{n.rotulo}</dt>
              <dd className="m-0 font-display text-[30px] leading-9 font-bold tabular-nums text-ouro-300">
                {n.valor}
              </dd>
            </div>
          ))}
        </dl>
      </aside>

      <main className="flex flex-[1_1_480px] flex-col px-esp-24 py-8 max-lg:order-first sm:px-20">
        <Link
          to="/"
          className="inline-flex min-h-11 items-center gap-1.5 self-end text-sm text-tinta-600 no-underline hover:text-tinta-900"
        >
          <ChevronLeft aria-hidden="true" className="size-4" />
          Voltar ao site
        </Link>
        <div className="mx-auto flex w-full max-w-[440px] flex-1 flex-col justify-center">
          <p className="text-rotulo tracking-[0.1em] text-ouro-700">BEM-VINDO DE VOLTA</p>
          <h1 className="mt-3 font-display text-titulo-pagina">Acesse seu espaço</h1>
          <p className="mt-2 text-corpo-m text-tinta-500">
            Entre para ver a leitura mais recente do seu estoque.
          </p>

          {senhaAlterada && !erro && (
            <p
              role="status"
              className="mt-6 mb-0 flex items-start gap-2 rounded-lg bg-verde-50 px-4 py-3 text-corpo-m text-verde-800"
            >
              <CircleCheck aria-hidden="true" className="mt-0.5 size-5 flex-none" />
              Senha alterada. Entre com a senha nova.
            </p>
          )}

          <form
            onSubmit={(e) => void enviar(e)}
            noValidate
            aria-busy={enviando}
            className="mt-9 flex flex-col gap-5"
          >
            <div className="flex flex-col gap-2">
              <Campo
                ref={campoEmail}
                rotulo="E-mail"
                type="email"
                name="email"
                autoComplete="username"
                inputMode="email"
                placeholder="voce@empresa.com.br"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-invalid={camposComErro || undefined}
                aria-describedby={descricao}
                className={cn(
                  camposComErro && "[&_input]:border-2 [&_input]:border-status-ruptura",
                )}
              />
              {erro && (
                <p
                  id={idErro}
                  role="alert"
                  className="m-0 flex items-start gap-1.5 text-corpo-s text-status-ruptura-texto"
                >
                  <CircleAlert aria-hidden="true" className="mt-0.5 size-4 flex-none" />
                  {erro.texto}
                </p>
              )}
            </div>
            <div className="flex flex-col gap-2">
              {opcoes?.recuperar_senha && (
                <Link
                  to="/esqueci-senha"
                  className="inline-flex min-h-11 items-center self-end text-[13px] font-semibold text-verde-700"
                >
                  Esqueci a senha
                </Link>
              )}
              <CampoSenha
                rotulo="Senha"
                name="senha"
                autoComplete="current-password"
                required
                value={senha}
                onChange={(e) => setSenha(e.target.value)}
                aria-invalid={camposComErro || undefined}
                aria-describedby={descricao}
                className={cn(
                  camposComErro && "[&_input]:border-2 [&_input]:border-status-ruptura",
                )}
              />
            </div>
            <label className="flex min-h-11 cursor-pointer items-center gap-3 text-corpo-m text-tinta-600">
              <input
                type="checkbox"
                checked={manter}
                onChange={(e) => setManter(e.target.checked)}
                className="size-[22px] accent-verde-700"
              />
              Manter conectado neste computador
            </label>
            <Botao type="submit" size="grande" disabled={enviando} className="h-14 text-base">
              {enviando ? "Entrando…" : "Entrar"}
            </Botao>
          </form>

          {opcoes?.google && (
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
              <a
                href={linkEntrarComGoogle(manter, volta)}
                className={cn(
                  variantesBotao({ variant: "secundario" }),
                  "h-[52px] gap-3 no-underline",
                )}
              >
                <LogoGoogle />
                Entrar com Google
              </a>
            </>
          )}

          {recursos.linkPorEmail && (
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
              <Botao type="button" variant="secundario" className="h-[52px]">
                Receber link de acesso por e-mail
              </Botao>
            </>
          )}

          <div className="mt-12 flex flex-col gap-3 border-t border-borda pt-8 text-center">
            {recursos.cadastro && (
              <p className="m-0 text-corpo-m text-tinta-600">
                Novo por aqui?{" "}
                <a href="#criar-conta" className="font-semibold text-verde-700 no-underline">
                  Criar conta grátis
                </a>
              </p>
            )}
            {recursos.demonstracaoPublica && (
              <p className="m-0 text-corpo-s text-tinta-500">
                Ou{" "}
                <a href="#demonstracao" className="font-semibold text-tinta-600">
                  explore a demonstração
                </a>{" "}
                com dados de exemplo
              </p>
            )}
            <p className="m-0 flex items-center justify-center gap-1.5 text-xs text-tinta-500">
              <Lock aria-hidden="true" className="size-3.5" />
              Conexão segura · seus dados ficam só no seu espaço
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
