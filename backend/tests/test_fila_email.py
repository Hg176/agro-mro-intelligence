"""Fila de e-mail (outbox) e worker no PostgreSQL, com um enviador falso (sem rede)."""

from __future__ import annotations

import random
import smtplib
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import ConfigError, EmailWorkerSettings, load_email_worker_settings
from app.correio import fila
from app.correio.envio import EnviadorSmtp, ErroDeEnvio, Mensagem, montar_email
from app.correio.modelos import montar
from app.correio.worker import Worker
from app.models import EmailOutbox, PasswordResetRequest
from app.services.autenticacao import agora_utc
from tests.conta_teste import URL_PUBLICA, Relogio


def _settings(monkeypatch: pytest.MonkeyPatch, **extra: str) -> EmailWorkerSettings:
    valores = {"APP_URL_PUBLICA": URL_PUBLICA, "EMAIL_MODO": "console",
               "EMAIL_REMETENTE": "Agro MRO <nao-responda@mail.exemplo.test>", **extra}
    for k, v in valores.items():
        monkeypatch.setenv(k, v)
    return load_email_worker_settings()


class EnviadorFalso:
    def __init__(self) -> None:
        self.enviadas: list[Mensagem] = []
        self.erros: list[ErroDeEnvio] = []

    def enviar(self, mensagem: Mensagem) -> None:
        if self.erros:
            raise self.erros.pop(0)
        self.enviadas.append(mensagem)


@pytest.fixture
def relogio_fixo() -> Relogio:
    return Relogio(agora_utc())


