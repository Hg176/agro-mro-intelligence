# Front-end na máquina local

Como instalar, rodar e testar o front-end (`frontend/`). Detalhes de código e das guardas: [`frontend/README.md`](../../frontend/README.md).

## Pré-requisitos

- **Node 22** (o CI usa 22). Confira com `node -v`.
- npm 10 ou mais novo (vem com o Node).

Com o login (01/12/2026), o modo padrão do `npm run dev` é o **misto**: entrar, `/me` e as rotas
de material vão para o backend de verdade. Para trabalhar **sem** backend, use o modo `mock`
(seção "Modos da API").

## Instalar

```bash
cd frontend
npm ci
```

Use `npm ci`, não `npm install`: ele instala exatamente o que está no `package-lock.json`. Para adicionar uma dependência, use `npm install <pacote>`. O `.npmrc` já grava a versão exata, sem `^` nem `~`, e o lock atualizado vai no mesmo commit.

## Rodar

```bash
npm run dev
```

Abre em http://localhost:5173. A porta é fixa: se estiver ocupada, o Vite avisa em vez de trocar de porta.

## Testar

```bash
npm run test         # testes uma vez
npm run test:watch   # testes em modo observação
npm run check        # tudo que o CI roda: typecheck, lint, testes, build e verificar-build
```

Rode `npm run check` antes de cada commit. Commit só com ele verde.

## Modos da API (`VITE_API_MODO`)

| Modo | Como rodar (Git Bash) | O que vai para o backend |
|---|---|---|
| **misto** (padrão) | `npm run dev` | as rotas que já existem no FastAPI: `/sessao`, `/me`, `/materials` (análise, ficha, fotos). O resto (Visão geral, catálogo `/materiais`, Planejamento, Importar, Regras...) fica no mock. |
| **mock** | `VITE_API_MODO=mock npm run dev` | nada (tudo no mock, como no F1). Não precisa de backend. |
| **real** | `VITE_API_MODO=real npm run dev` | tudo. Sem mock nenhum. |

- A lista do misto fica em **um arquivo só**: `ROTAS_NO_BACKEND` em
  `frontend/src/mocks/guardaDoDev.ts`. **Rota nova no backend → acrescente lá.**
- `VITE_API_REAL="/busca"` continua acrescentando rotas avulsas ao backend (nos modos misto e mock).
- `VITE_API_MOCK=false` continua valendo e equivale ao modo `real` (compatibilidade).
- O backend é `http://127.0.0.1:8000` pelo proxy do Vite; outro endereço: `VITE_API_ALVO`.
- No PowerShell: `$env:VITE_API_MODO="mock"; npm run dev`.
- Os testes (Vitest) usam **sempre** o mock, em qualquer modo.
- No **build de produção** o mock nunca entra, nem o código nem o `mockServiceWorker.js`. O
  `npm run verificar-build` confere isso.

**Atenção no modo misto:** o login é real (cookie `agro_sessao` do backend), mas as telas que
ainda estão no mock **não leem o cookie**: elas mostram os dados ilustrativos do design para
qualquer usuário. É esperado enquanto as rotas delas não existem no backend. O que é real no
misto: entrar e sair, o espaço escolhido, o nome do usuário na casca, o plano e as permissões
(GET /me), e a análise, a ficha e as fotos de material. As miniaturas das fotos no catálogo
(mock) apontam para `/materials/...` no backend: se o material não existir lá, o cartão mostra
o ícone no lugar da foto.

Não crie arquivo `.env` no repositório: o CI reprova qualquer `.env*` versionado, exceto `.env.example`. As variáveis acima vão na linha de comando ou num `.env.local` seu, que o `.gitignore` já ignora.

## Passo a passo: entrar de verdade (modo misto)

Na raiz do repositório, no Git Bash:

1. Postgres no ar: `docker compose -f infra/docker-compose.dev.yml up -d`
   ([postgres-local.md](postgres-local.md)).
2. Banco na última migração:
   `set -a && . ./.env && set +a && cd backend && ../.venv/Scripts/alembic.exe upgrade head && cd ..`
3. Usuário (uma vez): [usuarios.md](usuarios.md) (`criar-espaco` se o banco estiver vazio e
   `criar-usuario`).
4. Backend, num terminal: `cd backend && ../.venv/Scripts/python.exe -m uvicorn --factory app.main:create_app --env-file ../.env --reload`
5. Front, em outro: `cd frontend && npm run dev`
6. Abra http://localhost:5173/entrar e entre com o e-mail e a senha do passo 3.

`APP_ORIGENS` do `.env` precisa conter `http://localhost:5173` (o Vite repassa o `Origin` do
navegador; fora da lista o backend recusa as escritas com 403 `origem_recusada`).

## Forçar estados das telas (só com o mock)

Os parâmetros de sessão abaixo só valem no modo `mock` (no misto, `/sessao` e `/me` são reais).

Acrescente na URL. Os parâmetros podem ser combinados:

| Parâmetro                                          | Efeito                                                       |
| -------------------------------------------------- | ------------------------------------------------------------ |
| `?mock=carregando`                                 | A tela fica carregando (skeleton).                           |
| `?mock=erro`                                       | A rota da tela responde 500.                                 |
| `?mock=vazio`                                      | A rota da tela responde lista vazia.                         |
| `?plano=demonstracao` · `ativo` · `somente_leitura` | O plano que o `GET /api/v1/me` devolve. Padrão: `ativo`.     |
| `?sessao=expirada`                                 | O `GET /api/v1/me` responde 401 (a casca leva para /entrar). |
| `?sessao=deslogado`                                | Começa sem sessão; o Entrar (mock) aceita qualquer senha.    |
| `?login=erro` · `?login=bloqueado`                 | O Entrar (mock) responde 401 ou 429.                         |
| `?espacos=varios`                                  | Dois espaços: depois de entrar, a tela Escolher espaço.      |
| `?papel=analista` · `leitura`                      | Papel do usuário no `GET /api/v1/me` (padrão: dono).         |

Exemplo: http://localhost:5173/app/materiais?plano=somente_leitura&mock=vazio
