"""Textos dos e-mails: assunto, texto puro e HTML (os dois sempre, para todo cliente de e-mail).

Regras:
- tudo que vem de dado (nome da pessoa) passa por ``html.escape`` no HTML;
- o link de redefinição leva o token depois de ``#`` (fragmento): o navegador não manda o
  fragmento ao servidor, então o token não aparece em log do Nginx nem no Referer;
- sem imagem externa, sem rastreio de abertura, sem link encurtado;
- datas em America/Cuiaba (APP_DISPLAY_TIMEZONE), como no resto do produto.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

PRODUTO = "Agro MRO Intelligence"


@dataclass(frozen=True)
class Conteudo:
    assunto: str
    texto: str
    html: str


def _quando(iso: str, fuso: str) -> str:
    momento = datetime.fromisoformat(iso).astimezone(ZoneInfo(fuso))
    return momento.strftime("%d/%m/%Y às %H:%M") + " (horário de Cuiabá)"


def _primeiro_nome(nome: str) -> str:
    partes = nome.split()
    return partes[0] if partes else "tudo bem"


def _html(titulo: str, paragrafos: list[str], botao: tuple[str, str] | None, rodape: str) -> str:
    """Moldura simples, só com estilo inline (clientes de e-mail ignoram <style> e CSS externo)."""
    corpo = "".join(f'<p style="margin:0 0 16px;line-height:1.5">{p}</p>' for p in paragrafos)
    if botao:
        rotulo, url = botao
        corpo += (
            '<p style="margin:24px 0"><a href="' + html.escape(url, quote=True) + '" '
            'style="background:#1f5136;color:#ffffff;text-decoration:none;padding:12px 20px;'
            'border-radius:8px;font-weight:600;display:inline-block">' + html.escape(rotulo) + "</a></p>"
            '<p style="margin:0 0 16px;font-size:13px;color:#555;line-height:1.5">Se o botão não abrir, '
            "copie e cole este endereço no navegador:<br>"
            f'<span style="word-break:break-all">{html.escape(url)}</span></p>'
        )
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        f"<title>{html.escape(titulo)}</title></head>"
        '<body style="margin:0;background:#f4f4ef;font-family:Arial,Helvetica,sans-serif;color:#1b1b1b">'
        '<div style="max-width:560px;margin:0 auto;padding:24px">'
        f'<p style="margin:0 0 16px;font-weight:700;color:#1f5136">{PRODUTO}</p>'
        '<div style="background:#ffffff;border-radius:12px;padding:24px">'
        f'<h1 style="margin:0 0 16px;font-size:20px">{html.escape(titulo)}</h1>{corpo}</div>'
        f'<p style="margin:16px 0 0;font-size:12px;color:#666;line-height:1.5">{rodape}</p>'
        "</div></body></html>"
    )


RODAPE = ("Você recebeu este e-mail porque tem uma conta no Agro MRO Intelligence. "
          "Não responda: esta caixa não é lida.")


def montar(tipo: str, dados: dict[str, Any], *, url_publica: str, fuso: str) -> Conteudo:
    nome = _primeiro_nome(str(dados.get("nome", "")))
    nome_html = html.escape(nome)
    if tipo == "redefinir_senha":
        link = f"{url_publica}/redefinir-senha#token={dados['token']}"
        minutos = int(dados["minutos"])
        titulo = "Redefinir sua senha"
        texto = (
            f"Olá, {nome}.\n\n"
            "Recebemos um pedido para redefinir a senha da sua conta no Agro MRO Intelligence.\n"
            f"Abra o link abaixo para criar uma senha nova. Ele vale {minutos} minutos e funciona uma vez só:\n\n"
            f"{link}\n\n"
            "Se não foi você que pediu, ignore este e-mail: sua senha continua a mesma.\n\n"
            f"{RODAPE}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            "Recebemos um pedido para redefinir a senha da sua conta no Agro MRO Intelligence.",
            f"O link vale <strong>{minutos} minutos</strong> e funciona uma vez só.",
        ], ("Criar senha nova", link), "Se não foi você que pediu, ignore este e-mail: sua senha continua a "
           "mesma. " + RODAPE)
        return Conteudo("Redefinir sua senha do Agro MRO", texto, corpo)

    if tipo == "senha_alterada":
        quando = _quando(str(dados["quando"]), fuso)
        link = f"{url_publica}/esqueci-senha"
        titulo = "Sua senha foi alterada"
        texto = (
            f"Olá, {nome}.\n\n"
            f"A senha da sua conta no Agro MRO Intelligence foi alterada em {quando}.\n"
            "Por segurança, todos os aparelhos conectados foram desconectados.\n\n"
            f"Não foi você? Peça uma senha nova agora em {link} e avise o suporte.\n\n"
            f"{RODAPE}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            f"A senha da sua conta no Agro MRO Intelligence foi alterada em {html.escape(quando)}.",
            "Por segurança, todos os aparelhos conectados foram desconectados.",
            "<strong>Não foi você?</strong> Peça uma senha nova agora e avise o suporte.",
        ], ("Pedir senha nova", link), RODAPE)
        return Conteudo("Sua senha do Agro MRO foi alterada", texto, corpo)

    if tipo == "google_vinculado":
        quando = _quando(str(dados["quando"]), fuso)
        link = f"{url_publica}/esqueci-senha"
        titulo = "Conta Google ligada"
        texto = (
            f"Olá, {nome}.\n\n"
            f"Em {quando} sua conta no Agro MRO Intelligence foi ligada a uma conta Google com este "
            "mesmo e-mail. Daqui em diante você pode entrar com o botão \"Entrar com Google\".\n\n"
            f"Não foi você? Peça uma senha nova em {link} e avise o suporte.\n\n"
            f"{RODAPE}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            f"Em {html.escape(quando)} sua conta no Agro MRO Intelligence foi ligada a uma conta Google "
            "com este mesmo e-mail. Daqui em diante você pode entrar com o botão “Entrar com Google”.",
            "<strong>Não foi você?</strong> Peça uma senha nova e avise o suporte.",
        ], ("Pedir senha nova", link), RODAPE)
        return Conteudo("Sua conta do Agro MRO foi ligada ao Google", texto, corpo)

    raise ValueError(f"tipo de e-mail desconhecido: {tipo}")
