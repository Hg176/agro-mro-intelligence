"""Exact approved matrix and explicit manual/private/legacy provenance."""
import copy
import functools
import json
from pathlib import Path
from .approved_quantity import decimal_value

VERSION = "agro-mro-approved-service-v3-1.0.0"


@functools.lru_cache(maxsize=1)
def _standard_matrix_loaded():
    return json.loads((Path(__file__).parent / "data/approved_service_levels_v3.json").read_text(encoding="utf-8"))


def standard_matrix():
    return copy.deepcopy(_standard_matrix_loaded())


def resolve_approved_service(*, stored_value=None, stored_source=None, pqr=None, abc=None, xyz=None,
                             private_matrix=None, matrix_version=None):
    result = {"version": VERSION, "effective_value": None, "status": "unavailable", "source": None,
              "case": None, "matrix_version": matrix_version, "xyz_original": xyz,
              "xyz_used": xyz or "X", "warnings": ["XYZ não declarado: X efetivo"] if not xyz else []}
    if stored_source == "customer":
        value = stored_value
        result.update(source="customer", status="manual")
    elif stored_source is None:
        result.update(source="legacy_unconfirmed", reason="service_origin_unconfirmed", stored_unconfirmed_value=stored_value)
        return result
    else:
        if pqr not in {"P", "Q", "R", "S", "N"} or abc not in {"A", "B", "C", "D", "N"} or result["xyz_used"] not in {"X", "Y", "Z"}:
            result.update(reason="classification_missing_or_invalid")
            return result
        key = pqr + abc + result["xyz_used"]
        reference = standard_matrix()
        matrix = private_matrix if private_matrix is not None else {r["case"]: r["service_level"] for r in reference["rows"]}
        result.update(case=key, source="customer_matrix" if private_matrix is not None else "agro_mro_v3",
                      matrix_version=matrix_version if private_matrix is not None else reference["version"])
        if key not in matrix:
            result.update(reason="matrix_key_missing")
            return result
        value = matrix[key]
        result["status"] = "matrix"
    level = decimal_value(value)
    if level is None or not (level == 0 or .5 <= level < 1):
        result.update(status="unavailable", reason="service_level_invalid")
        return result
    result.update(effective_value=float(level), normal_inverse_allowed=level > 0)
    if level == 0:
        result.update(status="zero", reason="service_level_zero")
    return result
