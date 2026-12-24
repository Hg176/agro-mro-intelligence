import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { criarClienteConsultas } from "@/api/consultas";
import App from "@/App";
import "@/index.css";
import { aoErroDoReact, iniciarMonitoramento } from "@/monitoramento/iniciar";

/**
 * Mock (MSW) só no dev e fora do modo "real" (VITE_API_MODO=real ou VITE_API_MOCK=false; veja
 * src/mocks/guardaDoDev.ts). No modo "misto" (padrão) as rotas que já existem no backend
 * passam direto para ele.
 * `import.meta.env.DEV` é constante no build: o import dinâmico some do bundle de produção
 * (scripts/verificar-build.mjs confere).
 */
async function prepararMock(): Promise<void> {
  if (
    import.meta.env.DEV &&
    import.meta.env.VITE_API_MODO !== "real" &&
    import.meta.env.VITE_API_MOCK !== "false"
  ) {
    const { iniciarMock } = await import("./mocks/navegador");
    await iniciarMock();
  }
}

const raiz = document.getElementById("root");
if (!raiz) {
  throw new Error("Elemento #root não encontrado em index.html");
}

const clienteConsultas = criarClienteConsultas();

/**
 * Sentry só no build de produção e só se o servidor tiver SENTRY_DSN_FRONT
 * (src/monitoramento/iniciar.ts). Não segura a primeira tela: carrega em paralelo.
 */
if (import.meta.env.PROD) {
  void iniciarMonitoramento();
}

void prepararMock().then(() => {
  createRoot(raiz, { onCaughtError: aoErroDoReact, onRecoverableError: aoErroDoReact }).render(
    <StrictMode>
      <QueryClientProvider client={clienteConsultas}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
});
