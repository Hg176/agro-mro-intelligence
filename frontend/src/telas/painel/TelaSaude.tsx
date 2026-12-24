/** Saúde do sistema: e-mail, cálculo, backup e disco. Sem dado, diz que não sabe: nunca "em ordem". */
import {
  Calculator,
  Check,
  CircleAlert,
  CircleHelp,
  DatabaseBackup,
  HardDrive,
  Mail,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";

import type { EstadoSaude, SaudePainel } from "@/api/admin";
import { useSaudePainel } from "@/api/hooks/admin";
import { Destaque, FaixaConclusao } from "@/componentes/FaixaConclusao";
import { dataComHora, decimal, inteiro, larguraDaFracao, percentualDeFracao } from "@/lib/formato";
import { cn } from "@/lib/utils";
import { Cabecalho, Consultada, Dado, LinkCliente, Selo, type Tom } from "@/telas/painel/comum";

const ESTADOS: Record<EstadoSaude, readonly [LucideIcon, Tom, string]> = {
  ok: [Check, "bom", "Em ordem"],
  atencao: [CircleAlert, "ruim", "Precisa de atenção"],
  sem_informacao: [CircleHelp, "neutro", "Sem informação"],
};

function Parte({
  titulo,
  icone: Icone,
  parte,
  children,
}: {
  titulo: string;
  icone: LucideIcon;
  parte: { estado: EstadoSaude; frase: string };
  children?: ReactNode;
}) {
  const [iconeSelo, tom, texto] = ESTADOS[parte.estado];
  return (
    <section
      aria-label={titulo}
      className="flex min-w-0 flex-col gap-4 rounded-xl border border-borda bg-branco p-5 sm:p-esp-24"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="m-0 flex items-center gap-2.5 font-display text-titulo-secao text-tinta-900">
          <Icone aria-hidden="true" className="size-5 text-verde-700" />
          {titulo}
        </h2>
        <Selo icone={iconeSelo} tom={tom} texto={texto} />
      </div>
      <p className="m-0 text-corpo-m text-tinta-900">{parte.frase}</p>
      {children}
    </section>
  );
}

type Falha = { chave: number; quem: ReactNode; em: string; erro: string | null };

function Falhas({ falhas }: { falhas: Falha[] }) {
  if (falhas.length === 0) return null;
  return (
    <div className="border-t border-borda pt-4">
      <h3 className="m-0 text-corpo-s font-semibold text-tinta-600">Últimas falhas</h3>
      <ul className="mt-2 mb-0 flex list-none flex-col gap-3 p-0">
        {falhas.map((f) => (
          <li key={f.chave} className="text-corpo-s text-tinta-600">
            <span className="block text-corpo-m text-tinta-900">{f.quem}</span>
            {f.em}
            {f.erro && <span className="block [overflow-wrap:anywhere]">{f.erro}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Frase({ s }: { s: SaudePainel }) {
  const semInformacao = s.sem_informacao > 0 && (
    <>
      {" "}
      Falta informação de {inteiro(s.sem_informacao)} {s.sem_informacao === 1 ? "parte" : "partes"}.
    </>
  );
  if (s.atencao === 0) {
    return semInformacao ? <>Nada pede atenção.{semInformacao}</> : <>Tudo em ordem no sistema.</>;
  }
  return (
    <>
      <Destaque>
        {inteiro(s.atencao)} {s.atencao === 1 ? "parte pede" : "partes pedem"} atenção
      </Destaque>
      .{semInformacao}
    </>
  );
}

const CLASSE_DADOS = "m-0 grid grid-cols-2 gap-x-4 gap-y-3.5";

export function TelaSaude() {
  return (
    <>
      <Cabecalho titulo="Saúde do sistema" contexto="Atualiza sozinha a cada minuto." />
      <Consultada consulta={useSaudePainel()} oQue="a saúde do sistema">
        {(s) => (
          <>
            <FaixaConclusao frase={<Frase s={s} />} />
            <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-2">
              <Parte titulo="E-mails" icone={Mail} parte={s.email}>
                <dl className={CLASSE_DADOS}>
                  <Dado rotulo="Na fila">{inteiro(s.email.na_fila)}</Dado>
                  <Dado rotulo="Falhas em 7 dias">{inteiro(s.email.falhas_7_dias)}</Dado>
                </dl>
                <Falhas
                  falhas={s.email.ultimas_falhas.map((f) => ({
                    chave: f.id,
                    quem: f.tipo,
                    em: dataComHora(f.em),
                    erro: f.erro,
                  }))}
                />
              </Parte>
              <Parte titulo="Cálculos" icone={Calculator} parte={s.calculo}>
                <dl className={CLASSE_DADOS}>
                  <Dado rotulo="Na fila">{inteiro(s.calculo.na_fila)}</Dado>
                  <Dado rotulo="Calculando agora">{inteiro(s.calculo.calculando)}</Dado>
                </dl>
                <Falhas
                  falhas={s.calculo.ultimas_falhas.map((f) => ({
                    chave: f.conta_id,
                    quem: <LinkCliente id={f.conta_id} nome={f.nome} />,
                    em: dataComHora(f.em),
                    erro: f.erro,
                  }))}
                />
              </Parte>
              <Parte titulo="Backup" icone={DatabaseBackup} parte={s.backup}>
                {s.backup.em && (
                  <dl className={CLASSE_DADOS}>
                    <Dado rotulo="Último completo">{dataComHora(s.backup.em)}</Dado>
                    <Dado rotulo="Cópia fora do servidor">
                      {s.backup.fora_do_servidor ? "Sim" : "Não"}
                    </Dado>
                  </dl>
                )}
              </Parte>
              <Parte titulo="Disco" icone={HardDrive} parte={s.disco}>
                {s.disco.fracao_usada !== null && (
                  <>
                    <dl className={CLASSE_DADOS}>
                      <Dado rotulo="Livre">{decimal(s.disco.livre_gb)} GB</Dado>
                      <Dado rotulo="Total">{decimal(s.disco.total_gb)} GB</Dado>
                    </dl>
                    <div>
                      <div aria-hidden="true" className="h-2 rounded-pill bg-creme-100">
                        <div
                          className={cn(
                            "h-2 rounded-pill",
                            s.disco.estado === "ok" ? "bg-verde-700" : "bg-status-ruptura",
                          )}
                          style={{ width: larguraDaFracao(s.disco.fracao_usada) ?? "0%" }}
                        />
                      </div>
                      <p className="mt-1.5 mb-0 text-corpo-s text-tinta-600">
                        {percentualDeFracao(s.disco.fracao_usada)} usado
                      </p>
                    </div>
                  </>
                )}
              </Parte>
            </div>
          </>
        )}
      </Consultada>
    </>
  );
}
