"""Textos dos e-mails: assunto, texto puro e HTML (os dois sempre, para todo cliente de e-mail).

Regras:
- tudo que vem de dado (nome da pessoa) passa por ``html.escape`` no HTML;
- o link de redefinição (e o de confirmar cadastro) leva o token depois de ``#`` (fragmento): o navegador não manda o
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
RODAPE_CADASTRO = ("Você recebeu este e-mail porque ele foi usado no Agro MRO Intelligence. "
                   "Não responda: esta caixa não é lida.")

RODAPE_SUPORTE = ("Você recebeu este e-mail porque abriu um chamado no Agro MRO Intelligence. "
                  "Não responda por aqui: esta caixa não é lida. Para continuar, abra a conversa.")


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

    if tipo == "confirmar_cadastro":
        link = f"{url_publica}/confirmar-cadastro#token={dados['token']}"
        horas = int(dados["horas"])
        titulo = "Confirme seu cadastro"
        texto = (
            f"Olá, {nome}.\n\n"
            "Falta um passo para começar sua demonstração do Agro MRO Intelligence.\n"
            f"Abra o link abaixo para confirmar o e-mail. Ele vale {horas} horas e funciona uma vez só:\n\n"
            f"{link}\n\n"
            "Se não foi você que se cadastrou, ignore este e-mail: nenhuma conta será criada.\n\n"
            f"{RODAPE_CADASTRO}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            "Falta um passo para começar sua demonstração do Agro MRO Intelligence.",
            f"O link vale <strong>{horas} horas</strong> e funciona uma vez só.",
        ], ("Confirmar e começar", link), "Se não foi você que se cadastrou, ignore este e-mail: nenhuma conta "
           "será criada. " + RODAPE_CADASTRO)
        return Conteudo("Confirme seu cadastro no Agro MRO", texto, corpo)

    if tipo == "conta_existente":
        entrar = f"{url_publica}/entrar"
        titulo = "Você já tem uma conta"
        texto = (
            f"Olá, {nome}.\n\n"
            "Alguém tentou criar uma conta no Agro MRO Intelligence com este e-mail, mas você já tem uma.\n"
            f"Para entrar, use {entrar}. Esqueceu a senha? Use \"Esqueci a senha\" na mesma página.\n\n"
            "Se não foi você, ignore este e-mail: nada mudou na sua conta.\n\n"
            f"{RODAPE}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            "Alguém tentou criar uma conta no Agro MRO Intelligence com este e-mail, mas você já tem uma.",
            "Esqueceu a senha? Use “Esqueci a senha” na página de entrar.",
        ], ("Entrar", entrar), "Se não foi você, ignore este e-mail: nada mudou na sua conta. " + RODAPE)
        return Conteudo("Você já tem conta no Agro MRO", texto, corpo)

    if tipo == "demo_aviso":
        quando = _quando(str(dados["apagar_em"]), fuso).split(" às ")[0]
        entrar = f"{url_publica}/entrar"
        titulo = "Sua demonstração vai ser apagada"
        texto = (
            f"Olá, {nome}.\n\n"
            f"Faz tempo que você não entra na sua demonstração. Para não guardar dados sem uso, "
            f"a demonstração e os dados dela serão apagados em {quando}.\n"
            f"Quer manter? Basta entrar uma vez: {entrar}\n\n"
            f"{RODAPE}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            f"Faz tempo que você não entra na sua demonstração. Para não guardar dados sem uso, "
            f"a demonstração e os dados dela serão apagados em <strong>{html.escape(quando)}</strong>.",
            "Quer manter? Basta entrar uma vez.",
        ], ("Entrar e manter", entrar), RODAPE)
        return Conteudo(f"Sua demonstração do Agro MRO será apagada em {quando}", texto, corpo)

    if tipo == "demo_apagada":
        cadastro = f"{url_publica}/criar-conta"
        titulo = "Sua demonstração foi apagada"
        texto = (
            f"Olá, {nome}.\n\n"
            f"Sua demonstração ficou 180 dias sem acesso e foi apagada com a sua conta e todos os dados, "
            "como avisamos.\n"
            f"Quando quiser, é só criar uma conta nova: {cadastro}\n\n"
            f"{RODAPE_CADASTRO}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            "Sua demonstração ficou 180 dias sem acesso e foi apagada com a sua conta e todos os dados, "
            "como avisamos.",
            "Quando quiser, é só criar uma conta nova.",
        ], ("Criar conta", cadastro), RODAPE_CADASTRO)
        return Conteudo("Sua demonstração do Agro MRO foi apagada", texto, corpo)

    if tipo == "confirmar_email":
        link = f"{url_publica}/confirmar-email#token={dados['token']}"
        horas = int(dados["horas"])
        titulo = "Confirme seu e-mail novo"
        texto = (
            f"Olá, {nome}.\n\n"
            "Você pediu para trocar o e-mail de acesso da sua conta no Agro MRO Intelligence para este.\n"
            f"Abra o link abaixo para confirmar. Ele vale {horas} horas e funciona uma vez só:\n\n"
            f"{link}\n\n"
            "Até confirmar, o e-mail antigo continua valendo. Se não foi você, ignore este e-mail.\n\n"
            f"{RODAPE_CADASTRO}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            "Você pediu para trocar o e-mail de acesso da sua conta no Agro MRO Intelligence para este.",
            f"O link vale <strong>{horas} horas</strong> e funciona uma vez só. Até confirmar, o e-mail antigo "
            "continua valendo.",
        ], ("Confirmar e-mail novo", link), "Se não foi você, ignore este e-mail. " + RODAPE_CADASTRO)
        return Conteudo("Confirme seu e-mail novo no Agro MRO", texto, corpo)

    if tipo == "email_alterado":
        quando = _quando(str(dados["quando"]), fuso)
        novo = str(dados.get("novo_mascarado", ""))
        titulo = "Seu e-mail de acesso mudou"
        texto = (
            f"Olá, {nome}.\n\n"
            f"Em {quando} o e-mail de acesso da sua conta no Agro MRO Intelligence passou a ser {novo}.\n"
            "Daqui em diante, entre com o e-mail novo. Se você usava \"Entrar com Google\", use o Google "
            "do e-mail novo.\n\n"
            "Não foi você? Avise o suporte agora.\n\n"
            f"{RODAPE}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            f"Em {html.escape(quando)} o e-mail de acesso da sua conta no Agro MRO Intelligence passou a ser "
            f"<strong>{html.escape(novo)}</strong>. Daqui em diante, entre com o e-mail novo. Se você usava "
            "“Entrar com Google”, use o Google do e-mail novo.",
            "<strong>Não foi você?</strong> Avise o suporte agora.",
        ], None, RODAPE)
        return Conteudo("Seu e-mail de acesso ao Agro MRO mudou", texto, corpo)

    if tipo == "exclusao_pedida":
        apagar_em = _quando(str(dados["apagar_em"]), fuso).split(" às ")[0]
        titulo = "Sua conta será apagada"
        texto = (
            f"Olá, {nome}.\n\n"
            "Recebemos o pedido para excluir a sua conta no Agro MRO Intelligence. Ela já está bloqueada.\n"
            f"Em {apagar_em} apagaremos a conta, com todos os dados. As cópias de segurança somem "
            "em até 45 dias.\n\n"
            "Mudou de ideia ou não foi você? Fale com o suporte antes dessa data.\n\n"
            f"{RODAPE}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            "Recebemos o pedido para excluir a sua conta no Agro MRO Intelligence. Ela já está bloqueada.",
            f"Em <strong>{html.escape(apagar_em)}</strong> apagaremos a conta, com todos os dados. "
            "As cópias de segurança somem em até 45 dias.",
            "<strong>Mudou de ideia ou não foi você?</strong> Fale com o suporte antes dessa data.",
        ], None, RODAPE)
        return Conteudo("Sua conta do Agro MRO será apagada", texto, corpo)

    if tipo == "conta_apagada":
        titulo = "Sua conta foi apagada"
        texto = (
            f"Olá, {nome}.\n\n"
            "Como você pediu, a sua conta no Agro MRO Intelligence foi apagada, com todos os "
            "dados. As cópias de segurança somem em até 45 dias.\n\n"
            f"{RODAPE_CADASTRO}\n"
        )
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            "Como você pediu, a sua conta no Agro MRO Intelligence foi apagada, com todos os "
            "dados. As cópias de segurança somem em até 45 dias.",
        ], None, RODAPE_CADASTRO)
        return Conteudo("Sua conta do Agro MRO foi apagada", texto, corpo)

    if tipo == "suporte_equipe":
        numero = int(dados["chamado"])
        assunto = str(dados["assunto"])
        titulo = f"Chamado {numero} aberto" if dados["novo"] else f"Mensagem nova no chamado {numero}"
        rodape = "Aviso interno da equipe Agro MRO. Não responda: esta caixa não é lida."
        link = f"{url_publica}/admin/chamados/{numero}"
        texto = f"{titulo}. Assunto: {assunto}.\n\nPara ler e responder: {link}\n\n{rodape}\n"
        corpo = _html(titulo, [f"Assunto: <strong>{html.escape(assunto)}</strong>."],
                      ("Abrir no painel", link), rodape)
        return Conteudo(f"[Suporte] {titulo}", texto, corpo)

    if tipo == "suporte_resposta":
        link = f"{url_publica}/app/suporte?chamado={int(dados['chamado'])}"
        chamado, resposta = str(dados["titulo"]), str(dados["texto"])
        titulo = "Respondemos seu chamado"
        texto = (f"Olá, {nome}.\n\nSobre o chamado \"{chamado}\":\n\n{resposta}\n\n"
                 f"Para continuar a conversa: {link}\n\n{RODAPE_SUPORTE}\n")
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            f"Sobre o chamado <strong>{html.escape(chamado)}</strong>:",
            html.escape(resposta).replace("\n", "<br>"),
        ], ("Abrir a conversa", link), RODAPE_SUPORTE)
        return Conteudo(f"Suporte Agro MRO: resposta do chamado {int(dados['chamado'])}", texto, corpo)

    if tipo == "painel_acesso":
        link = f"{url_publica}/admin/confirmar#token={dados['token']}"
        minutos = int(dados["minutos"])
        quando = _quando(str(dados["quando"]), fuso)
        titulo = "Abrir o painel da equipe"
        alerta = ("Se não foi você, alguém tem a sua senha: não abra o link e troque a senha agora em "
                  f"{url_publica}/esqueci-senha.")
        texto = (f"Olá, {nome}.\n\nPediram acesso ao painel da equipe com a sua conta em {quando}.\n"
                 f"Abra o link no mesmo navegador em que você pediu. Ele vale {minutos} minutos e funciona uma "
                 f"vez só:\n\n{link}\n\n{alerta}\n")
        corpo = _html(titulo, [
            f"Olá, {nome_html}.",
            f"Pediram acesso ao painel da equipe com a sua conta em {html.escape(quando)}.",
            f"Abra o link <strong>no mesmo navegador</strong> em que você pediu. Ele vale {minutos} minutos e "
            "funciona uma vez só.",
        ], ("Abrir o painel", link), html.escape(alerta))
        return Conteudo("Abrir o painel da equipe Agro MRO", texto, corpo)

    raise ValueError(f"tipo de e-mail desconhecido: {tipo}")
