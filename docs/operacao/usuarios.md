# Usuários, espaços e login (operação)

> Login com workspace (01/12/2026). Ainda não existe cadastro pelo site nem convite pela tela:
> usuários e membros são criados pelo comando `python -m app.cli`. Recuperação de senha por
> e-mail e "Entrar com Google" (só para quem já tem conta) existem desde 10/12/2026 e são
> ligados pelo `.env`: veja `email.md`. Comandos novos: `desligar-google --email E` e
> `fila-email`; `trocar-senha` agora também põe o aviso "senha alterada" na fila.
> Comandos para o **Git Bash** do Windows, a partir da raiz do repositório.

## Modelo em uma frase

Um **usuário** (e-mail + senha Argon2id) pode ser **membro** de vários **espaços** (workspaces),
com um papel em cada um: `dono`, `analista` ou `leitura`. O espaço tem um **estado do plano**:
`demonstracao`, `ativo` ou `somente_leitura`. As permissões são **papel ∩ plano**, calculadas só
no backend (`backend/app/core/permissoes.py`):

| | dono | analista | leitura |
|---|---|---|---|
| plano `ativo` | tudo | tudo menos `gerenciar_espaco` | nada |
| plano `demonstracao` | tudo menos `exportar_excel` | idem, menos `gerenciar_espaco` | nada |
| plano `somente_leitura` | nada | nada | nada |

"Nada" é nada de **escrita**: ler (Visão geral, Materiais, análise, ficha) só exige ser membro.
`editar_fotos` é proposta do Hugo; quem pode enviar foto é pergunta aberta ao Sander.

## Antes: ambiente

O comando lê as mesmas variáveis da API (`DATABASE_URL`, `UPLOAD_DIR`, `APP_ORIGENS`...). No Git
Bash, carregue o `.env` da raiz no shell:

```bash
set -a && . ./.env && set +a
cd backend
```

E o banco precisa estar na última migração (`alembic upgrade head`, veja
[backend-local.md](backend-local.md) seção 3).

## Banco sem nenhum espaço: criar o espaço primeiro

```bash
../.venv/Scripts/python.exe -m app.cli criar-espaco --nome "Agro MRO Dev" --plano ativo
```

Saída: `Espaço criado: id N (...)`. Use esse `N` no `--workspace-id` abaixo. O plano é
obrigatório e sem padrão (`demonstracao`, `ativo` ou `somente_leitura`).

## Criar o primeiro usuário (num espaço que já existe)

A senha vem **só pelo stdin**: o `getpass` não funciona bem no Git Bash (mintty). O `read -rs`
lê sem mostrar na tela e sem ir para o histórico:

```bash
read -rs SENHA; printf '%s' "$SENHA" | ../.venv/Scripts/python.exe -m app.cli criar-usuario --email voce@exemplo.test --nome "Seu nome" --workspace-id 1 --papel dono --senha-stdin; unset SENHA
```

- Digite a senha e Enter (nada aparece). De 8 a 128 caracteres.
- Saída: `Usuário criado: id 1, membro do espaço 1 (...) como dono.` A senha e o hash nunca
  são impressos.
- Troque `voce@exemplo.test` pelo seu e-mail **só no terminal**: e-mail real nunca entra em
  código, teste, log de commit ou documentação.

Espaço novo em vez de um existente:

```bash
read -rs SENHA; printf '%s' "$SENHA" | ../.venv/Scripts/python.exe -m app.cli criar-usuario --email voce@exemplo.test --nome "Seu nome" --espaco-novo "Nome do espaço" --plano ativo --papel dono --senha-stdin; unset SENHA
```

## Outros comandos

```bash
# Pôr um usuário que já existe em outro espaço
../.venv/Scripts/python.exe -m app.cli adicionar-membro --email voce@exemplo.test --workspace-id 2 --papel leitura

# Desativar (também encerra todas as sessões abertas dele, na hora)
../.venv/Scripts/python.exe -m app.cli desativar-usuario --email voce@exemplo.test
```

Trocar a senha (também encerra todas as sessões abertas, em qualquer aparelho; a senha antiga
deixa de valer na hora):

```bash
read -rs SENHA; printf '%s' "$SENHA" | ../.venv/Scripts/python.exe -m app.cli trocar-senha --email voce@exemplo.test --senha-stdin; unset SENHA
```

Saída: `Senha trocada; N sessões encerradas.` Não existe comando de remover membro: a assinatura
é por CPF e cada espaço é da própria pessoa (decisão do Hugo, 02/12/2026).

Erros saem em `stderr` com código 1 e nada é gravado (e-mail repetido, espaço inexistente, senha
fora do tamanho, já é membro).

## Tela Minha conta (/app/conta)

O que a pessoa faz sozinha (regras em `backend/app/services/conta.py`):

- **Nome.** A tela não mostra nem renomeia o espaço: cada cliente tem um só (assinatura por CPF, Hugo 17/12/2026). Renomear espaço, se precisar, é pelo banco.
- **Senha:** pede a senha atual (errar conta para o bloqueio de 5/15 min, igual ao login). Ao
  trocar, os **outros** aparelhos saem; o atual continua. Vai o e-mail "senha alterada".
