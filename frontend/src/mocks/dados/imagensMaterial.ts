/**
 * Fotos do material no mock: guardadas em memória (Blob), até 3 por posição, capa = position 1.
 * Os ids de material são os do catálogo (posicoes.ts). O material 1 começa com 2 desenhos
 * fictícios (SVG) para a ficha e o cartão de Materiais mostrarem a capa.
 *
 * O backend real reabre a imagem com o Pillow e decide o tipo pelo conteúdo; aqui o mock só
 * confere o tipo declarado e o tamanho, para os estados de erro da tela existirem no dev.
 */
import type { CapaPosicao, ImagemMaterial } from "@/api/tipos";

export const LIMITE_FOTOS = 3;
export const MAX_BYTES = 5 * 1024 * 1024;
const TIPOS = ["image/jpeg", "image/png", "image/webp"];

type FotoMock = Omit<ImagemMaterial, "url" | "thumb_url" | "position"> & {
  versao: number;
  arquivo: Blob;
};

const fotos = new Map<number, FotoMock[]>();
let proximoId = 1;
let proximaVersao = 1;

function desenho(titulo: string, corpo: string, fundo: string): Blob {
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">` +
    `<rect width="400" height="300" fill="${fundo}"/>${corpo}` +
    `<text x="200" y="285" font-family="Arial" font-size="14" text-anchor="middle" fill="#5b6a63">${titulo}</text></svg>`;
  return new Blob([svg], { type: "image/svg+xml" });
}

const ESFERAS = Array.from({ length: 10 }, (_, i) => {
  const a = (i * Math.PI) / 5;
  const x = (200 + 83 * Math.cos(a)).toFixed(1);
  const y = (140 + 83 * Math.sin(a)).toFixed(1);
  return `<circle cx="${x}" cy="${y}" r="11" fill="#e8ece9" stroke="#7d8a84" stroke-width="2"/>`;
}).join("");

function semear(): void {
  const frente = desenho(
    "desenho fictício · frente",
    `<circle cx="200" cy="140" r="110" fill="#9aa6a0"/><circle cx="200" cy="140" r="96" fill="#c9d1cc"/>` +
      `<circle cx="200" cy="140" r="70" fill="#5b6a63"/><circle cx="200" cy="140" r="56" fill="#b7c1bb"/>` +
      `<circle cx="200" cy="140" r="34" fill="#eef1ee"/>${ESFERAS}`,
    "#eef1ee",
  );
  const lado = desenho(
    "desenho fictício · vista lateral",
    `<rect x="90" y="95" width="220" height="110" rx="14" fill="#9aa6a0"/>` +
      `<rect x="90" y="120" width="220" height="60" fill="#c9d1cc"/><rect x="90" y="138" width="220" height="24" fill="#5b6a63"/>`,
    "#f3efe6",
  );
  fotos.set(1, [novaFoto("rolamento-frente.jpg", frente), novaFoto("rolamento-lateral.jpg", lado)]);
}

function novaFoto(nome: string, arquivo: Blob): FotoMock {
  return {
    id: proximoId++,
    original_name: nome,
    // O mock não decodifica a imagem: dimensões fixas de exemplo (o backend mede o arquivo gravado).
    width: 1600,
    height: 1200,
    size_bytes: arquivo.size,
    versao: proximaVersao++,
    arquivo,
  };
}

function paraApi(materialId: number, foto: FotoMock, indice: number): ImagemMaterial {
  const base = `/api/v1/materials/${materialId}/images/${foto.id}`;
  const { versao, arquivo: _arquivo, ...resto } = foto;
  return {
    ...resto,
    position: indice + 1,
    url: `${base}?size=full&v=${versao}`,
    thumb_url: `${base}?size=thumb&v=${versao}`,
  };
}

/** Volta ao estado inicial (testes). */
export function reiniciarImagens(): void {
  fotos.clear();
  proximoId = 1;
  proximaVersao = 1;
  semear();
}

export function imagensDe(materialId: number): ImagemMaterial[] {
  return (fotos.get(materialId) ?? []).map((f, i) => paraApi(materialId, f, i));
}

export function capaDe(materialId: number): CapaPosicao | null {
  const capa = imagensDe(materialId)[0];
  return capa ? { image_id: capa.id, thumb_url: capa.thumb_url } : null;
}

export type ErroFotoMock = { status: number; code: string; message: string };

function conferir(arquivo: File): ErroFotoMock | null {
  if (arquivo.size > MAX_BYTES) {
    return {
      status: 413,
      code: "image_too_large",
      message: "A imagem tem mais de 5 MB. Reduza o tamanho e envie de novo.",
    };
  }
  if (!TIPOS.includes(arquivo.type)) {
    return {
      status: 415,
      code: "image_type_not_supported",
      message: "Esse arquivo não é uma imagem JPG, PNG ou WebP. Escolha outra imagem.",
    };
  }
  return null;
}

export function adicionarFoto(materialId: number, arquivo: File): ImagemMaterial | ErroFotoMock {
  const lista = fotos.get(materialId) ?? [];
  if (lista.length >= LIMITE_FOTOS) {
    return {
      status: 409,
      code: "image_limit_reached",
      message: "Este material já tem 3 fotos. Remova ou troque uma delas.",
    };
  }
  const erro = conferir(arquivo);
  if (erro) return erro;
  lista.push(novaFoto(arquivo.name, arquivo));
  fotos.set(materialId, lista);
  return paraApi(materialId, lista.at(-1)!, lista.length - 1);
}

export function trocarFoto(
  materialId: number,
  imagemId: number,
  arquivo: File,
): ImagemMaterial | ErroFotoMock | null {
  const lista = fotos.get(materialId) ?? [];
  const indice = lista.findIndex((f) => f.id === imagemId);
  if (indice < 0) return null;
  const erro = conferir(arquivo);
  if (erro) return erro;
  const atual = lista[indice]!;
  lista[indice] = {
    ...atual,
    original_name: arquivo.name,
    size_bytes: arquivo.size,
    versao: proximaVersao++,
    arquivo,
  };
  return paraApi(materialId, lista[indice]!, indice);
}

/** null = a lista não é exatamente a das fotos do material. */
export function reordenarFotos(materialId: number, ids: number[]): ImagemMaterial[] | null {
  const lista = fotos.get(materialId) ?? [];
  const mesmas =
    ids.length === lista.length &&
    new Set(ids).size === ids.length &&
    ids.every((id) => lista.some((f) => f.id === id));
  if (!mesmas) return null;
  const nova = ids.map((id) => lista.find((f) => f.id === id)!);
  fotos.set(materialId, nova);
  return imagensDe(materialId);
}

export function removerFoto(materialId: number, imagemId: number): boolean {
  const lista = fotos.get(materialId) ?? [];
  const resto = lista.filter((f) => f.id !== imagemId);
  if (resto.length === lista.length) return false;
  fotos.set(materialId, resto);
  return true;
}

export function arquivoDaFoto(materialId: number, imagemId: number): Blob | null {
  return (fotos.get(materialId) ?? []).find((f) => f.id === imagemId)?.arquivo ?? null;
}

reiniciarImagens();
