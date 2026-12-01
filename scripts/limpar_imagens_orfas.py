"""Lista (e, com --apagar, apaga) arquivos de foto sem registro no banco.

Arquivo órfão nasce quando a exclusão apaga o registro e o arquivo não sai, ou quando um envio
cai entre gravar o temporário e o commit. É inofensivo, mas ocupa disco. O contrário (registro
sem arquivo) não é tratado aqui: é incidente, veja docs/operacao/backup-restauracao.md.

    cd backend
    ../.venv/Scripts/dotenv.exe -f ../.env run -- ../.venv/Scripts/python.exe ../scripts/limpar_imagens_orfas.py
    ... limpar_imagens_orfas.py --apagar           # apaga de verdade
    ... limpar_imagens_orfas.py --idade-minima 120 # minutos (padrão 60: protege envios em andamento)

Lê DATABASE_URL e UPLOAD_DIR do ambiente (as mesmas da API). Só lista caminhos relativos a
UPLOAD_DIR; nunca imprime o caminho absoluto nem a URL do banco.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import load_settings  # noqa: E402
from app.db.base import make_engine  # noqa: E402
from app.models import MaterialImage  # noqa: E402
from app.services.imagens_material import arquivos_orfaos  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apagar", action="store_true", help="apaga os órfãos (sem isso, só lista)")
    parser.add_argument("--idade-minima", type=float, default=60, help="minutos (padrão 60)")
    args = parser.parse_args()

    settings = load_settings()
    engine = make_engine(settings)
    try:
        with Session(engine) as db:
            # Todas as chaves de todos os workspaces: a pasta é uma só.
            chaves = set()
            for chave, mini in db.execute(select(MaterialImage.storage_key, MaterialImage.thumb_key)):
                chaves.update((chave, mini))
    finally:
        engine.dispose()

    orfaos = arquivos_orfaos(settings.UPLOAD_DIR, chaves, idade_minima_s=args.idade_minima * 60)
    for caminho in orfaos:
        relativo = caminho.relative_to(settings.UPLOAD_DIR).as_posix()
        if args.apagar:
            caminho.unlink(missing_ok=True)
            print(f"apagado: {relativo}")
        else:
            print(f"órfão: {relativo}")
    acao = "apagado(s)" if args.apagar else "encontrado(s) (use --apagar para remover)"
    print(f"{len(orfaos)} arquivo(s) órfão(s) {acao}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
