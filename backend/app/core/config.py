"""Configuração do backend, só por variáveis de ambiente (pydantic-settings).

Duas classes, uma por processo, para cada um receber só a credencial de que precisa:

- ``AppSettings`` (API): APP_ENV, DATABASE_URL (papel agro_app, só DML),
  APP_DISPLAY_TIMEZONE, UPLOAD_DIR (fotos dos materiais, fora de pasta servida) e
  APP_ORIGENS (origens aceitas no cabeçalho Origin das escritas; proteção CSRF), LOG_FORMATO
  (texto | json, padrão texto) e LOG_NIVEL (DEBUG | INFO | WARNING | ERROR, padrão INFO).
  Opcionais da conta (10/12/2026): APP_URL_PUBLICA (endereço do site, para os links dos
  e-mails e o retorno do Google), EMAIL_ATIVO (a recuperação de senha só aparece com o worker de
  e-mail no ar) e GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET ("Entrar com Google"; os dois ou nenhum).
  Cadastro aberto (0007): CADASTRO_ABERTO (padrão false) + TERMOS_VERSAO (versão publicada dos
  termos e da privacidade, ex.: "2027-01"). Só abre com o e-mail no ar (confirmação do cadastro
  e avisos da demonstração dependem dele).
  Armazenamento (14/12/2026): COTA_ESPACO_GB (padrão 10) e COTA_DEMONSTRACAO_MB (padrão 500),
  cota de fotos + planilhas por espaço; FOTOS_ARMAZENAMENTO (disco | r2, padrão disco) e, no
  modo r2, R2_FOTOS_CONTA (id da conta Cloudflare), R2_FOTOS_BUCKET (padrão agro-mro-fotos),
  R2_FOTOS_CHAVE_ID e R2_FOTOS_CHAVE_SECRETA (token só deste bucket; não é o do backup).
  Academia (23/12/2026): BUNNY_STREAM_BIBLIOTECA + BUNNY_STREAM_CHAVE_TOKEN (os dois ou nenhum).
  Sem eles, todas as aulas aparecem como "em breve".
  Importação (24/12/2026): LEITURA_ISOLADA (padrão true), LEITURA_MEMORIA_MB (768) e
  LEITURA_TEMPO_SEGUNDOS (100), tetos da leitura da planilha num processo separado;
  IMPORTACAO_RECUSADOS_DIAS (0 = desligado), prazo para apagar arquivos recusados.
  Painel da equipe (24/12/2026): ESTADO_DIR (pasta com a anotação do último backup; opcional).
  Sentry do navegador (24/12/2026): SENTRY_DSN_FRONT (opcional; a API repassa os envios).
- Todas as classes (24/12/2026): SENTRY_DSN, SENTRY_AMOSTRA_DESEMPENHO (padrão 0.1) e SENTRY_RELEASE,
  opcionais. Sem SENTRY_DSN nada vai para o Sentry (app/core/monitoramento.py).
- ``EmailWorkerSettings`` (worker da fila de e-mail, ``python -m app.email.worker``):
  DATABASE_URL, APP_URL_PUBLICA, EMAIL_MODO (smtp | console; console é recusado em prod),
  EMAIL_REMETENTE e, no modo smtp, SMTP_HOST, SMTP_PORTA, SMTP_SEGURANCA, SMTP_USUARIO e
  SMTP_SENHA. A API NÃO recebe a senha do SMTP; o worker não recebe o segredo do Google.
- ``MigrationSettings`` (Alembic): APP_ENV e DATABASE_URL_MIGRATIONS (papel
  agro_owner, dono do schema). A API não recebe a senha do dono.

Regras:
- As URLs não têm valor padrão. Faltou, ``ConfigError`` com o NOME da variável.
- Só ``postgresql+psycopg://`` é aceito. Não existe modo SQLite.
- Nenhuma mensagem de erro mostra a URL, o usuário ou a senha: as URLs são
  ``SecretStr`` e a mensagem é montada aqui, sem o valor recebido.
- UPLOAD_DIR não tem padrão: tem de existir, ser pasta e aceitar escrita. A
  mensagem de erro diz só o nome da variável, nunca o caminho.
- Nenhum arquivo de configuração é lido. Local: ``uvicorn --env-file ../.env`` ou
  ``dotenv -f ../.env run -- alembic ...`` (docs/operacao/backend-local.md).
"""

from __future__ import annotations

