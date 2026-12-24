# Importação de planilhas e Visão geral (operação)

Como funciona a importação de Dados mestres, Movimentos e Pedidos em aberto, onde ficam os arquivos, como ler um
recibo e o que muda no deploy. Código: `backend/app/importacao/` (leitor, campos, normalização),
`backend/app/services/importacao.py`, `importacao_carga.py`, `visao_geral.py` e as rotas em
`backend/app/api/importacao.py` e `visao_geral.py` (migração `0005`; pedidos em aberto: `0010`).

## 1. Fluxo

1. **Enviar** (`POST /api/v1/importacao/arquivos`, multipart `arquivo`, `dataset`, `erp`): o
   arquivo é lido e **guardado**, mesmo quando a leitura recusa (estado `recusado`, com o motivo).
2. **Colunas** (`GET …/arquivos/{id}/colunas`): reconhecimento automático pelos apelidos ou o
   mapeamento lembrado do mesmo dataset + ERP.
3. **Prévia** (`POST …/previa`) e **correções** (`PUT …/correcoes`): normaliza todas as linhas,
   até 100 erros por linha. Nada vai para `materials` ou `movements`.
4. **Confirmar** (`POST …/confirmar {modo}`): **tudo ou nada**, numa transação só, com recibo em
   `import_loads`. A Visão geral da versão nova é calculada **em segundo plano** logo depois da
   resposta; até ficar pronta, `GET /api/v1/visao-geral` responde 202 `calculando`.

Formatos: `.xlsx` (só a aba aberta é lida), `.csv` e `.txt` (UTF-8 ou Latin-1; separador `;`,
`,`, tab ou `|`). `.xls` e `.xlsm` são recusados com o motivo ("Salve como .xlsx ou .csv").

## 2. Limites

| Limite | Valor | O que acontece acima |
|---|---|---|
| Tamanho do arquivo | 15 MiB | 413 `arquivo_grande` antes de ler (nada guardado) |
| Linhas de dados | 200.000 | recusado com motivo (arquivo guardado) |
| Colunas | 200 | recusado com motivo |
| Células lidas (vazias incluídas) | 5.000.000 (200 mil linhas × 25 colunas) | recusado: "grande demais depois de aberta" |
| Linhas lidas (vazias incluídas) | 1.048.576 (máximo do Excel) | recusado: "grande demais depois de aberta" |
| .xlsx descompactado (soma das partes do zip) | 300 MiB; textos compartilhados 100 MiB; 1.000 partes | recusado antes de abrir |
| Casas decimais | 4 | erro na linha (a coluna é NUMERIC(18,4); o banco arredondaria em silêncio) |
| Demonstração | 10 SKUs distintos (code) no espaço | recibo `blocked`, nada aplicado |

Os quatro tetos de "grande demais" existem contra arquivo malicioso: um .xlsx de 0,7 MB com
milhões de células repetidas levava 78 s e 800 MB de RAM para abrir (a API tem 1 GB e um
processo), e um .csv de 60 KB com uma linha larguíssima prendia a CPU por 15 s. Com os tetos, o
pior caso para em ~35 s e ~300 MB (medido em 09/12/2026). A `dimension` declarada na aba do
.xlsx é ignorada (não cria células vazias). Testes: `backend/tests/importacao/test_leitor_arquivo_malicioso.py`.
O cache de planilhas lidas também tem teto de 5 milhões de células somadas (sai a mais antiga).

### Leitura num processo separado (24/12/2026)

A planilha (no envio, e quando a prévia relê o arquivo do disco) é lida num **processo filho**
(`python -m app.importacao.leitura_filho`, código em `app/importacao/leitura_isolada.py`), não na
API. Se a leitura estourar, morre só o filho; a API e as outras pessoas seguem normais.

| Teto do filho | Padrão (`.env`) | O que acontece acima |
|---|---|---|
| Memória (RLIMIT_AS) | `LEITURA_MEMORIA_MB=768` | recusado: "grande demais depois de aberta" (arquivo guardado como recusado) |
| Tempo | `LEITURA_TEMPO_SEGUNDOS=100` (o Nginx desiste em 120) | filho morto; recusado: "demorou demais para abrir" |

- Medido em 24/12/2026 no container de desenvolvimento: uma planilha legítima de 160 mil linhas ×
  25 colunas (14 MB, perto do limite de 15 MB) leva ~50 s e usa ~600 MB para abrir. Por isso o
  teto é 768 MB, e o `mem_limit` da API subiu de 1 GB para 1,5 GB: API + cache de planilhas lidas
  + filho precisam caber juntos.
