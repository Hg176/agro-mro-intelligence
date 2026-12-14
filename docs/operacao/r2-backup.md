# Cópia externa do backup no Cloudflare R2 (V-10)

O backup diário da VPS (`infra/vps/backup_diario.sh`, 06:15 UTC) já guarda 7 dias **na própria
VPS**. Se a VPS some (disco, conta, invasão), some junto. O R2 é a cópia **fora** da VPS:

- vai o dump do dia (pasta `AAAA-MM-DD/`) e os arquivos da pasta `uploads` (fotos e planilhas
  originais) **de forma incremental**: cada arquivo sobe uma vez para `arquivos/<chave>.age`; o que
  for apagado na VPS vai para `apagados/AAAA-MM-DD/` e some depois da retenção. Com as fotos no R2
  (`fotos-r2.md`), elas são copiadas do bucket das fotos para `fotos/<chave>.age`;
- tudo **criptografado com age antes de sair** da VPS. A Cloudflare só vê arquivos `.age`;
- a chave que abre (privada) fica **só com o Hugo**, fora da VPS;
- o token do R2 só enxerga o bucket dos backups.

## Limite do plano gratuito (condição do Sander e do Zé)

O gratuito do R2 dá, por mês: **10 GB armazenados**, 1 milhão de operações classe A e 10 milhões
classe B; saída de dados é grátis. Só vale para a classe **Standard** (não escolha "Infrequent
Access"). Fonte: <https://developers.cloudflare.com/r2/pricing/>.

O script se protege assim:

| Proteção | Onde | Padrão |
|---|---|---|
| Apaga do R2 as pastas `AAAA-MM-DD` mais velhas que N dias, **mas guarda sempre as 7 mais recentes** (se a VPS parar uns dias, os últimos backups bons ficam) | `R2_RETENCAO_DIAS` no `.env` | 30 |
| Depois de cada envio mede o bucket; passou do limite, o backup termina com **código 3** (aparece como falha no `journalctl -u agro-backup`) | `R2_ALERTA_GB` no `.env` | 8 |
| Operações: ~10 escritas e ~10 leituras por backup → ~600/mês, longe de 1 milhão | — | — |

Conta de tamanho: com o backup incremental, cada foto ocupa o R2 uma vez só (não mais 30 cópias,
uma por dia). O que cresce por dia é só o dump. Se o alerta disparar, baixe `R2_RETENCAO_DIAS`
(ex.: 14) e veja o uso por espaço com `python -m app.cli uso-armazenamento` (`fotos-r2.md`).
Lote de envio: `BACKUP_LOTE` (padrão 200 arquivos por vez).

## Passo a passo do Hugo (uma vez)

Comandos no **Git Bash**, um por vez. Se ao colar aparecer `[200~`, apague e digite à mão.

### 1. Cloudflare: conta, R2 e bucket

1. Entre em <https://dash.cloudflare.com> (crie a conta se não tiver; use o e-mail da empresa).
2. Menu da esquerda: **Storage & databases → R2** (pode aparecer só "R2 object storage").
3. Ative o R2 com o cartão liberado pelo Sander/Zé. O plano é por uso, com a faixa grátis acima.
4. **Create bucket** → nome `agro-mro-backups` → localização **Automatic** → classe **Standard** →
   criar. Não ligue "Public access" nem domínio público.

### 2. Token só do bucket

1. Na página do R2, **Overview → Account Details → API Tokens → Manage**.
2. **Create Account API token** (ou "Create API token").
3. Nome: `agro-vps-backup`. Permissão: **Object Read & Write**. Escopo: **Apply to specific buckets
   only → agro-mro-backups**. TTL: sem prazo (ou 1 ano, e anote para renovar).
4. Criar. Aparecem **Access Key ID**, **Secret Access Key** e o endpoint
   `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`. **O Secret só aparece uma vez**: copie os três
   para o gerenciador de senhas agora. O `ACCOUNT_ID` é o pedaço de 32 caracteres do endpoint.

Não cole nada disso no chat.

### 3. Alerta de gasto

Em **Manage Account → Billing**, procure **Budget alerts** (alerta de orçamento) e crie um de
**US$ 1** para o seu e-mail. Se a conta permitir, em **Notifications → Add → Billable Usage**
crie também um alerta de R2 Storage em 8 GB. Com isso, se algo sair do gratuito, você fica
sabendo no primeiro dólar.

### 4. Chave do age (no seu PC, com o Docker Desktop aberto)

```bash
cd "/c/Documentos/Agro MRO"
```
```bash
mkdir -p chaves && cd chaves
```
```bash
docker run --rm ubuntu:24.04 sh -c "apt-get update -qq >/dev/null && apt-get install -y -qq age >/dev/null && age-keygen" > agro-backup.key
```
```bash
grep "public key" agro-backup.key
```

A última linha mostra `# public key: age1...` (62 caracteres): essa é a **pública** (pode ir no chat e no `.env`).
O arquivo `agro-backup.key` tem a **privada**. Guarde uma cópia no gerenciador de senhas (como
nota segura, o conteúdo inteiro) e outra num pendrive. **Sem essa chave, nenhum backup do R2 abre.**

Use a imagem `ubuntu:24.04`: ela traz o age 1.1.1, o mesmo da VPS. Versões novas do age (ex.: a do
Alpine atual) geram chaves pós-quânticas `age1pq1...`, bem longas, que o age da VPS não lê; o
`configurar_r2.sh` recusa essas chaves.

### 5. Ligar na VPS

O código precisa estar na VPS (deploy depois do merge deste PR). Então:

```bash
ssh -t agro-deploy /srv/agro-mro/app/infra/vps/configurar_r2.sh
```

Ele pergunta: Account ID, Access Key ID, Secret (não aparece enquanto cola), nome do bucket
(Enter aceita `agro-mro-backups`) e a chave pública `age1...`. No fim, grava, lê e apaga um
arquivo de prova no bucket e diz "R2 configurado e testado".

### 6. Primeiro envio

```bash
ssh agro-deploy "cd /srv/agro-mro/app && infra/vps/backup_diario.sh --motivo teste-r2"
```

Tem de aparecer `backup: R2 ok (r2:agro-mro-backups/AAAA-MM-DD)` e `R2 em uso 0.00 GB`. No painel
da Cloudflare, dentro do bucket, aparecem só arquivos `.age` e `SHA256SUMS_...`.

### 7. Restauração a partir do R2 (o teste que vale)

No PC, na pasta da chave:

```bash
cd "/c/Documentos/Agro MRO/chaves"
```
```bash
ssh agro-deploy /srv/agro-mro/app/infra/vps/testar_restauracao.sh --do-r2 < agro-backup.key
```

A chave vai pelo SSH direto para a memória da VPS (`/dev/shm`) e é apagada no fim. O script
baixa o backup mais recente do R2, descriptografa, confere as somas, restaura num banco de prova,
compara a contagem de todas as tabelas e das fotos com a produção e apaga tudo. Tem de terminar
em `restauração: OK`. **Só aí o R2 está pronto.** Repita uma vez por mês.

## Desfazer

- Parar de enviar: `ssh -t agro-deploy` e `rclone config delete r2` (o backup volta a ser só local).
- Revogar o token: painel do R2 → API Tokens → apagar `agro-vps-backup`.
- Chave do age vazou: gere outra (passo 4), rode o `configurar_r2.sh` de novo e apague do bucket
  os backups feitos com a chave antiga.
