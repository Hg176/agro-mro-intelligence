# Conta: fila de e-mail, recuperação de senha e Entrar com Google (operação)

> 10/12/2026. Tudo vem **desligado**: sem as variáveis abaixo, a tela Entrar mostra só e-mail e
> senha, como antes. Liga em três partes independentes: (A) e-mail, (B) recuperação de senha,
> (C) Google. Comandos para o **Git Bash** do Windows (PC) ou para a VPS (como `deploy`).

## 1. Como funciona

```
API (FastAPI)                         Postgres                        worker "email"
POST /senha/esqueci ──► mesma transação: token (sha256) + linha na email_outbox
                                         │
                                         └──► python -m app.correio.worker (a cada 3 s)
                                              pega até 10 (FOR UPDATE SKIP LOCKED), envia por SMTP,
                                              grava enviado | tenta de novo | falhou | expirado
```

- **Por que fila no Postgres** (e não Redis/RabbitMQ/Celery): o e-mail nasce na mesma transação
  do evento (se a gravação volta, o e-mail some junto); nada novo para instalar, vigiar ou pagar
  na VPS; o backup diário já cobre. Volume esperado: dezenas por dia.
- **Retentativa**: erro temporário (rede, 4xx, senha do SMTP errada) tenta de novo em 1 min, 5 min,
  30 min, 2 h e 6 h (±20 %), no máximo 6 vezes. Erro definitivo (5xx, endereço inexistente):
  desiste na hora. Link de senha que venceu antes de sair: `expirado`, não envia.
- **Idempotência**: cada e-mail tem uma chave única (ex.: `redefinir_senha:<id do token>`); o
  mesmo evento nunca vira dois e-mails. Se o worker cair entre o "aceito" do SMTP e a gravação,
  o e-mail pode sair duas vezes (aceitável para estes avisos).
- **Privacidade**: quando o envio termina, o destinatário e o conteúdo (inclusive o link) são
  apagados da linha; fica só tipo, estado, tentativas, datas e o sha256 do destinatário, por 30
  dias. Logs só com id, tipo, tentativa e código de erro.
- **E-mails que existem hoje**: `redefinir_senha` (link de 30 min), `senha_alterada` (depois de
  redefinir pelo site ou trocar pelo comando) e `google_vinculado` (primeira entrada com Google).

## 2. Recuperação de senha (regras)

- "Esqueci a senha" responde **sempre a mesma frase**, exista o e-mail ou não.
- Limites em 1 hora: 3 pedidos por e-mail (os seguintes são ignorados em silêncio) e 10 por IP
  (429). O Nginx ainda limita 10/min por IP em `/api/v1/senha/`.
- Link: `https://<site>/redefinir-senha#token=...`. O token vai depois do `#`: o navegador não
  manda essa parte ao servidor, então ele não aparece em log nem em Referer. A página tira o
  token da barra de endereço assim que abre. Banco guarda só o sha256. Uso único, 30 minutos;
  pedir de novo invalida o anterior.
- Trocar a senha encerra **todas** as sessões, libera o bloqueio de tentativas e manda o aviso
  "senha alterada".

## 3. Entrar com Google (regras)

- **"Entrar com Google"** só entra em conta que já existe. No primeiro
  acesso, a conta Google com o mesmo e-mail (verificado pelo Google) é ligada à conta e a pessoa
  recebe o aviso por e-mail. Depois disso vale o identificador do Google (`users.google_sub`).
- E-mail sem conta: volta para Entrar com "Não encontramos uma conta...". Nada é criado.
- **"Criar conta com Google"** (tela Criar conta, com o cadastro aberto) cria a conta e o espaço
  de demonstração. Veja `cadastro.md`.
- Fluxo OpenID Connect com PKCE, `state` (cookie + banco, uso único, 10 min) e `nonce`. O
  `id_token` vem direto do Google pelo servidor, em HTTPS; conferimos emissor, público, validade,
  nonce e e-mail verificado.
- Desfazer a ligação (suporte): `python -m app.cli desligar-google --email E`.

## 4. Parte A: provedor de e-mail e DNS

### 4.1 Escolher o provedor

O código fala **SMTP**, então qualquer provedor serve e trocar é só mudar o `.env`. Dois bons
para começar (confira os limites do plano gratuito no site, eles mudam):

| | Brevo | Resend |
|---|---|---|
| Host / porta | `smtp-relay.brevo.com` / 587 (starttls) | `smtp.resend.com` / 465 (ssl) ou 587 |
| Usuário | o "login SMTP" da conta | `resend` |
| Senha | uma **chave SMTP** gerada no painel | uma **API key** |

Crie a conta no nome da empresa. Nunca use a senha da caixa `comercial@agromro.com`.

### 4.2 Domínio de envio: `mail.agromro.com.br`

Use um **subdomínio só para envio** (ex.: `mail.agromro.com.br`), com remetente
`nao-responda@mail.agromro.com.br`. Assim a reputação dos e-mails automáticos fica separada, e o
e-mail comercial (`agromro.com`, cPanel) **não é tocado**.

