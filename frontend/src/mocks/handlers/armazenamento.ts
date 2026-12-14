/**
 * GET /api/v1/armazenamento (backend/app/api/armazenamento.py). Estado pela URL da página:
 *   ?armazenamento=aviso | cheio   (padrão: ok)
 * Com "cheio", o envio de foto responde 409 cota_cheia, como no backend.
 */
import { http, HttpResponse } from "msw";

import type { UsoArmazenamento } from "@/api/tipos";
import { latencia } from "@/mocks/cenario";

const GB = 1_000_000_000;
const LIMITE = 10 * GB;

export type EstadoArmazenamento = UsoArmazenamento["estado"];

export function estadoArmazenamento(): EstadoArmazenamento {
  const valor = new URLSearchParams(globalThis.location?.search ?? "").get("armazenamento");
  return valor === "aviso" || valor === "cheio" ? valor : "ok";
}

const USO: Record<EstadoArmazenamento, [number, string]> = {
  ok: [1.2 * GB, "1,2 GB"],
  aviso: [8.4 * GB, "8,4 GB"],
  cheio: [LIMITE, "10 GB"],
};

export function usoDoMock(): UsoArmazenamento {
  const estado = estadoArmazenamento();
  const [usado, texto] = USO[estado];
  return {
    usado_bytes: usado,
    limite_bytes: LIMITE,
    percentual: Math.min(100, Math.floor((usado * 100) / LIMITE)),
    estado,
    usado_texto: texto,
    limite_texto: "10 GB",
  };
}

export const MENSAGEM_COTA_CHEIA =
  "Seu espaço chegou ao limite de 10 GB (fotos e planilhas guardadas). Remova fotos que não usa para liberar espaço.";

export function cotaCheia(): Response {
  return HttpResponse.json(
    { detail: { code: "cota_cheia", message: MENSAGEM_COTA_CHEIA } },
    { status: 409 },
  );
}

export const handlersArmazenamento = [
  http.get("/api/v1/armazenamento", async () => {
    await latencia();
    return HttpResponse.json(usoDoMock());
  }),
];
