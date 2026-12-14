"""Lista (e, com --apagar, apaga) arquivos de foto sem registro no banco.

Atalho para ``python -m app.cli limpar-fotos-orfas`` (a lógica mora lá; na VPS roda pelo timer
agro-fotos-orfas, dentro do container da API). Funciona no disco (UPLOAD_DIR) e no R2
(FOTOS_ARMAZENAMENTO=r2). Só olha as pastas de foto ("{workspace_id}/..."): as planilhas da
importação ("importacoes/...") nunca entram.

Arquivo órfão nasce quando a exclusão apaga o registro e o arquivo não sai, ou quando um envio
cai entre gravar o arquivo e o commit. É inofensivo, mas ocupa espaço. O contrário (registro
sem arquivo) não é tratado aqui: é incidente, veja docs/operacao/backup-restauracao.md.

    cd backend
    ../.venv/Scripts/dotenv.exe -f ../.env run -- ../.venv/Scripts/python.exe ../scripts/limpar_imagens_orfas.py
    ... limpar_imagens_orfas.py --apagar           # apaga de verdade
    ... limpar_imagens_orfas.py --idade-minima 120 # minutos (padrão 60: protege envios em andamento)

Lê DATABASE_URL, UPLOAD_DIR e as variáveis R2_FOTOS_* do ambiente (as mesmas da API). Nunca
imprime o caminho absoluto, a URL do banco nem a chave do R2.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["limpar-fotos-orfas", *sys.argv[1:]]))
