"""Gera o mock da análise do material a partir do SERVIÇO REAL (sem banco).

    .venv/Scripts/python.exe tools/mock_analise_material.py      (da raiz do repositório)

Roda app.services.analise_material.montar_analise sobre a massa sintética do Laboratório R01
(backend/tests/motor/massa_lab.py) e grava frontend/src/mocks/dados/analiseMaterial.json. Assim o
mock do front tem exatamente a forma e os números da rota POST /api/v1/materials/{id}/analysis.
Rode de novo sempre que a resposta da rota mudar. Dados fictícios.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as Row

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

from app.services.analise_material import montar_analise, populacao_de  # noqa: E402
from tests.motor import massa_lab as L  # noqa: E402

DESTINO = RAIZ / "frontend" / "src" / "mocks" / "dados" / "analiseMaterial.json"


def _parametros(**troca):
    # Como no lab.py: NS não declarado com origem "default" (vai para a matriz) e cenário não
    # gravado (a análise calcula os 4 perfis). Sem origem, o NS ficaria indisponível.
    return {k: Row(**{**vars(v), "service_level": None, "selected_scenario": None, **troca})
            for k, v in L.PARAMETERS.items()}


def main() -> None:
    movimentos = defaultdict(list, L.MOVEMENTS)
    pop = populacao_de(L.MATERIALS, L.MASTERS, movimentos, _parametros())
    sem_lt = populacao_de(L.MATERIALS, L.MASTERS, movimentos, _parametros(lead_time_days=None))
    a1, a6 = L.MATERIALS[0], L.MATERIALS[5]
    saida = {
        "_origem": "tools/mock_analise_material.py (serviço real sobre a massa do Laboratório R01)",
        "almox01_matriz": montar_analise(pop, a1),
        "almox01_ns95": montar_analise(pop, a1, service_level=Decimal("0.95")),
        "almox02_matriz": montar_analise(pop, a6),
        "almox02_ns95": montar_analise(pop, a6, service_level=Decimal("0.95")),
        "almox01_sem_lt": montar_analise(sem_lt, a1),
    }
    for chave, valor in saida.items():
        if isinstance(valor, dict):
            valor["memory"]["source_version"] = "mock"
    DESTINO.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"gravado {DESTINO.relative_to(RAIZ)} ({DESTINO.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
