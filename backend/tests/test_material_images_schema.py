"""Esquema de material_images (migração 0003): regras garantidas pelo PRÓPRIO banco.

A API também valida, mas o banco é a última linha: posição fora de 1..3, posição repetida no
commit e foto presa a material de outro workspace são recusadas mesmo por SQL direto.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError


def _ws(conn: Connection, nome: str) -> int:
    return conn.execute(text("INSERT INTO workspaces (name, plan_state) VALUES (:n, 'ativo') RETURNING id"), {"n": nome}).scalar_one()


def _material(conn: Connection, ws: int, code: str = "000100", local: str = "ALMOX-01") -> int:
    return conn.execute(text(
        "INSERT INTO materials (workspace_id, code, location, short_description, unit) "
        "VALUES (:ws, :c, :l, 'Item fictício', 'UN') RETURNING id"), {"ws": ws, "c": code, "l": local}).scalar_one()


def _foto(conn: Connection, ws: int, mid: int, pos: int, chave: str) -> int:
    return conn.execute(text(
        "INSERT INTO material_images (workspace_id, material_id, position, storage_key, thumb_key, original_name, "
        "mime_type, size_bytes, width, height, sha256) VALUES (:ws, :mid, :p, :k, :t, 'foto.jpg', 'image/webp', "
        "10, 4, 3, :h) RETURNING id"),
        {"ws": ws, "mid": mid, "p": pos, "k": f"{chave}.webp", "t": f"{chave}_thumb.webp", "h": "0" * 64}).scalar_one()


@pytest.fixture
def base(app_engine: Engine) -> dict[str, int]:
    with app_engine.begin() as conn:
        ws = _ws(conn, "Espaço A")
        outro = _ws(conn, "Espaço B")
        return {"ws": ws, "mid": _material(conn, ws), "outro": outro, "mid_outro": _material(conn, outro)}


@pytest.mark.parametrize("pos", [0, 4])
def test_posicao_fora_de_1_a_3_e_recusada(app_engine: Engine, base: dict[str, int], pos: int) -> None:
    with pytest.raises(IntegrityError, match="ck_material_images_position_1_a_3"):
        with app_engine.begin() as conn:
            _foto(conn, base["ws"], base["mid"], pos, "a")


def test_posicao_repetida_so_e_cobrada_no_commit(app_engine: Engine, base: dict[str, int]) -> None:
    with app_engine.begin() as conn:
        a = _foto(conn, base["ws"], base["mid"], 1, "a")
        b = _foto(conn, base["ws"], base["mid"], 2, "b")
    # Troca no meio da transação: passa por um estado com duas posições 1 e fica válido no fim.
    with app_engine.begin() as conn:
        conn.execute(text("UPDATE material_images SET position = 1 WHERE id = :b"), {"b": b})
        conn.execute(text("UPDATE material_images SET position = 2 WHERE id = :a"), {"a": a})
    with app_engine.connect() as conn:
        ordem = conn.execute(text("SELECT id FROM material_images ORDER BY position")).scalars().all()
    assert ordem == [b, a]
    # Repetida de verdade: recusada no commit.
    with pytest.raises(IntegrityError, match="uq_material_images_workspace_id_material_id_position"):
        with app_engine.begin() as conn:
            _foto(conn, base["ws"], base["mid"], 1, "c")


def test_foto_nao_prende_em_material_de_outro_workspace(app_engine: Engine, base: dict[str, int]) -> None:
    with pytest.raises(IntegrityError, match="fk_material_images_workspace_id_material_id_materials"):
        with app_engine.begin() as conn:
            _foto(conn, base["ws"], base["mid_outro"], 1, "x")


def test_chave_de_armazenamento_e_unica(app_engine: Engine, base: dict[str, int]) -> None:
    with app_engine.begin() as conn:
        _foto(conn, base["ws"], base["mid"], 1, "mesma")
    with pytest.raises(IntegrityError, match="uq_material_images_storage_key"):
        with app_engine.begin() as conn:
            _foto(conn, base["ws"], base["mid"], 2, "mesma")


def test_material_com_foto_nao_e_apagado_em_cascata(app_engine: Engine, base: dict[str, int]) -> None:
    with app_engine.begin() as conn:
        _foto(conn, base["ws"], base["mid"], 1, "a")
    with pytest.raises(IntegrityError):
        with app_engine.begin() as conn:
            conn.execute(text("DELETE FROM materials WHERE id = :m"), {"m": base["mid"]})
