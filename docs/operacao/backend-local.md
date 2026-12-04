# Backend local (FastAPI + Alembic + PostgreSQL)

> B1: esqueleto do backend de produção, sem regra de negócio. Python 3.12.
> Pré-requisito: o PostgreSQL local da Fase A no ar e `healthy`
> ([postgres-local.md](postgres-local.md)).
> Comandos para o Git Bash do Windows; no Linux troque `.venv/Scripts/` por `.venv/bin/`.
> Servidor (VPS, Docker, Nginx, HTTPS, deploy e backup): [vps.md](vps.md).

## 1. Variáveis de ambiente

O backend **só lê o ambiente do processo**, nunca um arquivo por conta própria. As
variáveis ficam no `.env` da raiz (modelo: `.env.example`) e são entregues ao processo
pelo `uvicorn --env-file` ou pelo `dotenv run` (seções 3 e 4).

| Variável | Quem usa | Valor local |
|---|---|---|
| `APP_ENV` | API e Alembic | `dev` (`test` nos testes, `prod` em produção). Obrigatória. |
| `DATABASE_URL` | API | `postgresql+psycopg://agro_app:troque-me@127.0.0.1:55432/agro_mro` |
| `DATABASE_URL_MIGRATIONS` | Alembic | `postgresql+psycopg://agro_owner:troque-me@127.0.0.1:55432/agro_mro` |
| `APP_DISPLAY_TIMEZONE` | API | `America/Cuiaba` (só apresentação; banco e API gravam em UTC) |
| `UPLOAD_DIR` | API | `../uploads` (fotos dos materiais; relativo a `backend/`). Obrigatória. |
| `APP_ORIGENS` | API | `http://localhost:5173,http://127.0.0.1:5173` (origens do front aceitas nas escritas; CSRF). Obrigatória. |
| `TEST_DATABASE_URL` | testes | igual a `DATABASE_URL`, mas no banco `agro_mro_test` |
| `TEST_DATABASE_URL_MIGRATIONS` | testes | igual a `DATABASE_URL_MIGRATIONS`, mas no banco `agro_mro_test` |

Regras:

- As URLs **não têm valor padrão**. Faltou uma, o processo não sobe e a mensagem diz
  qual variável falta (`ConfigError: ... variável de ambiente ausente: DATABASE_URL`),
  sem mostrar URL, usuário ou senha.
- Só `postgresql+psycopg://` é aceito. Não existe modo SQLite.
- A API conecta como **agro_app** (só DML). O Alembic conecta como **agro_owner**
  (dono do schema). A API não recebe a senha do dono.
- `UPLOAD_DIR` também não tem padrão. A pasta tem de **existir, ser pasta e aceitar
  escrita** pelo usuário que roda a API; senão o processo não sobe
  (`ConfigError: ... UPLOAD_DIR: a pasta não existe ...`). A mensagem não mostra o caminho.
- Senhas só com letras, números, `-` e `_` (vão dentro da URL). A mesma senha aparece
  em `AGRO_APP_PASSWORD` e dentro de `DATABASE_URL`: trocou uma, troque a outra.

### Pasta das fotos (`UPLOAD_DIR`)

```bash
mkdir -p uploads          # na raiz do repositório; "uploads/" está no .gitignore
```

- Dentro dela a API grava `{workspace_id}/{material_id}/{uuid}.webp` e a miniatura
  `..._thumb.webp`. O nome original do arquivo fica só no banco, nunca no caminho.
- **Fora de qualquer pasta servida como estática** (Nginx, Vite, `public/`). A leitura
  é só pela rota `GET /api/v1/materials/{id}/images/{image_id}`, que filtra o workspace.
- Permissão: só o usuário da API lê e grava (Linux: `chmod 700`, dono = usuário do serviço).
- Os testes usam uma pasta temporária própria e apagam no fim (`backend/tests/conftest.py`).
- Arquivo sem registro no banco (sobra de exclusão) é limpo por
  `scripts/limpar_imagens_orfas.py` (veja o cabeçalho do script).
- **Entra no backup** junto com o banco (`backup-restauracao.md`).

## 2. Instalar

```bash
py -3.12 -m venv .venv                                   # se ainda não existir
.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
```

`scripts/test_backend.sh` faz isso sozinho quando falta (seção 5).

## 3. Migrar o banco

O esquema nasce **só pelo Alembic**. A aplicação nunca cria tabela.

```bash
cd backend
../.venv/Scripts/dotenv.exe -f ../.env run -- ../.venv/Scripts/alembic.exe upgrade head
../.venv/Scripts/dotenv.exe -f ../.env run -- ../.venv/Scripts/alembic.exe current    # 0001 (head)
```

Outros comandos úteis (sempre com o mesmo prefixo `dotenv ... run --`):