No provedor, adicione o domínio `mail.agromro.com.br`; ele mostra os registros. Na HostGator,
zona DNS de **agromro.com.br**, só **acrescente** (não apague nem mude o registro A do site):

| Tipo | Nome | Valor | Para quê |
|---|---|---|---|
| TXT | `mail` | o SPF que o provedor mostrar (ex.: `v=spf1 include:... ~all`) | autoriza o provedor |
| TXT ou CNAME | o nome que o provedor mostrar (ex.: `xxx._domainkey.mail`) | o valor do provedor | DKIM (assinatura) |
| TXT | `_dmarc` | `v=DMARC1; p=none; rua=mailto:comercial@agromro.com` | DMARC (começa só observando) |
| MX | `mail` (se o provedor pedir, ex.: retorno/bounce) | o valor do provedor | devoluções |

Espere o provedor marcar o domínio como **verificado**. Depois de algumas semanas sem problema,
suba o DMARC para `p=quarantine`.

## 5. Parte B: ligar o e-mail e a recuperação de senha

No `.env` (VPS: `/srv/agro-mro/app/.env`; PC: `.env` da raiz):

```
APP_URL_PUBLICA=https://agromro.com.br
EMAIL_ATIVO=true
EMAIL_REMETENTE=Agro MRO <nao-responda@mail.agromro.com.br>
EMAIL_RESPONDER_PARA=comercial@agromro.com
SMTP_HOST=smtp-relay.brevo.com
SMTP_PORTA=587
SMTP_SEGURANCA=starttls
SMTP_USUARIO=...
SMTP_SENHA=...
```

Na VPS: `infra/vps/deploy.sh` (com `EMAIL_ATIVO=true` ele sobe o serviço `email`) e
re-renderize o Nginx (seção "Atualizar o site do Nginx" de `vps.md`: há `location` novos para
`/api/v1/senha/` e `/api/v1/sessao/google/`). Conferir:

```bash
infra/vps/dc ps                                  # email: Up (healthy)
infra/vps/dc logs --tail 50 email                # "worker de e-mail no ar (modo smtp)"
infra/vps/dc run --rm -T api python -m app.cli fila-email
```

Teste de ponta a ponta: em https://agromro.com.br/entrar, "Esqueci a senha" com o seu e-mail.
O link chega em segundos; abra, troque a senha, entre de novo.

**Só a API recebe** `EMAIL_ATIVO` e `APP_URL_PUBLICA`; **só o worker recebe** a senha do SMTP.

### No PC (dev), sem provedor

O worker mostra o e-mail no terminal em vez de enviar (proibido em produção):

```bash
cd /c/Documentos/Agro\ MRO/agro-mro-intelligence
source .venv/Scripts/activate; set -a; source .env; set +a; cd backend
EMAIL_MODO=console EMAIL_REMETENTE="Agro MRO <dev@exemplo.test>" APP_URL_PUBLICA=http://localhost:5173 \
  python -m app.correio.worker
```

(a API precisa de `EMAIL_ATIVO=true` e `APP_URL_PUBLICA=http://localhost:5173` no `.env`.)

## 6. Parte C: ligar o Entrar com Google

1. https://console.cloud.google.com com a conta da empresa → projeto novo "Agro MRO".
2. **Tela de consentimento OAuth** (Google Auth Platform → Branding/Público): tipo **Externo**,
   nome "Agro MRO Intelligence", e-mail de suporte, domínio `agromro.com.br`, links de política de
   privacidade e termos (quando existirem). Escopos: só `openid`, `email` e `profile` (não
   precisam de verificação do Google). Publique o app ("Em produção"); em "Teste" só entram os
   e-mails cadastrados como testadores.
3. **Clientes → Criar cliente → Aplicativo da Web**. URIs de redirecionamento autorizados:
   - `https://agromro.com.br/api/v1/sessao/google/retorno`
   - `http://localhost:5173/api/v1/sessao/google/retorno` (dev, pelo proxy do Vite)
4. Copie o ID e a chave secreta para o `.env` (o segredo só no `.env`, nunca no git):

```
GOOGLE_CLIENT_ID=....apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=...
```

5. `infra/vps/deploy.sh`. O botão aparece sozinho na tela Entrar (`GET /api/v1/sessao/opcoes`).

## 7. Problemas comuns

| Sintoma | O que olhar |
|---|---|
| `fila-email` mostra `pendente` crescendo | `dc ps` (o `email` está de pé?), `dc logs email` |
| log `smtp_autenticacao` | usuário/chave SMTP errados; corrija o `.env` e `deploy.sh` (a fila guarda e tenta de novo por ~9 h) |
| `falhou` com `smtp_550`/`destinatario_recusado` | endereço inexistente; nada a fazer |
| e-mail cai no spam | domínio ainda não verificado no provedor; confira SPF/DKIM/DMARC |
| Google volta com `google_sem_conta` | a pessoa não tem conta com esse e-mail; crie com `criar-usuario` |
| Google volta com `google_pedido_invalido` | demorou mais de 10 min ou abriu em outro navegador; tente de novo |
| `redirect_uri_mismatch` na tela do Google | o URI do passo 6.3 não bate com `APP_URL_PUBLICA` |
