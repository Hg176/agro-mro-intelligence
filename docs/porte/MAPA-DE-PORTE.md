# Mapa de porte do protótipo para o backend de produção

> B1, 18/11/2026. **Só leitura do protótipo**: nenhum arquivo foi copiado, o pytest e o app
> do protótipo não foram executados e nada foi alterado na pasta dele.
> A ordem da seção 3 é **PROPOSTA para o Hugo aprovar**.

## 0. Origem conferida

| Item | Valor |
|---|---|
| Pasta | `../Ambiente de Teste/prototipo-sander` |
| Branch | `codex/agro-mro-ate-p7-e64-2026-11-16` (conferida com `git -C ... rev-parse --abbrev-ref HEAD`) |
| Commit | `6b83059` (conferido com `git -C ... rev-parse --short HEAD`) |
| Estado | limpo, exceto `backend/agro_mro.db.p2-migration.json` não versionado (já existia; não foi lido) |
| Como foi lido | contagem de linhas, `ast` dos imports (sem executar o código) e leitura de trechos |

Não foram lidos: `backend/agro_mro.db` e o `.bak` (podem conter dado real), `uploads/`.

**Linhas** = linhas físicas do arquivo (`wc -l` equivalente). **Depende de** = imports
internos de `app.*`. **Testes** = arquivos de `backend/tests/` que importam o módulo
diretamente (busca estática; cobertura transitiva não está somada).

## 1. Oráculos e fixtures

| Arquivo | Linhas | sha256 (conferido em 18/11/2026) | Quem usa |
|---|---|---|---|
| `backend/tests/fixtures/golden_master_sio_12.json` | 1534 | `3389337652c81f087d47148779225d2a57cb0ec8430e20fc4ea4edc8a6c386ab` | `test_control_rules.py` (3 testes), via `golden_master.compare_case` contra `analytics.calculate_material_batch` |
| `backend/tests/fixtures/p3_controlled_e41.json` | 10474 | `b6bbc00fa16222c6e5e9f522a489177919fc7c5e9f2589dee94d4fb007b88fb8` | `test_p3_closure_e41.py` (12 funções; uma delas parametrizada nos 42 casos) |
| `backend/tests/fixtures/p3_controlled_e41.sha256` | 1 | contém só o hash do `.json` acima (sem nome de arquivo; não é formato `sha256sum`) | `test_p3_closure_e41.py:37` |
| `backend/app/data/approved_service_levels_v3.json` | 532 | — | `approved_service.py:10` (matriz NS 75 V3); hash também conferido por `lineage.py:236` |

Na entrada desses arquivos (tarefa de porte), as linhas do
`tools/db_parity/ORACLE_MANIFEST.sha256` passam a existir, no formato `sha256sum` e
com caminho relativo à raiz. O B1 **não** preencheu o manifesto porque não copiou nenhum
oráculo.

## 2. Módulos de `backend/app/` por camada

Total: 47 arquivos `.py` em `backend/app/` (8.003 linhas somando todos), mais
`app/data/approved_service_levels_v3.json`.

### (a) Motor puro: sem banco e sem FastAPI (núcleo V3)

Nenhum destes importa SQLAlchemy, FastAPI ou Pydantic.

| Módulo | Linhas | Depende de | Libs externas | Testes do protótipo | Oráculos |
|---|---|---|---|---|---|
| `analysis_context.py` | 195 | — | dataclasses, datetime, decimal, hashlib, json, math | `test_analysis_context.py` (8), `test_p3b_frequency_coverage.py` (1), `test_p3_closure_e41.py`, `test_material_sheet_i03_equivalence.py` (este usa banco/API) | E41 |
| `approved_quantity.py` | 48 | — | decimal | `test_approved_math_p3.py` (19) | E41 (indireto) |
| `classifications.py` | 102 | — | datetime | `test_classifications.py` (4) | — |
| `approved_classifications.py` | 115 | analysis_context, approved_quantity, **classifications** | collections, datetime, decimal, fractions | `test_approved_math_p3.py`, `test_p3_closure_e41.py`, `test_p3b_frequency_coverage.py` | E41 |
| `approved_service.py` | 45 | approved_quantity | json, pathlib | `test_approved_math_p3.py`, `test_p3_closure_e41.py` (`test_exact_75_service_keys_against_original_v3`) | matriz V3 + E41 |
| `approved_inventory.py` | 234 | approved_quantity | collections, datetime, decimal, math, statistics | `test_approved_math_p3.py`, `test_p3_closure_e41.py`, `test_p3b_frequency_coverage.py`, `test_legacy_boundaries_i08.py`, `test_material_sheet_i03_equivalence.py` | E41 |
| `data/approved_service_levels_v3.json` | 532 | — | — | via `approved_service.py` | é o próprio dado de referência |

