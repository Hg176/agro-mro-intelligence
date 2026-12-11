"""Quem entrega o e-mail: SMTP do provedor (produção) ou console (só no dev).

SMTP e não a API HTTP de um provedor: qualquer provedor sério (Brevo, Resend, Amazon SES,
Mailgun, Postmark) aceita SMTP com usuário e senha. Trocar de provedor = trocar 4 variáveis do
.env, sem código e sem biblioteca nova (smtplib é da biblioteca padrão).

Classificação de erro (a fila decide se tenta de novo):
- temporário: rede, tempo esgotado, servidor caiu, resposta 4xx, falha de autenticação (é erro
  de configuração: tentando de novo, dá tempo de corrigir a senha sem perder o e-mail);
- definitivo: resposta 5xx (ex.: destinatário não existe), endereço recusado.
O código guardado é curto (ex.: ``smtp_550``); a resposta do servidor nunca vai para o banco
nem para o log, porque pode repetir o endereço do destinatário.
"""

from __future__ import annotations

import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, parseaddr
from typing import Protocol

from app.core.config import EmailWorkerSettings

TEMPO_LIMITE_S = 20


@dataclass(frozen=True)
class Mensagem:
    id_fila: int
    para: str
    assunto: str
    texto: str
    html: str


class ErroDeEnvio(Exception):
    def __init__(self, codigo: str, *, definitivo: bool) -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.definitivo = definitivo


class Enviador(Protocol):
    def enviar(self, mensagem: Mensagem) -> None: ...


def montar_email(mensagem: Mensagem, *, remetente: str, responder_para: str | None) -> EmailMessage:
    dominio = parseaddr(remetente)[1].rsplit("@", 1)[-1]
    email = EmailMessage()
    email["From"] = remetente
    email["To"] = mensagem.para
    email["Subject"] = mensagem.assunto
    email["Date"] = formatdate(localtime=False)
    # Fixo por linha da fila: se o mesmo e-mail sair duas vezes, o cliente de e-mail reconhece.
    email["Message-ID"] = f"<fila-{mensagem.id_fila}@{dominio}>"
    # E-mail automático: servidores não respondem com "estou de férias".
    email["Auto-Submitted"] = "auto-generated"
    if responder_para:
        email["Reply-To"] = responder_para
    email.set_content(mensagem.texto)
    email.add_alternative(mensagem.html, subtype="html")
    return email


class EnviadorSmtp:
    def __init__(self, settings: EmailWorkerSettings) -> None:
        self._s = settings

    def _conectar(self) -> smtplib.SMTP:
        s = self._s
        contexto = ssl.create_default_context()
        assert s.SMTP_HOST is not None
        if s.SMTP_SEGURANCA == "ssl":
            return smtplib.SMTP_SSL(s.SMTP_HOST, s.SMTP_PORTA, timeout=TEMPO_LIMITE_S, context=contexto)
        conexao = smtplib.SMTP(s.SMTP_HOST, s.SMTP_PORTA, timeout=TEMPO_LIMITE_S)
        conexao.starttls(context=contexto)
        return conexao

    def enviar(self, mensagem: Mensagem) -> None:
        s = self._s
        email = montar_email(mensagem, remetente=s.EMAIL_REMETENTE, responder_para=s.EMAIL_RESPONDER_PARA)
        try:
            with self._conectar() as conexao:
                assert s.SMTP_USUARIO is not None and s.SMTP_SENHA is not None
                conexao.login(s.SMTP_USUARIO, s.SMTP_SENHA.get_secret_value())
                conexao.send_message(email)
        except smtplib.SMTPAuthenticationError:
            raise ErroDeEnvio("smtp_autenticacao", definitivo=False) from None
        except smtplib.SMTPRecipientsRefused as exc:
            codigos = [c for c, _ in exc.recipients.values()]
            temporario = all(400 <= c < 500 for c in codigos)
            raise ErroDeEnvio("destinatario_recusado", definitivo=not temporario) from None
        except smtplib.SMTPResponseException as exc:
            raise ErroDeEnvio(f"smtp_{exc.smtp_code}", definitivo=exc.smtp_code >= 500) from None
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError):
            raise ErroDeEnvio("smtp_desconectou", definitivo=False) from None
        except (TimeoutError, socket.timeout):
            raise ErroDeEnvio("tempo_esgotado", definitivo=False) from None
        except ssl.SSLError:
            raise ErroDeEnvio("tls", definitivo=False) from None
        except (smtplib.SMTPException, OSError):
            raise ErroDeEnvio("rede", definitivo=False) from None


class EnviadorConsole:
    """Só no dev (a configuração recusa em produção): mostra o e-mail no terminal do worker."""

    def __init__(self, settings: EmailWorkerSettings) -> None:
        self._s = settings

    def enviar(self, mensagem: Mensagem) -> None:
        separador = "=" * 72
        print(f"{separador}\n[e-mail do dev, não enviado] Para: {mensagem.para}\nAssunto: {mensagem.assunto}\n\n"
              f"{mensagem.texto}{separador}", flush=True)


def enviador_da_config(settings: EmailWorkerSettings) -> Enviador:
    return EnviadorSmtp(settings) if settings.EMAIL_MODO == "smtp" else EnviadorConsole(settings)