@pytest.fixture
def fabrica(app_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=app_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def enviador() -> EnviadorFalso:
    return EnviadorFalso()


@pytest.fixture
def worker(monkeypatch: pytest.MonkeyPatch, fabrica, enviador, relogio_fixo) -> Worker:
    return Worker(_settings(monkeypatch), fabrica, enviador, relogio=relogio_fixo)


def _enfileirar(fabrica, agora, chave: str = "teste:1", **kw: Any) -> None:
    dados = kw.pop("dados", {"nome": "Ana Souza", "quando": agora.isoformat()})
    with fabrica() as db:
        fila.enfileirar(db, tipo=kw.pop("tipo", "senha_alterada"), para="ana@exemplo.test", dados=dados,
                        chave=chave, agora=agora, **kw)
        db.commit()


def _linhas(fabrica) -> list[EmailOutbox]:
    with fabrica() as db:
        return list(db.scalars(select(EmailOutbox).order_by(EmailOutbox.id)))


def test_mesma_chave_nao_entra_duas_vezes(fabrica, relogio_fixo) -> None:
    with fabrica() as db:
        assert fila.enfileirar(db, tipo="senha_alterada", para="a@exemplo.test", dados={"nome": "A", "quando": "x"},
                               chave="k", agora=relogio_fixo.agora)
        assert not fila.enfileirar(db, tipo="senha_alterada", para="a@exemplo.test",
                                   dados={"nome": "A", "quando": "x"}, chave="k", agora=relogio_fixo.agora)
        with pytest.raises(ValueError):
            fila.enfileirar(db, tipo="propaganda", para="a@exemplo.test", dados={}, chave="z",
                            agora=relogio_fixo.agora)
        db.commit()
    assert len(_linhas(fabrica)) == 1


def test_worker_envia_e_apaga_destinatario_e_conteudo(worker, fabrica, enviador, relogio_fixo) -> None:
    _enfileirar(fabrica, relogio_fixo.agora)
    assert worker.uma_rodada() == 1
    assert len(enviador.enviadas) == 1
    m = enviador.enviadas[0]
    assert m.para == "ana@exemplo.test" and m.assunto == "Sua senha do Agro MRO foi alterada"
    assert "Olá, Ana." in m.texto
    (linha,) = _linhas(fabrica)
    assert (linha.status, linha.attempts, linha.to_email, linha.payload) == ("enviado", 1, None, None)
    assert linha.sent_at == relogio_fixo.agora and linha.to_hash == fila.hash_destinatario("ana@exemplo.test")
    assert worker.uma_rodada() == 0  # nada mais a enviar


def test_erro_temporario_tenta_de_novo_com_espera_crescente(worker, fabrica, enviador, relogio_fixo) -> None:
    _enfileirar(fabrica, relogio_fixo.agora)
    enviador.erros = [ErroDeEnvio("rede", definitivo=False), ErroDeEnvio("smtp_421", definitivo=False)]
    worker.uma_rodada()
    (linha,) = _linhas(fabrica)
    assert (linha.status, linha.last_error, linha.attempts) == ("pendente", "rede", 1)
    espera = linha.next_attempt_at - relogio_fixo.agora
    assert timedelta(seconds=48) <= espera <= timedelta(seconds=72)
    assert linha.to_email == "ana@exemplo.test"  # ainda vai precisar

    assert worker.uma_rodada() == 0  # antes da hora, não tenta
    relogio_fixo.agora = linha.next_attempt_at
    worker.uma_rodada()
    (linha,) = _linhas(fabrica)
    assert (linha.last_error, linha.attempts) == ("smtp_421", 2)
    assert timedelta(minutes=4) <= linha.next_attempt_at - relogio_fixo.agora <= timedelta(minutes=6)

    relogio_fixo.agora = linha.next_attempt_at
    worker.uma_rodada()
    (linha,) = _linhas(fabrica)
    assert linha.status == "enviado" and linha.attempts == 3 and linha.last_error is None


def test_erro_definitivo_desiste_na_hora(worker, fabrica, enviador, relogio_fixo) -> None:
    _enfileirar(fabrica, relogio_fixo.agora)
    enviador.erros = [ErroDeEnvio("smtp_550", definitivo=True)]
    worker.uma_rodada()
    (linha,) = _linhas(fabrica)
    assert (linha.status, linha.last_error, linha.to_email, linha.payload) == ("falhou", "smtp_550", None, None)


def test_desiste_depois_de_seis_tentativas(worker, fabrica, enviador, relogio_fixo) -> None:
    _enfileirar(fabrica, relogio_fixo.agora)
    enviador.erros = [ErroDeEnvio("rede", definitivo=False) for _ in range(fila.MAX_TENTATIVAS)]
    for _ in range(fila.MAX_TENTATIVAS):
        (linha,) = _linhas(fabrica)
        relogio_fixo.agora = max(relogio_fixo.agora, linha.next_attempt_at)
        worker.uma_rodada()
    (linha,) = _linhas(fabrica)
    assert (linha.status, linha.attempts, linha.to_email) == ("falhou", fila.MAX_TENTATIVAS, None)


def test_link_vencido_vira_expirado_sem_enviar(worker, fabrica, enviador, relogio_fixo) -> None:
    _enfileirar(fabrica, relogio_fixo.agora, expira_em=relogio_fixo.agora + timedelta(minutes=30))
    relogio_fixo.agora += timedelta(minutes=31)
    assert worker.uma_rodada() == 0
    assert enviador.enviadas == []
    (linha,) = _linhas(fabrica)
    assert (linha.status, linha.payload) == ("expirado", None)


def test_reserva_vencida_e_retomada(fabrica, worker, enviador, relogio_fixo) -> None:
    """Worker que morreu no meio: a reserva vence em 2 min e outro pega o e-mail."""
    _enfileirar(fabrica, relogio_fixo.agora)
    with fabrica() as db:
        assert len(fila.pegar_lote(db, agora=relogio_fixo.agora)) == 1
        db.commit()
    assert worker.uma_rodada() == 0  # reservado
    relogio_fixo.agora += fila.RESERVA
    assert worker.uma_rodada() == 1
    (linha,) = _linhas(fabrica)
    assert (linha.status, linha.attempts) == ("enviado", 2)


def test_dois_workers_nao_pegam_o_mesmo_email(fabrica, relogio_fixo) -> None:
    for i in range(3):
        _enfileirar(fabrica, relogio_fixo.agora, chave=f"k{i}")
    with fabrica() as a, fabrica() as b:
        lote_a = fila.pegar_lote(a, agora=relogio_fixo.agora, limite=2)  # trava 2 linhas, sem commit
        lote_b = fila.pegar_lote(b, agora=relogio_fixo.agora, limite=10)
        assert len(lote_a) == 2 and len(lote_b) == 1
        assert not {x.id for x in lote_a} & {x.id for x in lote_b}
        a.commit()
        b.commit()


def test_conteudo_invalido_e_descartado(worker, fabrica, enviador, relogio_fixo) -> None:
    _enfileirar(fabrica, relogio_fixo.agora, tipo="redefinir_senha", dados={"nome": "A"})  # sem token
    assert worker.uma_rodada() == 0
    (linha,) = _linhas(fabrica)
    assert (linha.status, linha.last_error) == ("falhou", "conteudo_invalido")


def test_limpeza(worker, fabrica, relogio_fixo) -> None:
    _enfileirar(fabrica, relogio_fixo.agora)
    worker.uma_rodada()
    with fabrica() as db:
        db.add(PasswordResetRequest(email_hash="0" * 64, ip="1.2.3.4", created_at=relogio_fixo.agora))
        db.commit()
    relogio_fixo.agora += timedelta(days=31)
    worker.limpar_se_preciso()
    with fabrica() as db:
        assert db.scalar(select(func.count()).select_from(EmailOutbox)) == 0
        assert db.scalar(select(func.count()).select_from(PasswordResetRequest)) == 0


def test_espera_depois_sem_sorteio_extremo() -> None:
    r = random.Random(1)
    for tentativa, base in enumerate(fila.ESPERAS, start=1):
        espera = fila.espera_depois(tentativa, r)
        assert base * 0.8 <= espera <= base * 1.2
    assert fila.espera_depois(99, r) <= fila.ESPERAS[-1] * 1.2


# --- textos ---------------------------------------------------------------------------------


def test_modelo_redefinir_tem_link_com_fragmento_e_escapa_o_nome() -> None:
    c = montar("redefinir_senha", {"nome": "<script>alert(1)</script> Silva", "token": "tok_123", "minutos": 30},
               url_publica=URL_PUBLICA, fuso="America/Cuiaba")
    assert f"{URL_PUBLICA}/redefinir-senha#token=tok_123" in c.texto
    assert f"{URL_PUBLICA}/redefinir-senha#token=tok_123" in c.html
    assert "<script>" not in c.html and "&lt;script&gt;" in c.html
    assert "30 minutos" in c.texto and "ignore este e-mail" in c.texto


def test_modelo_senha_alterada_mostra_hora_de_cuiaba() -> None:
    c = montar("senha_alterada", {"nome": "Ana", "quando": "2026-12-10T14:00:00+00:00"},
               url_publica=URL_PUBLICA, fuso="America/Cuiaba")
    assert "10/12/2026 às 10:00 (horário de Cuiabá)" in c.texto
    assert f"{URL_PUBLICA}/esqueci-senha" in c.texto


def test_modelos_da_tela_minha_conta() -> None:
    kw = {"url_publica": URL_PUBLICA, "fuso": "America/Cuiaba"}
    c = montar("confirmar_email", {"nome": "<b>Ana</b>", "token": "tok_9", "horas": 24}, **kw)
    assert f"{URL_PUBLICA}/confirmar-email#token=tok_9" in c.texto and "24 horas" in c.texto
    assert "<b>Ana" not in c.html and "&lt;b&gt;Ana" in c.html
    c = montar("email_alterado", {"nome": "Ana", "quando": "2026-12-10T14:00:00+00:00",
                                  "novo_mascarado": "an•••@exemplo.test"}, **kw)
    assert "an•••@exemplo.test" in c.texto and "10/12/2026 às 10:00" in c.texto
    c = montar("exclusao_pedida", {"nome": "Ana", "apagar_em": "2026-12-25T14:00:00+00:00"}, **kw)
    assert "25/12/2026" in c.texto and "bloqueada" in c.texto and "45 dias" in c.texto
    c = montar("conta_apagada", {"nome": "Ana"}, **kw)
    assert "foi apagada" in c.texto


def test_todo_tipo_de_email_tem_modelo() -> None:
    from app.models.conta import TIPOS_EMAIL

    dados = {"nome": "Ana", "token": "t", "minutos": 30, "horas": 24, "quando": "2026-12-10T14:00:00+00:00",
             "apagar_em": "2026-12-25T14:00:00+00:00", "espaco": "E", "novo_mascarado": "a•••@x.test",
             "chamado": 7, "assunto": "Outro assunto", "novo": True, "titulo": "T", "texto": "R"}
    for tipo in TIPOS_EMAIL:
        c = montar(tipo, dados, url_publica=URL_PUBLICA, fuso="America/Cuiaba")
        assert c.assunto
        # Cliente tem um espaço só (assinatura por CPF): e-mail não fala de "espaço" (Hugo, 17/12/2026).
        assert "espaço" not in (c.assunto + c.texto + c.html).lower(), tipo


def test_mensagem_mime(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, EMAIL_RESPONDER_PARA="suporte@exemplo.test")
    email = montar_email(Mensagem(7, "ana@exemplo.test", "Assunto", "texto", "<p>html</p>"),
                         remetente=s.EMAIL_REMETENTE, responder_para=s.EMAIL_RESPONDER_PARA)
    assert email["Message-ID"] == "<fila-7@mail.exemplo.test>"
    assert email["Auto-Submitted"] == "auto-generated" and email["Reply-To"] == "suporte@exemplo.test"
    assert [p.get_content_type() for p in email.iter_parts()] == ["text/plain", "text/html"]


# --- SMTP (smtplib trocado por um falso) -----------------------------------------------------


class SmtpFalso:
    erro: Exception | None = None
    enviados: list[Any] = []

    def __init__(self, *a: Any, **kw: Any) -> None:
        pass

    def __enter__(self) -> SmtpFalso:
        return self

    def __exit__(self, *a: Any) -> None:
        pass

    def starttls(self, **kw: Any) -> None:
        pass

    def login(self, usuario: str, senha: str) -> None:
        if isinstance(SmtpFalso.erro, smtplib.SMTPAuthenticationError):
            raise SmtpFalso.erro

    def send_message(self, msg: Any) -> None:
        if SmtpFalso.erro is not None:
            raise SmtpFalso.erro
        SmtpFalso.enviados.append(msg)


@pytest.mark.parametrize(("erro", "codigo", "definitivo"), [
    (smtplib.SMTPAuthenticationError(535, b"x"), "smtp_autenticacao", False),
    (smtplib.SMTPRecipientsRefused({"a@exemplo.test": (550, b"nao existe")}), "destinatario_recusado", True),
    (smtplib.SMTPRecipientsRefused({"a@exemplo.test": (450, b"depois")}), "destinatario_recusado", False),
    (smtplib.SMTPDataError(554, b"spam"), "smtp_554", True),
    (smtplib.SMTPDataError(451, b"depois"), "smtp_451", False),
    (smtplib.SMTPServerDisconnected("caiu"), "smtp_desconectou", False),
    (TimeoutError(), "tempo_esgotado", False),
    (ConnectionRefusedError(), "rede", False),
])
def test_smtp_classifica_erros(monkeypatch: pytest.MonkeyPatch, erro: Exception, codigo: str,
                               definitivo: bool) -> None:
    s = _settings(monkeypatch, EMAIL_MODO="smtp", SMTP_HOST="smtp.exemplo.test", SMTP_USUARIO="u",
                  SMTP_SENHA="segredo-smtp")
    monkeypatch.setattr(smtplib, "SMTP", SmtpFalso)
    SmtpFalso.erro = erro
    with pytest.raises(ErroDeEnvio) as exc:
        EnviadorSmtp(s).enviar(Mensagem(1, "a@exemplo.test", "A", "t", "<p>h</p>"))
    assert (exc.value.codigo, exc.value.definitivo) == (codigo, definitivo)
    assert "segredo-smtp" not in str(exc.value) and "a@exemplo.test" not in str(exc.value)
    SmtpFalso.erro = None
    EnviadorSmtp(s).enviar(Mensagem(2, "a@exemplo.test", "A", "t", "<p>h</p>"))
    assert SmtpFalso.enviados[-1]["To"] == "a@exemplo.test"


# --- configuração do worker -----------------------------------------------------------------


def test_config_console_proibido_em_producao(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    with pytest.raises(ConfigError, match="console"):
        _settings(monkeypatch)


def test_config_smtp_incompleto_sem_vazar_senha(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigError) as exc:
        _settings(monkeypatch, EMAIL_MODO="smtp", SMTP_SENHA="segredo-smtp")
    assert "SMTP_HOST" in str(exc.value) and "SMTP_USUARIO" in str(exc.value)
    assert "segredo-smtp" not in str(exc.value)


@pytest.mark.parametrize("remetente", ["sem-arroba", "Nome <>", ""])
def test_config_remetente_invalido(monkeypatch: pytest.MonkeyPatch, remetente: str) -> None:
    with pytest.raises(ConfigError, match="EMAIL_REMETENTE"):
        _settings(monkeypatch, EMAIL_REMETENTE=remetente)


def test_config_da_api_google_vai_em_par(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import load_settings
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "1-a.apps.googleusercontent.com")
    with pytest.raises(ConfigError, match="GOOGLE_CLIENT_SECRET"):
        load_settings()
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "nao-e-um-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "s")
    with pytest.raises(ConfigError, match="GOOGLE_CLIENT_ID"):
        load_settings()
    monkeypatch.setenv("APP_URL_PUBLICA", "https://exemplo.test/")
    with pytest.raises(ConfigError, match="APP_URL_PUBLICA"):
        load_settings()


def test_config_smtp_com_variaveis_vazias_do_compose(monkeypatch: pytest.MonkeyPatch) -> None:
    # O compose passa "" quando a variável não está no .env.
    with pytest.raises(ConfigError) as exc:
        _settings(monkeypatch, EMAIL_MODO="smtp", SMTP_HOST="", SMTP_USUARIO="", SMTP_SENHA="")
    assert "SMTP_HOST, SMTP_USUARIO, SMTP_SENHA" in str(exc.value)