Soma: 739 linhas de Python + 532 de JSON. `classifications.py` não estava na lista
esperada, mas entra junto porque `approved_classifications.py` depende dele.

### (a') Também puros, mas fora do núcleo V3 (legado, apresentação ou experimental)

Sem banco e sem FastAPI. Entram só se uma tarefa pedir, porque vários são do caminho
legado (anterior ao motor aprovado) ou de itens que o Sander disse que vão sair.

| Módulo | Linhas | Depende de | Testes | Observação |
|---|---|---|---|---|
| `analytics.py` | 232 | — | `test_analytics.py` (4), `test_analysis_period_math.py`, `test_control_rules.py`, `test_analysis_context.py`, `test_legacy_boundaries_i08.py` | cálculo legado; é o que o Golden Master compara (seção 4.2) |
| `series.py` | 72 | analytics | `test_analysis_period_math.py`, `test_legacy_boundaries_i08.py`, `test_lineage_p2.py` | séries mensais |
| `workspace_rules.py` | 102 | analysis_context, classifications | `test_analysis_context.py`, `test_analysis_period_math.py` | classificação por workspace (legado) |
| `forecast.py` | 97 | — | `test_forecast_experimental.py`, `test_legacy_boundaries_i08.py` | experimental 0.1.0 (D-16, P8) |
| `control_rules.py` | 81 | — | `test_control_rules.py` | alertas AM-* (códigos vão ser renomeados) |
| `golden_master.py` | 34 | — | `test_control_rules.py` | comparação R x Python com tolerância (seção 4.2) |
| `stock_story.py` | 56 | — | — | Trilha do estoque |
| `dashboard_visuals.py` | 110 | — | `test_dashboard_visuals.py` | gráfico que o Sander pediu para refazer |
| `tmer_standard.py` | 34 | — | — | TMER: provável remoção (02/11) |
| `methodology.py` | 35 | approved_classifications, control_rules | — | textos de metodologia |
| `approved_material_sheet.py` | 128 | — | `test_material_sheet_i03.py`, `test_dashboard_experience_e51.py`, `test_approved_exports_i07.py` | montagem da ficha (só `copy`) |
| `approved_analysis_contract.py` | 54 | — | 8 arquivos (I01–I08) | contrato Pydantic de entrada da análise |
| `pdf_report.py` | 61 | — | — | texto do PDF |
| `exports.py` | 7 | — | `test_exports.py` | — |
| `__init__.py` | 1 | — | — | — |

### (b) Modelos, banco e schemas

| Módulo | Linhas | Depende de | Testes | Observação |
|---|---|---|---|---|
| `database.py` | 23 | — | 25 arquivos | `DATABASE_URL` com padrão SQLite (`database.py:7`); substituído por `app/db/base.py` |
| `models.py` | 381 | database | 24 arquivos | 27 `__tablename__` (o D09 conta 37 tabelas no total; aqui são 27 + 8 + 3 = 38 declarações, conferir no P-7) |
| `lineage_models.py` | 164 | database, models | `test_lineage_p2.py`, `test_approved_planning_i04.py` | 8 `__tablename__` P2 (trace_*) |
| `planning_work_models.py` | 44 | database, models | 6 arquivos P6/E59 | 3 `__tablename__` P6 |
| `schemas.py` | 216 | approved_analysis_contract | `test_approved_planning_i04.py` | schemas Pydantic da API |

### (c) Serviços que usam banco

