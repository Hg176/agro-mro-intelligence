"""Quantity contract D-14/V3. Does not change the legacy rounding helper."""
from decimal import Decimal, InvalidOperation, ROUND_CEILING

VERSION = "agro-mro-approved-quantity-v3-1.0.0"


def decimal_value(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except InvalidOperation:
        return None


def quantity_policy(*, nature=None, fractional_step=None, package_multiple=None, declared_unit=None):
    origin = "customer" if nature else None
    if nature is None and (declared_unit or "").upper().strip() in {"UN", "PC", "PECA", "PEÇA"}:
        nature, origin = "inteiro", "declared_unit_mapping"
    multiple, step = decimal_value(package_multiple), decimal_value(fractional_step)
    quantum, source = None, None
    if multiple is not None and multiple > 0:
        quantum, source = multiple, "package_multiple"
    elif nature == "inteiro":
        quantum, source = Decimal(1), "integer_nature"
    elif nature == "fracionavel" and step is not None and step > 0:
        quantum, source = step, "fractional_step"
    return {"version": VERSION, "nature": nature, "nature_origin": origin,
            "quantum": str(quantum) if quantum is not None else None, "quantum_origin": source,
            "state": "resolved" if quantum is not None else "unavailable",
            "reason": None if quantum is not None else "quantity_quantum_missing"}


def apply_quantity(raw, policy):
    value, quantum = decimal_value(raw), decimal_value(policy["quantum"])
    if value is None or quantum is None:
        return None
    return float((max(value, Decimal(0)) / quantum).to_integral_value(rounding=ROUND_CEILING) * quantum)


def manual_warning(value, policy):
    value, quantum = decimal_value(value), decimal_value(policy["quantum"])
    if value is None:
        return None
    if quantum is None:
        return "manual_preserved_quantum_missing"
    return "manual_preserved_quantum_incompatible" if value % quantum else None