- A API só monta a planilha depois que o filho saiu: os dois picos de memória não se somam.
- O filho recebe só `PATH` e idioma no ambiente (nenhuma senha) e nunca é repetido sozinho.
- `LEITURA_ISOLADA=false`, ou fora do Linux (PC com Windows), lê na própria API como antes.
- Log: `agro_mro.importacao` com `estado` = `tempo_esgotado`, `memoria` ou `morto` (sem conteúdo).
- Testes: `backend/tests/importacao/test_leitura_isolada.py`.

### Freios contra abuso (10/12/2026)

| Freio | Valor | Resposta |
|---|---|---|
| Envios de planilha, por usuário | 10 por minuto e 60 por hora | 429 `muitas_tentativas` + `Retry-After`, antes de ler o corpo |
| Prévia, correção e confirmação, por usuário | 60 por minuto | 429 `muitas_tentativas` + `Retry-After` |
| Envio, por IP (Nginx) | 20 por minuto, rajada de 10 | 429 do Nginx |
| Prévia, correção e confirmação, por IP (Nginx) | 120 por minuto, rajada de 30 | 429 do Nginx |
| Trabalho pesado (ler, colunas, prévia, correção, confirmar) | um de cada vez no processo; espera até 20 s | 429 `importacao_ocupada` + `Retry-After: 60` |
| Correções por arquivo | 1.000 (refazer uma correção existente não conta) | 422 `correcoes_demais` |
| Código e Local | caractere invisível, de controle ou de formatação é erro de linha; os demais textos perdem esses caracteres; todo texto em NFC | erro na prévia |

Os limites por usuário ficam na memória do processo (`app/core/limites.py`): servem porque a API
roda com um processo só. Recusas (arquivo recusado, grande demais, limite estourado) vão para o
log `agro_mro.importacao` com `user_id`, `workspace_id`, `estado` (o motivo em código) e
`quantidade`; a partir de 5 recusas do mesmo usuário em 10 minutos, cada nova vira WARNING
"recusas em série na importação" (sem conteúdo do arquivo nem nome). Testes:
`backend/tests/test_importacao_freios.py`, `backend/tests/importacao/test_leitor_fuzz.py`.

Medido no dev (3.344 posições, 50.000 movimentos, 4 de dezembro de 2026):
- confirmar o MD leva de 2,2 a 2,4 s;
- confirmar os movimentos leva de 6,1 a 6,3 s;
- o pré-cálculo da Visão geral, em segundo plano, leva de 21,5 a 22,0 s;
- a Visão geral lida do cache responde em 0,04 s.

Para medir de novo, use `tools/sintetico/medir_importacao.py`.

## 3. Onde ficam os arquivos (dado de cliente)

`UPLOAD_DIR/importacoes/{workspace_id}/{uuid}{ext}`. O nome original fica só no banco
(`import_files.original_name`); o caminho (`storage_key`) nunca sai na API. **São planilhas do
cliente, com dado real**: mesmo cuidado das fotos e do dump do banco.
- Entram no backup de `UPLOAD_DIR`.
- Nunca vão para issue, log, print ou teste.
- Não há exclusão automática de planilha lida ou confirmada. A retenção segue a regra de
  "preservar até revisão explícita" (CONTEXTO §9.5); na demonstração o original é apagado depois
  da carga.
- **Planilhas recusadas na leitura** (24/12/2026): o comando `limpar-importacoes` apaga o arquivo
  e o registro das recusadas há mais de `IMPORTACAO_RECUSADOS_DIAS` dias. Recusada nunca vira
  carga (sem recibo, correção ou mapeamento), então nada do histórico se perde; ela só ocupa
  disco, backup e cota do espaço. **Padrão 0 = desligado**, até a decisão do prazo (sugestão:
  30 dias). Sem `--apagar`, só lista:

  ```bash
  infra/vps/dc run --rm -T --no-deps api python -m app.cli limpar-importacoes --dias 30
  infra/vps/dc run --rm -T --no-deps api python -m app.cli limpar-importacoes --dias 30 --apagar
  ```

  Testes: `backend/tests/test_importacao_limpeza.py`.
- Os logs (`agro_mro.importacao`) só levam `arquivo_id`, `carga_id`, `dataset`, número de linhas
  e estado. Nunca conteúdo de célula, nome de material ou nome do arquivo.

## 4. Tudo ou nada e como ler um recibo

Cada confirmação gera uma linha em `import_loads` (o `carga_id` da API é `public_id`):

| `estado` | O que significa | O que foi aplicado |
|---|---|---|
| `completed` | carga gravada; `data_version_antes` → `data_version_depois` | tudo |
| `blocked` | havia linha com erro (até 100 em `erros`) ou o limite da demonstração | **nada** |
| `failed` | exceção no meio; `motivo` traz o tipo da exceção (sem traceback) | **nada** (rollback) |

`linhas_recebidas = inseridas + atualizadas + duplicadas` (`duplicadas` são as linhas de
movimento que já tinham entrado antes: o fingerprint é por arquivo + número da linha).

