/**
 * Ficha do material e fotos — rotas reais do backend:
 *   GET    /api/v1/materials/{id}/sheet                       (app/services/ficha_material.py)
 *   GET    /api/v1/materials/{id}/images                      (app/api/material_images.py)
 *   POST   /api/v1/materials/{id}/images                      multipart, campo "file"
 *   PUT    /api/v1/materials/{id}/images/{image_id}/file
 *   PUT    /api/v1/materials/{id}/images/order                {"image_ids": [...]}
 *   DELETE /api/v1/materials/{id}/images/{image_id}
 *   GET    /api/v1/materials/{id}/images/{image_id}?size=thumb|full
 *
 * A ficha é a saída do SERVIÇO REAL sobre a massa do Laboratório R01, gravada por
 * tools/mock_ficha_material.py. O mock só escolhe a variante:
 *   - id fora do catálogo de Materiais (posicoes.ts) → 404, como no backend;
 *   - material 6 → ALMOX-02 (saldo negativo); qualquer outro → ALMOX-01 com perfil salvo
 *     "Maior proteção" (o "Rolamento fictício" do laboratório, como na análise).
 * Estados pela URL da página:
 *   ?mock=carregando | erro
 *   ?ficha=motor | sem_perfil | sem_lt | sem_md | nao_encontrado
 *   ?ficha=pedidos → a ficha padrão com 2 pedidos em aberto (1 atrasado)
 *   ?armazenamento=cheio → enviar ou trocar foto responde 409 cota_cheia
 * As fotos vêm de mocks/dados/imagensMaterial.ts (memória).
 */
import { http, HttpResponse } from "msw";

import type { DataIso, FichaMaterial } from "@/api/tipos";
import { aplicarEstadoTela, latencia } from "@/mocks/cenario";
import { cotaCheia, estadoArmazenamento } from "@/mocks/handlers/armazenamento";
import gravado from "@/mocks/dados/fichaMaterial.json";
import {
  adicionarFoto,
  arquivoDaFoto,
  imagensDe,
  removerFoto,
  reordenarFotos,
  trocarFoto,
  type ErroFotoMock,
} from "@/mocks/dados/imagensMaterial";
import { POSICOES } from "@/mocks/dados/posicoes";
import { d } from "@/mocks/dados/util";

type Variante =
  | "almox01_protecao"
  | "almox01_motor"
  | "almox01_sem_perfil"
  | "almox01_sem_lt"
  | "almox02"
  | "sem_md";
const FICHAS = gravado as unknown as Record<Variante, FichaMaterial>;

const VARIANTE_DA_PAGINA: Record<string, Variante> = {
  motor: "almox01_motor",
  sem_perfil: "almox01_sem_perfil",
  sem_lt: "almox01_sem_lt",
  sem_md: "sem_md",
};

function cenarioDaPagina(): string | null {
  return new URLSearchParams(globalThis.location?.search ?? "").get("ficha");
}

const naoEncontrado = () =>
  HttpResponse.json(
    { detail: { code: "material_not_found", message: "Material não encontrado." } },
    { status: 404 },
  );

function noCatalogo(id: number): boolean {
  return POSICOES.some((p) => p.material_id === id);
}

function idDaRota(valor: unknown): number {
  const texto = String(valor);
  // guarda-ok: id da rota do mock, não é Decimal
  return /^\d+$/.test(texto) ? Number(texto) : -1;
}

const erroFoto = (e: ErroFotoMock) =>
  HttpResponse.json({ detail: { code: e.code, message: e.message } }, { status: e.status });

const fotoNaoEncontrada = () =>
  HttpResponse.json(
    { detail: { code: "image_not_found", message: "Foto não encontrada." } },
    { status: 404 },
  );

async function arquivoDoFormulario(request: Request): Promise<File | null> {
  const dados = await request.formData().catch(() => null);
  const arquivo = dados?.get("file") ?? null;
  // Checagem pela forma: no Node (testes) o File do corpo não é o File global do jsdom.
  return arquivo === null || typeof arquivo === "string" ? null : arquivo;
}

const semArquivo = () =>
  HttpResponse.json(
    { detail: { code: "file_missing", message: 'Envie a imagem no campo "file".' } },
    { status: 422 },
  );

