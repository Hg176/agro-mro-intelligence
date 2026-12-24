# VPS de teste/produção (Hostinger KVM 2)

> Montada em dezembro de 2026 (Tarefa V). Ubuntu 24.04 LTS, `srv2231099.hstgr.cloud`
> (189.24.42.178). Site em **https://agromro.com.br** desde 08/12/2026 (seção 6). Nenhum segredo neste arquivo: senhas ficam só no `.env` do servidor e no
> gerenciador de senhas do Hugo. Comandos do PC são para o **Git Bash**.

## 1. Desenho

```
                 Internet
                    │  só 22, 80, 443 (ufw; o Docker não publica nada para fora)
┌───────────────────┼─────────────────────────────────────────────────────────────┐
│ VPS               ▼                                                             │
│  sshd (22, só chave)        Nginx do host (80 → 301 https; 443 TLS Let's Encrypt)│
│                              ├─ /            → /srv/agro-mro/www (build do Vite)  │
│                              ├─ /api/        → 127.0.0.1:8000                     │
│                              └─ /api/v1/sessao (limite 10/min por IP) → idem      │
│                                         │                                         │
│  Docker (projeto agro-mro, rede "agro" 172.30.0.0/24, gateway 172.30.0.1)         │
│   ┌─────────────────────────────┐   ┌──────────────────────────────────┐          │
│   │ api  (uvicorn, UID 10001,   │──▶│ postgres 17.11 (SEM porta no host)│         │
│   │ read-only, 127.0.0.1:8000)  │   │ volume agro_pgdata                │         │
│   └──────────────┬──────────────┘   └──────────────────────────────────┘          │
│                  └── /srv/agro-mro/uploads (fotos, dono 10001, 750)               │
│                                                                                   │
│  systemd: agro-backup.timer (06:15 UTC) → backups em /srv/agro-mro/backups        │
│           (→ Cloudflare R2 criptografado com age, desde 08/12 / V-10)          │
└───────────────────────────────────────────────────────────────────────────────────┘
```

## 2. Usuários do servidor

| Usuário | Para quê | sudo | docker |
|---|---|---|---|
| `root` | Só na montagem. **Desde o V-9 o SSH recusa root** (`PermitRootLogin no`); só pelo terminal do hPanel. | — | — |
| `hugo` | Administração do sistema (apt, ufw, nginx, certbot, systemd): `ssh -t agro-hugo` + `sudo`. | sim (com senha) | não |
| `deploy` | Dono da aplicação: deploy, backup, logs, comandos do app. | **não** | sim (grupo `docker`) |

O grupo `docker` equivale a root na prática: quem entra como `deploy` controla os containers.
Por isso a chave do `deploy` é tratada como a do root (mesma chave do Hugo, só no PC dele).

Atalhos no `~/.ssh/config` do PC: `agro-hugo` (User hugo) e `agro-deploy` (User deploy).

## 3. Onde fica cada coisa

| Caminho | O quê | Dono / modo |
|---|---|---|
| `/srv/agro-mro/app` | clone do repositório (deploy key só leitura) | deploy |
| `/srv/agro-mro/app/.env` | segredos do servidor (gerado por `infra/vps/gerar_env.sh`) | deploy, 600 |
| `/srv/agro-mro/uploads` | fotos dos materiais (montada em `/data/uploads` na API) | 10001:10001, 750 |
| `/srv/agro-mro/www` | front publicado (`www.anterior` = versão anterior) | deploy, legível pelo www-data |
| `/srv/agro-mro/estado` | `backup`: data do último backup completo, para o painel da equipe (montada só leitura em `/data/estado` na API; criada pelo `backup_diario.sh`) | deploy, 755 |
| `/srv/agro-mro/backups/AAAA-MM-DD/` | dump + `SHA256SUMS` (tar.gz das fotos só sem R2; com R2 os arquivos vão incrementais, `fotos-r2.md`); `ULTIMO_OK` na raiz | deploy, 700 |
| volume Docker `agro-mro_agro_pgdata` | dados do PostgreSQL | — |
| `/etc/nginx/sites-available/agro-mro.conf` | site renderizado de `infra/nginx/agro-mro.conf.template` | root |
| `/etc/nginx/snippets/agro-*.conf` | cabeçalhos de segurança e proxy (`infra/nginx/snippets/`) | root |
| `/etc/letsencrypt/` | certificado (renovação automática) | root |
| `/etc/systemd/system/agro-backup.{service,timer}` | agenda do backup (`infra/vps/systemd/`) | root |
| `/etc/ssh/sshd_config.d/00-agro.conf` | endurecimento do SSH | root |

