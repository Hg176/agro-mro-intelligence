# tools/golden_v3: Golden Master V3

Régua do porte do motor: o **V3 original do Sander** (protótipo, commit `6b83059`).

| Arquivo | Para quê |
|---|---|
| `casos.py` | Casos sintéticos (124) e serialização sem perda. Só biblioteca padrão; recebe as funções do motor por parâmetro, então roda igual no original e no portado. Toda chamada passa **todos** os argumentos explícitos (inclusive `lead_time_days`). |
| `_rodar_original.py` | Processo filho: `python -I -B`, `sys.path` só com a pasta `backend/` do protótipo + biblioteca padrão. Confere que os seis módulos vieram do protótipo e que nada de SQLAlchemy/FastAPI/Pydantic foi carregado. |
| `gerar.py` | Confere branch/commit do protótipo, que o disco é igual ao commit, e que o `git status` do protótipo não mudou. Grava `backend/tests/fixtures/golden_master_v3.json`. |
| `medir_tempo.py` | Medição de tempo (não é teste, não roda no CI). |

O teste `backend/tests/motor/test_golden_master_v3.py` roda os mesmos casos no `app.motor`
portado e compara campo a campo, sem tolerância: Decimal por `str`, float por `float.hex()`,
o resto por `==`. Na falha, mostra caso, caminho do campo, esperado e obtido.

## Casos

- os 42 do E41 (entradas do `p3_controlled_e41.json`), no caminho completo:
  `prepare_analysis` → `classify_approved` → `resolve_approved_service` → `calculate_approved`;
- `controlled()` de `test_approved_math_p3.py` e 35 variações: R ausente/13, LT 1/13 (histórico
  menor que o LT), σLT ausente/0/2,5, NS 0/0,5/0,9999/ausente/inválido, manuais ES/PP/EM (inclusive
  EM manual abaixo do PP), os quatro cenários e um inválido, quantum inteiro/fracionável/múltiplo de
  embalagem/sem unidade/UN/KG, saldo e preço ausentes, `physical_only`, LT e R fora do domínio;
- fonte vazia (declarada completa ou não) e janelas fracionárias;
- pipelines próprios: coorte ABC completa, coorte com item sem preço, item N (sem saída, liberado por
  saída e por consumo preservado), XYZ ausente, NS manual/zero/0,5 do cliente, NS legado sem origem,
  matriz privada sem a chave, histórico menor que o LT, MD sem data/invertido/data em texto, período
  de um dia, bordas inclusivas e exclusões (antes/depois, abertura sintética, identidade alheia),
  ERP não homologado, cortes do cliente, série longa com LT 30 e R 60;
- `resolve_approved_service` (12), `quantity_policy`/`apply_quantity`/`manual_warning` (6),
  `poisson_quantile`, `window_quantile`, ABC/PQR legados de `classifications.py` e a matriz V3.

## Regerar

**Só a partir do protótipo, nunca do código portado.** O arquivo é oráculo: está no
`tools/db_parity/ORACLE_MANIFEST.sha256` e trocar o hash exige decisão registrada.

```bash
python tools/golden_v3/gerar.py          # protótipo em ../Ambiente de Teste/prototipo-sander
```

Casos novos: acrescente em `casos.py`, regere a partir do protótipo, atualize o manifesto e a
linha do `backend/app/motor/PROVENIENCIA.md`, e registre o motivo no PR.

Ponto de atenção: a igualdade exata de float depende de a `libm` dar o mesmo bit. Conferido em
18/11/2026: o golden gerado no Windows (Python 3.12.10) passa bit a bit no Linux (python:3.12-slim,
3.12.16, glibc). Se um dia divergir só em outra plataforma, isso é achado a registrar, não motivo
para tolerância.