| Módulo | Linhas | Depende de | Testes |
|---|---|---|---|
| `approved_analysis_service.py` | 425 | analysis_context, approved_analysis_contract, approved_classifications, approved_inventory, approved_quantity, approved_service, classifications, lineage, lineage_models, models, service_matrix | 11 arquivos (I01–I08, E51/E52, P6) |
| `approved_dashboard.py` | 537 | approved_analysis_service, approved_material_sheet, control_rules, lineage, models | `test_approved_dashboard_i06.py`, `test_approved_exports_i07.py`, `test_dashboard_closure_e52.py`, `test_dashboard_experience_e51.py` |
| `approved_exports.py` | 127 | approved_analysis_service, approved_dashboard, approved_inventory, approved_material_sheet, **approved_math_api**, approved_temporal, lineage, models | `test_approved_exports_i07.py` |
| `approved_planning.py` | 247 | analysis_context, approved_analysis_contract, approved_analysis_service, approved_material_sheet, **approved_math_api**, lineage, models, planning_work | `test_approved_planning_i04.py`, `test_planning_work_p6_extended.py` |
| `approved_temporal.py` | 134 | **approved_math_api**, lineage | `test_approved_temporal_i05.py` |
| `lineage.py` | 329 | analysis_context, analytics, approved_inventory, classifications, control_rules, forecast, lineage_models, models, series | 10 arquivos |
| `service_matrix.py` | 140 | approved_service, lineage, lineage_models, models | `test_service_classifications_i02.py` |
| `planning_work.py` | 185 | approved_planning, lineage, models, planning_work_models, schemas | 5 arquivos P6/E59 |
| `master_lead_time.py` | 70 | lineage_models | — (coberto por `test_master_lead_time_p3b.py` via API) |
| `report_periods.py` | 129 | models | `test_report_periods.py` (legado, substituído pela janela do MD, D-03) |
| `reference_data.py` | 59 | models | — (semeia unidades/grupos no startup) |
| `export_renderers.py` | 269 | approved_exports | `test_approved_exports_i07.py` (openpyxl, reportlab) |
| `security.py` | 54 | — | `test_security_configuration.py` e 3 outros (token HMAC próprio, PBKDF2). **Não portado** (login de produção, 01/12/2026): sessão no servidor + Argon2id |
| `notifications.py` | 43 | — | — (SMTP) |

### (d) Rotas e HTTP

| Módulo | Linhas | Depende de | Testes |
|---|---|---|---|
| `main.py` | 2211 | 41 módulos internos (quase todos) | 11 arquivos importam `app.main`; a maioria dos testes de API passa por ele |
| `approved_math_api.py` | 102 | approved_analysis_contract, approved_analysis_service, approved_dashboard, approved_material_sheet, approved_service, approved_temporal, lineage, models | via `main` (`test_approved_math_api_p3.py`) |
| `planning_work_api.py` | 99 | models, planning_work | via `main` |
| `lineage_api.py` | 80 | approved_planning, lineage, lineage_models | via `main` |
| `approved_exports_api.py` | 40 | approved_dashboard, approved_exports, export_renderers | via `main` |
| `legacy_transition.py` | 30 | — | via `main` |
| `private_cache.py` | 22 | — (starlette) | via `main` (D11-A06) |

## 3. Ordem de porte — APROVADA pelo Hugo em 18/11/2026

### Estado (atualizado no B2, 18/11/2026)