## 4. Rotina (como `deploy`)

```bash
ssh agro-deploy
cd /srv/agro-mro/app
```

### Deploy

```bash
infra/vps/deploy.sh                    # BRANCH_DEPLOY do .env (main)
infra/vps/deploy.sh feat/deploy-vps    # outro branch, tag ou commit
```

Passos: git (checkout destacado do ref) → build da API → build do front em `www.novo` → **backup
pre-deploy** → migrações → `up -d postgres api calculo` → troca `www` ↔ `www.novo` → `/api/v1/saude`
(10 × 3 s). Parou com erro? **Não há rollback nem nova tentativa automática**: veja "Deploy
falhou" abaixo.

### Ver estado e logs

```bash
infra/vps/dc ps
infra/vps/dc logs --tail 80 api            # JSON, uma linha por registro (monitoramento.md)
infra/vps/dc logs --tail 80 postgres
curl -s http://127.0.0.1:8000/api/v1/health/db   # só de dentro da VPS (de fora é 404)
cat /srv/agro-mro/backups/ULTIMO_OK
```

Nunca rode `cat .env`, `env` ou `infra/vps/dc config` sem filtro: mostram as senhas. Para conferir
nomes: `cut -d= -f1 .env`.

### Comandos do app (usuários)

```bash
infra/vps/dc run --rm -T api python -m app.cli criar-espaco --nome "Nome" --plano ativo
# espaço de teste, apagado inteiro (sem volta, sem e-mail; contas só dele vão junto):
infra/vps/dc run --rm -T --no-deps api python -m app.cli apagar-espaco --workspace-id N --confirmar-nome "Nome exato"
read -rs SENHA; printf '%s' "$SENHA" | infra/vps/dc run --rm -T api python -m app.cli criar-usuario --email voce@exemplo.test --nome "Nome" --workspace-id 1 --papel dono --senha-stdin; unset SENHA
```

O `-T` é obrigatório para o stdin chegar ao comando. Detalhes em [usuarios.md](usuarios.md).

Fila de e-mail e Google: `docs/operacao/email.md` (serviço `email` do compose, sobe só com
`EMAIL_ATIVO=true`; `infra/vps/dc logs --tail 50 email`).

Painel da equipe (`/admin`: chamados, clientes, saúde; quem entra e como):
`docs/operacao/painel-admin.md`.

Cobrança das assinaturas (Asaas: chave, token do webhook, desbloquear conta):
`docs/operacao/cobranca-asaas.md`.

### Backup e teste de restauração

```bash
infra/vps/backup_diario.sh --motivo manual     # na hora (o timer roda todo dia às 06:15 UTC)
infra/vps/testar_restauracao.sh                # backup local mais recente → banco de prova
scripts/db_restore_drill.sh                    # ensaio completo (precisa do ambiente abaixo)
```

Para os scripts de `scripts/` (que usam `scripts/lib/pg.sh`) apontarem para a produção:

```bash
export COMPOSE_FILE_DEV=/srv/agro-mro/app/infra/docker-compose.prod.yml
export PG_CONTAINER="$(infra/vps/dc ps -q postgres)"
scripts/db_check_roles.sh
scripts/db_restore_drill.sh
```

