/**
 * Tela de carregamento das páginas públicas (landing, entrar, conta), no lugar do texto solto
 * "Carregando…" enquanto o código da página chega (pedido do Hugo, 21/12/2026).
 * Marca no centro com pulso leve e uma barra fina que desliza; com "reduzir movimento" fica
 * parada. `escuro` usa o verde do hero da landing, para não piscar creme → verde.
 */
import { Leaf } from "lucide-react";

import { cn } from "@/lib/utils";

export function CarregandoPagina({ escuro = false }: { escuro?: boolean }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "grid min-h-screen place-items-center",
        escuro ? "bg-verde-900 text-branco" : "bg-creme-100 text-tinta-900",
      )}
    >
      <div className="flex flex-col items-center gap-5 motion-safe:animate-aparecer">
        <span className="flex items-center gap-3">
          <span className="grid size-12 place-items-center rounded-[13px] bg-ouro-500 motion-safe:animate-pulso-lento">
            <Leaf aria-hidden="true" className="size-6 text-verde-950" />
          </span>
          <span className="flex flex-col leading-none">
            <span className="text-[19px] font-semibold">Agro MRO</span>
            <span
              className={cn(
                "mt-1 text-[9px] font-semibold tracking-[0.24em]",
                escuro ? "text-ouro-300" : "text-ouro-700",
              )}
            >
              INTELLIGENCE
            </span>
          </span>
        </span>
        <span
          aria-hidden="true"
          className={cn(
            "relative h-1 w-40 overflow-hidden rounded-pill",
            escuro ? "bg-verde-800" : "bg-borda",
          )}
        >
          <span className="absolute inset-y-0 left-0 w-1/3 rounded-pill bg-ouro-500 motion-safe:animate-deslizar" />
        </span>
        <span className="sr-only">Carregando…</span>
      </div>
    </div>
  );
}