import os
import re
import tempfile
from email.utils import parseaddr
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

REQUIRED_DRIVER = "postgresql+psycopg"


class ConfigError(RuntimeError):
    """Configuração ausente ou inválida. A mensagem nunca contém segredo."""


def _check_database_url(value: SecretStr) -> SecretStr:
    raw = value.get_secret_value().strip()
    if not raw:
        raise ValueError("vazia")
    try:
        url = make_url(raw)
    except ArgumentError:
        raise ValueError(f"não é uma URL de banco válida (esperado {REQUIRED_DRIVER}://...)") from None
    if url.drivername != REQUIRED_DRIVER:
        raise ValueError(
            f"driver {url.drivername!r} recusado; use {REQUIRED_DRIVER}:// (o backend roda só em PostgreSQL)"
        )
    if not url.username:
        raise ValueError("sem usuário")
    if not url.database:
        raise ValueError("sem nome de banco")
    return SecretStr(raw)


class _Base(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=None,  # nunca lê arquivo: só o ambiente do processo
        extra="ignore",  # o ambiente tem outras variáveis (POSTGRES_PASSWORD etc.)
        case_sensitive=True,
        frozen=True,
    )

    APP_ENV: Literal["dev", "test", "prod"]
    # Sentry (app/core/monitoramento.py; docs/operacao/monitoramento.md). Vazio = desligado.
    # DSN do projeto FastAPI no Sentry; vale para a API e para os serviços calculo e email.
    SENTRY_DSN: SecretStr | None = None
    # Fração das requisições com medição de tempo (0 = só erros; 0.1 = 1 em cada 10).
    SENTRY_AMOSTRA_DESEMPENHO: float = Field(default=0.1, ge=0.0, le=1.0)
    # Versão no ar (ex.: o commit), para saber em qual deploy o erro começou. Opcional.
    SENTRY_RELEASE: str | None = None

    @field_validator("SENTRY_DSN", mode="before")
    @classmethod
    def sentry_vazio(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("SENTRY_DSN")
    @classmethod
    def valida_sentry_dsn(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        return SecretStr(_check_sentry_dsn(value.get_secret_value()))

    @field_validator("SENTRY_RELEASE")
    @classmethod
    def valida_release(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not re.fullmatch(r"[A-Za-z0-9._@+-]{1,64}", value.strip()):
            raise ValueError("use só letras, números e . _ @ + - (ex.: o hash do commit)")
        return value.strip()

    def sentry_ativo(self) -> bool:
        return self.SENTRY_DSN is not None


# DSN do Sentry: https://<chave pública>@<host>/<id do projeto>. A mensagem nunca repete o valor.
_SENTRY_DSN = re.compile(r"^https://[A-Za-z0-9]{16,64}@[A-Za-z0-9.-]+(?::\d{1,5})?/\d{1,20}$")


def _check_sentry_dsn(value: str) -> str:
    valor = value.strip()
    if not _SENTRY_DSN.fullmatch(valor):
        raise ValueError("esperado https://<chave>@<host>/<número do projeto> (copie de Settings > Client Keys)")
    return valor


def _check_upload_dir(value: Path) -> Path:
    # As mensagens não repetem o caminho: ele revelaria a estrutura do servidor.
    if not value.exists():
        raise ValueError("a pasta não existe; crie-a antes de subir a API")
    if not value.is_dir():
        raise ValueError("não é uma pasta")
    try:
        fd, teste = tempfile.mkstemp(prefix=".escrita-", dir=value)
    except OSError:
        raise ValueError("a API não consegue gravar nesta pasta (permissão)") from None
    os.close(fd)
    os.unlink(teste)
    return value.resolve()


_ORIGEM = re.compile(r"^https?://[A-Za-z0-9.-]+(?::\d{1,5})?$")


def _check_origens(value: str) -> str:
    # A mensagem nunca repete o valor recebido.
    itens = [o.strip() for o in value.split(",")]
    if not value.strip() or any(not o for o in itens):
        raise ValueError("vazia ou com item vazio (use http(s)://host[:porta] separados por vírgula)")
    if any(not _ORIGEM.fullmatch(o) for o in itens):
        raise ValueError("cada origem deve ser http(s)://host[:porta], sem caminho e sem barra no fim")
    return ",".join(itens)


def _check_url_publica(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    valor = value.strip()
    if not _ORIGEM.fullmatch(valor):
        raise ValueError("use http(s)://host[:porta], sem caminho e sem barra no fim")
    return valor


class AppSettings(_Base):
    DATABASE_URL: SecretStr
    APP_DISPLAY_TIMEZONE: str = Field(default="America/Cuiaba")
    # Planilhas da importação (importacoes/...) e, no modo disco, as fotos dos materiais
    # ({workspace_id}/{material_id}/{uuid}.webp). Entra no backup.
    UPLOAD_DIR: Path
    # Origens do front aceitas nas escritas (POST/PUT/PATCH/DELETE com cabeçalho Origin).
    APP_ORIGENS: str
    # Logs técnicos (app/core/logs.py). Valor fora da lista: ConfigError com o nome da variável.
    LOG_FORMATO: Literal["texto", "json"] = "texto"
    LOG_NIVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Conta (opcionais). Sem APP_URL_PUBLICA não há link de e-mail nem retorno do Google.
    APP_URL_PUBLICA: str | None = None
    EMAIL_ATIVO: bool = False
    # Quem recebe o aviso de chamado novo (app/services/suporte.py). Vazia = sem aviso por e-mail.
    SUPORTE_EMAIL: str | None = None
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: SecretStr | None = None
    CADASTRO_ABERTO: bool = False
    TERMOS_VERSAO: str | None = None
    # Cota por espaço: fotos + planilhas guardadas (app/services/cota.py).
    COTA_ESPACO_GB: int = Field(default=10, ge=1, le=1000)
    COTA_DEMONSTRACAO_MB: int = Field(default=500, ge=10, le=100_000)
    # Leitura da planilha num processo separado (app/importacao/leitura_isolada.py): teto de
    # memória do processo de leitura (MB) e de tempo (s). False = lê na própria API (só PC).
    LEITURA_ISOLADA: bool = True
    LEITURA_MEMORIA_MB: int = Field(default=768, ge=128, le=4096)
    LEITURA_TEMPO_SEGUNDOS: int = Field(default=100, ge=5, le=600)
    # Arquivos de importação recusados na leitura são apagados (arquivo e registro) depois de N
    # dias pelo comando limpar-importacoes. 0 = nunca apaga (padrão até a decisão de retenção).
    IMPORTACAO_RECUSADOS_DIAS: int = Field(default=0, ge=0, le=3650)
    # Onde ficam as fotos: disco (UPLOAD_DIR) ou r2 (bucket privado, link assinado).
    FOTOS_ARMAZENAMENTO: Literal["disco", "r2"] = "disco"
    R2_FOTOS_CONTA: str | None = None
    R2_FOTOS_BUCKET: str = "agro-mro-fotos"
    R2_FOTOS_CHAVE_ID: str | None = None
    R2_FOTOS_CHAVE_SECRETA: SecretStr | None = None
    # Onde a Visão geral é recalculada (app/services/fila_calculo.py). False (PC e testes): na
    # própria API, em segundo plano. True (produção): a API só põe o pedido na fila do Postgres e
    # o serviço "calculo" (python -m app.calculo.worker) calcula, um espaço por vez.
    CALCULO_NA_FILA: bool = False
    # Cobrança das assinaturas (app/services/asaas.py). Sem ASAAS_API_KEY a tela Seu plano não
    # oferece a assinatura pelo sistema. A chave e o token do webhook vão juntos; a chave tem de ser
    # do ambiente escolhido ($aact_hmlg_ no sandbox, $aact_prod_ na produção).
    ASAAS_AMBIENTE: Literal["sandbox", "producao"] = "sandbox"
    ASAAS_API_KEY: SecretStr | None = None
    ASAAS_WEBHOOK_TOKEN: SecretStr | None = None
    # Vídeos da Academia no Bunny Stream (app/services/academia.py; docs/operacao/academia.md).
    # BIBLIOTECA = número da biblioteca de vídeos. CHAVE_TOKEN = "Token authentication key" da aba
    # Security da biblioteca (NÃO é a API key: esta aplicação não envia nem apaga vídeo).
    BUNNY_STREAM_BIBLIOTECA: str | None = None
    BUNNY_STREAM_CHAVE_TOKEN: SecretStr | None = None
    # Pasta onde o backup_diario.sh anota o último backup completo (arquivo "backup"), só leitura
    # aqui. Vazia ou sem o arquivo = o painel da equipe mostra "sem informação".
    ESTADO_DIR: Path | None = None
    # Sentry do front (projeto React no Sentry). Vazio = o navegador não manda nada. O navegador
    # não fala com o Sentry: manda para /api/v1/monitoramento/sentry e a API repassa (sem o IP de
    # quem usa e sem precisar abrir o CSP). Público por natureza (vai para o navegador).
    SENTRY_DSN_FRONT: str | None = None

    @field_validator("SENTRY_DSN_FRONT")
    @classmethod
    def valida_sentry_front(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _check_sentry_dsn(value)

    def sentry_front_ativo(self) -> bool:
        return self.SENTRY_DSN_FRONT is not None

    @field_validator("ESTADO_DIR", mode="before")
    @classmethod
    def estado_vazio(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("DATABASE_URL")
    @classmethod
    def valida_url(cls, value: SecretStr) -> SecretStr:
        return _check_database_url(value)

    @field_validator("APP_URL_PUBLICA")
    @classmethod
    def valida_url_publica(cls, value: str | None) -> str | None:
        return _check_url_publica(value)

    @field_validator("SUPORTE_EMAIL")
    @classmethod
    def valida_suporte_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not re.fullmatch(r"[^@\s<>,;]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", value.strip()):
            raise ValueError("use um endereço só, sem nome (ex.: suporte@dominio.com)")
        return value.strip()

    @field_validator("GOOGLE_CLIENT_ID")
    @classmethod
    def valida_google_id(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com", value.strip()):
            raise ValueError("esperado <id>.apps.googleusercontent.com")
        return value.strip()

    @model_validator(mode="after")
    def google_completo(self) -> AppSettings:
        tem_id = self.GOOGLE_CLIENT_ID is not None
        segredo = self.GOOGLE_CLIENT_SECRET
        tem_segredo = segredo is not None and bool(segredo.get_secret_value().strip())
        if tem_id != tem_segredo:
            raise ValueError("GOOGLE_CLIENT_ID e GOOGLE_CLIENT_SECRET vão juntos (os dois ou nenhum)")
        return self

    @field_validator("R2_FOTOS_CONTA")
    @classmethod
    def valida_conta_r2(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not re.fullmatch(r"[0-9a-f]{32}", value.strip()):
            raise ValueError("esperado o id da conta Cloudflare (32 caracteres 0-9 a-f)")
        return value.strip()

    @field_validator("R2_FOTOS_BUCKET")
    @classmethod
    def valida_bucket_r2(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", value.strip()):
            raise ValueError("nome de bucket inválido (3 a 63: a-z, 0-9 e hífen)")
        return value.strip()

    @model_validator(mode="after")
    def r2_completo(self) -> AppSettings:
        if self.FOTOS_ARMAZENAMENTO != "r2":
            return self
        segredo = self.R2_FOTOS_CHAVE_SECRETA.get_secret_value().strip() if self.R2_FOTOS_CHAVE_SECRETA else ""
        valores = {"R2_FOTOS_CONTA": self.R2_FOTOS_CONTA, "R2_FOTOS_CHAVE_ID": self.R2_FOTOS_CHAVE_ID,
                   "R2_FOTOS_CHAVE_SECRETA": segredo}
        faltam = [n for n, v in valores.items() if not (v or "").strip()]
        if faltam:
            raise ValueError("FOTOS_ARMAZENAMENTO=r2 precisa de: " + ", ".join(faltam))
        return self

    @field_validator("TERMOS_VERSAO")
    @classmethod
    def valida_termos(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", value.strip()):
            raise ValueError("use só letras, números, ponto, hífen ou sublinhado (ex.: 2027-01)")
        return value.strip()

    @model_validator(mode="after")
    def cadastro_completo(self) -> AppSettings:
        if self.CADASTRO_ABERTO and self.TERMOS_VERSAO is None:
            raise ValueError("CADASTRO_ABERTO=true precisa de TERMOS_VERSAO (termos e privacidade publicados)")
        return self

    @model_validator(mode="after")
    def asaas_completo(self) -> AppSettings:
        chave = self.ASAAS_API_KEY.get_secret_value().strip() if self.ASAAS_API_KEY else ""
        token = self.ASAAS_WEBHOOK_TOKEN.get_secret_value().strip() if self.ASAAS_WEBHOOK_TOKEN else ""
        if bool(chave) != bool(token):
            raise ValueError("ASAAS_API_KEY e ASAAS_WEBHOOK_TOKEN vão juntos (os dois ou nenhum)")
        if chave:
            prefixo = "$aact_prod_" if self.ASAAS_AMBIENTE == "producao" else "$aact_hmlg_"
            if not chave.startswith(prefixo):
                raise ValueError(f"ASAAS_API_KEY não é do ambiente {self.ASAAS_AMBIENTE} (esperado {prefixo}...)")
            if not 32 <= len(token) <= 255 or any(c.isspace() for c in token):
                raise ValueError("ASAAS_WEBHOOK_TOKEN: de 32 a 255 caracteres, sem espaços")
        return self

    @model_validator(mode="after")
    def bunny_completo(self) -> AppSettings:
        biblioteca = (self.BUNNY_STREAM_BIBLIOTECA or "").strip()
        chave = self.BUNNY_STREAM_CHAVE_TOKEN.get_secret_value().strip() if self.BUNNY_STREAM_CHAVE_TOKEN else ""
        if bool(biblioteca) != bool(chave):
            raise ValueError("BUNNY_STREAM_BIBLIOTECA e BUNNY_STREAM_CHAVE_TOKEN vão juntos (os dois ou nenhum)")
        if biblioteca and not re.fullmatch(r"[0-9]{1,12}", biblioteca):
            raise ValueError("BUNNY_STREAM_BIBLIOTECA: use só o número da biblioteca")
        return self

    def academia_ativa(self) -> bool:
        return bool((self.BUNNY_STREAM_BIBLIOTECA or "").strip())

    def cobranca_ativa(self) -> bool:
        return self.ASAAS_API_KEY is not None and bool(self.ASAAS_API_KEY.get_secret_value().strip())

    def cadastro_ativo(self) -> bool:
        return self.CADASTRO_ABERTO and self.recuperar_senha_ativa()

    def recuperar_senha_ativa(self) -> bool:
        return self.EMAIL_ATIVO and self.APP_URL_PUBLICA is not None

    def email_da_equipe(self) -> str | None:
        """Endereço que recebe os avisos do suporte; None com o e-mail desligado."""
        return self.SUPORTE_EMAIL if self.EMAIL_ATIVO else None

    def google_ativo(self) -> bool:
        return self.GOOGLE_CLIENT_ID is not None and self.APP_URL_PUBLICA is not None

    @field_validator("APP_DISPLAY_TIMEZONE")
    @classmethod
    def valida_fuso(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"fuso {value!r} desconhecido (exemplo: America/Cuiaba)") from None
        return value

    @field_validator("APP_ORIGENS")
    @classmethod
    def valida_origens(cls, value: str) -> str:
        return _check_origens(value)

    def origens(self) -> frozenset[str]:
        return frozenset(self.APP_ORIGENS.split(","))

    @field_validator("UPLOAD_DIR")
    @classmethod
    def valida_upload_dir(cls, value: Path) -> Path:
        return _check_upload_dir(value)

    def database_url(self) -> URL:
        return make_url(self.DATABASE_URL.get_secret_value())


class EmailWorkerSettings(_Base):
    DATABASE_URL: SecretStr
    APP_URL_PUBLICA: str
    APP_DISPLAY_TIMEZONE: str = Field(default="America/Cuiaba")
    EMAIL_MODO: Literal["smtp", "console"]
    # Ex.: "Agro MRO <nao-responda@mail.agromro.com.br>" (domínio com SPF/DKIM no provedor).
    EMAIL_REMETENTE: str
    EMAIL_RESPONDER_PARA: str | None = None
    SMTP_HOST: str | None = None
    SMTP_PORTA: int = Field(default=587, ge=1, le=65535)
    SMTP_SEGURANCA: Literal["starttls", "ssl"] = "starttls"
    SMTP_USUARIO: str | None = None
    SMTP_SENHA: SecretStr | None = None
    # Segundos entre buscas na fila quando ela está vazia.
    EMAIL_INTERVALO_S: float = Field(default=3.0, ge=0.5, le=60)
    LOG_FORMATO: Literal["texto", "json"] = "texto"
    LOG_NIVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("DATABASE_URL")
    @classmethod
    def valida_url(cls, value: SecretStr) -> SecretStr:
        return _check_database_url(value)

    @field_validator("APP_URL_PUBLICA")
    @classmethod
    def valida_url_publica(cls, value: str) -> str:
        valor = _check_url_publica(value)
        if valor is None:
            raise ValueError("vazia")
        return valor

    @field_validator("EMAIL_REMETENTE")
    @classmethod
    def valida_remetente(cls, value: str) -> str:
        _, endereco = parseaddr(value)
        if not re.fullmatch(r"[^@\s<>]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", endereco or ""):
            raise ValueError('use "Nome <endereco@dominio>" ou só o endereço')
        return value.strip()

    @model_validator(mode="after")
    def smtp_completo(self) -> EmailWorkerSettings:
        if self.EMAIL_MODO == "console" and self.APP_ENV == "prod":
            raise ValueError("EMAIL_MODO=console mostra o link no log: proibido em produção")
        if self.EMAIL_MODO == "smtp":
            senha = self.SMTP_SENHA.get_secret_value().strip() if self.SMTP_SENHA else ""
            valores = {"SMTP_HOST": self.SMTP_HOST, "SMTP_USUARIO": self.SMTP_USUARIO, "SMTP_SENHA": senha}
            faltam = [n for n, v in valores.items() if not (v or "").strip()]
            if faltam:
                raise ValueError("no modo smtp faltam: " + ", ".join(faltam))
        return self

    def database_url(self) -> URL:
        return make_url(self.DATABASE_URL.get_secret_value())


class CalculoWorkerSettings(_Base):
    """Serviço "calculo" (app/calculo/worker.py): só o banco e os logs."""
    DATABASE_URL: SecretStr
    # Segundos entre buscas na fila quando ela está vazia.
    CALCULO_INTERVALO_S: float = Field(default=2.0, ge=0.5, le=60)
    LOG_FORMATO: Literal["texto", "json"] = "texto"
    LOG_NIVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("DATABASE_URL")
    @classmethod
    def valida_url(cls, value: SecretStr) -> SecretStr:
        return _check_database_url(value)

    def database_url(self) -> URL:
        return make_url(self.DATABASE_URL.get_secret_value())


class MigrationSettings(_Base):
    DATABASE_URL_MIGRATIONS: SecretStr

    @field_validator("DATABASE_URL_MIGRATIONS")
    @classmethod
    def valida_url(cls, value: SecretStr) -> SecretStr:
        return _check_database_url(value)

    def database_url(self) -> URL:
        return make_url(self.DATABASE_URL_MIGRATIONS.get_secret_value())


def _format(cls_name: str, exc: ValidationError) -> str:
    missing: list[str] = []
    invalid: list[str] = []
    for err in exc.errors(include_url=False, include_input=False, include_context=False):
        name = ".".join(str(p) for p in err["loc"]) or "?"
        if err["type"] == "missing":
            missing.append(name)
        else:
            msg = str(err["msg"]).removeprefix("Value error, ")
            invalid.append(f"{name}: {msg}" if err["loc"] else msg)
    parts = []
    if missing:
        parts.append("variável de ambiente ausente: " + ", ".join(missing))
    if invalid:
        parts.append("variável de ambiente inválida: " + "; ".join(invalid))
    return f"configuração do backend ({cls_name}) recusada: " + " | ".join(parts)


def load_settings() -> AppSettings:
    """Lê e valida a configuração da API. Falha com ``ConfigError`` sem segredo."""
    try:
        return AppSettings()  # type: ignore[call-arg]
    except ValidationError as exc:
        raise ConfigError(_format("API", exc)) from None


def load_email_worker_settings() -> EmailWorkerSettings:
    """Lê e valida a configuração do worker de e-mail. Falha com ``ConfigError`` sem segredo."""
    try:
        return EmailWorkerSettings()  # type: ignore[call-arg]
    except ValidationError as exc:
        raise ConfigError(_format("worker de e-mail", exc)) from None


def load_calculo_worker_settings() -> CalculoWorkerSettings:
    """Lê e valida a configuração do serviço de cálculo. Falha com ``ConfigError`` sem segredo."""
    try:
        return CalculoWorkerSettings()  # type: ignore[call-arg]
    except ValidationError as exc:
        raise ConfigError(_format("serviço de cálculo", exc)) from None


def load_migration_settings() -> MigrationSettings:
    """Lê e valida a configuração das migrações. Falha com ``ConfigError`` sem segredo."""
    try:
        return MigrationSettings()  # type: ignore[call-arg]
    except ValidationError as exc:
        raise ConfigError(_format("migrações", exc)) from None