**Rode o `testar_restauracao.sh` pelo menos uma vez por mês** e anote o resultado. Um backup só
vale depois de restaurado e conferido. O banco de prova `agro_mro_restore_check` é apagado no fim
(também se falhar); se sobrar, apague: `source scripts/lib/pg.sh && psql_as postgres postgres -c
'DROP DATABASE agro_mro_restore_check WITH (FORCE)'` (com o ambiente acima).

O backup agendado aparece em `journalctl -u agro-backup -n 50` (como hugo, com sudo) e na data do
`ULTIMO_OK`. Retenção local: 7 dias. R2: 30 dias (`R2_RETENCAO_DIAS`, apagado pelo próprio script,
guardando sempre as 7 pastas mais recentes); alerta (código 3) acima de `R2_ALERTA_GB` (8). Como
ligar o R2 e testar a restauração vinda de lá: [`r2-backup.md`](r2-backup.md).

### Certificado

Renovação automática (timer do certbot) pelo webroot `/var/www/certbot`; o hook
`/etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh` recarrega o Nginx. Conferir:
`sudo certbot renew --dry-run` e `sudo certbot certificates`.

### Atualizar o site do Nginx (quando o template mudar)

O deploy (`deploy.sh`, como `deploy`) não mexe no Nginx do host. Quando
`infra/nginx/agro-mro.conf.template` ou `infra/nginx/snippets/` mudarem, depois do deploy, como
`hugo` (pede a senha do sudo):

```bash
ssh -t agro-hugo
cd /srv/agro-mro/app
sudo cp /etc/nginx/sites-available/agro-mro.conf /root/agro-mro.conf.antes-$(date +%F)
sudo cp infra/nginx/snippets/*.conf /etc/nginx/snippets/
DOMINIO="$(grep '^DOMINIO=' .env | cut -d= -f2)"   # o .env é do deploy: se não ler, digite o domínio
DOMINIO="$DOMINIO" envsubst '${DOMINIO}' < infra/nginx/agro-mro.conf.template \
  | sudo tee /etc/nginx/sites-available/agro-mro.conf >/dev/null
sudo nginx -t && sudo systemctl reload nginx
```

`nginx -t` falhou? Nada foi recarregado: volte a cópia (`sudo cp /root/agro-mro.conf.antes-<data>
/etc/nginx/sites-available/agro-mro.conf`) e veja o erro.

## 5. Deploy falhou

O `deploy.sh` para no primeiro erro e diz em qual passo. Nada é desfeito sozinho.

| Parou em | O que já mudou | O que fazer |
|---|---|---|
| 1–3 (git, build) | nada no ar | corrigir o código/rede e rodar de novo |
| 4 (backup) | nada no ar | ver o erro; o deploy não segue sem backup |
| 5 (migração) | talvez parte da migração (cada migração é uma transação) | **não** repetir às cegas: ler `infra/vps/dc run --rm migrar` → erro; `curl -s 127.0.0.1:8000/api/v1/health/db`; decidir com o Hugo |
| 6–8 (subida, saúde) | banco migrado, API nova | `infra/vps/dc logs --tail 80 api`; se precisar voltar o front: `mv www www.quebrado && mv www.anterior www` |

Voltar a API para o commit anterior só é seguro se a migração nova não mudou o esquema de forma
incompatível; na dúvida, restaurar o backup `pre-deploy` (procedimento de incidente, ver
`backup-restauracao.md`).

## 6. Trocar de domínio

Domínio atual: **`agromro.com.br`** (desde 08/12/2026). O `www.agromro.com.br` só redireciona para
ele; o certificado cobre os dois nomes. O DNS fica na HostGator (conta do Sander): o
`agromro.com.br` está como "Sem hospedagem (apenas Zona de DNS)" e só o **registro A** aponta para
a VPS (o `www` é CNAME para o próprio domínio). O e-mail `comercial@agromro.com` é do
`agromro.com`, outro domínio: **não trocar nameservers nem mexer na zona do `.com`**.