| Passo | Estado | Onde |
|---|---|---|
| P-1 `approved_quantity` | ✅ feito no B2 | `backend/app/motor/approved_quantity.py`, `tests/motor/test_p1_quantidade.py` |
| P-2 `analysis_context` | ✅ feito no B2 | `backend/app/motor/analysis_context.py`, `tests/motor/test_p2_contexto.py` (3 de 8 testes; os 5 que usam o legado ficaram de fora) |
| P-3 `classifications` + `approved_classifications` | ✅ feito no B2 | `tests/motor/test_classifications.py`, `test_p3_classificacao.py` (`test_p3b_frequency_coverage.py` foi para o P-5 porque também chama `calculate_approved`) |
| P-4 `approved_service` + matriz V3 | ✅ feito no B2 | `backend/app/motor/data/`, `tests/motor/test_p4_servico.py`, oráculos do E41 no manifesto |
| P-5 `approved_inventory` | ✅ feito no B2 | `tests/motor/test_p5_estoque.py`, `test_p5_e41.py` (42 casos), `test_assinatura_r_lt.py` |
| Golden Master V3 (régua do porte) | ✅ feito no B2 | `tools/golden_v3/`, `backend/tests/fixtures/golden_master_v3.json` (124 casos, igualdade exata) |
| I05 `approved_temporal` + I03 `approved_material_sheet` (+ `lineage` puro) | ✅ análise do material (30/11) | `backend/app/motor/`, `tests/motor/test_analise_material.py` (massa do Laboratório R01) |
| P-6 | ⚪ pendente | — |
| P-7 | 🟡 mínimo (análise do material, 30/11) | migração `0002`: `materials`, `material_master_data`, `movements`, `planning_parameters`, só as colunas que o motor lê; LT/R/NS/cenário sem default (4.1); FK composta (workspace_id, material_id). Migração `0003` (ficha do material, 30/11): `material_images` (até 3 por posição, capa = position 1, UNIQUE da posição adiada para reordenar). Migração `0005` (importação, 04/12/2026): `import_files`, `import_file_corrections`, `import_column_mappings`, `import_loads` (recibo) e `visao_geral_leituras` (cache por `data_version`); `workspaces.data_version`; `materials.unit`/`short_description` anuláveis + `unit_source`; `movements.import_load_id` e UNIQUE parcial (workspace_id, fingerprint); `planning_parameters.lead_time_source`. Faltam linhagem P2 (`trace_*`), pedidos, regras por espaço e o restante do cadastro |
| P-8 | 🟡 leitura da análise, leitura única por posição e Visão geral (04/12/2026) | `backend/app/services/analise_material.py`; `leitura_posicoes.py` (prepare → classes → NS → calculate_approved no cenário salvo → project_sheet, situação e sinais; a ficha usa a mesma leitura, RB-LEI-03); `visao_geral.py` (população inteira, cache por versão, pré-cálculo em segundo plano); `importacao.py` / `importacao_carga.py` (tudo ou nada com recibo). Matriz V3 lida uma vez por processo (`approved_service.py`, registrado no PROVENIENCIA). Sem linhagem P2, sem matriz privada, cortes padrão |
| P-9 | 🟡 auth/tenant de produção feito (login, 01/12/2026); rotas de domínio parciais | Migração `0004`: `users` + `workspace_members` (papel) + `user_sessions` + `login_attempts`, `workspaces.plan_state`. Sessão por cookie HttpOnly no servidor (sha256 do token), Argon2id, bloqueio de tentativas, CSRF por cabeçalho + Origin, cache privado. Workspace só da sessão (`app/api/deps.py`: `workspace_atual` → `Contexto`; `exigir(permissao)`); X-Workspace-Id extinto. Guardas: toda rota `/api/v1` exige login (`test_rotas_exigem_login.py`) e acesso cruzado 404 nas rotas de material e foto. Rotas: sessão, `/me`, análise, ficha, fotos, `/importacao` (painel, arquivos, colunas, prévia, correções, confirmar, cargas, modelo) e `/visao-geral` (+ `/excel`), com acesso cruzado 404 em toda rota com id (04/12/2026). Faltam materiais/catálogo, linhagem, planejamento, exportação de mudanças e RLS |

Proveniência e sha256 de cada arquivo portado: `backend/app/motor/PROVENIENCIA.md`. Única linha de
código alterada no núcleo: `approved_inventory.py:45` (assinatura, decisão 5).

### Plano original dos passos

Cada passo é um PR próprio, com os testes do protótipo correspondentes portados junto e
rodando no PostgreSQL quando tocarem banco. Oráculo entra byte a byte e com linha no
`ORACLE_MANIFEST.sha256` antes do código que ele testa.

