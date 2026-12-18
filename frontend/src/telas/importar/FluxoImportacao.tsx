/**
 * Fluxo de uma carga (Dados mestres ou Movimentos): Arquivo → Colunas → Prévia → Concluído.
 * O estado do fluxo fica na memória da tela; tudo o que é dado (leitura, colunas, validação,
 * contagens, recibo e resumo) vem da API.
 *
 * Confirmação (escrita, nunca repete sozinha, D12):
 * - 409 arquivo_ja_confirmado: mostra a carga que já existe (o carga_id vem no detalhe);
 * - 422 carga_bloqueada: nada gravado; volta para a Prévia com os erros lidos de novo da API;
 * - 5xx, rede ou tempo esgotado: gravação incerta; pede para conferir o histórico antes de
 *   tentar de novo (o backend devolve carga_falhou ou carga_nao_registrada).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { chaves } from "@/api/chaves";
import { ApiErro } from "@/api/cliente";
import { useColunasDoArquivo, useProgressoCarga } from "@/api/hooks";
import { confirmarImportacao, corrigirLinha, gerarPrevia, type Mapeamento } from "@/api/importacao";
import type {
  ArquivoRecebido,
  DatasetImportacao,
  ErpOrigem,
  ModoImportacao,
  PreviaImportacao,
} from "@/api/tipos";
import { Stepper } from "@/componentes/Stepper";

import { EtapasConfirmacao, type FaseConfirmacao } from "./Feedback";
import { PassoArquivo } from "./PassoArquivo";
import { PassoColunas } from "./PassoColunas";
import { PassoConcluido } from "./PassoConcluido";
import { PassoPrevia } from "./PassoPrevia";
import { MODOS, PASSOS } from "./textos";

type Passo = 0 | 1 | 2;

/**
 * Depois deste tempo sem resposta, a etapa "Validando" dá lugar a "Gravando" (a ordem real do
 * trabalho no servidor; o estado final vem da resposta).
 */
export const TEMPO_VALIDANDO_MS = 1200;
export type DatasetDoFluxo = DatasetImportacao;

const mensagem = (erro: unknown, padrao: string) =>
  erro instanceof ApiErro ? erro.mensagem : erro ? padrao : null;

/** Gravação incerta (rede, tempo esgotado, 5xx) não promete nada e não repete sozinha (D12). */
export const INCERTA =
  "Não sabemos se a importação foi gravada. Confira em Cargas anteriores antes de enviar de novo.";

/** Código e carga_id do detalhe de um erro de regra (409/422 da confirmação). */
function detalheDaCarga(erro: unknown): { code: string | null; cargaId: string | null } {
  if (!(erro instanceof ApiErro) || typeof erro.detalhe !== "object" || erro.detalhe === null) {
    return { code: null, cargaId: null };
  }
  const d = erro.detalhe as { code?: unknown; carga_id?: unknown };
  return {
    code: typeof d.code === "string" ? d.code : null,
    cargaId: typeof d.carga_id === "string" ? d.carga_id : null,
  };
}

function erroDaGravacao(erro: unknown): string | null {
  if (!erro) return null;
  if (erro instanceof ApiErro && erro.status >= 400 && erro.status < 500) return erro.mensagem;
  return INCERTA;
}