Para trocar de novo (todos os templates esperam `DOMINIO` e `www.DOMINIO`):

1. **DNS**: registro A do domínio novo (e do `www`, direto ou por CNAME) para 189.24.42.178.
   Conferir do PC: `nslookup novo.dominio 8.8.8.8`.
2. **Nginx, etapa 1** (como hugo + sudo, em `/srv/agro-mro/app`): renderizar o template do desafio
   **ao lado** do site atual e ligar:
   `DOMINIO=novo.dominio envsubst '${DOMINIO}' < infra/nginx/agro-mro-acme.conf.template | sudo tee /etc/nginx/sites-available/agro-mro-novo.conf`,
   `sudo ln -s /etc/nginx/sites-available/agro-mro-novo.conf /etc/nginx/sites-enabled/`,
   `sudo nginx -t && sudo systemctl reload nginx`.
3. **Certificado**: `sudo certbot certonly --webroot -w /var/www/certbot -d novo.dominio -d www.novo.dominio --dry-run`,
   depois sem `--dry-run`.
4. **.env** (como deploy): editar só `DOMINIO=novo.dominio` e `APP_ORIGENS=https://novo.dominio`
   (sem barra no fim, sem o www), com `nano .env`, sem imprimir o arquivo.
5. **Nginx completo** (como hugo): guardar a cópia, renderizar `agro-mro.conf.template` com o
   domínio novo em `agro-mro.conf`, apagar `sites-enabled/agro-mro-novo.conf` e
   `sites-available/agro-mro-novo.conf`, `sudo nginx -t && sudo systemctl reload nginx`.
6. **API** (como deploy): `infra/vps/dc up -d api` (relê `APP_ORIGENS`).
7. **Testar** do PC: `curl -sI http://novo.dominio` (301), `curl -sI https://www.novo.dominio` (301
   para o principal), `curl -s https://novo.dominio/api/v1/saude`, login no navegador.
8. **Nome antigo**: sem server no Nginx ele cai no `default_server` (444 / handshake recusado) e a
   renovação dele falharia; apagar o certificado: `sudo certbot delete --cert-name nome.antigo`.
9. **HSTS de 1 ano**: em `infra/nginx/snippets/agro-seguranca.conf`, `max-age=31536000`;
   commit, copiar para `/etc/nginx/snippets/`, `nginx -t`, reload. Só depois de alguns dias com
   tudo funcionando (HSTS longo prende o navegador no HTTPS).
10. Atualizar o monitor externo (`/api/v1/saude`) e este arquivo.

## 7. Se o SSH travar

1. Abrir o **terminal do navegador** no hPanel (VPS → Terminal / Console). Ele entra como root
   pelo console, sem passar pelo sshd nem pelo ufw.
2. Ver o motivo: `sshd -t` (erro de configuração?), `systemctl status ssh`, `ufw status`,
   `fail2ban-client status sshd` (seu IP banido? `fail2ban-client set sshd unbanip <ip>`).
3. Desfazer o endurecimento, se for ele: `mv /etc/ssh/sshd_config.d/00-agro.conf /root/` e
   `systemctl restart ssh`; ou `ufw disable`.
4. Último recurso: restaurar o snapshot do hPanel (V-4 ou V-8).

## 8. Registro da montagem (o que foi feito e como desfazer)

