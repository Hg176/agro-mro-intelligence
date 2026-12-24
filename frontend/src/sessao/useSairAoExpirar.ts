import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";

import { aoExpirarSessao } from "@/api/cliente";

/** "/entrar?volta=/app/materiais%3Fq%3D..." a partir da rota atual. */
export function caminhoEntrar(volta: string): string {
  return `/entrar?volta=${encodeURIComponent(volta)}`;
}

/** Qualquer rota que responder 401: limpa o cache e vai para /entrar, com a volta para cá. */
export function useSairAoExpirar(rotaAtual: string) {
  const cliente = useQueryClient();
  const navegar = useNavigate();

  const rotaRef = useRef(rotaAtual);
  useEffect(() => {
    rotaRef.current = rotaAtual;
  }, [rotaAtual]);

  useEffect(
    () =>
      aoExpirarSessao(() => {
        const volta = rotaRef.current;
        cliente.clear();
        void navegar(caminhoEntrar(volta), { replace: true });
      }),
    [cliente, navegar],
  );
}
