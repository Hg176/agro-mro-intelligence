# app.motor: núcleo do motor matemático V3

**Porte fiel do V3 do protótipo; mudança de fórmula só com aceite do Sander.**

Origem: protótipo do Sander, commit `6b83059` (sha256 e linhas alteradas em
[PROVENIENCIA.md](PROVENIENCIA.md)). Sem banco, sem FastAPI, sem Pydantic e sem modelos: o guarda
`backend/tests/motor/test_motor_puro.py` reprova qualquer import desses pela AST. Os nomes dos
arquivos são os mesmos do protótipo.

## Módulos, em ordem de dependência

| Módulo | Depende de | O que faz |
|---|---|---|
| `approved_quantity.py` | — | Contrato de quantidade D-14: `decimal_value` (ausente/inválido → `None`, nunca zero), `quantity_policy` (quantum por múltiplo de embalagem, natureza inteira ou passo fracionável), `apply_quantity` (arredonda para cima no quantum), `manual_warning`. |
| `analysis_context.py` | — | Preparação P1 auditável: janela do MD (datas inclusivas, bloqueio sem data ou com datas invertidas), seleção dos movimentos elegíveis sem reescrever nenhum, exclusões com motivo, identidade workspace + SKU + Local, origens dos parâmetros e digest da versão. |
| `classifications.py` | — | ABC de consumo e PQR por frequência da Baseline V1 (cortes 80/95 e 3/12, item N com 180 dias). Usado pelo `approved_classifications` (`is_new_item`, `pqr_frequency`, cortes padrão). |
| `approved_classifications.py` | analysis_context, approved_quantity, classifications | ABC aprovado com fronteira exata (`Fraction`), coorte por datas de MD iguais (coorte incompleta bloqueia), PQR de entradas e saídas, N liberado por consumo comprovado. |
| `approved_service.py` + `data/approved_service_levels_v3.json` | approved_quantity | Nível de serviço: manual do cliente > matriz privada (chave ausente = sem valor) > matriz V3 de 75 casos; NS 0 é legítimo; XYZ ausente vira X efetivo, com aviso. |
| `approved_inventory.py` | approved_quantity | `calculate_approved`: saldos e indicadores físicos, ES (5 métodos), PP (2), EM (3 na seleção + 4 só para comparação, incluindo o Poisson), cenários, precedência manual > cenário > Motor, quantum e conflito de EM manual abaixo do PP. |

| `lineage.py` | — | Só `canonical` e `hash_value` (JSON canônico e sha256), extraídos do lineage do protótipo. |
| `approved_temporal.py` | lineage | I05, a Trilha do estoque: projeta o resultado de `calculate_approved` em saldo diário (abertura, entradas, saídas, fechamento, oficial só no último dia) e meses, sem recalcular política. Saldo negativo fica negativo; sem abertura qualificada, o saldo é NC com motivo. |
| `approved_material_sheet.py` | — | I03, a projeção da ficha: campos com regra (R01–R26), origem e estado (`available`/`zero`/`unavailable`/`conflict` com motivo) e os métodos por família com a regra R10–R23. Não tem fórmula. |

Ordem do porte: P-1 `approved_quantity` → P-2 `analysis_context` → P-3 `classifications` +
`approved_classifications` → P-4 `approved_service` + matriz → P-5 `approved_inventory`.

## Uso (como a ficha)

```python
ctx = prepare_analysis(material, master, movimentos)
classes = classify_approved(materiais_da_coorte, masters, movimentos_por_id)
ns = resolve_approved_service(stored_value=..., stored_source=..., pqr=..., abc=..., xyz=...)
r = calculate_approved(ctx.movements, period_start=..., as_of=..., lead_time_days=LT,  # obrigatório
                       review_period_days=R_ou_None, service_level=ns["effective_value"], ...)
```

- `lead_time_days` é obrigatório (a única mudança de código do porte; decisão 5 do Hugo).
  `review_period_days` ausente continua ausente: EM-02, EM-03 e os comparativos ficam sem valor,
  com motivo.
- O resultado sai em **float** (`numeric_result`). A conversão para Decimal é da fronteira
  (P-8/P-9); a lista de campos está em `docs/porte/MAPA-DE-PORTE.md` §4.5.

## Como se prova que o porte é fiel

- `backend/tests/motor/`: testes do protótipo portados sem mudar valor esperado, os 42 casos
  congelados do E41 e o Golden Master V3 (124 casos rodados no original e no portado, com
  igualdade exata). Veja `tools/golden_v3/README.md`.
- `tools/db_parity/ORACLE_MANIFEST.sha256`: sha256 da matriz, dos fixtures e do Golden Master.