| Passo | Feito | Como desfazer |
|---|---|---|
| V-1 | Arquivos de produção no repositório (branch `feat/deploy-vps`): `backend/Dockerfile`, `infra/docker-compose.prod.yml`, `infra/vps/*`, `infra/nginx/*`, este guia. | Reverter o commit "VPS 1". |
| V-0 | Conferência: Ubuntu 24.04.5, kernel 6.8.0-151, 2 vCPU, 7,8 GiB, disco 96 GB, sem swap, só a 22 aberta; `50-cloud-init.conf` com `PasswordAuthentication yes` (por isso o `00-agro.conf`). DNS do hostname: A 189.24.42.178 e AAAA 2a02:4780:c6:7e62::1. | — |
| V-2 | `apt full-upgrade`; instalados ufw, fail2ban, unattended-upgrades, apt-listchanges, nginx 1.24, git, rsync, curl, ca-certificates, gnupg, age 1.1.1, rclone 1.60.1 (do apt; R2 existe desde o 1.59). Fuso UTC. Swap 2 GB em `/swapfile` (fstab) e `vm.swappiness=10` (`/etc/sysctl.d/90-agro-swap.conf`). Usuários `hugo` (grupo sudo) e `deploy` (sem sudo) com o `authorized_keys` do root (700/600). Pastas de `/srv/agro-mro` (seção 3) e `/var/www/certbot`. | `swapoff /swapfile && rm /swapfile` e tirar a linha do fstab; `userdel -r hugo` / `userdel -r deploy`; `rm -r /srv/agro-mro /var/www/certbot`; apagar `/etc/sysctl.d/90-agro-swap.conf`. |
| V-3 | SSH: `/etc/ssh/sshd_config.d/00-agro.conf` (só chave, root `prohibit-password`, `AllowUsers root hugo deploy`, MaxAuthTries 3, LoginGraceTime 30, sem X11 nem agent forwarding). ufw: deny entrada, `limit 22/tcp`, 80 e 443 (IPv4 e IPv6). fail2ban: `/etc/fail2ban/jail.local` (sshd, systemd, 1 h, 10 min, 5 tentativas, `bantime.increment`, **`journalmatch` com `ssh.service`**: no 24.04 o padrão procura `sshd.service` e não veria nada); sem `ignoreip`. Atualizações automáticas só de segurança, reinício 07:30 UTC (`/etc/apt/apt.conf.d/52agro-unattended` e `20auto-upgrades`). Rede: `/etc/sysctl.d/90-agro-rede.conf`. | SSH: `mv /etc/ssh/sshd_config.d/00-agro.conf /root/ && systemctl restart ssh`. ufw: `ufw disable` (ou `ufw reset`). fail2ban: apagar `jail.local`, `systemctl restart fail2ban`. Apagar os dois arquivos do apt e o do sysctl, depois `sysctl --system`. |
| V-4 | Docker 29.10.1 e Compose v5.8.1 do repositório oficial (`/etc/apt/sources.list.d/docker.list`, chave `/etc/apt/keyrings/docker.asc`, impressão `9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88`). `/etc/docker/daemon.json`: json-file 10m × 5, `live-restore`, `no-new-privileges`. `deploy` no grupo `docker`; `hugo` não. Teste `hello-world` como deploy (imagem removida). | `apt purge docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin`, `rm -r /var/lib/docker /etc/docker /etc/apt/sources.list.d/docker.list /etc/apt/keyrings/docker.asc`, `gpasswd -d deploy docker`. |
| V-5 | Deploy key só leitura do repositório em `/home/deploy/.ssh/github_deploy` (privada nunca sai da VPS), `~/.ssh/config` do deploy para `github.com` e `known_hosts` com a impressão ED25519 oficial do GitHub (`SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU`). Clone em `/srv/agro-mro/app`, branch `feat/deploy-vps`. | Apagar a chave em GitHub → Settings → Deploy keys; `rm ~/.ssh/github_deploy*` (deploy); `rm -r /srv/agro-mro/app`. |
| V-6 | `.env` gerado (600 deploy; só nomes conferidos). Postgres `healthy`, papéis criados pelo init; `db_check_roles.sh` 27 ok. Imagem `agro-mro-api:local` (315 MB), migrações 0001–0004, API como UID 10001 só com as variáveis dela. Front compilado (Node 22.23.5, `VITE_API_MODO=real`, sem MSW) em `/srv/agro-mro/www`. Portas: 8000 só em 127.0.0.1; 5432/8000 fechadas vistas do PC. | `infra/vps/dc down` (mantém o volume); apagar dados: `infra/vps/dc down -v` (**apaga o banco**); `rm .env` só junto com `down -v` (as senhas do volume são as do .env). |
| V-7 | Nginx: site `default` desligado; `server_tokens off` no `nginx.conf`; snippets em `/etc/nginx/snippets/`; site `/etc/nginx/sites-available/agro-mro.conf` renderizado do template (etapa 1 guardada em `/root/agro-mro.conf.etapa1`). Certbot 2.9.0 (apt), webroot `/var/www/certbot`, certificado de `srv2231099.hstgr.cloud` emitido pelo Hugo (e-mail dele, Termos aceitos por ele), validade até 2027-03-03; hook `/etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh`. Testes de fora: 301→https, 200 com todos os cabeçalhos, `health/db`/`docs`/`openapi.json` 404, `/saude` 200, TLS 1.1 recusado, HTTPS pelo IP recusado no handshake. IP real conferido em `login_attempts` (IPv6 público do PC, não 172.30.0.1; `X-Forwarded-For` forjado ignorado). | Voltar à etapa 1: `cp /root/agro-mro.conf.etapa1 /etc/nginx/sites-available/agro-mro.conf && nginx -t && systemctl reload nginx`. Tirar o site: `rm /etc/nginx/sites-enabled/agro-mro.conf` e religar o `default`. Certificado: `certbot delete --cert-name srv2231099.hstgr.cloud`. |
| V-D | Espaço "Agro MRO" e o usuário dono (Hugo) criados pelo Hugo com `app.cli` (senha digitada por ele, via `--senha-stdin`); login no navegador conferido por ele. | Desativar o usuário pelo `app.cli` (nunca apagar linha à mão). |
| V-8 | `/etc/systemd/system/agro-backup.{service,timer}` (cópia de `infra/vps/systemd/`, roda como `deploy`, todo dia 06:15 UTC ± 5 min, `Persistent=true`). Primeiro backup manual 2026-12-03: dump 42.695 bytes + tar das fotos (0 arquivos), `SHA256SUMS` OK, `ULTIMO_OK` escrito; R2 ainda não configurado (só cópia local). `testar_restauracao.sh`: 11 tabelas + fotos iguais, banco de prova apagado. `db_restore_drill.sh` contra a produção: 11 tabelas com contagem e conteúdo iguais, banco de prova apagado. Disco: 5,4 GB de 96 GB usados. | `systemctl disable --now agro-backup.timer`, `rm /etc/systemd/system/agro-backup.*`, `systemctl daemon-reload`. Os backups em `/srv/agro-mro/backups` ficam (apagar só de propósito). |
| V-9 | SSH fechado para root: `00-agro.conf` com `PermitRootLogin no` e `AllowUsers hugo deploy` (cópia anterior em `/root/00-agro.conf.antes-v9`); `sshd -t` ok antes do restart, com sessão root aberta e reversão automática se o `deploy` não entrasse. Testado em conexões novas: `agro-hugo` e `agro-deploy` entram, `agro-root` recusado (`Permission denied (publickey)`). | Pelo terminal do hPanel (root): `cp /root/00-agro.conf.antes-v9 /etc/ssh/sshd_config.d/00-agro.conf && sshd -t && systemctl restart ssh`. |