| Comando | Para quê |
|---|---|
| `alembic history` | lista as revisões |
| `alembic check` | falha se o modelo (`app/models`) e o banco divergirem |
| `alembic upgrade head --sql` | mostra o SQL sem executar |
| `alembic revision --autogenerate -m "..."` | rascunho de migração nova (revise antes de commitar) |

As tabelas criadas pelo `agro_owner` recebem SELECT/INSERT/UPDATE/DELETE para o
`agro_app` pelo `DEFAULT PRIVILEGES` da Fase A. **Migração não faz GRANT.**

## 4. Subir a API

```bash
cd backend
../.venv/Scripts/python.exe -m uvicorn --factory app.main:create_app --env-file ../.env --reload --no-access-log
```

**`--no-access-log` sempre:** o log de acesso do próprio uvicorn mostra a URL com os valores e a
query string. O da aplicação (logger `agro_mro.acesso`) escreve uma linha por requisição com a
rota em forma de template (`/api/v1/materials/{material_id}/sheet`), status, duração, `user_id` e
`workspace_id`, e nunca e-mail, nome, IP ou query string.

Logs técnicos (`app/core/logs.py`):

| Variável | Valores | Para quê |
|---|---|---|
| `LOG_FORMATO` | `texto` (padrão) · `json` | `texto` para ler no terminal; `json` (uma linha por registro: `ts`, `nivel`, `logger`, `msg`, `request_id` e só os campos permitidos) para produção. |
| `LOG_NIVEL` | `DEBUG` · `INFO` (padrão) · `WARNING` · `ERROR` | nível mínimo. |

Toda resposta da API traz `X-Request-Id` (o cliente pode mandar um, de 8 a 64 letras, números e
hífen; senão a API gera). Erro não tratado responde 500 `erro_interno` com o `request_id`: o
traceback fica só no log, e o código achado na resposta leva à linha certa. Veja
[monitoramento.md](monitoramento.md).

| URL | Resposta esperada |
|---|---|
| `http://127.0.0.1:8000/api/v1/health` | `200 {"status":"ok"}` (não toca no banco) |
| `http://127.0.0.1:8000/api/v1/health/db` | `200 {"status":"ok","schema":"0005"}` |
| `http://127.0.0.1:8000/api/v1/docs` | documentação interativa (desligada com `APP_ENV=prod`) |
| `http://127.0.0.1:8000/api/v1/me` | `401 sessao_expirada` sem login (veja 4.1) |
| `http://127.0.0.1:8000/api/v1/saude` | `200 {"status":"ok"}` ou `503 {"status":"indisponivel"}` (pública, para monitor externo; GET e HEAD; o motivo fica só no log `agro_mro.saude`) |

### 4.1 Login, cookie e CSRF (testar com curl)

Toda rota de dado exige sessão: cookie `agro_sessao` (HttpOnly, SameSite=Lax, Path=/api; Secure
em produção). O workspace vem **só da sessão**: não existe mais cabeçalho de workspace.
Escritas (POST/PUT/PATCH/DELETE) exigem o cabeçalho `X-Requested-With: agro-mro`; se vier
`Origin`, ele tem de estar em `APP_ORIGENS`. Toda resposta da API sai com
`Cache-Control: private, no-store` e `Vary: Cookie`.

Crie o usuário antes ([usuarios.md](usuarios.md)). Com a API no ar, no Git Bash, na raiz do
repositório (`cookies.txt` guarda o cookie entre as chamadas; apague no fim):

```bash
read -rs SENHA
printf '{"email":"voce@exemplo.test","senha":"%s","manter_conectado":false}' "$SENHA" \
  | curl -s -c cookies.txt -H "Content-Type: application/json" -H "X-Requested-With: agro-mro" \
      --data-binary @- http://127.0.0.1:8000/api/v1/sessao; echo
unset SENHA
curl -s -b cookies.txt http://127.0.0.1:8000/api/v1/me; echo
curl -s -b cookies.txt http://127.0.0.1:8000/api/v1/sessao/espacos; echo
curl -s -b cookies.txt -c cookies.txt -X DELETE -H "X-Requested-With: agro-mro" -o /dev/null -w "%{http_code}\n" \
  http://127.0.0.1:8000/api/v1/sessao
curl -s -b cookies.txt http://127.0.0.1:8000/api/v1/me; echo     # 401 de novo
rm -f cookies.txt
```

