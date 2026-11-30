"""Extração de canonical e hash_value de backend/app/lineage.py (6b83059), linhas 25-36, sem mudança.

Só o que o approved_temporal usa (lineage.hash_value). O resto do lineage original é banco e
entra no P-8. Ver PROVENIENCIA.md.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json


def canonical(value):
    def convert(item):
        if isinstance(item, datetime):
            return (item.astimezone(timezone.utc).replace(tzinfo=None) if item.tzinfo else item).isoformat()
        if isinstance(item, (date, datetime)): return item.isoformat()
        if isinstance(item, Decimal): return str(item)
        raise TypeError(type(item).__name__)
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=convert, allow_nan=False)


def hash_value(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()
