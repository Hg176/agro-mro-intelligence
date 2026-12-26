"""Comandos de operação de usuários (rodar a partir de backend/):

    python -m app.cli criar-usuario --email E --nome "Nome" (--espaco-novo "Nome" --plano P | --workspace-id N) \\
        --papel dono|analista|leitura --senha-stdin
    python -m app.cli adicionar-membro --email E --workspace-id N --papel dono|analista|leitura
    python -m app.cli desativar-usuario --email E          (também revoga as sessões)
    python -m app.cli criar-espaco --nome "Nome" --plano demonstracao|ativo|somente_leitura
    python -m app.cli trocar-senha --email E --senha-stdin  (também encerra todas as sessões e
                                                              põe o aviso "senha alterada" na fila)
    python -m app.cli desligar-google --email E            (desfaz a ligação com a conta Google)
    python -m app.cli fila-email                            (quantos e-mails em cada estado)
    python -m app.cli limpar-demos                          (avisa e apaga demonstrações paradas há
                                                              180 dias e apaga as contas com exclusão
                                                              pedida há 15 dias; 1 vez por dia na VPS)
    python -m app.cli cancelar-exclusao --email E           (desbloqueia a conta antes dos 15 dias)
    python -m app.cli desbloquear-conta --workspace-id N    (tira o bloqueio por estorno no pagamento)
    python -m app.cli limpar-fotos-orfas [--apagar] [--idade-minima MIN]
                                                            (fotos sem registro no banco, no disco ou
                                                              no R2; roda 1 vez por semana na VPS)
    python -m app.cli migrar-fotos-r2 [--apagar-do-disco]   (copia as fotos do disco para o R2;
                                                              docs/operacao/fotos-r2.md)
    python -m app.cli uso-armazenamento                     (uso da cota: total e os 10 maiores)
    python -m app.cli publicar-novidade --titulo "T" --texto "Texto" [--link /app/... | https://...]
                                                            (novidade do Agro MRO no sino de todas as
                                                              pessoas, por 180 dias)
    python -m app.cli listar-novidades                      (as publicadas, com o id)
    python -m app.cli remover-novidade --id N               (tira do sino de todos)
    python -m app.cli listar-chamados [--todos]             (suporte: os que esperam resposta, com o id)
    python -m app.cli ver-chamado --id N                    (a conversa inteira)
    python -m app.cli responder-chamado --id N --texto "T"  (ou --texto-stdin; avisa a pessoa no sino e
                                                              por e-mail; docs/operacao/suporte.md)
    python -m app.cli resolver-chamado --id N               (fecha sem escrever)
    python -m app.cli marcar-equipe --email E               (libera o painel /admin para a pessoa; ela
                                                              confirma pelo link enviado ao e-mail)
    python -m app.cli desmarcar-equipe --email E            (tira o acesso ao painel, na hora)
    python -m app.cli listar-equipe                         (quem abre o painel;
                                                              docs/operacao/painel-admin.md)
    python -m app.cli consultar-acessos --email E --responsavel "Nome" --motivo "Processo nº..." \\
        [--de AAAA-MM-DD] [--ate AAAA-MM-DD]                (registros de acesso de uma conta, em CSV; só com
                                                              ordem judicial; a consulta fica anotada;
                                                              docs/operacao/registros-acesso.md)
    python -m app.cli apagar-espaco --workspace-id N --confirmar-nome "Nome exato"
                                                            (apaga o espaço inteiro, sem volta e sem
                                                              e-mail; ex.: espaços de teste)

Não existe comando de remover membro: a assinatura é por CPF e cada espaço é da própria pessoa
(decisão do Hugo, 02/12/2026).

A senha vem SÓ do stdin (--senha-stdin): o getpass não funciona bem no Git Bash (mintty). No Git
Bash, sem a senha aparecer na tela nem ficar no histórico:

    read -rs SENHA; printf '%s' "$SENHA" | python -m app.cli criar-usuario ... --senha-stdin; unset SENHA

Usa DATABASE_URL (papel agro_app), como a API. Nunca imprime a senha nem o hash.
Veja docs/operacao/usuarios.md.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta
from typing import TextIO

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import senhas
from app.core.permissoes import ESTADOS_PLANO, PAPEIS

# Bloqueado só vem do webhook (estorno); a CLI não cria espaço bloqueado.
ESTADOS_DA_CLI = tuple(e for e in ESTADOS_PLANO if e != "bloqueado")
from app.correio import fila
from app.models import User, Workspace, WorkspaceMember
from app.services.autenticacao import agora_utc, hash_email, normalizar_email, revogar_todas_do_usuario


class ErroDoComando(Exception):
    """Erro para o operador (mensagem curta, sem senha)."""


def _ler_senha(entrada: TextIO) -> str:
    senha = entrada.read()
    # printf '%s' não põe quebra de linha; echo põe. Tira só a quebra final.
    if senha.endswith("\r\n"):
        senha = senha[:-2]
    elif senha.endswith("\n"):
        senha = senha[:-1]
    try:
        senhas.validar(senha)
    except senhas.SenhaInvalida as exc:
        raise ErroDoComando(str(exc)) from None
    return senha


def _usuario(db: Session, email: str) -> User:
    usuario = db.scalar(select(User).where(func.lower(User.email) == normalizar_email(email)))
    if usuario is None:
        raise ErroDoComando("Usuário não encontrado.")
    return usuario


def _workspace(db: Session, workspace_id: int) -> Workspace:
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise ErroDoComando(f"Espaço {workspace_id} não encontrado.")
    return ws


def _vincular(db: Session, ws: Workspace, usuario: User, papel: str) -> None:
    existe = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws.id,
                                                     WorkspaceMember.user_id == usuario.id))
    if existe is not None:
        raise ErroDoComando(f"O usuário já é membro do espaço {ws.id} (papel {existe.role}).")
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=usuario.id, role=papel))


def criar_usuario(db: Session, args: argparse.Namespace, entrada: TextIO) -> str:
    if not args.senha_stdin:
        raise ErroDoComando("Passe a senha pelo stdin com --senha-stdin (veja docs/operacao/usuarios.md).")
    senha = _ler_senha(entrada)
    email = args.email.strip()
    if "@" not in email or any(c.isspace() for c in email):
        raise ErroDoComando("E-mail inválido.")
    if db.scalar(select(User.id).where(func.lower(User.email) == normalizar_email(email))) is not None:
        raise ErroDoComando("Já existe um usuário com esse e-mail.")
    if args.espaco_novo:
        ws = Workspace(name=args.espaco_novo.strip(), plan_state=args.plano)
        db.add(ws)
        db.flush()
    else:
        ws = _workspace(db, args.workspace_id)
    usuario = User(email=email, name=args.nome.strip(), password_hash=senhas.gerar_hash(senha), is_active=True)
    db.add(usuario)
    db.flush()
    _vincular(db, ws, usuario, args.papel)
    return f"Usuário criado: id {usuario.id}, membro do espaço {ws.id} ({ws.name}) como {args.papel}."


def adicionar_membro(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    usuario = _usuario(db, args.email)
    ws = _workspace(db, args.workspace_id)
    _vincular(db, ws, usuario, args.papel)
    return f"Usuário {usuario.id} agora é membro do espaço {ws.id} ({ws.name}) como {args.papel}."


def criar_espaco(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    nome = args.nome.strip()
    if not nome or len(nome) > 120:
        raise ErroDoComando("O nome do espaço precisa ter de 1 a 120 caracteres.")
    ws = Workspace(name=nome, plan_state=args.plano)
    db.add(ws)
    db.flush()
    return f"Espaço criado: id {ws.id} ({ws.name}), plano {ws.plan_state}."


def trocar_senha(db: Session, args: argparse.Namespace, entrada: TextIO) -> str:
    if not args.senha_stdin:
        raise ErroDoComando("Passe a senha pelo stdin com --senha-stdin (veja docs/operacao/usuarios.md).")
    usuario = _usuario(db, args.email)
    senha = _ler_senha(entrada)
    usuario.password_hash = senhas.gerar_hash(senha)
    # Quem tinha a senha antiga não fica com sessão aberta (inclusive em outro aparelho).
    agora = agora_utc()
    revogadas = revogar_todas_do_usuario(db, usuario.id, agora=agora)
    # Aviso para a pessoa (se a fila estiver desligada, vence em 1 dia sem enviar).
    fila.enfileirar(db, tipo="senha_alterada", para=usuario.email, user_id=usuario.id, agora=agora,
                    dados={"nome": usuario.name, "quando": agora.isoformat()},
                    chave=f"senha_alterada:cli:{usuario.id}:{agora.isoformat()}", expira_em=agora + timedelta(days=1))
    return f"Senha trocada; {revogadas} sessões encerradas."


def desligar_google(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    usuario = _usuario(db, args.email)
    if usuario.google_sub is None:
        raise ErroDoComando("Este usuário não tem conta Google ligada.")
    usuario.google_sub = None
    revogadas = revogar_todas_do_usuario(db, usuario.id, agora=agora_utc())
    return f"Conta Google desligada do usuário {usuario.id}; {revogadas} sessão(ões) encerrada(s)."


def fila_email(db: Session, _args: argparse.Namespace, _entrada: TextIO) -> str:
    totais = fila.resumo(db)
    if not totais:
        return "Fila de e-mail vazia."
    ordem = ("pendente", "enviando", "enviado", "falhou", "expirado")
    return "Fila de e-mail: " + ", ".join(f"{estado} {totais.get(estado, 0)}" for estado in ordem)


def limpar_demos(db: Session, _args: argparse.Namespace, _entrada: TextIO) -> str:
    import os
    from pathlib import Path

    from app.services import demonstracao

    pasta = os.environ.get("UPLOAD_DIR", "").strip()
    if not pasta or not Path(pasta).is_dir():
        raise ErroDoComando("UPLOAD_DIR não está definido ou não é uma pasta.")
    fotos_r2 = None
    if os.environ.get("FOTOS_ARMAZENAMENTO", "").strip() == "r2":
        from app.core.config import load_settings
        from app.services import imagens_material

        fotos_r2 = imagens_material.armazenamento_fotos(load_settings())
    motor = db.get_bind()
    db.rollback()
    from app.services import conta

    agora = agora_utc()
    r = demonstracao.limpar_demonstracoes(lambda: Session(motor), Path(pasta), agora=agora, fotos_r2=fotos_r2)
    x = conta.apagar_contas_excluidas(lambda: Session(motor), Path(pasta), agora=agora, fotos_r2=fotos_r2)
    from app.services import autenticacao, cobranca, equipe, notificacoes, registros_acesso, uso

    with Session(motor) as s2:
        encerradas = cobranca.encerrar_periodos_pagos(s2, hoje=_hoje_local(agora))
        vencidos = cobranca.apagar_pagamentos_vencidos(s2, hoje=_hoje_local(agora))
        s2.commit()
    with Session(motor) as s3:
        sino = notificacoes.rotina_diaria(s3, hoje=_hoje_local(agora), agora=agora)
        registros = equipe.apagar_antigos(s3, agora=agora)
        s3.commit()
    with Session(motor) as s4:
        acessos = registros_acesso.apagar_antigos(s4, agora=agora)
        contagens = uso.apagar_antigos(s4, hoje=_hoje_local(agora))
        sessoes = autenticacao.apagar_sessoes_encerradas(s4, agora=agora)
        s4.commit()
    texto = (f"Demonstrações: {r.avisos} aviso(s) na fila, {len(r.apagados)} apagada(s), "
             f"{r.contas_apagadas} conta(s) apagada(s). "
             f"Exclusões pedidas: {x.contas} conta(s) apagada(s), {len(x.espacos)} espaço(s). "
             f"Assinaturas canceladas que passaram a somente leitura: {encerradas}. "
             f"Registros de pagamento com mais de 5 anos apagados: {vencidos}. "
             f"Sino: {sino.vencimentos} aviso(s) de vencimento, {sino.apagadas} aviso(s) antigo(s) apagado(s). "
             f"Painel: {registros} registro(s) de acesso com mais de 1 ano apagado(s). "
             f"Registros de acesso com mais de 6 meses apagados: {acessos}. "
             f"Contagens de uso com mais de 13 meses apagadas: {contagens}. "
             f"Sessões encerradas há mais de {autenticacao.GUARDAR_ENCERRADAS.days} dias apagadas: {sessoes}.")
    if r.falhas or x.falhas:
        raise ErroDoComando(f"{texto} {r.falhas + x.falhas} falha(s): veja o log.")
    return texto


def cancelar_exclusao(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import conta

    usuario = _usuario(db, args.email)
    if not conta.cancelar_exclusao(db, usuario.id):
        raise ErroDoComando(f"O usuário {usuario.id} não tem exclusão pedida.")
    return f"Exclusão do usuário {usuario.id} cancelada; a conta voltou a entrar."


def _hoje_local(agora):  # noqa: ANN001, ANN202
    import os
    from zoneinfo import ZoneInfo

    return agora.astimezone(ZoneInfo(os.environ.get("APP_DISPLAY_TIMEZONE", "").strip() or "America/Cuiaba")).date()


def desbloquear_conta(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    """Tira o bloqueio por estorno/contestação (CONTEXTO §16.1) e recalcula pelo que foi pago."""
    from app.services import cobranca

    novo = cobranca.desbloquear(db, args.workspace_id, hoje=_hoje_local(agora_utc()))
    if novo is None:
        raise ErroDoComando(f"O espaço {args.workspace_id} não existe ou não está bloqueado.")
    db.commit()
    return f"Espaço {args.workspace_id} desbloqueado: plano agora {novo}."


def apagar_espaco(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    """Apaga um espaço inteiro (dados, cargas, fila, planilhas e fotos no disco). Contas que só
    eram membros dele são apagadas junto; quem tem outro espaço fica. Sem e-mail de aviso."""
    from app.services import demonstracao

    settings = _settings()
    if settings.FOTOS_ARMAZENAMENTO == "r2":
        raise ErroDoComando("Com FOTOS_ARMAZENAMENTO=r2 as fotos ficariam no bucket; este comando é só para "
                            "fotos no disco. Nada foi apagado.")
    ws = db.scalar(select(Workspace).where(Workspace.id == args.workspace_id).with_for_update())
    if ws is None:
        raise ErroDoComando(f"Espaço {args.workspace_id} não encontrado.")
    if ws.name != args.confirmar_nome:
        raise ErroDoComando(f"Para confirmar, passe --confirmar-nome com o nome exato do espaço {ws.id}. "
                            "Nada foi apagado.")
    nome = ws.name
    contas = demonstracao.apagar_espaco(db, settings.UPLOAD_DIR, ws, agora=agora_utc(), avisar=False,
                                         registrar=False)
    db.commit()
    demonstracao.apagar_arquivos(settings.UPLOAD_DIR, args.workspace_id)
    return f"Espaço {args.workspace_id} ({nome}) apagado; {contas} conta(s) sem outro espaço apagada(s)."


def publicar_novidade(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import notificacoes

    try:
        n = notificacoes.publicar_novidade(db, titulo=args.titulo, texto=args.texto, link=args.link, agora=agora_utc())
    except notificacoes.EntradaInvalida as exc:
        raise ErroDoComando(f"{exc} Nada foi publicado.") from None
    return f"Novidade {n.id} publicada no sino de todas as pessoas: {n.title}"


def listar_novidades(db: Session, _args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import notificacoes

    lista = notificacoes.listar_novidades_publicadas(db)
    if not lista:
        return "Nenhuma novidade publicada."
    return "\n".join(f"{n.id}  {n.published_at:%Y-%m-%d %H:%M} UTC  {n.title}" for n in lista)


def remover_novidade(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import notificacoes

    try:
        n = notificacoes.remover_novidade(db, args.id, agora=agora_utc())
    except notificacoes.NaoEncontrada as exc:
        raise ErroDoComando(str(exc)) from None
    return f"Novidade {n.id} removida do sino: {n.title}"


def marcar_equipe(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import equipe

    usuario = _usuario(db, args.email)
    if not usuario.is_active:
        raise ErroDoComando("Esta conta está desativada.")
    if not equipe.marcar(db, usuario):
        raise ErroDoComando(f"O usuário {usuario.id} já é da equipe.")
    return (f"Usuário {usuario.id} ({usuario.name}) agora é da equipe. O painel fica em /admin e pede "
            "a confirmação pelo e-mail da conta.")


def desmarcar_equipe(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import equipe

    usuario = _usuario(db, args.email)
    if not equipe.desmarcar(db, usuario, agora=agora_utc()):
        raise ErroDoComando(f"O usuário {usuario.id} não é da equipe.")
    return f"Usuário {usuario.id} ({usuario.name}) saiu da equipe; o painel já não abre para essa conta."


def listar_equipe(db: Session, _args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import equipe

    pessoas = equipe.listar(db)
    if not pessoas:
        return "Ninguém está marcado como equipe."
    return "\n".join(f"{u.id}  {u.email}  {u.name}" + ("" if u.is_active else "  (conta desativada)")
                     for u in pessoas)


def _limpo(texto: str) -> str:
    """Texto escrito por cliente, sem caractere de controle: não pode mexer no terminal de quem lê."""
    return "".join(c if c == "\n" or c.isprintable() else "?" for c in texto)


def listar_chamados(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import suporte

    lista = suporte.listar_da_equipe(db, todos=args.todos)
    if not lista:
        return "Nenhum chamado." if args.todos else "Nenhum chamado esperando resposta."
    return "\n".join(f"{t.id}  {t.waiting_since or t.updated_at:%Y-%m-%d %H:%M} UTC  {t.status}  [{suporte.ROTULOS[t.topic]}]  "
                     f"{_limpo(t.title)}  ({_limpo(u.name)})" for t, u in lista)


def ver_chamado(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import suporte

    try:
        t, pessoa, mensagens = suporte.ler_da_equipe(db, args.id)
    except suporte.NaoEncontrado:
        raise ErroDoComando(f"Chamado {args.id} não encontrado.") from None
    partes = [f"Chamado {t.id} ({t.status})  [{suporte.ROTULOS[t.topic]}]  {_limpo(t.title)}",
              f"{_limpo(pessoa.name)} <{_limpo(pessoa.email)}>, espaço {t.workspace_id}"]
    partes += [f"\n--- {m.author}, {m.created_at:%Y-%m-%d %H:%M} UTC ---\n{_limpo(m.body)}" for m in mensagens]
    return "\n".join(partes)


def responder_chamado(db: Session, args: argparse.Namespace, entrada: TextIO) -> str:
    from app.services import suporte

    por_email = _settings().EMAIL_ATIVO
    try:
        t = suporte.responder(db, args.id, texto=entrada.read() if args.texto_stdin else args.texto,
                              por_email=por_email, agora=agora_utc())
    except suporte.NaoEncontrado:
        raise ErroDoComando(f"Chamado {args.id} não encontrado.") from None
    except suporte.EntradaInvalida as exc:
        raise ErroDoComando(f"{exc} Nada foi enviado.") from None
    return f"Resposta gravada no chamado {t.id}. Aviso: sino" + (" e e-mail." if por_email else " (e-mail desligado).")


def resolver_chamado(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import suporte

    try:
        t = suporte.resolver_pela_equipe(db, args.id, agora=agora_utc())
    except suporte.NaoEncontrado:
        raise ErroDoComando(f"Chamado {args.id} não encontrado.") from None
    return f"Chamado {t.id} resolvido."


def _settings():  # noqa: ANN202
    from app.core.config import ConfigError, load_settings

    try:
        return load_settings()
    except ConfigError as exc:
        raise ErroDoComando(str(exc)) from None


def limpar_fotos_orfas(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.models import MaterialImage
    from app.services import imagens_material as fotos
    from app.services.objetos_r2 import FalhaR2

    settings = _settings()
    chaves: set[str] = set()
    for chave, mini in db.execute(select(MaterialImage.storage_key, MaterialImage.thumb_key)):
        chaves.update((chave, mini))  # todas as chaves de todos os espaços: a pasta/bucket é um só
    db.rollback()
    idade = args.idade_minima * 60
    linhas: list[str] = []
    try:
        if settings.FOTOS_ARMAZENAMENTO == "r2":
            cliente = fotos.cliente_r2(settings)
            orfaos = fotos.objetos_orfaos(cliente, chaves, idade_minima_s=idade)
            for chave in orfaos:
                if args.apagar:
                    cliente.apagar(chave)
                linhas.append(f"{'apagado' if args.apagar else 'órfão'} (R2): {chave}")
        else:
            orfaos = fotos.arquivos_orfaos(settings.UPLOAD_DIR, chaves, idade_minima_s=idade)
            for caminho in orfaos:
                relativo = caminho.relative_to(settings.UPLOAD_DIR).as_posix()
                if args.apagar:
                    caminho.unlink(missing_ok=True)
                linhas.append(f"{'apagado' if args.apagar else 'órfão'}: {relativo}")
    except FalhaR2 as exc:
        raise ErroDoComando(str(exc)) from None
    acao = "apagado(s)" if args.apagar else "encontrado(s) (use --apagar para remover)"
    linhas.append(f"{len(orfaos)} arquivo(s) de foto órfão(s) {acao}.")
    return "\n".join(linhas)


def limpar_importacoes(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    """Planilhas recusadas na leitura há mais de N dias (IMPORTACAO_RECUSADOS_DIAS ou --dias)."""
    from app.services import importacao
    from app.services.imagens_material import Armazenamento

    settings = _settings()
    dias = args.dias if args.dias is not None else settings.IMPORTACAO_RECUSADOS_DIAS
    if dias <= 0:
        return ("Limpeza desligada (IMPORTACAO_RECUSADOS_DIAS=0). Defina o prazo no .env ou use --dias N.")
    lista = importacao.limpar_recusados(db, Armazenamento(settings.UPLOAD_DIR), dias, apagar=args.apagar)
    linhas = [f"{'apagado' if args.apagar else 'recusado'}: arquivo {a['arquivo_id']} espaço {a['workspace_id']} "
              f"{a['tamanho_bytes']} bytes, enviado em {a['enviado_em']}" for a in lista]
    total = sum(a["tamanho_bytes"] for a in lista)
    acao = "apagado(s)" if args.apagar else "encontrado(s) (use --apagar para remover)"
    linhas.append(f"{len(lista)} arquivo(s) recusado(s) há mais de {dias} dia(s), {total} bytes, {acao}.")
    return "\n".join(linhas)


def _dia(valor: str) -> datetime:
    try:
        return datetime.strptime(valor, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        raise argparse.ArgumentTypeError("use AAAA-MM-DD") from None


def consultar_acessos(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    """CSV na saída. O main grava o inventário (commit) ANTES de imprimir."""
    from app.services import registros_acesso

    responsavel, motivo = " ".join(args.responsavel.split()), " ".join(args.motivo.split())
    if not 2 <= len(responsavel) <= 120 or not 5 <= len(motivo) <= 500:
        raise ErroDoComando("Diga quem consulta (2 a 120 letras) e o motivo (5 a 500), ex.: o número do processo.")
    ate = args.ate + timedelta(days=1) if args.ate else None
    if args.de and ate and args.de >= ate:
        raise ErroDoComando("O período está invertido: --de vem depois de --ate.")
    linhas = registros_acesso.consultar(db, email=args.email, responsavel=responsavel, motivo=motivo, de=args.de,
                                        ate=ate, agora=agora_utc())
    pedido = hash_email(args.email)
    saida = ["conta;sessao;email_confere;ip;porta;primeiro_uso_utc;ultimo_uso_utc"]
    saida += [f"{r.user_ref};{r.session_ref};{'sim' if r.email_hash == pedido else 'nao'};{r.ip};"
              f"{r.port if r.port is not None else ''};{r.first_at.isoformat()};{r.last_at.isoformat()}"
              for r in linhas]
    return "\n".join(saida)


def migrar_fotos_r2(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    """Copia cada foto (completa e miniatura) do disco para o R2, com a MESMA chave.

    Idempotente: o que já está no R2 é pulado. Pode rodar antes de trocar FOTOS_ARMAZENAMENTO
    (com as credenciais R2_FOTOS_* no .env) e de novo depois, para pegar o que entrou no meio.
    --apagar-do-disco só com FOTOS_ARMAZENAMENTO=r2 já ligado, e só apaga o que está no R2.
    """
    from app.models import MaterialImage
    from app.services import imagens_material as fotos
    from app.services.objetos_r2 import FalhaR2

    settings = _settings()
    if not (settings.R2_FOTOS_CONTA and settings.R2_FOTOS_CHAVE_ID and settings.R2_FOTOS_CHAVE_SECRETA):
        raise ErroDoComando("Preencha R2_FOTOS_CONTA, R2_FOTOS_CHAVE_ID e R2_FOTOS_CHAVE_SECRETA no .env.")
    if args.apagar_do_disco and settings.FOTOS_ARMAZENAMENTO != "r2":
        raise ErroDoComando("--apagar-do-disco só depois de ligar FOTOS_ARMAZENAMENTO=r2 (e reiniciar a API).")
    cliente = fotos.cliente_r2(settings)
    disco = fotos.Armazenamento(settings.UPLOAD_DIR)
    chaves = [c for linha in db.execute(select(MaterialImage.storage_key, MaterialImage.thumb_key)
                                        .order_by(MaterialImage.id)) for c in linha]
    db.rollback()
    copiadas = ja_estavam = sem_arquivo = apagadas = 0
    try:
        for chave in chaves:
            local = disco.caminho(chave)
            if cliente.existe(chave):
                ja_estavam += 1
            elif local.is_file():
                cliente.gravar(chave, local.read_bytes(), tipo=fotos.MIME_GRAVADO, cache=fotos.CACHE_OBJETO)
                copiadas += 1
            else:
                sem_arquivo += 1
                continue
            if args.apagar_do_disco and local.is_file():
                local.unlink()
                apagadas += 1
    except FalhaR2 as exc:
        raise ErroDoComando(f"{exc}. Copiadas até aqui: {copiadas}. Rode de novo: o que já foi é pulado.") from None
    texto = (f"Fotos no R2: {copiadas} arquivo(s) copiado(s), {ja_estavam} já estavam lá, "
             f"{sem_arquivo} sem arquivo no disco.")
    if args.apagar_do_disco:
        texto += f" {apagadas} apagado(s) do disco."
    return texto


def uso_armazenamento(db: Session, _args: argparse.Namespace, _entrada: TextIO) -> str:
    from app.services import cota

    settings = _settings()
    espacos = list(db.execute(select(Workspace.id, Workspace.name, Workspace.plan_state).order_by(Workspace.id)))
    usos = sorted(((cota.uso_bytes(db, wid), wid, nome, plano) for wid, nome, plano in espacos), reverse=True)
    db.rollback()
    total = sum(u for u, *_ in usos)
    linhas = [f"Total: {cota.texto_tamanho(total)} em {len(usos)} espaço(s). "
              f"Fotos em: {settings.FOTOS_ARMAZENAMENTO}."]
    for uso, wid, _nome, plano in usos[:10]:
        limite = cota.limite_bytes(settings, plano)
        linhas.append(f"  espaço {wid} ({plano}): {cota.texto_tamanho(uso)} de {cota.texto_tamanho(limite)} "
                      f"({min(100, uso * 100 // limite)}%)")
    return "\n".join(linhas)


def desativar_usuario(db: Session, args: argparse.Namespace, _entrada: TextIO) -> str:
    usuario = _usuario(db, args.email)
    usuario.is_active = False
    revogadas = revogar_todas_do_usuario(db, usuario.id, agora=agora_utc())
    return f"Usuário {usuario.id} desativado; {revogadas} sessão(ões) encerrada(s)."


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.cli", description="Usuários do Agro MRO Intelligence.")
    sub = p.add_subparsers(dest="comando", required=True)

    c = sub.add_parser("criar-usuario", help="cria um usuário e o vincula a um espaço")
    c.add_argument("--email", required=True)
    c.add_argument("--nome", required=True)
    destino = c.add_mutually_exclusive_group(required=True)
    destino.add_argument("--espaco-novo", metavar="NOME", help="cria um espaço novo com este nome")
    destino.add_argument("--workspace-id", type=int, help="espaço que já existe")
    c.add_argument("--plano", choices=ESTADOS_DA_CLI, help="estado do plano do espaço novo")
    c.add_argument("--papel", choices=PAPEIS, required=True)
    c.add_argument("--senha-stdin", action="store_true", help="lê a senha do stdin (obrigatório)")
    c.set_defaults(funcao=criar_usuario)

    m = sub.add_parser("adicionar-membro", help="vincula um usuário a outro espaço")
    m.add_argument("--email", required=True)
    m.add_argument("--workspace-id", type=int, required=True)
    m.add_argument("--papel", choices=PAPEIS, required=True)
    m.set_defaults(funcao=adicionar_membro)

    e = sub.add_parser("criar-espaco", help="cria um espaço (workspace) sem membros")
    e.add_argument("--nome", required=True)
    e.add_argument("--plano", choices=ESTADOS_DA_CLI, required=True, help="estado do plano (sem padrão)")
    e.set_defaults(funcao=criar_espaco)

    t = sub.add_parser("trocar-senha", help="troca a senha e encerra todas as sessões do usuário")
    t.add_argument("--email", required=True)
    t.add_argument("--senha-stdin", action="store_true", help="lê a senha nova do stdin (obrigatório)")
    t.set_defaults(funcao=trocar_senha)

    d = sub.add_parser("desativar-usuario", help="desativa o usuário e encerra as sessões")
    d.add_argument("--email", required=True)
    d.set_defaults(funcao=desativar_usuario)

    g = sub.add_parser("desligar-google", help="desfaz a ligação com a conta Google e encerra as sessões")
    g.add_argument("--email", required=True)
    g.set_defaults(funcao=desligar_google)

    f = sub.add_parser("fila-email", help="mostra quantos e-mails há em cada estado da fila")
    f.set_defaults(funcao=fila_email)

    lim = sub.add_parser("limpar-demos", help="avisa e apaga demonstrações sem acesso há 180 dias")
    lim.set_defaults(funcao=limpar_demos)

    db_ = sub.add_parser("desbloquear-conta", help="tira o bloqueio por estorno e recalcula o plano")
    db_.add_argument("--workspace-id", type=int, required=True)
    db_.set_defaults(funcao=desbloquear_conta)

    cx = sub.add_parser("cancelar-exclusao", help="desfaz um pedido de exclusão de conta (antes dos 15 dias)")
    cx.add_argument("--email", required=True)
    cx.set_defaults(funcao=cancelar_exclusao)

    o = sub.add_parser("limpar-fotos-orfas", help="lista (ou apaga) fotos sem registro no banco")
    o.add_argument("--apagar", action="store_true", help="apaga os órfãos (sem isso, só lista)")
    o.add_argument("--idade-minima", type=float, default=60,
                   help="minutos (padrão 60: protege envios em andamento)")
    o.set_defaults(funcao=limpar_fotos_orfas)

    li = sub.add_parser("limpar-importacoes", help="lista (ou apaga) planilhas recusadas na leitura há mais de N dias")
    li.add_argument("--apagar", action="store_true", help="apaga arquivo e registro (sem isso, só lista)")
    li.add_argument("--dias", type=int, default=None, help="prazo em dias (padrão: IMPORTACAO_RECUSADOS_DIAS)")
    li.set_defaults(funcao=limpar_importacoes)

    ac = sub.add_parser("consultar-acessos", help="registros de acesso de uma conta (só com ordem judicial)")
    ac.add_argument("--email", required=True)
    ac.add_argument("--responsavel", required=True, help="nome de quem está consultando")
    ac.add_argument("--motivo", required=True, help="ex.: número do processo")
    ac.add_argument("--de", type=_dia, help="primeiro dia (AAAA-MM-DD, UTC)")
    ac.add_argument("--ate", type=_dia, help="último dia, incluído (AAAA-MM-DD, UTC)")
    ac.set_defaults(funcao=consultar_acessos)
    r2 = sub.add_parser("migrar-fotos-r2", help="copia as fotos do disco para o R2 (mesma chave)")
    r2.add_argument("--apagar-do-disco", action="store_true",
                    help="depois de conferir que está no R2, apaga do disco (só com FOTOS_ARMAZENAMENTO=r2)")
    r2.set_defaults(funcao=migrar_fotos_r2)

    ap = sub.add_parser("apagar-espaco", help="apaga um espaço inteiro (ex.: espaço de teste), sem volta")
    ap.add_argument("--workspace-id", type=int, required=True)
    ap.add_argument("--confirmar-nome", required=True, help="o nome exato do espaço (confirmação)")
    ap.set_defaults(funcao=apagar_espaco)

    u = sub.add_parser("uso-armazenamento", help="uso da cota de armazenamento por espaço")
    u.set_defaults(funcao=uso_armazenamento)

    nv = sub.add_parser("publicar-novidade", help="publica uma novidade no sino de todas as pessoas")
    nv.add_argument("--titulo", required=True, help="até 120 caracteres")
    nv.add_argument("--texto", required=True, help="até 1000 caracteres")
    nv.add_argument("--link", help="opcional: /app/... (tela do sistema) ou https://...")
    nv.set_defaults(funcao=publicar_novidade)

    ln = sub.add_parser("listar-novidades", help="lista as novidades publicadas")
    ln.set_defaults(funcao=listar_novidades)

    rn = sub.add_parser("remover-novidade", help="tira uma novidade do sino de todos")
    rn.add_argument("--id", type=int, required=True)
    rn.set_defaults(funcao=remover_novidade)

    me = sub.add_parser("marcar-equipe", help="libera o painel /admin para uma pessoa da equipe")
    me.add_argument("--email", required=True)
    me.set_defaults(funcao=marcar_equipe)

    de = sub.add_parser("desmarcar-equipe", help="tira o acesso de uma pessoa ao painel /admin")
    de.add_argument("--email", required=True)
    de.set_defaults(funcao=desmarcar_equipe)

    le = sub.add_parser("listar-equipe", help="lista quem abre o painel /admin")
    le.set_defaults(funcao=listar_equipe)

    lc = sub.add_parser("listar-chamados", help="chamados de suporte esperando resposta")
    lc.add_argument("--todos", action="store_true", help="os 100 mais recentes, em qualquer estado")
    lc.set_defaults(funcao=listar_chamados)

    vc = sub.add_parser("ver-chamado", help="mostra a conversa de um chamado")
    vc.add_argument("--id", type=int, required=True)
    vc.set_defaults(funcao=ver_chamado)

    rc = sub.add_parser("responder-chamado", help="responde um chamado e avisa a pessoa")
    rc.add_argument("--id", type=int, required=True)
    origem = rc.add_mutually_exclusive_group(required=True)
    origem.add_argument("--texto", help="até 4000 caracteres")
    origem.add_argument("--texto-stdin", action="store_true", help="lê a resposta da entrada (várias linhas)")
    rc.set_defaults(funcao=responder_chamado)

    fc = sub.add_parser("resolver-chamado", help="marca um chamado como resolvido")
    fc.add_argument("--id", type=int, required=True)
    fc.set_defaults(funcao=resolver_chamado)
    return p


def main(argv: list[str] | None = None, *, entrada: TextIO | None = None, saida: TextIO | None = None,
         motor: Engine | None = None) -> int:
    # Git Bash (mintty) é UTF-8; sem isso o Python no Windows escreve em cp1252 num pipe.
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    parser = _parser()
    args = parser.parse_args(argv)
    saida = saida or sys.stdout
    if args.comando == "criar-usuario" and args.espaco_novo and not args.plano:
        parser.error("--espaco-novo exige --plano (demonstracao, ativo ou somente_leitura)")
    if args.comando == "criar-usuario" and args.workspace_id is not None and args.plano:
        parser.error("--plano só vale com --espaco-novo")
    if motor is None:
        from app.core.config import load_settings
        from app.db.base import make_engine

        motor = make_engine(load_settings())
    try:
        with Session(motor) as db:
            mensagem = args.funcao(db, args, entrada or sys.stdin)
            db.commit()
    except ErroDoComando as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    except IntegrityError:
        print("Erro: o banco recusou a gravação (dado repetido ou inválido). Nada foi gravado.", file=sys.stderr)
        return 1
    print(mensagem, file=saida)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