| Passo | O que entra | Testes/oráculos que entram junto | Pronto quando |
|---|---|---|---|
| P-1 | `approved_quantity.py` (48) | casos de quantum de `test_approved_math_p3.py` | testes de quantum verdes, sem float novo |
| P-2 | `analysis_context.py` (195) | `test_analysis_context.py` (só os testes do contexto; ver 4.4) | janela/série/saldos idênticos |
| P-3 | `classifications.py` (102) + `approved_classifications.py` (115) | `test_classifications.py`, `test_p3b_frequency_coverage.py`, testes ABC/PQR/N de `test_approved_math_p3.py` | cortes exatos (80/95, 3/12, N 180) |
| P-4 | `approved_service.py` (45) + `data/approved_service_levels_v3.json` | `test_exact_75_service_keys_against_original_v3` e testes de NS de `test_approved_math_p3.py` | 75 chaves iguais à V3 |
| P-5 | `approved_inventory.py` (234) | restante de `test_approved_math_p3.py`; `p3_controlled_e41.json` + `.sha256` e a parte **pura** de `test_p3_closure_e41.py` (`test_frozen_independent_motor_oracles` nos 42 casos e os testes sem `client`) | 42 casos E41 verdes, sem mudar o fixture |
| P-6 | Golden Master: `golden_master_sio_12.json` + `golden_master.py` + o que o teste exigir (`analytics.py`, `control_rules.py`) | `test_control_rules.py` | só depois da decisão da seção 4.2 |
| P-7 | Camada (b): modelos novos a partir de `models.py`, `lineage_models.py`, `planning_work_models.py`, com `WorkspaceScoped`, migrações Alembic e as correções da seção 4 | guarda de workspace, `alembic check`, teste de acesso cruzado por tabela | esquema por migração, sem create_all |
| P-8 | Camada (c) começando por `approved_analysis_service.py` e `lineage.py` | I01, P2 e a parte com banco do E41 (`test_synthetic_import_engine_api_database_and_replay`) | mesmos números do passo P-5, agora lendo do PostgreSQL |
| P-9 | Camada (d): rotas por domínio (matemática aprovada, linhagem, planejamento, exportação), já com auth/tenant de produção | testes de API + acesso cruzado (404) em toda rota | `main.py` de 2211 linhas **não** é portado inteiro |