export function FluxoImportacao({
  dataset,
  posicoesAtuais,
  aoImportarMovimentos,
}: {
  dataset: DatasetDoFluxo;
  posicoesAtuais: number | null;
  aoImportarMovimentos: (() => void) | null;
}) {
  const cliente = useQueryClient();
  const [passo, setPasso] = useState<Passo>(0);
  const [erp, setErp] = useState<ErpOrigem>("sap");
  const [arquivo, setArquivo] = useState<ArquivoRecebido | null>(null);
  const [trocas, setTrocas] = useState<Mapeamento>({});
  const [lembrar, setLembrar] = useState(true);
  const [previa, setPrevia] = useState<PreviaImportacao | null>(null);
  const [modo, setModo] = useState<ModoImportacao>("append");
  const [cargaId, setCargaId] = useState<string | null>(null);
  const [fase, setFase] = useState<FaseConfirmacao | null>(null);

  const colunas = useColunasDoArquivo(passo >= 1 && arquivo ? arquivo.arquivo_id : null);
  const progresso = useProgressoCarga(cargaId);
  const estadoCarga = progresso.data?.estado;
  const atualizarPainel = () =>
    void cliente.invalidateQueries({ queryKey: chaves.importacao, exact: true });

  // Mapeamento = o que a API reconheceu (ou lembrou) + o que você trocou.
  const mapeamento: Mapeamento = {
    ...Object.fromEntries((colunas.data?.campos ?? []).map((c) => [c.campo, c.coluna])),
    ...trocas,
  };

  const gerar = useMutation({
    mutationFn: () => gerarPrevia(arquivo?.arquivo_id ?? "", mapeamento, lembrar),
    onSuccess: (p) => {
      setPrevia(p);
      setPasso(2);
    },
  });
  const corrigir = useMutation({
    mutationFn: (c: { linha: number; campo: string; valor: string }) =>
      corrigirLinha(arquivo?.arquivo_id ?? "", c),
    onSuccess: setPrevia,
  });
  const confirmar = useMutation({
    mutationFn: () => confirmarImportacao(arquivo?.arquivo_id ?? "", modo),
    onMutate: () => setFase("validando"),
    onSuccess: (r) => setCargaId(r.carga_id),
    onError: (erro) => {
      const { code, cargaId: existente } = detalheDaCarga(erro);
      if (code === "arquivo_ja_confirmado" && existente) {
        setFase(null);
        setCargaId(existente); // mostra a carga que já foi gravada; nada é reenviado
      } else if (code === "carga_bloqueada") {
        setFase("erro_validacao");
        gerar.mutate(); // lê a prévia de novo (com os erros) da API
      } else {
        setFase("erro_gravacao");
      }
      atualizarPainel(); // recibo blocked/failed (ou incerto) aparece no histórico
    },
  });

  // Validando → Gravando enquanto a resposta não chega (só a ordem das etapas; nada é inventado).
  useEffect(() => {
    if (fase !== "validando") return;
    const relogio = setTimeout(
      () => setFase((f) => (f === "validando" ? "gravando" : f)),
      TEMPO_VALIDANDO_MS,
    );
    return () => clearTimeout(relogio);
  }, [fase]);

  // Ao terminar (bem ou mal), o histórico muda: lê o painel de novo.
  useEffect(() => {
    if (estadoCarga === "concluida" || estadoCarga === "falhou") atualizarPainel();
    if (estadoCarga === "concluida") {
      // Os dados do espaço mudaram: a barra superior (locais, período, "Atualizado há"), a Visão
      // geral e Materiais leem de novo da API.
      for (const chave of [
        chaves.sessao,
        chaves.visaoGeral,
        chaves.todosMateriais,
        chaves.saudeDados,
      ]) {
        void cliente.invalidateQueries({ queryKey: chave });
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [estadoCarga]);

  // Fase mostrada: o recibo lido da API decide o fim (pronto ou não concluída).
  const faseExibida: FaseConfirmacao | null =
    fase === null
      ? null
      : estadoCarga === "concluida"
        ? "pronto"
        : estadoCarga === "falhou"
          ? "erro_gravacao"
          : fase;

  const recomecar = () => {
    setPasso(0);
    setArquivo(null);
    setTrocas({});
    setPrevia(null);
    setCargaId(null);
    setFase(null);
    gerar.reset();
    confirmar.reset();
  };

  const concluido = estadoCarga === "concluida" && progresso.data?.resumo;
  const gravando =
    confirmar.isPending ||
    (cargaId !== null && (estadoCarga === undefined || estadoCarga === "gravando"));
  const jaConfirmado = detalheDaCarga(confirmar.error).code === "arquivo_ja_confirmado";

  return (
    <div className="px-8 pt-7 pb-8">
      <Stepper
        passos={PASSOS}
        atual={concluido ? PASSOS.length : passo}
        rotulo="Etapas da importação"
      />

      {concluido && progresso.data?.resumo ? (
        <>
          {faseExibida === "pronto" && previa && (
            <div className="mt-6">
              <EtapasConfirmacao fase="pronto" linhas={previa.prontas} dataset={dataset} />
            </div>
          )}
          {jaConfirmado && (
            <p role="status" className="mt-6 text-corpo-m text-tinta-600">
              Este arquivo já tinha sido confirmado. Esta é a carga gravada; nada foi enviado de
              novo.
            </p>
          )}
          <PassoConcluido
            dataset={dataset}
            resumo={progresso.data.resumo}
            aoImportarMovimentos={aoImportarMovimentos}
          />
        </>
      ) : passo === 0 ? (
        <PassoArquivo
          dataset={dataset}
          erp={erp}
          aoMudarErp={setErp}
          arquivo={arquivo}
          aoReceber={setArquivo}
          aoTrocar={recomecar}
          aoContinuar={() => setPasso(1)}
        />
      ) : passo === 1 ? (
        <PassoColunas
          colunas={colunas.data}
          carregando={colunas.isPending}
          erro={mensagem(colunas.error, "Não foi possível ler as colunas do arquivo.")}
          mapeamento={mapeamento}
          aoMudar={(campo, coluna) => setTrocas((t) => ({ ...t, [campo]: coluna }))}
          lembrar={lembrar}
          aoMudarLembrar={setLembrar}
          aoVoltar={() => setPasso(0)}
          aoVerPrevia={() => {
            if (!gerar.isPending) gerar.mutate();
          }}
          gerandoPrevia={gerar.isPending}
          erroPrevia={mensagem(gerar.error, "Não foi possível gerar a prévia. Tente de novo.")}
        />
      ) : previa ? (
        <PassoPrevia
          dataset={dataset}
          fase={faseExibida}
          modos={MODOS[dataset]}
          previa={previa}
          posicoesAtuais={posicoesAtuais}
          modo={modo}
          aoMudarModo={setModo}
          aoCorrigir={(c) => corrigir.mutate(c)}
          corrigindo={corrigir.isPending}
          erroCorrecao={mensagem(corrigir.error, "Não foi possível conferir a correção.")}
          progresso={progresso.data}
          gravando={gravando}
          erroConfirmacao={erroDaGravacao(confirmar.error ?? progresso.error)}
          aoVoltar={() => setPasso(1)}
          aoConfirmar={() => {
            if (!gravando) confirmar.mutate();
          }}
        />
      ) : null}
    </div>
  );
}