- O `printf` monta o JSON com a senha: se ela tiver aspas (`"`) ou barra invertida (`\`), o
  JSON quebra. Para testar, use uma senha sem esses caracteres.
- Com mais de um espaço, o login responde `espaco_atual_id: null` e `/me` dá 409
  `espaco_nao_escolhido` até escolher:
  `curl -s -b cookies.txt -X PUT -H "Content-Type: application/json" -H "X-Requested-With: agro-mro" -d '{"workspace_id":1}' http://127.0.0.1:8000/api/v1/sessao/espaco`.
- Erros sempre no formato `{"detail": {"code", "message"}}`: `credenciais_invalidas` (401),
  `muitas_tentativas` (429, com `Retry-After`), `sessao_expirada` (401), `espaco_nao_escolhido`
  (409), `sem_permissao` (403), `csrf` / `origem_recusada` (403).

## 5. Rodar os testes

```bash
bash scripts/test_backend.sh              # todos
bash scripts/test_backend.sh -k health    # argumentos extras vão para o pytest
```

O script cria o `.venv` e instala `backend/requirements-dev.txt` se faltar, confere que
o container do Postgres está `healthy`, monta `TEST_DATABASE_URL*` a partir das senhas
do `.env` (se ainda não estiverem definidas) e roda `pytest backend/tests`. Saída em
`reports/junit-backend.xml`.

- Os testes rodam **só** em `agro_mro_test` (a trava `assert_safe_test_database` recusa
  qualquer banco que não termine em `_test` ou que não seja local).
- A sessão começa com `alembic downgrade base` + `upgrade head` como `agro_owner`. Antes de
  cada teste, `TRUNCATE ... RESTART IDENTITY CASCADE` em todas as tabelas menos
  `alembic_version`. O banco de desenvolvimento `agro_mro` não é tocado.
- **Teste pulado é falha**: o conftest marca a sessão como falha e
  `scripts/check_no_pg_skips.py --todos` confere o junit.
- No Windows o teste de "banco fora do ar" leva cerca de 5 s (o `connect_timeout`); no
  Linux, menos de 1 s.

## 6. `/api/v1/health/db` respondeu 503

A resposta diz o motivo, sem dado de conexão. O log da API traz o detalhe (tipo da
exceção, revisão do banco e do código).

### `{"status":"schema_out_of_date"}`

A revisão gravada no banco (`alembic_version`) é diferente do head do código, ou a
tabela `alembic_version` não existe (banco nunca migrado).

1. Veja onde o banco está: `alembic current` (seção 3).
2. Veja o head do código: `alembic heads`.
3. Banco **atrás** do código (caso comum depois de `git pull`): `alembic upgrade head`.
4. Banco **à frente** do código ou com revisão desconhecida (você está numa branch mais
   velha que a última migração aplicada): volte para a branch certa. **Não** rode
   `downgrade` no banco de desenvolvimento para "fazer o health passar" sem saber o que a
   migração apaga.
5. A API não migra sozinha, de propósito: migração é passo explícito.

### `{"status":"database_unavailable"}`

A API não conseguiu conectar em até 5 s.

1. `docker compose -f infra/docker-compose.dev.yml ps`: o Postgres está `healthy`?
2. `DATABASE_URL` aponta para `127.0.0.1:55432` e o banco `agro_mro`?
3. A senha dentro da URL é a mesma de `AGRO_APP_PASSWORD`? Se a senha mudou depois do
   primeiro `up`, veja "O init só roda com volume vazio" em
   [postgres-local.md](postgres-local.md).
4. `scripts/db_check_roles.sh` termina com "0 falha(s)"?

## 7. Estrutura

```
backend/
  requirements.txt / requirements-dev.txt   versões exatas (pip freeze em ambiente limpo)
  alembic.ini, alembic/                     migrações (env.py usa DATABASE_URL_MIGRATIONS)
  pytest.ini
  app/
    main.py              create_app() + lifespan; prefixo /api/v1
    core/config.py       AppSettings (API) e MigrationSettings (Alembic)
    db/base.py           Base (naming_convention), make_engine, get_db
    db/types.py          Quantidade = Numeric(18,4), Percentual = Numeric(5,4), DataHoraUTC, utcnow()
    db/mixins.py         WorkspaceScoped, Timestamps
    db/migrations.py     head do código x revisão do banco
    models/workspace.py  tabela workspaces
    api/health.py        /health e /health/db
    api/sessao.py        POST/DELETE /sessao, GET /sessao/espacos, PUT /sessao/espaco
    api/me.py            GET /me
    api/deps.py          sessao_atual, workspace_atual (Contexto), exigir(permissao)
    api/middlewares.py   CachePrivado e ProtecaoCsrf
    core/senhas.py       Argon2id
    core/permissoes.py   papel ∩ plano
    services/autenticacao.py  sessões, bloqueio, espaços
    cli.py               python -m app.cli (usuários; docs/operacao/usuarios.md)
  tests/                 sempre PostgreSQL agro_mro_test
```

Tabela nova de dado de cliente: herde `WorkspaceScoped` (workspace_id NOT NULL, FK
RESTRICT, índice) e gere a migração pelo Alembic. O guarda
`tests/test_workspace_scope_guard.py` reprova qualquer tabela fora da allowlist sem isso.