Os módulos de (a') entram sob demanda, dentro do passo que precisar deles, ou ficam de
fora se o Sander confirmar a remoção (TMER, gráfico antigo, períodos de relatório).

## 4. Pontos a corrigir no porte e contradições encontradas

### 4.1 `PlanningParameter.review_period_days` com default 30 (corrigir no porte)

- `models.py:135`: `review_period_days: Mapped[int] = mapped_column(default=30)`.
- O motor já trata R ausente corretamente: `approved_inventory.py:55`, `:107`, `:155`,
  `:165` e `:180` deixam EM-02 (Agro MRO), EM-03 (empírico, `Q(R)`) e os comparativos
  EM-04 a EM-07 (horizonte `H = LT + R`) sem valor. Motivos devolvidos (medido no B2):
  EM-02 e EM-04 a EM-07 `review_period_missing`; EM-03 `complete_lead_or_review_window_missing`
  (o motivo do EM-03 não diz que foi o R; ver 4.10).
- Mas, como a coluna nasce com 30, **R nunca chega ausente ao motor**: o EM é calculado
  com R = 30 sem o cliente ter informado. Isso contraria "ausente ≠ zero ≠ padrão"
  (regra 3) e a pendência 9 do CONTEXTO §14 ("LT 15, R 30 e UN padrão não são
  declaração do cliente").
- **No porte:** a coluna nasce anulável, sem default; ausente continua ausente e o motor
  devolve NC com motivo. Se deve existir um R padrão (e com que origem aparece na tela),
  **a regra é do Sander**.
- Mesmo caso, mesma tabela: `lead_time_days` com default 15 (`models.py:132`) e
  `selected_scenario` com default `"engine"` (`models.py:141`); e a assinatura
  `calculate_approved(..., lead_time_days=15, ...)` (`approved_inventory.py:44-45`). Vão
  para o Sander junto. **Feito no B2 (decisão 5 do Hugo):** no motor, `lead_time_days` virou
  obrigatório (sem o padrão 15) e `review_period_days` continua `None`; `selected_scenario="engine"`
  ficou (é a precedência aprovada). Os defaults de banco (`models.py`) são do P-7. O `service_level` default 0.95 com origem `"default"`
  (`models.py:133-134`) não chega ao cálculo: `resolve_approved_service` só usa valor
  gravado quando a origem é `customer` e, nos outros casos, vai para a matriz.

### 4.2 Golden Master compara com tolerância e em float

- `golden_master.py:21-30`: `compare_case(..., absolute_tolerance=0.01)` converte para
  `float` e aceita diferença de até 0,01.
- O único teste que usa o fixture (`test_control_rules.py`) compara o R com o cálculo
  **legado** (`analytics.calculate_material_batch`), não com o motor aprovado V3.
- CONTEXTO §15.3: "Diferença numérica é bug, não tolerância", e `tools/db_parity/compare.py`
  não tem opção de tolerância.
- **Decisão do Hugo (18/11/2026, B2):** o oráculo do porte é o **V3 original do Sander**, com
  igualdade exata (Decimal por `==`/`str`, float por bit, str/None/bool por `==`). Implementado
  como `golden_master_v3.json`, gerado do protótipo por `tools/golden_v3/gerar.py`. O SIO 12
  (`golden_master_sio_12.json`, R × legado com tolerância de 0,01) continua fora: é o P-6 e depende
  de decisão do Sander sobre o que ele compara.

### 4.3 E41 também tem tolerância (com Decimal)

- `p3_controlled_e41.json` declara `tolerance: raw_absolute 1e-9, raw_relative 1e-12`
  (identidade exata só para aplicados, manuais e classes), e `test_p3_closure_e41.py:62-63`
  aplica isso em `Decimal`.
- É bem mais estreita que a do Golden Master, mas é tolerância. Portar como está não
  altera o oráculo. **Decisão do Hugo (18/11/2026, B2):** é a única tolerância permitida, só no
  bruto, aplicada em Decimal como no teste original.
- **Medido no B2:** no código original, 233 de 588 `raw` e **70 de 714 métricas físicas** do E41 só
  passam com essa tolerância (os oráculos físicos têm 50 dígitos; o motor devolve float). O
  `compare()` original aplica a tolerância também às físicas (menos `observation_days`), e foi
  portado igual. Aplicados, selecionados e quantum continuam exatos. O valor exato do original
  fica travado, bit a bit, pelo Golden Master V3.
- `test_approved_math_p3.py` usava `pytest.approx` (abs 1e-10) em 3 lugares. As linhas 67 e 70
  viraram igualdade exata (que vale no original). Na linha 57, 5 de 14 `raw_value` diferem do
  oráculo escrito à mão em até 2e-15, então ela passou a usar a regra do E41 (1e-9/1e-12).
  **Para o Hugo confirmar:** é a regra do E41 aplicada fora do E41, e é mais larga (1e-9) que a
  original (1e-10).

### 4.4 Testes do protótipo presos a SQLite e ao diretório de trabalho

- `tests/conftest.py:3` força `DATABASE_URL=sqlite:///./test_agro_mro.db` e
  `conftest.py:14-16` faz `drop_all` + `create_all` a cada teste (AM-07). Não se porta:
  o conftest de produção é o do B1 (Alembic + TRUNCATE em `agro_mro_test`).
- `test_p3_closure_e41.py:32-37` (`require_disposable`) exige SQLite e um `cwd` com
  `work/2026-10-12_E41`, e grava `e41-comparisons.jsonl` no `cwd`. No porte, a **trava**
  muda (vira `assert_safe_test_database` e saída em `reports/`), o **fixture não muda**.
  Mudança no harness de oráculo: registrar a decisão do Hugo no PR.
  **Feito no B2:** `require_disposable` confere só `synthetic_only`,
  `do_not_import_into_customer_workspaces` e o sha256 do fixture contra o `.sha256`; o jsonl vai
  para `backend/reports/` (ignorado pelo git).
- `test_approved_math_p3.py:20` importa o helper `inputs` de `test_analysis_context.py`,
  que importa `analytics` e `workspace_rules` (legado). Para portar o P-1..P-5 sem trazer
  o legado, o helper vai para um módulo de apoio de teste. Não muda nenhum valor esperado.

### 4.5 O motor devolve float em alguns campos

- `approved_service.py:42` devolve `effective_value=float(level)`; `approved_inventory.py`
  tem 16 chamadas `float(` e `approved_classifications.py`, 2. Parte é cálculo interno
  (raiz, quantil normal), parte vai para o resultado.
- Regra do produto: quantidade e dinheiro em `Decimal`/`Numeric` no banco e na API.
- **No porte:** a matemática interna fica idêntica (é a homologada; mudar float por
  Decimal pode mudar resultado e quebrar E41). A conversão para `Decimal` acontece na
  fronteira (persistência/DTO), com regra de arredondamento a definir. A regra de
  arredondamento na fronteira é **decisão do Sander** se mudar algum número exibido.

**Campos que saem como float do motor (para o passo da fronteira Decimal, P-8/P-9).** Levantado
no B2 lendo o código portado (idêntico ao 6b83059):

- `calculate_approved` termina em `numeric_result()` (`approved_inventory.py:227-234`), que converte
  **todo** `Decimal` do resultado em `float`: nenhum número sai como Decimal.
  - Já em float explícito (`approved_inventory.py:198-207`): `incoming_quantity`, `outgoing_quantity`,
    `opening_declared`, `inferred_opening`, `opening_used`, `stock_quantity`,
    `reconstructed_final_from_declared`, `reconciliation_delta`, `stock_value`, `accounting_price`,
    `average_stock`.
  - Convertidos por `numeric_result` (eram Decimal): `average_daily_consumption`,
    `daily_demand_std_dev`, `turnover`, `coverage_days`, `annualized_consumption`,
    `maximum_daily_consumption`, `tmea_days`, `service_factor` (Z), `B_days`, `lead_time_demand`,
    `lead_time_std_dev`, `safety_stock`, `reorder_point`, `dispersion_ratio`.
  - Métodos (`calculation_methods.*` e `additional_maximum_methods`): `raw_value` (`float(raw)`,
    linha 111), `value` e `effective_if_selected` (`apply_quantity` devolve float,
    `approved_quantity.py:39`); na linha "client", `raw_value` e `value` = `float(manual)`
    (linhas 190-191).
  - `maximum_selected`, `maximum_stock` e `scenarios.*` (vêm de `apply_quantity` ou de `float(manual)`).
- `approved_service.py:42`: `effective_value=float(level)` (o NS resolvido).
- `approved_classifications.py:33-34` (`approved_abc`): `daily_consumption_value` e `cumulative_share`
  (`round(float(Fraction), …)`); no resultado de `classify_approved` viram `abc_daily_value` e
  `cumulative_share`.
- `classifications.pqr_frequency` (entra no resultado de `classify_approved`):
  `entry_frequency_year`, `output_frequency_year`, `tmer_days`, `tmea_days` (`round(float, 4)`).
- Fica como texto: `quantity_policy.quantum` (`str`).

### 4.6 `workspace_id` anulável no protótipo

- `models.py:23` (`users`): `workspace_id` anulável. **Feito** (login, 01/12/2026): virou `users` (identidade global, sem CPF) + `workspace_members` (papel dono | analista | leitura).
- `models.py:56` (`units_of_measure`) e `models.py:67` (`merchandise_groups`):
  `workspace_id` NULL significa "padrão global". O guarda do B1 exige `workspace_id NOT NULL`.
  **Decisão técnica do Hugo no P-7:** tabela global separada (na allowlist, com motivo)
  + tabela do workspace, ou outra forma; não pode ficar NULL como "global" numa tabela
  escopada.
- As demais tabelas declaram `workspace_id` com FK sem `ON DELETE`; no porte, todas usam
  `WorkspaceScoped` (RESTRICT + índice).
- **Regra para o P-7 (decisão do Hugo, 18/11/2026, B2):** os padrões globais (matriz NS V3,
  unidades de medida, grupos de mercadoria) são **copiados para cada workspace na criação do
  workspace**. Nenhuma tabela escopada aceita `workspace_id` NULL como "global", e não há exceção de
  `workspace_id` na allowlist para isso. A matriz V3 de referência fica como arquivo só leitura em
  `backend/app/motor/data/approved_service_levels_v3.json` (fonte da cópia), não como tabela.

### 4.7 Startup cria tabelas e usa `on_event`

- `main.py:230-232`: `@app.on_event("startup")` + `Base.metadata.create_all(...)` excluindo
  as tabelas P2/P6 (confirma D01). No produto: `lifespan`, esquema só por Alembic, e a API
  não semeia dados no startup (semeadura vira migração de dados ou comando explícito).

### 4.8 Serviço importando módulo de rota

- `approved_temporal.py:127`, `approved_exports.py:12` e `approved_planning.py:17`
  importam `read_material_analysis` de `approved_math_api.py` (camada de rota). No porte,
  essa função desce para a camada de serviço, para (c) não depender de (d).

### 4.9 Outros pontos já conhecidos, confirmados no código

- `database.py:7`: padrão `sqlite:///./agro_mro.db`. No produto não existe modo SQLite.
- `security.py`: token próprio (HMAC) e PBKDF2. **Não portado**: o login de produção (01/12/2026) usa sessão no servidor com cookie HttpOnly e Argon2id (`app/core/senhas.py`, `app/services/autenticacao.py`).
- `tools/db_parity/ORACLE_MANIFEST.sha256` diz "será preenchido no B1", mas o B1 não copia
  oráculo: o preenchimento passa para os passos P-4 a P-6.

### 4.10 Estranhezas vistas no código original durante o B2 (não corrigidas)

Nenhuma foi alterada: o porte é fiel. Ficam para decisão (do Sander, se for regra; do Hugo, se for técnica).

1. **Motivo do EM-03 sem R** (`approved_inventory.py:157-158`): com `review_period_days=None`, o EM
   Motor (`Q(LT) + Q(R)`) devolve `complete_lead_or_review_window_missing`, e não
   `review_period_missing` como o EM-02 e os comparativos. Só por esse motivo, a tela não consegue
   dizer "falta o R".
2. **Tudo vira float no fim** (`numeric_result`, linhas 227-234): o motor calcula em Decimal e devolve
   float, inclusive saldos e valores em BRL (`stock_value`). Ver a lista em 4.5.
3. **Comparação entre tipos misturados** (`approved_inventory.py:162` e `:182`): `selected < reorder`
   e `max(row["value"], reorder)` comparam float com Decimal. Funciona em Python, mas
   `effective_if_selected` sai como Decimal ou float conforme o maior (o `numeric_result` iguala depois).
4. **`resolve_approved_service` relê o JSON da matriz do disco a cada chamada**
   (`approved_service.py:10` e `:29`): cerca de 0,3 ms por item na medição da seção 5. É desempenho,
   não correção; cache só com aceite, porque muda o caminho do dado de referência.
5. **`classify_approved` refaz `prepare_analysis`** de cada item (`approved_classifications.py:51`),
   mesmo quando o chamador já preparou. Desempenho.
6. **O `.sha256` do E41 só confere com os bytes CRLF**: no git do protótipo o blob do
   `p3_controlled_e41.json` está em LF (`95383c4e…`), e o hash gravado é o do arquivo CRLF
   (`b6bbc00f…`). Num checkout Linux do protótipo, o `require_disposable` original falharia. Aqui
   foi resolvido com `-text` no `.gitattributes`.
7. **Oráculos do `test_approved_math_p3.py` escritos à mão em float** divergem do motor em ~1e-15 em
   5 métodos (ver 4.3); o docstring do teste já declarava a tolerância de 1e-10/1e-12.
8. **Padrão de assinatura no original** (`lead_time_days=15` em `calculate_approved`): corrigido no
   porte pela decisão 5; `PlanningParameter` ainda tem os defaults de banco (é o P-7).

## 5. Tempo medido (B2)

`tools/golden_v3/medir_tempo.py`: 1.000 posições sintéticas × 365 dias (159.279 movimentos, uma
coorte), `prepare_analysis` + `classify_approved` + `resolve_approved_service` + `calculate_approved`
no `app.motor` portado, sem banco. Máquina do Hugo (Windows 11, Intel 64 Family 6 Model 165,
Python 3.12.10), 3 execuções em 18/11/2026:

| Etapa | Faixa (s, 1.000 itens) |
|---|---|
| `prepare_analysis` | 1,37 a 1,51 |
| `classify_approved` | 1,74 a 2,84 |
| `resolve_approved_service` | 0,29 a 0,49 |
| `calculate_approved` | 1,80 a 2,45 |
| **Total** | **5,38 a 7,28 s (5,4 a 7,3 ms por item)** |

Mede só o motor em memória: não inclui leitura do banco, linhagem, serialização nem HTTP. É a
referência para o P-8 (o protótipo tinha limite de 120 s / 1 GiB por processo, e o N3344 não foi
certificado).

## 6. Depende de quem

| Item | Quem decide |
|---|---|
| Ordem de porte (seção 3) | Hugo |
| R/LT/cenário padrão (4.1) | Sander |
| Golden Master: oráculo de qual motor e com que igualdade (4.2) | Hugo + Sander |
| Tolerância do bruto no E41 (4.3) | Hugo + Sander |
| Adaptação do harness E41 (4.4) | Hugo |
| Arredondamento na fronteira Decimal (4.5) | Sander, se mudar número exibido |
| Tabelas globais de referência (4.6) | Hugo (decidido no B2: cópia por workspace) |
| Tolerância do E41 aplicada à linha 57 do math_p3 (4.3) | Hugo |
| Motivo do EM-03 sem R; cache da matriz; float no resultado (4.10) | Sander (regra e texto) e Hugo (técnica) |