| V-10 | (08/12/2026) Cloudflare R2: bucket `agro-mro-backups` (Standard), token de conta só Object Read & Write nesse bucket, sem filtro de IP; alerta de orçamento na conta. Chave do age gerada no PC do Hugo (age 1.1.1 via `ubuntu:24.04`; privada só com ele). `configurar_r2.sh` gravou o remote `r2` (`no_check_bucket`) e `AGE_RECIPIENT`/`R2_BUCKET` no `.env`. Primeiro envio `teste-r2`: dump 3,0 MB + uploads 6,9 MB `.age` + `SHA256SUMS`. **Restauração a partir do R2 OK**: 16 tabelas e fotos conferidas, 0 aviso, banco de prova e chave apagados. Achados: `rclone rcat` dá 501 no R2 e `purge` loga 403 do versionamento (trocados por `copyto`/`delete`). | `rclone config delete r2` (deploy) e tirar `AGE_RECIPIENT` do `.env`; apagar o token no painel do R2. |
| V-11 | (04/12/2026, PR da importação) Nginx: `location = /api/v1/importacao/arquivos` com `client_max_body_size 16m` (o resto do site segue 6m). API com um worker (`WEB_CONCURRENCY: "1"` no compose; o CMD do Dockerfile deixou de passar `--workers 2`). Migração 0005 (importação e cache da Visão geral) entra pelo `deploy.sh`. Testado fora da VPS: `nginx -t` e, num container `nginx:1.24`, 10 MB na rota de envio passam (502 sem API), 17 MB → 413, 10 MB em fotos e na prévia → 413; imagem da API sobe com um processo. | Nginx: voltar a cópia `/root/agro-mro.conf.antes-<data>` e `nginx -t && systemctl reload nginx`. Workers: `WEB_CONCURRENCY` no compose. A 0005 só volta com downgrade do Alembic (perde as tabelas da importação; antes, backup). |
| V-12 | (08/12/2026) Domínio `agromro.com.br` (+ `www` redirecionando), seção 6. HostGator: domínio em "apenas Zona de DNS", registro A 189.24.42.178 TTL 300 (antes 162.240.81.81). Nginx: etapa 1 em `agro-mro-novo.conf`, certificado Let's Encrypt de `agromro.com.br` + `www`, `.env` com `DOMINIO`/`APP_ORIGENS` novos, site completo re-renderizado do template (com o bloco do www). Certificado de `srv2231099.hstgr.cloud` apagado. | Voltar a cópia `/root/agro-mro.conf.antes-<data>`, `DOMINIO`/`APP_ORIGENS` antigos no `.env`, `infra/vps/dc up -d api`; o certificado antigo teria de ser emitido de novo. |
| V-13 | (16/12/2026) HSTS de 1 ano (`max-age=31536000`) em `agro-seguranca.conf`, após 7 dias estáveis no `agromro.com.br`. | Voltar `max-age=86400` no snippet, copiar para `/etc/nginx/snippets/`, `nginx -t`, reload (navegadores que já viram o de 1 ano só esquecem quando ele vencer). |