/** Formato de pending_orders do backend (ficha_material.pedidos_em_aberto). */
const PEDIDOS_DE_EXEMPLO: NonNullable<FichaMaterial["pending_orders"]> = {
  count: 2,
  total_quantity: d("8"),
  total_value: d("1250"),
  without_value: 1,
  overdue: 1,
  orders: [
    {
      expected_on: "2026-11-02" as DataIso,
      quantity: d("5"),
      reference: "4500012345",
      supplier: "Fornecedor Exemplo",
      supply_value: d("1250"),
      overdue: true,
    },
    {
      expected_on: "2027-01-10" as DataIso,
      quantity: d("3"),
      reference: null,
      supplier: null,
      supply_value: null,
      overdue: false,
    },
  ],
};

export const handlersFichaMaterial = [
  http.get("/api/v1/materials/:id/sheet", async ({ params }) => {
    const pronto = await aplicarEstadoTela();
    if (pronto) return pronto;
    const id = idDaRota(params.id);
    const cenario = cenarioDaPagina();
    if (cenario === "nao_encontrado" || !noCatalogo(id)) return naoEncontrado();

    const variante: Variante =
      VARIANTE_DA_PAGINA[cenario ?? ""] ?? (id === 6 ? "almox02" : "almox01_protecao");
    const ficha = structuredClone(FICHAS[variante]);
    if (variante !== "almox02" && id !== 1) {
      ficha.identity.id = id;
      ficha.identity.locations = ficha.identity.locations.map((l) =>
        l.location === "ALMOX-01" ? { ...l, material_id: id } : l,
      );
    }
    ficha.images = imagensDe(id);
    if (cenario === "pedidos") {
      ficha.pending_orders = PEDIDOS_DE_EXEMPLO;
      ficha.pending_orders_reason = null;
    }
    return HttpResponse.json(ficha);
  }),

  http.get("/api/v1/materials/:id/images", async ({ params }) => {
    await latencia();
    const id = idDaRota(params.id);
    if (!noCatalogo(id)) return naoEncontrado();
    return HttpResponse.json(imagensDe(id));
  }),

  http.post("/api/v1/materials/:id/images", async ({ params, request }) => {
    await latencia();
    const id = idDaRota(params.id);
    if (!noCatalogo(id)) return naoEncontrado();
    const arquivo = await arquivoDoFormulario(request);
    if (!arquivo) return semArquivo();
    if (estadoArmazenamento() === "cheio") return cotaCheia();
    const resultado = adicionarFoto(id, arquivo);
    return "status" in resultado
      ? erroFoto(resultado)
      : HttpResponse.json(resultado, { status: 201 });
  }),

  http.put("/api/v1/materials/:id/images/order", async ({ params, request }) => {
    await latencia();
    const id = idDaRota(params.id);
    if (!noCatalogo(id)) return naoEncontrado();
    const corpo = (await request.json().catch(() => null)) as { image_ids?: unknown } | null;
    const ids = Array.isArray(corpo?.image_ids) ? (corpo.image_ids as number[]) : [];
    const lista = reordenarFotos(id, ids);
    if (!lista) {
      return HttpResponse.json(
        {
          detail: {
            code: "image_order_mismatch",
            message: "A nova ordem precisa conter exatamente as fotos deste material.",
          },
        },
        { status: 422 },
      );
    }
    return HttpResponse.json(lista);
  }),

  http.put("/api/v1/materials/:id/images/:imagem/file", async ({ params, request }) => {
    await latencia();
    const id = idDaRota(params.id);
    if (!noCatalogo(id)) return naoEncontrado();
    const arquivo = await arquivoDoFormulario(request);
    if (!arquivo) return semArquivo();
    if (estadoArmazenamento() === "cheio") return cotaCheia();
    const resultado = trocarFoto(id, idDaRota(params.imagem), arquivo);
    if (resultado === null) return fotoNaoEncontrada();
    return "status" in resultado ? erroFoto(resultado) : HttpResponse.json(resultado);
  }),

  http.delete("/api/v1/materials/:id/images/:imagem", async ({ params }) => {
    await latencia();
    const id = idDaRota(params.id);
    if (!noCatalogo(id)) return naoEncontrado();
    return removerFoto(id, idDaRota(params.imagem))
      ? new HttpResponse(null, { status: 204 })
      : fotoNaoEncontrada();
  }),

  http.get("/api/v1/materials/:id/images/:imagem", async ({ params }) => {
    const id = idDaRota(params.id);
    if (!noCatalogo(id)) return naoEncontrado();
    const arquivo = arquivoDaFoto(id, idDaRota(params.imagem));
    if (!arquivo) return fotoNaoEncontrada();
    // ArrayBuffer (não o Blob): o Blob do jsdom não atravessa o fetch do Node nos testes.
    return new HttpResponse(await arquivo.arrayBuffer(), {
      headers: {
        "Content-Type": arquivo.type || "image/webp",
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
      },
    });
  }),
];
