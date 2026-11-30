/**
 * Foto que só sai pela API (a rota filtra o workspace e, enquanto não há login, pede o
 * cabeçalho X-Workspace-Id). Por isso não é <img src="/api/..."> direto: busca o arquivo
 * pelo cliente, mostra por URL de objeto e revoga ao desmontar ou trocar de arquivo.
 * Quando o login por cookie existir, isto pode virar <img src> direto.
 */
import { useEffect, useRef, type ReactNode } from "react";

import { useArquivoImagem } from "@/api/hooks";
import { cn } from "@/lib/utils";

type Props = {
  url: string;
  alt: string;
  className?: string;
  /** Mostrado enquanto carrega ou se a foto não vier. */
  reserva?: ReactNode;
};

export function ImagemProtegida({ url, alt, className, reserva = null }: Props) {
  const arquivo = useArquivoImagem(url);
  const imagem = useRef<HTMLImageElement>(null);
  const blob = arquivo.data;

  useEffect(() => {
    const elemento = imagem.current;
    if (!blob || !elemento || typeof URL.createObjectURL !== "function") return;
    const objeto = URL.createObjectURL(blob);
    elemento.src = objeto;
    return () => URL.revokeObjectURL(objeto);
  }, [blob]);

  if (!blob) return <>{reserva}</>;
  return <img ref={imagem} alt={alt} className={cn("block", className)} />;
}