**Estado final (03/12/2026):** app no ar em `https://srv2231099.hstgr.cloud`; só 22/80/443 abertas;
SSH só por chave, sem root; backup diário local 06:15 UTC com restauração testada.
**Pendente:** monitor externo, versões fixas no CI. (Domínio definitivo: V-12.)
**Todo mês:** rodar `infra/vps/testar_restauracao.sh` (como `deploy`) e conferir que termina com
"restauração: OK" e o banco de prova apagado. O teste também confere que toda foto e planilha
citada no banco existe no backup e abre uma amostra (`RESTAURACAO_AMOSTRA`, padrão 20).

**Fotos e espaço por cliente** (cota de 10 GB, limpeza semanal de órfãos, fotos no R2):
[`fotos-r2.md`](fotos-r2.md).

**Certbot sem terminal** (`certbot renew` por SSH ou timer) espera um atraso aleatório de até 8 min
antes de rodar. Para testar na hora: `sudo certbot renew --dry-run --no-random-sleep-on-renew`.

**Cuidado com o `ufw limit 22`:** 6 conexões novas em 30 s vindas do mesmo IP derrubam as seguintes
(timeout) e cada nova tentativa renova o bloqueio. Se acontecer, **pare de tentar** por 1 minuto.
Para muitos comandos seguidos, use uma conexão só (`ssh agro-deploy` e trabalhe lá dentro).
