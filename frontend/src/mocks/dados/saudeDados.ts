/** Saúde dos dados de exemplo (formato de app/api/saude_dados.py). Massa sintética. */
import type { DataHoraIso, SaudeDados } from "@/api/tipos";

import { d } from "./util";

export const SAUDE_DADOS: SaudeDados = {
  posicoes: 812,
  completas: 655,
  percentual_completas: d("80.66502463054187192118226601"),
  travadas_abc: 64,
  calculado_em: "2026-11-11T13:20:00Z" as DataHoraIso,
  pendencias: [
    {
      causa: "sem_preco",
      tipo: "corrigir",
      posicoes: 6,
      travam_abc: 64,
      exemplos: [
        { code: "000000000010045", location: "1001", material_id: 3 },
        { code: "000000000010321", location: "1001", material_id: 7 },
        { code: "000000000011002", location: "2001", material_id: 12 },
      ],
      planilha: true,
    },
    {
      causa: "sem_unidade",
      tipo: "corrigir",
      posicoes: 41,
      travam_abc: null,
      exemplos: [
        { code: "000000000010002", location: "1001", material_id: 1 },
        { code: "000000000010019", location: "1001", material_id: 2 },
        { code: "000000000010088", location: "2001", material_id: 4 },
      ],
      planilha: true,
    },
    {
      causa: "sem_lead_time",
      tipo: "corrigir",
      posicoes: 23,
      travam_abc: null,
      exemplos: [{ code: "000000000010100", location: "1001", material_id: 5 }],
      planilha: true,
    },
    {
      causa: "sem_dados_mestres",
      tipo: "corrigir",
      posicoes: 9,
      travam_abc: null,
      exemplos: [{ code: "000000000099001", location: "1001", material_id: 40 }],
      planilha: true,
    },
    {
      causa: "nivel_servico_zero",
      tipo: "informativa",
      posicoes: 18,
      travam_abc: null,
      exemplos: [{ code: "000000000010500", location: "2001", material_id: 9 }],
      planilha: false,
    },
  ],
};

export const SAUDE_DADOS_VAZIA: SaudeDados = {
  posicoes: 0,
  completas: 0,
  percentual_completas: null,
  travadas_abc: 0,
  calculado_em: "2026-11-11T13:20:00Z" as DataHoraIso,
  pendencias: [],
};
