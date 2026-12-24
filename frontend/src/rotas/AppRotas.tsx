import { lazy, Suspense, type ComponentType } from "react";
import { Navigate, Route, Routes } from "react-router";

import { CarregandoPagina } from "@/componentes/CarregandoPagina";
import { Esqueleto } from "@/componentes/Esqueleto";
import { telaDisponivel } from "@/config/telasSemBackend";
import { LayoutApp } from "@/layout/LayoutApp";
import { telasDoMenu } from "@/rotas/mapa";
import { ComTitulo } from "@/rotas/TituloDaAba";
import { RotaProtegida } from "@/sessao/RotaProtegida";
import { EmBreve, EmConstrucao, EmPreparacao, NaoEncontrada } from "@/telas/provisorias";

/**
 * Telas do menu já feitas (as outras mostram "Em construção" com o passo). Cada uma é um
 * pedaço separado do build (lazy por rota): a casca carrega primeiro e a tela vem quando
 * a rota abre.
 */
const TELAS: Record<string, ComponentType> = {
  "/app/visao-geral": lazy(() => import("@/telas/visao-geral/TelaVisaoGeral")),
  "/app/materiais": lazy(() => import("@/telas/materiais/TelaMateriais")),
  "/app/importar": lazy(() => import("@/telas/importar/TelaImportar")),
  "/app/planejamento": lazy(() => import("@/telas/planejamento/TelaPlanejamento")),
  "/app/regras": lazy(() => import("@/telas/regras/TelaRegras")),
  "/app/saude-dados": lazy(() => import("@/telas/saude-dados/TelaSaudeDados")),
  "/app/nivel-servico": lazy(() => import("@/telas/nivel-servico/TelaNivelServico")),
  "/app/academia": lazy(() => import("@/telas/academia/TelaAcademia")),
  "/app/casos-controle": lazy(() => import("@/telas/casos-controle/TelaCasosControle")),
  "/app/suporte": lazy(() => import("@/telas/suporte/TelaSuporte")),
};

/** Enquanto o código da tela chega: o mesmo skeleton de cabeçalho das telas. */
function CarregandoTela() {
  return (
    <div role="status" aria-label="Carregando a tela" className="flex flex-col gap-3">
      <Esqueleto className="h-4 w-32" />
      <Esqueleto className="h-11 w-80 max-w-full" />
      <Esqueleto className="h-5 w-[28rem] max-w-full" />
    </div>
  );
}

/** Passo do F1 em que cada tela com design entra (docs/design/README.md). */
const PASSO: Record<string, string> = {
  "/app/visao-geral": "F1-7",
  "/app/materiais": "F1-8",
  "/app/importar": "F1-9",
  "/app/planejamento": "F1-10",
  "/app/regras": "F1-11",
  "/app/nivel-servico": "F1-12",
  "/app/tipos-movimento": "F1-13",
  "/app/tmer": "F1-14",
};

/** Análise do material: arquivo próprio no build (Recharts só carrega aqui). */
const TelaLanding = lazy(() => import("@/telas/landing/TelaLanding"));
const TelaEntrar = lazy(() => import("@/telas/entrar/TelaEntrar"));
const TelaEscolherEspaco = lazy(() => import("@/telas/escolher-espaco/TelaEscolherEspaco"));
const TelaEsqueciSenha = lazy(() => import("@/telas/conta/TelaEsqueciSenha"));
const TelaRedefinirSenha = lazy(() => import("@/telas/conta/TelaRedefinirSenha"));
const TelaCriarConta = lazy(() => import("@/telas/conta/TelaCriarConta"));
const TelaConfirmarCadastro = lazy(() => import("@/telas/conta/TelaConfirmarCadastro"));
const TelaConfirmarEmail = lazy(() => import("@/telas/conta/TelaConfirmarEmail"));
const TelaConta = lazy(() => import("@/telas/conta/minha-conta/TelaConta"));
const TelaAula = lazy(() => import("@/telas/academia/TelaAula"));
const TelaPlano = lazy(() => import("@/telas/plano/TelaPlano"));
const TelaDocumentoLegal = lazy(() => import("@/telas/conta/TelaDocumentoLegal"));
const TelaAnaliseMaterial = lazy(() => import("@/telas/analise-material/TelaAnaliseMaterial"));
const TelaFichaMaterial = lazy(() => import("@/telas/ficha-material/TelaFichaMaterial"));
/** Painel da equipe: fora de /app, porque não depende do plano nem dos dados de quem entra. */
const RotasPainel = lazy(() => import("@/telas/painel/RotasPainel"));

/** /_fundamentos só existe no dev: o import some do build de produção. */
const TelaFundamentos = import.meta.env.DEV
  ? lazy(() => import("@/telas/fundamentos/TelaFundamentos"))
  : null;

