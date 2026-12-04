"""Leitura de UM arquivo de um corpo multipart, em blocos, com corte no limite.

O ``UploadFile`` do FastAPI lê o corpo inteiro (para disco) antes da rota. Aqui o corpo é lido
em pedaços pelo ``python-multipart`` e a leitura para assim que o arquivo passa do limite:
nada acima de ``limite`` bytes fica em memória. Content-Length acima do limite (mais a folga
do envelope multipart) é recusado antes de ler qualquer byte.

Campos de texto pequenos do mesmo formulário (ex.: dataset e erp da importação) vêm em
``campos`` quando pedidos em ``campos_texto`` (até 1 KB cada). Quem chama escolhe a exceção de
arquivo grande (``erro_grande``) e de arquivo ausente (``erro_ausente``); o padrão é o das fotos.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import Request
from python_multipart.multipart import MultipartParser, parse_options_header

from app.services.imagens_material import ArquivoAusente, ImagemGrande

# Envelope do multipart (boundary, cabeçalhos da parte, outros campos pequenos).
FOLGA_ENVELOPE = 64 * 1024


@dataclass
class _Parte:
    cabecalhos: dict[bytes, bytes] = field(default_factory=dict)
    campo: bytes = b""
    valor: bytes = b""


# Limite de cada campo de texto do formulário.
LIMITE_CAMPO_TEXTO = 1024


@dataclass
class ArquivoRecebido:
    nome: str | None
    dados: bytes
    campos: dict[str, str] = field(default_factory=dict)


async def ler_arquivo(request: Request, campo: str, limite: int, *,
                      erro_grande: Callable[[], Exception] = ImagemGrande,
                      erro_ausente: Callable[[], Exception] = ArquivoAusente,
                      campos_texto: tuple[str, ...] = ()) -> ArquivoRecebido:
    tipo, opcoes = parse_options_header(request.headers.get("content-type", ""))
    fronteira = opcoes.get(b"boundary")
    if tipo != b"multipart/form-data" or not fronteira:
        raise erro_ausente()
    declarado = request.headers.get("content-length")
    if declarado is not None and declarado.isdigit() and int(declarado) > limite + FOLGA_ENVELOPE:
        raise erro_grande()

    atual = _Parte()
    encontrado: dict[str, object] = {}
    pedacos: list[bytes] = []
    tamanho = 0
    textos: dict[str, bytearray] = {}

    def on_part_begin() -> None:
        nonlocal atual, pedacos, tamanho
        atual, pedacos, tamanho = _Parte(), [], 0

    def on_header_field(dados: bytes, inicio: int, fim: int) -> None:
        atual.campo += dados[inicio:fim]

    def on_header_value(dados: bytes, inicio: int, fim: int) -> None:
        atual.valor += dados[inicio:fim]

    def on_header_end() -> None:
        atual.cabecalhos[atual.campo.lower()] = atual.valor
        atual.campo, atual.valor = b"", b""

    def on_part_data(dados: bytes, inicio: int, fim: int) -> None:
        nonlocal tamanho
        nome = _nome_do_campo(atual)
        if nome in campos_texto and nome != campo:
            buffer = textos.setdefault(nome, bytearray())
            if len(buffer) + fim - inicio <= LIMITE_CAMPO_TEXTO:
                buffer.extend(dados[inicio:fim])
            return
        if nome != campo or "dados" in encontrado:
            return
        tamanho += fim - inicio
        if tamanho > limite:
            raise erro_grande()
        pedacos.append(bytes(dados[inicio:fim]))

    def on_part_end() -> None:
        if _nome_do_campo(atual) == campo and "dados" not in encontrado:
            _, disp = parse_options_header(atual.cabecalhos.get(b"content-disposition", b""))
            nome = disp.get(b"filename")
            encontrado["nome"] = nome.decode("utf-8", "replace") if nome is not None else None
            encontrado["dados"] = b"".join(pedacos)

    parser = MultipartParser(fronteira, {
        "on_part_begin": on_part_begin,
        "on_header_field": on_header_field,
        "on_header_value": on_header_value,
        "on_header_end": on_header_end,
        "on_part_data": on_part_data,
        "on_part_end": on_part_end,
    })
    recebido = 0
    async for bloco in request.stream():
        recebido += len(bloco)
        if recebido > limite + FOLGA_ENVELOPE:
            raise erro_grande()
        parser.write(bloco)
    parser.finalize()
    if "dados" not in encontrado or not encontrado["dados"]:
        raise erro_ausente()
    return ArquivoRecebido(
        nome=encontrado["nome"], dados=encontrado["dados"],  # type: ignore[arg-type]
        campos={k: bytes(v).decode("utf-8", "replace").strip() for k, v in textos.items()},
    )


def _nome_do_campo(parte: _Parte) -> str | None:
    _, disp = parse_options_header(parte.cabecalhos.get(b"content-disposition", b""))
    nome = disp.get(b"name")
    return nome.decode("utf-8", "replace") if nome is not None else None