- **Aparelhos conectados:** lista cada sessão aberta com o rótulo do aparelho ("Chrome no Windows", tirado do User-Agent no login; só o rótulo é guardado, migração 0013) e o último uso. "Sair" encerra um aparelho; "Sair de todos os outros" encerra o resto. Sessões abertas antes da 0013 aparecem como "Aparelho não identificado".
- **Trocar o e-mail:** pede a senha atual e manda um link (24 h, uso único) ao e-mail **novo**.
  Até o clique, o antigo vale. Confirmado, o antigo recebe o aviso "e-mail alterado". Precisa do
  e-mail ligado (`EMAIL_ATIVO` + `APP_URL_PUBLICA`, ver `email.md`); desligado, a tela manda falar
  com o suporte. No máximo 3 pedidos por hora.
- **Cópia dos dados (LGPD):** só o dono. Um `.zip` com uma planilha CSV por assunto (`;`, UTF-8),
  sem fotos (só a lista). Uma cópia a cada 5 minutos por pessoa.
- **Excluir conta:** senha atual + a palavra EXCLUIR. Na hora: conta bloqueada, todas as sessões
  encerradas e o e-mail "sua conta será apagada em 15 dias". Dono de espaço **com outras
  pessoas** (ex.: o espaço 1 da equipe) não consegue pela tela: vai pelo suporte.

### Exclusão de conta: o que roda depois

O `limpar-demos` (timer `agro-demos`, 1 vez por dia, ver `cadastro.md`) também apaga as contas com
exclusão pedida há 15 dias ou mais: os espaços de que a pessoa é dona (com dados, cargas, arquivos
e fotos), o vínculo com outros espaços e a conta. Fica só o registro mínimo em
`account_deletions` (sha256 do e-mail, termos aceitos e datas), por 5 anos, e as faturas pagas ou
estornadas em `payment_records` (sem nome nem e-mail; `cobranca-asaas.md`), também por 5 anos. Os
registros de acesso ficam até completar 6 meses (`registros-acesso.md`). A pessoa recebe o
e-mail "sua conta foi apagada". Os backups somem sozinhos em até 45 dias.

**O timer precisa estar ligado na VPS** (`systemctl list-timers 'agro-demos*'`). Sem ele, a conta
fica só bloqueada e nada é apagado.

Desfazer um pedido antes dos 15 dias (a pessoa mudou de ideia e falou com o suporte): pelo painel da equipe, na conta
do cliente (`painel-admin.md`), ou por comando:

```bash
infra/vps/dc run --rm -T --no-deps api python -m app.cli cancelar-exclusao --email voce@exemplo.test
```

## Sessão e segurança (resumo)

- Cookie `agro_sessao`: HttpOnly, SameSite=Lax, Path=/api, Secure em produção. O banco guarda só
  o sha256 do token. Sem "manter conectado": 12 h sem uso, no máximo 7 dias. Com "manter
  conectado": **7 dias sem uso e teto de 30 dias desde o login** (usar desliza os 7 dias, mas
  nunca passa dos 30; depois disso, entrar de novo). Sem JWT e sem refresh token (decisão do
  Hugo, 02/12/2026).
- **Sessão encerrada é apagada 30 dias depois do fim** (saída, prazo sem uso ou teto, o que vier
  primeiro), pelo `limpar-demos` diário. Sessão aberta nunca sai. Prazo: `GUARDAR_ENCERRADAS` em
  `backend/app/services/autenticacao.py`; mudou, mude também a Política de privacidade. Os registros
  de acesso continuam os 6 meses deles.
- **Trocar a senha** (`trocar-senha`, acima) encerra todas as sessões, em qualquer aparelho.
- **Sair de todos os aparelhos:** no app, o link abaixo de "Sair" no menu lateral chama
  `DELETE /api/v1/sessao/todas`, que encerra todas as sessões da pessoa (inclusive a atual). Pelo
  terminal: `curl -b cookies.txt -X DELETE -H "X-Requested-With: agro-mro" .../api/v1/sessao/todas`.
- Bloqueio: 5 senhas erradas do mesmo e-mail em 15 min bloqueiam o e-mail por 15 min; 30 falhas
  do mesmo IP em 15 min bloqueiam o IP. Para liberar antes do prazo (só em desenvolvimento), apague
  as tentativas: `DELETE FROM login_attempts;` como `agro_owner`.
- Registros de acesso (IP, porta, data e hora de uso) guardados por 6 meses: `registros-acesso.md`.
- Tirar alguém de um espaço (`DELETE FROM workspace_members ...`) vale na próxima requisição.

## Atrás do Nginx (produção, ainda não configurado)

O bloqueio por IP usa `request.client.host`. Atrás do Nginx, o uvicorn tem de rodar com
`--proxy-headers --forwarded-allow-ips=<IP do Nginx>` (e o Nginx mandar `X-Forwarded-For`);
senão todo mundo aparece com o IP do proxy e 30 falhas de qualquer pessoa bloqueiam todas.
Não aceite `X-Forwarded-For` de qualquer origem: só do proxy.
