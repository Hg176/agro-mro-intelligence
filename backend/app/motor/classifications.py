"""Classificações de consumo e frequência da Baseline V1.

O SIO de 2019 é a referência comparativa. Os cortes abaixo são os do
contrato homologado do Agro MRO; a classe informada pelo cliente permanece
separada da classe calculada.
"""

from __future__ import annotations

from datetime import date


CLASSIFICATION_VERSION = "agro-mro-abc-pqr-1.0.0"
NEW_ITEM_DAYS = 180
DEFAULT_CLASSIFICATION_SETTINGS = {
    "abc_a": 0.80, "abc_b": 0.95,
    "pqr_output_q": 3.0, "pqr_output_p": 12.0,
    "pqr_entry_q": 3.0, "pqr_entry_p": 12.0,
    "new_item_days": NEW_ITEM_DAYS,
}


def is_new_item(registered_on: date | None, as_of: date,
                new_item_days: int = NEW_ITEM_DAYS) -> bool:
    return registered_on is not None and 0 <= (as_of - registered_on).days < new_item_days


def abc_consumption(rows: list[dict], *, as_of: date, window_days: int,
                    cut_a: float = 0.80, cut_b: float = 0.95,
                    new_item_days: int = NEW_ITEM_DAYS) -> dict[int, dict]:
    """Média diária de saídas × custo, cortes acumulados 80% e 95%.

    `rows` contém somente valores do mesmo espaço. Valores nulos ou sem custo
    recebem D; o estado N prevalece quando há cadastro recente conhecido.
    """
    if window_days < 1 or not 0 < cut_a < cut_b < 1 or new_item_days < 1:
        raise ValueError("A janela ABC precisa ter pelo menos um dia")
    measured = []
    for row in rows:
        outgoing = max(float(row.get("outgoing_quantity") or 0), 0)
        cost = max(float(row.get("unit_cost") or 0), 0)
        value = outgoing / int(row.get("window_days") or window_days) * cost
        measured.append({**row, "daily_consumption_value": value})
    ranked = sorted(
        measured,
        key=lambda row: (-row["daily_consumption_value"], str(row.get("code", "")),
                         str(row.get("location", "")), row["material_id"]),
    )
    total = sum(row["daily_consumption_value"] for row in ranked)
    cumulative = 0.0
    result = {}
    for row in ranked:
        value = row["daily_consumption_value"]
        if value > 0:
            cumulative += value
        share = cumulative / total if total else None
        grade = "D" if value == 0 else "A" if share <= cut_a else "B" if share <= cut_b else "C"
        if is_new_item(row.get("registered_on"), row.get("as_of") or as_of, new_item_days):
            grade = "N"
        result[row["material_id"]] = {
            "grade": grade,
            "daily_consumption_value": round(value, 4),
            "cumulative_share": round(share, 6) if share is not None and value > 0 else None,
            "version": CLASSIFICATION_VERSION,
        }
    return result


def pqr_frequency(
    *, entries: int, outputs: int, window_days: int,
    registered_on: date | None, as_of: date,
    entry_q: float = 3.0, entry_p: float = 12.0,
    output_q: float = 3.0, output_p: float = 12.0,
    new_item_days: int = NEW_ITEM_DAYS,
) -> dict:
    """Frequência anualizada de transações, independentemente do valor ABC."""
    if (window_days < 1 or entries < 0 or outputs < 0 or
        not 0 < entry_q < entry_p or not 0 < output_q < output_p or new_item_days < 1):
        raise ValueError("Janela e contagens de movimentos inválidas")

    def grade(count: int, q: float, p: float) -> str:
        if is_new_item(registered_on, as_of, new_item_days):
            return "N"
        if count == 0:
            return "S"
        if count * 365 >= p * window_days:
            return "P"
        if count * 365 >= q * window_days:
            return "Q"
        return "R"

    entry_frequency = entries / window_days * 365
    output_frequency = outputs / window_days * 365
    return {
        "entry_grade": grade(entries, entry_q, entry_p).lower(),
        "output_grade": grade(outputs, output_q, output_p),
        "entry_frequency_year": round(entry_frequency, 4),
        "output_frequency_year": round(output_frequency, 4),
        "tmer_days": round(window_days / entries, 4) if entries else None,
        "tmea_days": round(window_days / outputs, 4) if outputs else None,
        "version": CLASSIFICATION_VERSION,
    }
