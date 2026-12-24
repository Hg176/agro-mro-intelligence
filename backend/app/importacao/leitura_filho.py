"""Processo filho da leitura isolada: ``python -m app.importacao.leitura_filho <teto em bytes>``.

Lê do stdin um pickle (nome, conteúdo), aplica o teto de memória a si mesmo (RLIMIT_AS) ANTES de
abrir a planilha, lê com o ``leitor`` e escreve no stdout um pickle (tipo, valor):
("ok", Planilha) | ("recusa", motivo) | ("grande", None) | ("memoria", None) | ("erro", nome do tipo).
Só a API chama este módulo (app/importacao/leitura_isolada.py); o pickle vem dela.
"""

from __future__ import annotations

import pickle
import sys
from typing import Any


def main() -> int:
    teto = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    if teto > 0:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (teto, teto))
    from app.importacao import leitor

    resposta: tuple[str, Any]
    try:
        nome, conteudo = pickle.loads(sys.stdin.buffer.read())
        resposta = ("ok", leitor.ler(nome, conteudo))
    except leitor.ArquivoGrande:
        resposta = ("grande", None)
    except leitor.LeituraRecusada as exc:
        resposta = ("recusa", exc.motivo)
    except MemoryError:
        resposta = ("memoria", None)
    except Exception as exc:  # pragma: no cover - o leitor não deixa exceção crua sair
        resposta = ("erro", type(exc).__name__)
    try:
        saida = pickle.dumps(resposta, protocol=pickle.HIGHEST_PROTOCOL)
    except MemoryError:
        # Montar a resposta também conta no teto: planilha grande demais.
        saida = pickle.dumps(("memoria", None))
    sys.stdout.buffer.write(saida)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
