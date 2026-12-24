/**
 * Sino de notificações (barra superior a partir de 1024 px e barra verde abaixo disso).
 *
 * - O número no sino é o que o backend conta como não lido (GET /notificacoes), conferido de
 *   2 em 2 minutos e ao voltar para a aba. Mais de 9 vira "9+" (o número exato fica no rótulo).
 * - O toque abre um painel pela direita (Jakob: o mesmo padrão da gaveta do menu). Cada aviso
 *   abre a tela do link e conta como lido; aviso sem link é marcado como lido no toque.
 * - Avisos de Casos de controle vêm agrupados por alerta ("Saldo negativo: 12 posições novas"),
 *   nunca um por item (Miller: poucos blocos, cada um com a contagem).
 * - O rodapé leva a Minha conta, onde a pessoa escolhe quais alertas avisam.
 * Falha ao carregar: o sino fica sem número e o painel mostra o erro com "Tentar de novo".
 */
import { AlertTriangle, Bell, CreditCard, ExternalLink, LifeBuoy, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { useMarcarLidas, useNotificacoes } from "@/api/hooks";
import type { Notificacao, TipoNotificacao } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { Esqueleto } from "@/componentes/Esqueleto";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { dataComHora, inteiro } from "@/lib/formato";
import { cn } from "@/lib/utils";

const ICONE: Record<TipoNotificacao, typeof Bell> = {
  casos: AlertTriangle,
  plano: CreditCard,
  suporte: LifeBuoy,
  novidade: Sparkles,
};

const ROTULO_TIPO: Record<TipoNotificacao, string> = {
  casos: "Casos de controle",
  plano: "Seu plano",
  suporte: "Suporte",
  novidade: "Novidade do Agro MRO",
};

const BOTAO = {
  claro:
    "relative grid size-12 cursor-pointer place-items-center rounded-lg border border-borda bg-branco text-tinta-900 hover:bg-verde-50",
  verde:
    "relative grid size-11 shrink-0 cursor-pointer place-items-center rounded-lg border-0 bg-transparent text-branco hover:bg-verde-800",
} as const;

export function rotuloDoSino(naoLidas: number | undefined): string {
  if (!naoLidas) return "Notificações";
  return `Notificações, ${inteiro(naoLidas)} ${naoLidas === 1 ? "não lida" : "não lidas"}`;
}

/** Só links do próprio app ou https; o resto (javascript:, http:) nunca vira link. */
function tipoDoLink(link: string | null): "interno" | "externo" | null {
  if (!link) return null;
  if (link.startsWith("/app")) return "interno";
  if (link.startsWith("https://")) return "externo";
  return null;
}

export function Sino({
  variante = "claro",
  className,
}: {
  variante?: keyof typeof BOTAO;
  className?: string;
}) {
  const consulta = useNotificacoes();
  const local = useLocation();
  const rota = `${local.pathname}${local.search}`;
  // Fecha sozinho quando a rota muda (a pessoa abriu um aviso), sem efeito.
  const [abertoEm, setAbertoEm] = useState<string | null>(null);
  const aberto = abertoEm === rota;
  const naoLidas = consulta.data?.nao_lidas ?? 0;

  return (
    <>
      <button
        type="button"
        aria-label={rotuloDoSino(consulta.data?.nao_lidas)}
        aria-haspopup="dialog"
        aria-expanded={aberto}
        onClick={() => setAbertoEm(rota)}
        className={cn(BOTAO[variante], className)}
      >
        <Bell aria-hidden="true" className={variante === "verde" ? "size-6" : "size-5"} />
        {naoLidas > 0 && (
          <span
            aria-hidden="true"
            className="absolute -top-1 -right-1 grid h-5 min-w-5 place-items-center rounded-full bg-status-ruptura px-1 text-[11px] leading-none font-semibold text-branco tabular-nums"
          >
            {naoLidas > 9 ? "9+" : naoLidas}
          </span>
        )}
      </button>
      <Sheet open={aberto} onOpenChange={(v) => setAbertoEm(v ? rota : null)}>
        <SheetContent
          side="right"
          showCloseButton={false}
          className="w-[400px] max-w-[92vw] gap-0 bg-branco p-0 pt-[env(safe-area-inset-top)] pr-[env(safe-area-inset-right)] pb-[env(safe-area-inset-bottom)] sm:max-w-[400px]"
        >
          <Painel fechar={() => setAbertoEm(null)} />
        </SheetContent>
      </Sheet>
    </>
  );
}

function Painel({ fechar }: { fechar: () => void }) {
  const consulta = useNotificacoes();
  const marcar = useMarcarLidas();
  const naoLidas = consulta.data?.nao_lidas ?? 0;

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-borda px-5 py-4">
        <div className="min-w-0 flex-1">
          <SheetTitle className="m-0 font-display text-titulo-m text-tinta-900">
            Notificações
          </SheetTitle>
          <SheetDescription className="m-0 mt-0.5 text-corpo-s text-tinta-500">
            {naoLidas > 0
              ? `${inteiro(naoLidas)} ${naoLidas === 1 ? "não lida" : "não lidas"}`
              : "Tudo em dia"}
          </SheetDescription>
        </div>
        <button
          type="button"
          aria-label="Fechar notificações"
          onClick={fechar}
          className="grid size-11 cursor-pointer place-items-center rounded-lg border-0 bg-transparent text-tinta-600 hover:bg-verde-50 hover:text-tinta-900"
        >
          <X aria-hidden="true" className="size-5" />
        </button>
      </div>

      {naoLidas > 0 && (
        <div className="flex justify-end border-b border-borda px-5 py-2">
          <Botao
            variant="fantasma"
            disabled={marcar.isPending}
            onClick={() => marcar.mutate(undefined)}
          >
            {marcar.isPending && marcar.variables === undefined
              ? "Marcando…"
              : "Marcar todas como lidas"}
          </Botao>
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto">
        {consulta.isPending ? (
          <div
            role="status"
            aria-label="Carregando notificações"
            className="flex flex-col gap-3 p-5"
          >
            <Esqueleto className="h-20 w-full rounded-xl" />
            <Esqueleto className="h-20 w-full rounded-xl" />
          </div>
        ) : consulta.isError ? (
          <div role="alert" className="flex flex-col items-start gap-3 p-5">
            <p className="m-0 text-corpo-m text-tinta-900">
              Não foi possível carregar as notificações.
            </p>
            <Botao variant="secundario" onClick={() => void consulta.refetch()}>
              Tentar de novo
            </Botao>
          </div>
        ) : consulta.data.itens.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
            <Bell aria-hidden="true" className="size-8 text-tinta-300" />
            <p className="m-0 text-corpo-l font-semibold text-tinta-900">
              Nenhum aviso por enquanto
            </p>
            <p className="m-0 text-corpo-m text-tinta-600">
              Quando um caso de controle ganhar posições novas, a assinatura estiver perto de vencer
              ou houver novidade no Agro MRO, o aviso aparece aqui.
            </p>
          </div>
        ) : (
          <ul aria-label="Notificações" className="m-0 flex list-none flex-col p-0">
            {consulta.data.itens.map((n) => (
              <Item key={n.id} aviso={n} marcar={(id) => marcar.mutate(id)} />
            ))}
          </ul>
        )}
        {marcar.isError && (
          <p role="alert" className="m-0 px-5 py-3 text-corpo-s text-status-ruptura-texto">
            Não foi possível marcar como lida. Tente de novo.
          </p>
        )}
      </div>

      <div className="border-t border-borda px-5 py-3">
        <Link
          to="/app/conta#avisos"
          onClick={fechar}
          className="text-corpo-m font-medium text-verde-700 underline-offset-2 hover:underline"
        >
          Escolher quais alertas avisam
        </Link>
      </div>
    </div>
  );
}

function Item({ aviso, marcar }: { aviso: Notificacao; marcar: (id: string) => void }) {
  const navegar = useNavigate();
  const Icone = ICONE[aviso.tipo];
  const destino = tipoDoLink(aviso.link);
  const conteudo = (
    <>
      <span
        aria-hidden="true"
        className={cn(
          "mt-0.5 grid size-9 shrink-0 place-items-center rounded-full",
          aviso.tipo === "casos"
            ? "bg-status-alerta-bg text-status-alerta-texto"
            : aviso.tipo === "plano" || aviso.tipo === "suporte"
              ? "bg-verde-50 text-verde-800"
              : "bg-ouro-100 text-ouro-700",
        )}
      >
        <Icone className="size-4" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-start gap-2">
          <span
            className={cn(
              "min-w-0 flex-1 text-corpo-m text-tinta-900",
              aviso.lida ? "font-medium" : "font-semibold",
            )}
          >
            {aviso.titulo}
          </span>
          {!aviso.lida && (
            <span className="mt-1.5 size-2 shrink-0 rounded-full bg-status-ruptura">
              <span className="sr-only">Não lida</span>
            </span>
          )}
        </span>
        <span className="mt-1 block text-corpo-s text-tinta-600">{aviso.texto}</span>
        <span className="mt-1.5 flex items-center gap-1 text-corpo-s text-tinta-500">
          {ROTULO_TIPO[aviso.tipo]} · {dataComHora(aviso.criada_em)}
          {destino === "externo" && <ExternalLink aria-hidden="true" className="size-3.5" />}
        </span>
      </span>
    </>
  );
  const classe = cn(
    "flex w-full gap-3 border-0 border-b border-borda px-5 py-4 text-left no-underline",
    aviso.lida ? "bg-branco" : "bg-verde-50",
    (destino || !aviso.lida) && "cursor-pointer hover:bg-creme-100",
  );
  const aoAbrir = () => {
    if (!aviso.lida) marcar(aviso.id);
  };

  if (destino === "externo" && aviso.link) {
    return (
      <li>
        <a
          href={aviso.link}
          target="_blank"
          rel="noopener noreferrer"
          onClick={aoAbrir}
          className={classe}
        >
          {conteudo}
        </a>
      </li>
    );
  }
  if (destino === "interno" && aviso.link) {
    const link = aviso.link;
    return (
      <li>
        <button
          type="button"
          className={classe}
          onClick={() => {
            aoAbrir();
            void navegar(link);
          }}
        >
          {conteudo}
        </button>
      </li>
    );
  }
  return (
    <li>
      {aviso.lida ? (
        <div className={classe}>{conteudo}</div>
      ) : (
        <button type="button" className={classe} onClick={aoAbrir}>
          {conteudo}
        </button>
      )}
    </li>
  );
}