- **`blocked`**: corrija na prévia (ou na origem) e confirme de novo. O mesmo arquivo pode ser
  confirmado depois de corrigido.
- **`failed`**: confira o estado (`SELECT estado, motivo FROM import_loads WHERE public_id = …`)
  e o log `agro_mro.importacao` com o mesmo `carga_id` antes de tentar de novo.
- **500 `carga_nao_registrada`**: a carga falhou e nem o recibo da falha gravou. Há log ERROR com
  o `carga_id`. Nada foi aplicado.
- **Nunca há nova tentativa automática** (D12). Confirmar o mesmo arquivo duas vezes responde 409
  `arquivo_ja_confirmado` com o `carga_id` existente.
- **Substituir** (Movimentos e Pedidos em aberto) apaga os movimentos, ou os pedidos, do espaço.
  Os arquivos e os recibos antigos continuam guardados (AM-05).

## 4.1 Pedidos em aberto (dataset `pipeline`, migração 0010)

- Campos: Código, Local, Entrega prevista e Quantidade em aberto (obrigatórios); Número do pedido
  (até 60), Fornecedor (até 160) e Valor do pedido (total em R$, >= 0) opcionais.
- Tabela `pipeline_orders`. Identidade do pedido: espaço + SKU + Local + entrega + quantidade +
  número. Reimportar não duplica; valor e fornecedor informados atualizam o pedido que já existe.
  **Substituir tudo** troca a lista inteira (o que foi entregue some): é o modo natural quando o
  ERP exporta a lista atual de pedidos em aberto.
- **Só valem pedidos de itens que estão no MD** (decisão do Hugo, 15/12/2026), em qualquer
  plano: os outros são ignorados e contados no recibo (`resumo.ignoradas_sem_md`). Sem MD no
  espaço, ou nenhuma linha de item do MD: carga bloqueada, nada apagado.
- **Não entra no saldo, na Trilha nem no motor.** Aparece só como aviso na ficha do material
  (`pending_orders`, com "atrasado" pelo dia de `APP_DISPLAY_TIMEZONE`). A carga não cria
  posição e não sobe `data_version`: a Visão geral e os casos do plano continuam valendo. A etapa
  "Pedidos em aberto" da implantação na Visão geral é conferida no banco a cada leitura.

## 5. Visão geral (cache)

`visao_geral_leituras` guarda uma leitura por (espaço, `data_version`). Cada carga `completed`
sobe `workspaces.data_version` e pede o cálculo.
- **Produção (`CALCULO_NA_FILA=true`, desde 16/12/2026):** o pedido vai para a fila
  `calculo_fila` e o serviço `calculo` calcula um espaço por vez. Falha: até 3 tentativas. Ver
  `calculo.md`.
- **PC e testes:** FastAPI BackgroundTasks, no mesmo processo. Se o processo cair no meio, o
  próximo GET vê que ninguém está calculando (advisory lock livre) e agenda de novo; falha só gera
  log ERROR em `agro_mro.visao_geral`.
- Leituras de versões antigas são apagadas ao gravar a nova.
- **Formato 3 (18/12/2026):** a leitura traz também `resumo` (contagens por letra, alertas e as
  posições abaixo do PP), e o mesmo cálculo grava a classe ABC/PQR de cada posição em
  `posicao_classes` (migração 0014). Cada tela lê só a parte que usa (`partes` em
  `visao_geral.obter`): Visão geral = `visao`; Materiais e busca = `posicoes` (guardadas também na
  memória da API, até 40 mil posições); Regras e letras, Nível de serviço e Planejamento =
  `resumo`. A ficha e a análise do material leem a classe em `posicao_classes` e só os dados da
  própria posição; sem o cálculo da versão atual, reclassificam o espaço inteiro (mais lento, mesmo
  resultado). Ao subir o formato, cada espaço recalcula uma vez na próxima abertura da Visão geral.

## 6. Deploy (Nginx da VPS e workers)

- **Nginx** (`infra/nginx/agro-mro.conf.template`): o site tem `client_max_body_size 6m` (fotos).
  Só o envio de planilha tem limite maior: `location = /api/v1/importacao/arquivos` com
  `client_max_body_size 16m` (15 MiB + envelope multipart). Prévia, correções e confirmação são
  JSON pequeno e seguem com 6m. Envio, prévia, correção e confirmação têm `limit_req` por IP
  (zonas `importar_envio` e `importar_operacao`). O Nginx guarda o corpo grande num arquivo temporário do próprio
  Nginx enquanto repassa (apagado no fim da requisição). Aplicar na VPS: `vps.md`, seção 4 ("Atualizar o site do Nginx").
- **Um worker** (`WEB_CONCURRENCY: "1"` no compose de produção): o cache de planilha lida é da
  memória do processo. O cálculo da Visão geral já não roda na API (serviço `calculo`).