/** Todas as rotas do app. Usado pelo App (BrowserRouter) e pelos testes (MemoryRouter). */
export function AppRotas() {
  return (
    <Routes>
      {TelaFundamentos && (
        <Route
          path="/_fundamentos"
          element={
            <ComTitulo titulo="Fundamentos">
              <Suspense fallback={<p role="status">Carregando os fundamentos…</p>}>
                <TelaFundamentos />
              </Suspense>
            </ComTitulo>
          }
        />
      )}
      <Route
        path="/"
        element={
          <ComTitulo titulo="Planejamento de estoques MRO">
            <Suspense fallback={<CarregandoPagina escuro />}>
              <TelaLanding />
            </Suspense>
          </ComTitulo>
        }
      />
      <Route
        path="/entrar"
        element={
          <ComTitulo titulo="Entrar">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaEntrar />
            </Suspense>
          </ComTitulo>
        }
      />

      <Route
        path="/esqueci-senha"
        element={
          <ComTitulo titulo="Esqueci a senha">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaEsqueciSenha />
            </Suspense>
          </ComTitulo>
        }
      />
      <Route
        path="/redefinir-senha"
        element={
          <ComTitulo titulo="Criar senha nova">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaRedefinirSenha />
            </Suspense>
          </ComTitulo>
        }
      />

      <Route
        path="/criar-conta"
        element={
          <ComTitulo titulo="Criar conta">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaCriarConta />
            </Suspense>
          </ComTitulo>
        }
      />
      <Route
        path="/confirmar-cadastro"
        element={
          <ComTitulo titulo="Confirmar cadastro">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaConfirmarCadastro />
            </Suspense>
          </ComTitulo>
        }
      />
      <Route
        path="/confirmar-email"
        element={
          <ComTitulo titulo="Confirmar e-mail novo">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaConfirmarEmail />
            </Suspense>
          </ComTitulo>
        }
      />
      <Route
        path="/termos"
        element={
          <ComTitulo titulo="Termos de uso">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaDocumentoLegal tipo="termos" />
            </Suspense>
          </ComTitulo>
        }
      />
      <Route
        path="/privacidade"
        element={
          <ComTitulo titulo="Política de privacidade">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaDocumentoLegal tipo="privacidade" />
            </Suspense>
          </ComTitulo>
        }
      />

      <Route
        path="/escolher-espaco"
        element={
          <ComTitulo titulo="Escolher espaço">
            <Suspense fallback={<CarregandoPagina />}>
              <TelaEscolherEspaco />
            </Suspense>
          </ComTitulo>
        }
      />

      <Route
        path="/admin/*"
        element={
          <Suspense fallback={<CarregandoPagina />}>
            <RotasPainel />
          </Suspense>
        }
      />

      <Route path="/app" element={<RotaProtegida />}>
        <Route element={<LayoutApp />}>
          <Route index element={<Navigate to="/app/visao-geral" replace />} />
          {telasDoMenu().map((t) => {
            const Tela = TELAS[t.caminho];
            return (
              <Route
                key={t.caminho}
                path={t.caminho}
                element={
                  <ComTitulo titulo={t.titulo}>
                    {!telaDisponivel(t.caminho) ? (
                      <EmPreparacao titulo={t.titulo} />
                    ) : Tela ? (
                      <Suspense fallback={<CarregandoTela />}>
                        <Tela />
                      </Suspense>
                    ) : t.emBreve ? (
                      <EmBreve titulo={t.titulo} />
                    ) : (
                      <EmConstrucao titulo={t.titulo} passo={PASSO[t.caminho] ?? "F1"} />
                    )}
                  </ComTitulo>
                }
              />
            );
          })}
          <Route
            path="/app/materiais/:materialId"
            element={
              <ComTitulo titulo="Ficha do material">
                <Suspense fallback={<p role="status">Carregando a ficha…</p>}>
                  <TelaFichaMaterial />
                </Suspense>
              </ComTitulo>
            }
          />
          <Route
            path="/app/materiais/:materialId/analise"
            element={
              <ComTitulo titulo="Analisar material">
                <Suspense fallback={<p role="status">Carregando a análise…</p>}>
                  <TelaAnaliseMaterial />
                </Suspense>
              </ComTitulo>
            }
          />
          <Route
            path="/app/academia/:slug"
            element={
              <ComTitulo titulo="Aula da Academia">
                <Suspense fallback={<CarregandoTela />}>
                  <TelaAula />
                </Suspense>
              </ComTitulo>
            }
          />
          <Route
            path="/app/plano"
            element={
              <ComTitulo titulo="Seu plano">
                <Suspense fallback={<CarregandoTela />}>
                  <TelaPlano />
                </Suspense>
              </ComTitulo>
            }
          />
          <Route
            path="/app/conta"
            element={
              <ComTitulo titulo="Minha conta">
                <Suspense fallback={<Esqueleto className="h-[420px] w-full rounded-2xl" />}>
                  <TelaConta />
                </Suspense>
              </ComTitulo>
            }
          />
          <Route
            path="*"
            element={
              <ComTitulo titulo="Página não encontrada">
                <NaoEncontrada dentroDoApp />
              </ComTitulo>
            }
          />
        </Route>
      </Route>

      <Route
        path="*"
        element={
          <ComTitulo titulo="Página não encontrada">
            <NaoEncontrada dentroDoApp={false} />
          </ComTitulo>
        }
      />
    </Routes>
  );
}
