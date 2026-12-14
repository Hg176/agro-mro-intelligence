/**
 * Galeria da ficha: foto grande, 3 espaços de miniatura (capa marcada), "Adicionar foto" no
 * primeiro espaço livre, arrastar e soltar, e as ações da foto aberta: "Usar como capa",
 * "Trocar foto" e "Remover" (com confirmação).
 *
 * - O tipo e o tamanho são conferidos aqui só para avisar cedo; quem decide é o backend.
 * - Escrita sem retry automático: se o envio falhar, a mensagem diz o motivo e o usuário envia
 *   de novo. Enquanto envia, os botões ficam travados e a barra de progresso aparece.
 * - Depois de qualquer mudança, ficha e Materiais são recarregados (a capa vira a miniatura).
 * - De 80% do espaço do plano para cima, um aviso com ícone (Von Restorff: só ele destaca);
 *   no limite o backend recusa o envio (409) e a mensagem dele aparece no erro.
 * - Fotos sempre pela rota da API (ImagemProtegida), que confere o espaço da sessão.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, Package, TriangleAlert } from "lucide-react";
import { useEffect, useId, useRef, useState, type DragEvent } from "react";

import { ApiErro } from "@/api/cliente";
import { chaves } from "@/api/chaves";
import { enviarImagem, removerImagem, reordenarImagens, trocarImagem } from "@/api/imagensMaterial";
import { useArmazenamento } from "@/api/hooks";
import type { ImagemMaterial } from "@/api/tipos";
import { Botao } from "@/componentes/Botao";
import { Confirmacao } from "@/componentes/Confirmacao";
import { ImagemProtegida } from "@/componentes/ImagemProtegida";
import { cn } from "@/lib/utils";
import { AcaoProtegida } from "@/sessao/AcaoProtegida";

import {
  AJUDA_FOTOS,
  avisoArmazenamento,
  ERRO_TAMANHO,
  ERRO_TIPO,
  LIMITE_FOTOS,
  MAX_BYTES,
  PERMISSAO_FOTOS,
  TIPOS_ACEITOS,
} from "./textos";

type Props = {
  materialId: number;
  descricao: string;
  imagens: ImagemMaterial[];
};

type Acao =
  | { tipo: "enviar"; arquivo: File }
  | { tipo: "trocar"; imagemId: number; arquivo: File }
  | { tipo: "capa"; ids: number[] }
  | { tipo: "remover"; imagemId: number };

const AVISO_SUCESSO: Record<Acao["tipo"], string> = {
  enviar: "Foto enviada.",
  trocar: "Foto trocada.",
  capa: "Capa trocada. O cartão em Materiais já mostra a nova miniatura.",
  remover: "Foto removida.",
};

function problemaNoArquivo(arquivo: File): string | null {
  if (!(TIPOS_ACEITOS as readonly string[]).includes(arquivo.type)) return ERRO_TIPO;
  if (arquivo.size > MAX_BYTES) return ERRO_TAMANHO;
  return null;
}

export function Galeria({ materialId, descricao, imagens }: Props) {
  const cliente = useQueryClient();
  const idAjuda = useId();
  const entrada = useRef<HTMLInputElement>(null);
  const miniaturas = useRef<HTMLDivElement>(null);
  const [selecionadaId, setSelecionadaId] = useState<number | null>(null);
  const [trocandoId, setTrocandoId] = useState<number | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [confirmarRemocao, setConfirmarRemocao] = useState(false);
  const [arrastando, setArrastando] = useState(false);
  // Depois de remover, o foco vai para o primeiro espaço da galeria quando a lista nova chegar.
  const focarGaleria = useRef(false);
  useEffect(() => {
    if (!focarGaleria.current) return;
    focarGaleria.current = false;
    miniaturas.current?.querySelector<HTMLButtonElement>("button")?.focus();
  }, [imagens]);

  const selecionada = imagens.find((f) => f.id === selecionadaId) ?? imagens[0] ?? null;
  const indice = selecionada ? imagens.indexOf(selecionada) : -1;
  const cheia = imagens.length >= LIMITE_FOTOS;
  const armazenamento = useArmazenamento();
  const avisoEspaco = armazenamento.data ? avisoArmazenamento(armazenamento.data) : null;

  const mutacao = useMutation({
    mutationFn: async (acao: Acao) => {
      if (acao.tipo === "enviar") return [await enviarImagem(materialId, acao.arquivo)];
      if (acao.tipo === "trocar")
        return [await trocarImagem(materialId, acao.imagemId, acao.arquivo)];
      if (acao.tipo === "capa") return reordenarImagens(materialId, acao.ids);
      await removerImagem(materialId, acao.imagemId);
      return [];
    },
    onMutate: () => {
      setAviso(null);
      setErro(null);
    },
    onSuccess: async (resultado, acao) => {
      if (acao.tipo === "enviar" || acao.tipo === "trocar")
        setSelecionadaId(resultado[0]?.id ?? null);
      if (acao.tipo === "capa") setSelecionadaId(acao.ids[0] ?? null);
      if (acao.tipo === "remover") {
        setSelecionadaId(null);
        focarGaleria.current = true;
      }
      setAviso(
        acao.tipo === "enviar" && imagens.length === 0
          ? "Foto enviada. Ela já é a capa do cartão em Materiais."
          : AVISO_SUCESSO[acao.tipo],
      );
      await Promise.all([
        cliente.invalidateQueries({ queryKey: chaves.fichaMaterial(materialId) }),
        cliente.invalidateQueries({ queryKey: chaves.todosMateriais }),
        cliente.invalidateQueries({ queryKey: chaves.armazenamento }),
      ]);
    },
    onError: (e) => {
      if (e instanceof ApiErro && e.status === 409)
        void cliente.invalidateQueries({ queryKey: chaves.armazenamento });
      setErro(
        e instanceof ApiErro
          ? e.mensagem
          : "Não foi possível concluir. Confira as fotos e tente de novo.",
      );
    },
  });
  const ocupado = mutacao.isPending;

  function escolherArquivo(arquivo: File | undefined) {
    if (!arquivo || ocupado) return;
    const problema = problemaNoArquivo(arquivo);
    if (problema) {
      setAviso(null);
      setErro(problema);
      setTrocandoId(null);
      return;
    }
    if (trocandoId !== null) {
      mutacao.mutate({ tipo: "trocar", imagemId: trocandoId, arquivo });
    } else if (cheia) {
      setErro("Este material já tem 3 fotos. Remova ou troque uma delas.");
    } else {
      mutacao.mutate({ tipo: "enviar", arquivo });
    }
    setTrocandoId(null);
  }

  function abrirSeletor(trocar: number | null) {
    setTrocandoId(trocar);
    entrada.current?.click();
  }

  function aoSoltar(evento: DragEvent<HTMLElement>) {
    evento.preventDefault();
    setArrastando(false);
    setTrocandoId(null);
    escolherArquivo(evento.dataTransfer.files[0]);
  }

  return (
    <section
      aria-labelledby="titulo-fotos"
      aria-busy={ocupado}
      className={cn(
        "flex min-w-0 flex-col gap-3 rounded-xl",
        arrastando && "outline-2 outline-offset-4 outline-verde-700 outline-dashed",
      )}
      onDragOver={(e) => {
        e.preventDefault();
        if (!cheia) setArrastando(true);
      }}
      onDragLeave={() => setArrastando(false)}
      onDrop={aoSoltar}
    >
      <h2 id="titulo-fotos" className="text-rotulo uppercase text-ouro-700">
        Fotos do material · até {LIMITE_FOTOS}
      </h2>

      <div className="grid aspect-[4/3] place-items-center overflow-hidden rounded-xl border border-borda bg-branco">
        {selecionada ? (
          <ImagemProtegida
            key={selecionada.url}
            url={selecionada.url}
            alt={`${descricao}, foto ${indice + 1} de ${imagens.length}${indice === 0 ? " (capa)" : ""}`}
            className="size-full object-contain"
            reserva={
              <p className="text-corpo-s text-tinta-600">Não foi possível mostrar a foto.</p>
            }
          />
        ) : (
          <div className="flex flex-col items-center gap-2 text-center text-corpo-m text-tinta-600">
            <Package aria-hidden="true" className="size-10 text-verde-300" strokeWidth={1.6} />
            Sem foto. Adicione até {LIMITE_FOTOS}.
          </div>
        )}
      </div>

      <div ref={miniaturas} className="grid grid-cols-3 gap-2.5">
        {Array.from({ length: LIMITE_FOTOS }, (_, i) => {
          const foto = imagens[i];
          if (foto) {
            const atual = foto.id === selecionada?.id;
            return (
              <button
                key={foto.id}
                type="button"
                aria-label={`Ver foto ${i + 1}${i === 0 ? ", capa" : ""}`}
                aria-pressed={atual}
                onClick={() => setSelecionadaId(foto.id)}
                className={cn(
                  "relative aspect-square min-h-11 overflow-hidden rounded-lg border border-borda bg-branco focus-visible:shadow-foco focus-visible:outline-none",
                  atual && "outline-3 -outline-offset-3 outline-verde-700",
                )}
              >
                <ImagemProtegida url={foto.thumb_url} alt="" className="size-full object-cover" />
                {i === 0 && (
                  <span
                    aria-hidden="true"
                    className="absolute top-1.5 left-1.5 rounded-sm bg-verde-900 px-1.5 py-0.5 text-[10.5px] leading-[14px] font-semibold tracking-[0.05em] uppercase text-verde-100"
                  >
                    Capa
                  </span>
                )}
              </button>
            );
          }
          if (i === imagens.length) {
            return (
              <AcaoProtegida key="adicionar" permissao={PERMISSAO_FOTOS} className="w-full">
                <button
                  type="button"
                  disabled={ocupado}
                  aria-describedby={idAjuda}
                  onClick={() => abrirSeletor(null)}
                  className="grid aspect-square min-h-11 w-full place-content-center justify-items-center gap-1 rounded-lg border border-dashed border-verde-700 bg-branco text-center text-[13px] leading-[18px] font-semibold text-verde-700 hover:bg-verde-50 focus-visible:shadow-foco focus-visible:outline-none disabled:opacity-60"
                >
                  <ImagePlus aria-hidden="true" className="size-5" />
                  Adicionar foto
                </button>
              </AcaoProtegida>
            );
          }
          return (
            <div
              key={`vazio-${i}`}
              aria-hidden="true"
              className="aspect-square rounded-lg border border-borda bg-creme-100"
            />
          );
        })}
      </div>

      <input
        ref={entrada}
        type="file"
        accept={TIPOS_ACEITOS.join(",")}
        className="sr-only"
        tabIndex={-1}
        aria-label={trocandoId !== null ? "Escolher a nova foto" : "Escolher uma foto"}
        onChange={(e) => {
          escolherArquivo(e.target.files?.[0]);
          e.target.value = "";
        }}
      />

      {selecionada && (
        <div className="flex flex-wrap gap-2" aria-label="Ações da foto aberta" role="group">
          {indice > 0 && (
            <AcaoProtegida permissao={PERMISSAO_FOTOS}>
              <Botao
                variant="secundario"

                disabled={ocupado}
                onClick={() =>
                  mutacao.mutate({
                    tipo: "capa",
                    ids: [
                      selecionada.id,
                      ...imagens.filter((f) => f.id !== selecionada.id).map((f) => f.id),
                    ],
                  })
                }
              >
                Usar como capa
              </Botao>
            </AcaoProtegida>
          )}
          <AcaoProtegida permissao={PERMISSAO_FOTOS}>
            <Botao
              variant="secundario"

              disabled={ocupado}
              onClick={() => abrirSeletor(selecionada.id)}
            >
              Trocar foto
            </Botao>
          </AcaoProtegida>
          <AcaoProtegida permissao={PERMISSAO_FOTOS}>
            <Botao
              variant="secundario"

              disabled={ocupado}
              className="border-status-ruptura text-status-ruptura-texto"
              onClick={() => setConfirmarRemocao(true)}
            >
              Remover
            </Botao>
          </AcaoProtegida>
        </div>
      )}

      {ocupado && (
        <div className="flex flex-col gap-1">
          <div
            role="progressbar"
            aria-label="Enviando a foto"
            className="h-1.5 overflow-hidden rounded-full bg-creme-100"
          >
            <div className="h-full w-1/3 rounded-full bg-verde-700 motion-safe:animate-pulse" />
          </div>
          <p className="text-corpo-s text-tinta-600">Salvando… não feche a página.</p>
        </div>
      )}

      <p id={idAjuda} className="text-corpo-s text-tinta-600">
        {AJUDA_FOTOS} Você também pode arrastar a imagem para cá.
      </p>
      {avisoEspaco && (
        <p
          className={cn(
            "flex items-start gap-2 rounded-lg px-3 py-2 text-corpo-s",
            armazenamento.data?.estado === "cheio"
              ? "bg-status-ruptura-bg text-status-ruptura-texto"
              : "bg-status-alerta-bg text-status-alerta-texto",
          )}
        >
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {avisoEspaco}
        </p>
      )}
      <p role="status" aria-live="polite" className="text-corpo-s text-verde-700 empty:hidden">
        {aviso}
      </p>
      {erro && (
        <p role="alert" className="text-corpo-s font-semibold text-status-ruptura-texto">
          {erro}
        </p>
      )}

      {selecionada && (
        <Confirmacao
          aberta={confirmarRemocao}
          aoMudar={setConfirmarRemocao}
          titulo={`Remover a foto ${indice + 1}?`}
          descricao={
            indice === 0 && imagens.length > 1
              ? "Ela é a capa: a próxima foto passa a ser a capa do cartão em Materiais."
              : "A foto sai da ficha e do cartão em Materiais."
          }
          textoConfirmar="Remover foto"
          variante="perigo"
          aoConfirmar={() => mutacao.mutate({ tipo: "remover", imagemId: selecionada.id })}
        />
      )}
    </section>
  );
}
