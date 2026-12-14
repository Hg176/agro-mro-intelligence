/**
 * Foto que só sai pela API (a rota filtra o workspace da sessão). Vai num <img src> comum:
 * - fotos no disco da VPS: a rota devolve o arquivo (o cookie de sessão, Path=/api, vai junto);
 * - fotos no Cloudflare R2: a rota confere o acesso e redireciona (302) para um link assinado
 *   que vale poucas horas. Um fetch com credenciais não segue esse redirecionamento para outro
 *   domínio sem CORS, por isso a foto não passa mais pelo cliente da API.
 * A URL já traz ?v= da versão: trocou a foto, muda a URL e o navegador busca de novo.
 * Se a foto não vier (sessão vencida, arquivo sumiu), aparece a reserva no lugar.
 */
import { useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

type Props = {
  url: string;
  alt: string;
  className?: string;
  /** Mostrado se a foto não vier. */
  reserva?: ReactNode;
};

export function ImagemProtegida({ url, alt, className, reserva = null }: Props) {
  const [falhou, setFalhou] = useState<string | null>(null);

  if (falhou === url) return <>{reserva}</>;
  return (
    <img
      src={url}
      alt={alt}
      decoding="async"
      onError={() => setFalhou(url)}
      className={cn("block", className)}
    />
  );
}
