/** Contagem de uso (POST /uso/tela, /uso/visita e /uso/presenca): no mock só responde 204, não guarda nada. */
import { http, HttpResponse } from "msw";

export const handlersUso = [
  http.post("/api/v1/uso/tela", () => new HttpResponse(null, { status: 204 })),
  http.post("/api/v1/uso/visita", () => new HttpResponse(null, { status: 204 })),
  http.post("/api/v1/uso/presenca", () => new HttpResponse(null, { status: 204 })),
];
