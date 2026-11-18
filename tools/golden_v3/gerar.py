"""Gera backend/tests/fixtures/golden_master_v3.json a partir do código ORIGINAL do protótipo.

    python tools/golden_v3/gerar.py                       # protótipo em ../Ambiente de Teste/prototipo-sander
    python tools/golden_v3/gerar.py --prototipo <pasta>

NUNCA gere a partir do código portado (app.motor): o oráculo é o V3 original do Sander.
Regerar exige decisão registrada (o arquivo está no ORACLE_MANIFEST.sha256).

O que este script garante antes de gravar:
- o protótipo está no commit 6b83059 e na branch esperada;
- os seis módulos e a matriz no disco são o conteúdo do commit (igual ao blob, tirando o CR);
- `git status` do protótipo é o mesmo antes e depois (nada foi escrito lá);
- os casos rodam num processo separado (python -I -B, sys.path só com a pasta backend do
  protótipo + biblioteca padrão), sem o pacote "app" deste repositório.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ROOT = AQUI.parents[1]
SAIDA = ROOT / "backend" / "tests" / "fixtures" / "golden_master_v3.json"
COMMIT = "6b83059"
BRANCH = "codex/agro-mro-ate-p7-e64-2026-11-16"
MODULOS = ("approved_quantity", "analysis_context", "classifications", "approved_classifications",
           "approved_service", "approved_inventory")
FORMATO = "agro-mro-golden-master-v3/1"


def _git(proto: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(proto), *args], check=True, capture_output=True).stdout


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prototipo", default=str(ROOT.parent / "Ambiente de Teste" / "prototipo-sander"))
    proto = Path(ap.parse_args().prototipo).resolve()

    head = _git(proto, "rev-parse", "--short", "HEAD").decode().strip()
    branch = _git(proto, "rev-parse", "--abbrev-ref", "HEAD").decode().strip()
    if head != COMMIT or branch != BRANCH:
        print(f"ERRO: protótipo em {branch}@{head}; esperado {BRANCH}@{COMMIT}", file=sys.stderr)
        return 1
    status_antes = _git(proto, "status", "--porcelain", "--ignored")

    origem = {}
    arquivos = [f"backend/app/{m}.py" for m in MODULOS] + ["backend/app/data/approved_service_levels_v3.json"]
    for rel in arquivos:
        blob = _git(proto, "show", f"{COMMIT}:{rel}")
        disco = (proto / rel).read_bytes()
        if disco.replace(b"\r\n", b"\n") != blob:
            print(f"ERRO: {rel} no disco difere do commit {COMMIT}", file=sys.stderr)
            return 1
        origem[rel] = {"sha256_commit": _sha(blob), "sha256_disco_executado": _sha(disco)}

    with tempfile.TemporaryDirectory() as tmp:
        bruto = Path(tmp) / "bruto.json"
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        subprocess.run(
            [sys.executable, "-I", "-B", str(AQUI / "_rodar_original.py"), str(proto / "backend"),
             str(AQUI / "casos.py"), str(bruto)],
            check=True, env=env, cwd=tmp,
        )
        dados = json.loads(bruto.read_text(encoding="utf-8"))

    if _git(proto, "status", "--porcelain", "--ignored") != status_antes:
        print("ERRO: o git status do protótipo mudou durante a geração", file=sys.stderr)
        return 1

    golden = {
        "formato": FORMATO,
        "aviso": "Oráculo gerado do código ORIGINAL do protótipo. Não regerar a partir de app.motor.",
        "serializacao": {"Decimal": {"d": "str(valor)"}, "float": {"f": "float.hex()"}, "tuple": {"t": "[...]"},
                         "dict_chave_nao_texto": {"m": "[[chave, valor], ...]"}, "date": {"date": "iso"},
                         "erro": {"erro": "nome da exceção", "msg": "mensagem"}},
        "origem": {"repositorio": "prototipo-sander", "branch": BRANCH, "commit": COMMIT, "arquivos": origem},
        "python": dados["python"],
        "total_casos": len(dados["casos"]),
        "casos": dados["casos"],
    }
    SAIDA.write_text(json.dumps(golden, ensure_ascii=False, indent=1, sort_keys=False) + "\n",
                     encoding="utf-8", newline="\n")
    print(f"gravado {SAIDA.relative_to(ROOT)}: {golden['total_casos']} casos, sha256 {_sha(SAIDA.read_bytes())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
