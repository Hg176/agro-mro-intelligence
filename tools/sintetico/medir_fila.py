"""Teste de carga da fila de cálculo da Visão geral, com massa SINTÉTICA, no PostgreSQL de dev/teste.

Cria um espaço por tamanho pedido (MD + movimentos sintéticos, importados pelas rotas de verdade no
TestClient, com CALCULO_NA_FILA=true: cada carga só põe o pedido na fila), confere a mensagem de
posição na fila e roda o serviço de cálculo num PROCESSO SEPARADO (``python -m app.calculo.worker
--uma-vez``), como na VPS. Enquanto ele calcula, mede:

- o pico de memória (RSS) do serviço durante o cálculo de cada espaço;
- quanto cada cálculo levou e quanto cada espaço esperou na fila;
- o tempo de resposta da API (GET /visao-geral de um espaço já calculado) ao mesmo tempo.

No fim APAGA tudo o que criou. Nada de dado de cliente.

    cd backend
    ../.venv/Scripts/dotenv.exe -f ../.env run -- ../.venv/Scripts/python.exe ../tools/sintetico/medir_fila.py
    (opções: --tamanhos 1000,5000,15000 --mov-por-posicao 4 --dias 730)
"""

from __future__ import annotations

import argparse
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ / "backend"), str(RAIZ)]
os.environ["CALCULO_NA_FILA"] = "true"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.main import create_app  # noqa: E402
from tools.sintetico.gerar_planilhas import gerar  # noqa: E402
from tools.sintetico.medir_importacao import _carga, _csv, _limpar, _preparar_espaco  # noqa: E402

VG = "/api/v1/visao-geral"


def _rss_mb(pid: int) -> int | None:
    try:
        with open(f"/proc/{pid}/status") as f:
            for linha in f:
                if linha.startswith("VmRSS"):
                    return int(linha.split()[1]) // 1024
    except OSError:
        return None
    return None


def _cliente(app, token: str) -> TestClient:
    cli = TestClient(app)
    cli.cookies.set("agro_sessao", token, path="/api")
    cli.headers.update({"X-Requested-With": "agro-mro"})
    return cli


def _espaco(app, posicoes: int, mov_por_posicao: int, dias: int) -> tuple[int, int, str]:
    ws, user_id, token = _preparar_espaco(app)
    md, mov = gerar(posicoes, dias, posicoes * mov_por_posicao, com_erros=False)
    with _cliente(app, token) as cli:
        _carga(cli, _csv(md), "md.csv", "master_data")
        _carga(cli, _csv(mov), "mov.csv", "movements")
    return ws, user_id, token


def _rodar_servico(app, pid_alvo: list[int]) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, "-m", "app.calculo.worker", "--uma-vez"], cwd=RAIZ / "backend",
                            env={**os.environ, "LOG_NIVEL": "WARNING"})
    pid_alvo.append(proc.pid)
    return proc


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tamanhos", default="1000,5000,15000", help="posições por espaço, separadas por vírgula")
    p.add_argument("--mov-por-posicao", type=int, default=4)
    p.add_argument("--dias", type=int, default=730)
    a = p.parse_args()
    if os.environ.get("APP_ENV") == "prod":
        sys.exit("Não rode a medição em produção.")
    tamanhos = [int(t) for t in a.tamanhos.split(",")]
    app = create_app()
    criados: list[tuple[int, int]] = []
    with TestClient(app):
        try:
            # Espaço pequeno já calculado: é o "cliente navegando" enquanto a fila trabalha.
            nav_ws, nav_user, nav_token = _espaco(app, 200, a.mov_por_posicao, a.dias)
            criados.append((nav_ws, nav_user))
            subprocess.run([sys.executable, "-m", "app.calculo.worker", "--uma-vez"], cwd=RAIZ / "backend",
                           env={**os.environ, "LOG_NIVEL": "WARNING"}, check=True)
            nav = _cliente(app, nav_token)
            assert nav.get(VG).status_code == 200

            espacos: dict[int, int] = {}
            for n in tamanhos:
                t0 = time.perf_counter()
                ws, user_id, token = _espaco(app, n, a.mov_por_posicao, a.dias)
                criados.append((ws, user_id))
                espacos[ws] = n
                with _cliente(app, token) as cli:
                    r = cli.get(VG)
                print(f"espaço de {n} posições importado em {time.perf_counter() - t0:.1f}s; "
                      f"GET: {r.status_code} \"{r.json().get('message', '')}\"")

            # Serviço em processo separado + amostragem de memória e da API ao mesmo tempo.
            pid: list[int] = []
            picos: dict[int, int] = {}
            latencias: list[float] = []
            fim = threading.Event()

            def amostrar() -> None:
                while not fim.is_set():
                    if pid:
                        rss = _rss_mb(pid[0])
                        with app.state.engine.connect() as conn:
                            atual = conn.execute(text(
                                "SELECT workspace_id FROM calculo_fila WHERE status = 'calculando'")).scalar()
                        if rss is not None and atual in espacos:
                            picos[atual] = max(picos.get(atual, 0), rss)
                    fim.wait(0.2)

            def navegar() -> None:
                while not fim.is_set():
                    t = time.perf_counter()
                    assert nav.get(VG).status_code == 200
                    latencias.append((time.perf_counter() - t) * 1000)
                    fim.wait(0.5)

            fios = [threading.Thread(target=amostrar), threading.Thread(target=navegar)]
            for f in fios:
                f.start()
            t0 = time.perf_counter()
            proc = _rodar_servico(app, pid)
            proc.wait()
            total = time.perf_counter() - t0
            fim.set()
            for f in fios:
                f.join()

            with app.state.engine.connect() as conn:
                linhas = conn.execute(text(
                    "SELECT workspace_id, status, duration_ms, extract(epoch FROM started_at - requested_at) "
                    "FROM calculo_fila WHERE workspace_id = ANY(:ids) ORDER BY requested_at"),
                    {"ids": list(espacos)}).all()
            print(f"\nserviço de cálculo: {len(linhas)} espaços em {total:.1f}s (um por vez)")
            print(f"{'posições':>9} {'estado':>8} {'cálculo':>9} {'esperou':>9} {'pico RSS':>9}")
            for ws, estado, ms, espera in linhas:
                print(f"{espacos[ws]:>9} {estado:>8} {(ms or 0) / 1000:>8.1f}s {float(espera):>8.1f}s "
                      f"{picos.get(ws, 0):>7} MB")
            if latencias:
                latencias.sort()
                p95 = latencias[int(len(latencias) * 0.95) - 1] if len(latencias) >= 20 else max(latencias)
                print(f"\nAPI ao mesmo tempo (GET /visao-geral com cache, {len(latencias)} chamadas): "
                      f"mediana {statistics.median(latencias):.0f} ms, p95 {p95:.0f} ms, "
                      f"máximo {max(latencias):.0f} ms")
        finally:
            for ws, user_id in criados:
                with app.state.engine.begin() as conn:
                    conn.execute(text("DELETE FROM calculo_fila WHERE workspace_id = :w"), {"w": ws})
                _limpar(app, ws, user_id)


if __name__ == "__main__":
    main()
