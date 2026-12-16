# Monitoramento

## Saúde para monitor externo: `/api/v1/saude`

Rota pública (sem login, sem cookie, não renova sessão), feita para um monitor de fora (UptimeRobot,
Better Stack ou parecido). Aceita **GET** e **HEAD** (HEAD devolve o mesmo status, sem corpo).

| Resposta | Quer dizer |
|---|---|
| `200 {"status":"ok"}` | A API está no ar, o banco responde e o esquema do banco é o do código (revisão do Alembic igual ao head). |
| `503 {"status":"indisponivel"}` | O banco não respondeu **ou** o esquema está diferente do código (migração faltando ou a mais). A resposta não diz qual dos dois, de propósito: quem está de fora não precisa saber. |
| sem resposta / erro de rede | A API (ou o Nginx, ou a máquina) está fora do ar. |

**Onde olhar o motivo de um 503:** no log da API, logger `agro_mro.saude`, nível WARNING:
`saude: banco inacessível (OperationalError)` ou `saude: esquema desatualizado (banco=..., código=...)`.
Com o motivo, siga `backend-local.md` seção 6 (os mesmos casos do `/health/db`).

**Monitor:** chamar `https://<domínio>/api/v1/saude` a cada **5 minutos**, alertando em qualquer
resposta diferente de 200. `/api/v1/health` e `/api/v1/health/db` seguem para uso interno e para o
healthcheck do Docker (o `/health/db` diz o motivo e a revisão; não exponha para fora).

## Logs técnicos

A API escreve no stderr, no formato de `LOG_FORMATO` (`texto` no dev, `json` em produção) e nível
de `LOG_NIVEL` (padrão `INFO`). Rode o uvicorn com `--no-access-log`: o log de acesso do próprio
uvicorn mostra a URL com os valores e a query string.

### Campos do JSON

Uma linha por registro, só com estes campos:

| Campo | O que é |
|---|---|
| `ts` | data e hora em UTC (ISO 8601, milissegundos) |
| `nivel` | DEBUG, INFO, WARNING, ERROR |
| `logger` | origem: `agro_mro.acesso` (uma linha por requisição), `agro_mro.erro` (erro não tratado), `agro.auth` (login, sair de todos), `agro_mro.saude`, `agro_mro.health` |
| `msg` | a mensagem |
| `request_id` | o mesmo do cabeçalho `X-Request-Id` da resposta |
| `metodo`, `rota`, `status`, `duracao_ms` | na linha de acesso; `rota` é o template (`/api/v1/materials/{material_id}/sheet`), nunca a URL com valores; rota inexistente = `(sem rota)` |
| `user_id`, `workspace_id` | quando a requisição tem sessão (números, nunca nome ou e-mail) |
| `erro_tipo`, `traceback` | só em erro (o traceback nunca vai para a resposta) |
| `arquivo_id`, `carga_id`, `dataset`, `linhas`, `estado`, `quantidade` | importação (`agro_mro.importacao`): ids públicos, contagens e o motivo de recusa em código |
| `workspace_id`, `tentativa`, `duracao_ms`, `estado`, `erro_tipo` | serviço de cálculo (`agro_mro.calculo`, contêiner `calculo`): "visão geral calculada", falha com o tipo do erro, "cálculo interrompido". Ver `calculo.md` |

**Alerta a vigiar:** WARNING "recusas em série na importação" = o mesmo usuário teve 5 ou mais
envios recusados em 10 minutos (arquivo inválido, grande demais ou limite de frequência). Pode ser
alguém testando arquivos maliciosos. Ver o `user_id` e o `workspace_id` no registro.

Qualquer outro campo passado por engano num `extra=` é descartado pelo formatador.

### O que nunca entra no log

Senha, valor do cookie `agro_sessao` ou de qualquer token, e-mail em claro (o login registra só os 8
primeiros caracteres do sha256 do e-mail), nome, IP, URL com valores e query string, mensagem do
driver do banco (só o tipo da exceção). `tests/test_logs.py` confere isso a cada push.

### Achar uma requisição pelo `X-Request-Id`

Toda resposta da API traz o cabeçalho `X-Request-Id`. Um erro não tratado responde
`500 {"detail": {"code": "erro_interno", ..., "request_id": "..."}}` e a tela pode mostrar esse
código ao usuário. Com ele:

```bash
# log em arquivo ou saída do container, formato json
grep '"request_id": "<código>"' api.log
docker compose logs api | grep '<código>'
```

Aparecem a linha de acesso (rota, status, duração, user_id) e, se houve, o traceback. Um monitor ou
outro serviço pode mandar o próprio `X-Request-Id` (8 a 64 letras, números e hífen); a API usa o
mesmo e devolve igual, o que liga os dois lados.
