# Imagem de produção da API do Agro MRO Intelligence (FastAPI + Alembic).
#
# Construída pelo compose de produção (infra/docker-compose.prod.yml, serviço "api"). A mesma
# imagem roda as migrações (serviço "migrar") e os comandos de operação (python -m app.cli).
# Nenhum segredo aqui nem na imagem: as variáveis chegam pelo "environment:" do compose.
#
# Tag exata (Python 3.12, igual ao CI). Mudou a versão? Mude também .github/workflows/ci.yml.
FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Usuário sem privilégio com UID/GID fixos: a pasta das fotos no servidor
# (/srv/agro-mro/uploads) pertence a 10001:10001.
RUN groupadd --system --gid 10001 agro \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent \
            --shell /usr/sbin/nologin agro

WORKDIR /app

# Só as dependências de produção (requirements-dev.txt fica de fora).
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Só o backend: alembic.ini na raiz do WORKDIR (app/db/migrations.py procura em /app).
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

USER 10001:10001
EXPOSE 8000

# /health não toca no banco: diz só se o processo responde.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"]

# --proxy-headers só confia no gateway da rede do compose (172.30.0.1): é por ele que chegam as
# conexões do Nginx do host (127.0.0.1:8000 → docker-proxy → container). Qualquer outro remetente
# tem o X-Forwarded-For ignorado.
# --no-access-log: o log de acesso do uvicorn mostra a URL com valores e a query string
# (docs/operacao/monitoramento.md); a linha de acesso é do middleware RequestId.
# Workers: pela variável WEB_CONCURRENCY (o uvicorn lê quando não há --workers). Padrão 1; o
# compose de produção fixa "1" (pré-cálculo da Visão geral em BackgroundTasks; ver o comentário
# lá). O bloqueio de tentativas de login fica no banco, então mais workers não mudaria a contagem.
ENV WEB_CONCURRENCY=1
CMD ["uvicorn", "--factory", "app.main:create_app", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "172.30.0.1", \
     "--no-server-header", "--no-access-log"]
