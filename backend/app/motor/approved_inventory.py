"""Explicit V2/V3 variant. Legacy analytics.py and SIO fixtures stay intact.

Inputs are the eligible P1 movements and effective, provenance-bearing parameters.
This module has no database, forecast, TMER, GR or UI side effects.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from math import exp, lgamma, log
from statistics import NormalDist, stdev

from .approved_quantity import apply_quantity, decimal_value, manual_warning, quantity_policy

VERSION = "agro-mro-approved-inventory-v3-1.0.0"
FAMILY = "agro_mro_native_approved_v3"
POISSON_CAPACITY = 1000


def window_quantile(series, window, probability):
    """Same non-interpolated contract; decimal sums preserve fractional lots."""
    if len(series) < window:
        return None
    total = sum(series[:window], Decimal(0))
    values = [total]
    for index in range(window, len(series)):
        total += series[index] - series[index - window]
        values.append(total)
    values.sort()
    rank = int((probability * len(values)).to_integral_value(rounding=ROUND_CEILING))
    return values[max(0, min(rank - 1, len(values) - 1))]


def poisson_quantile(mean, probability):
    if mean == 0:
        return 0
    cumulative = 0.0
    for count in range(POISSON_CAPACITY + 1):
        cumulative += exp(-mean + count * log(mean) - lgamma(count + 1))
        if cumulative >= probability:
            return count
    return None


def calculate_approved(movements, *, period_start, as_of, opening_stock=None, official_stock=None,
                       declared_average_price=None, lead_time_days, service_level=None,
                       service_level_resolution=None, review_period_days=None, package_multiple=None,
                       lead_time_std_dev=None, selected_scenario="engine", manual_safety_stock=None,
                       manual_reorder_point=None, manual_maximum_stock=None, quantity_nature=None,
                       fractional_step=None, declared_unit=None, protection_safety_stock=None,
                       protection_horizon_days=None, protection_reference=None, source_complete=False,
                       physical_only=False):
    days = (as_of - period_start).days + 1
    if days < 1 or not (physical_only and lead_time_days is None) and (type(lead_time_days) is not int or not 1 <= lead_time_days <= 365):
        raise ValueError("Invalid MD period or lead time")
    if review_period_days is not None and (type(review_period_days) is not int or not 1 <= review_period_days <= 365):
        raise ValueError("Invalid review period")
    if selected_scenario not in {"engine", "conservative", "protection", "risk"} and not (physical_only and selected_scenario is None):
        raise ValueError("Unknown scenario")
    for name, value in (("service_level", service_level), ("lead_time_std_dev", lead_time_std_dev),
                        ("manual_safety_stock", manual_safety_stock), ("manual_reorder_point", manual_reorder_point),
                        ("manual_maximum_stock", manual_maximum_stock), ("protection_safety_stock", protection_safety_stock)):
        if value is not None and (decimal_value(value) is None or decimal_value(value) < 0):
            raise ValueError("Invalid " + name)
    chosen = list(movements)
    if any(not period_start <= m.occurred_on <= as_of or m.direction not in {"IN", "OUT"}
           or decimal_value(m.quantity) is None or decimal_value(m.quantity) <= 0 for m in chosen):
        raise ValueError("Approved motor requires qualified P1 movements")
    quantities = [decimal_value(m.quantity) for m in chosen]
    incoming = sum((q for m, q in zip(chosen, quantities) if m.direction == "IN"), Decimal(0))
    outgoing = sum((q for m, q in zip(chosen, quantities) if m.direction == "OUT"), Decimal(0))
    official, declared = decimal_value(official_stock), decimal_value(opening_stock)
    cost = decimal_value(declared_average_price)
    inferred = official - incoming + outgoing if official is not None else None
    opening = inferred if inferred is not None else declared
    deltas, demand = defaultdict(Decimal), defaultdict(Decimal)
    for move, quantity in zip(chosen, quantities):
        deltas[move.occurred_on] += quantity if move.direction == "IN" else -quantity
        if move.direction == "OUT":
            demand[move.occurred_on] += quantity
    complete_daily = bool(chosen) or source_complete is True
    series = [demand[period_start + timedelta(days=n)] for n in range(days)] if complete_daily else []
    closings, running = [], opening
    if running is not None and complete_daily:
        for n in range(days):
            running += deltas[period_start + timedelta(days=n)]
            closings.append(running)
    average = sum(closings, Decimal(0)) / days if closings else None
    mu = outgoing / days if complete_daily else None
    sigma = decimal_value(stdev(series)) if len(series) > 1 else Decimal(0) if series else None
    reconstructed = declared + incoming - outgoing if declared is not None else None
    qp = quantity_policy(nature=quantity_nature, fractional_step=fractional_step,
                         package_multiple=package_multiple, declared_unit=declared_unit)
    ns_d, ls_d = decimal_value(service_level), decimal_value(lead_time_std_dev)
    ns = float(ns_d) if ns_d is not None else None
    ls = float(ls_d) if ls_d is not None else None
    if ns is not None and not (ns == 0 or .5 <= ns < 1):
        raise ValueError("Service level must be zero or in [0.5, 1)")
    if ls is not None and ls < 0:
        raise ValueError("Negative lead-time deviation")
    policy_ready = not physical_only and complete_daily and days >= max(2, lead_time_days) and ns is not None and ns > 0
    policy_reason = ("fundamental_parameters_missing" if physical_only else "movements_insufficient" if not complete_daily else "service_level_unresolved" if ns is None
                     else "service_level_zero" if ns == 0 else "history_shorter_than_lead_time" if not policy_ready else None)
    z = decimal_value(NormalDist().inv_cdf(ns)) if policy_ready else None
    ls = ls_d
    tmea = Decimal(days) / sum(v > 0 for v in series) if any(series) else None
    qlt = window_quantile(series, lead_time_days, ns_d) if policy_ready else None
    qr = window_quantile(series, review_period_days, ns_d) if policy_ready and review_period_days is not None else None

    def method(key, label, raw, formula, reason=None, scope="current_policy"):
        value = apply_quantity(raw, qp)
        return {"key": key, "label": label, "raw_value": float(raw) if raw is not None else None, "value": value, "formula": formula,
                "available": value is not None, "reason": (policy_reason or reason or "required_input_missing") if raw is None
                else qp["reason"] if value is None else None, "selection_scope": scope,
                "rule_version": VERSION, "homologation": "business_approved_v3",
                "applicability": "not_evaluated"}

    def scenarios(rows):
        values = [Decimal(str(r["value"])) for r in rows if r["value"] is not None and r["key"] != "client"]
        positive = [v for v in values if v > 0]
        return {"conservative": apply_quantity(sum(values) / len(values), qp) if values else None,
                "protection": apply_quantity(max(values), qp) if values else None,
                "risk": apply_quantity(min(positive), qp) if positive else None}

    def choose(rows, values, manual):
        if manual is not None:
            return float(manual), "client"
        if values.get(selected_scenario) is not None:
            return values[selected_scenario], selected_scenario
        row = next((r for r in rows if r["key"] == "engine" and r["available"]), None)
        row = row or next((r for r in rows if r["available"]), None)
        return (row["value"], row["key"]) if row else (None, "not_calculated")

    inv = mu + z * sigma if z is not None else None
    time_buffer = lead_time_days + z * ls if z is not None and ls is not None else None
    ss = [method("inverse_normal", "Inversa Normal", inv, "μ + Z × σ"),
          method("tmea", "TMEA", inv / (time_buffer / tmea) if inv is not None and tmea and time_buffer is not None and time_buffer > 0 else None,
                 "(μ + Z × σ) ÷ ((LT + Z × σLT) ÷ TMEA)", "tmea_or_lead_deviation_or_buffer_missing"),
          method("root_traditional", "Raiz tradicional", z * (sigma ** 2 * lead_time_days + ls ** 2 * mu ** 2).sqrt() if z is not None and ls is not None else None,
                 "Z × √(σ² × LT + σLT² × μ²)", "lead_time_deviation_missing" if ls is None else None),
          method("factor_traditional", "Fator tradicional", z * sigma * Decimal(lead_time_days).sqrt() if z is not None else None, "Z × σ × √LT"),
          method("engine", "Motor Estatístico Agro MRO", max(qlt - mu * lead_time_days, 0) if qlt is not None else None,
                 "Q_NS(LT) − μ × LT", "complete_lead_window_missing" if policy_ready else None)]
    ss_s = scenarios(ss)
    safety, ss_source = choose(ss, ss_s, manual_safety_stock)
    safety = decimal_value(safety)
    pp = [method("traditional", "Tradicional", mu * lead_time_days + safety if policy_ready and safety is not None else None,
                 "μ × LT + ES escolhido"),
          method("engine", "Motor Estatístico Agro MRO", qlt, "Q_NS(LT)", "complete_lead_window_missing" if policy_ready else None)]
    pp_s = scenarios(pp)
    reorder, pp_source = choose(pp, pp_s, manual_reorder_point)
    reorder = decimal_value(reorder)
    b = max(z, 0) * ls if z is not None and ls is not None else None
    em = [method("traditional", "Tradicional", safety + reorder if policy_ready and safety is not None and reorder is not None else None,
                 "ES escolhido + PP escolhido"),
          method("agro_mro", "Agro MRO", safety + mu * (lead_time_days + review_period_days + b) if policy_ready and safety is not None and b is not None and review_period_days is not None else None,
                 "ES escolhido + μ × (LT + R + máximo(Z,0) × σLT)", "review_period_missing" if review_period_days is None else "lead_time_deviation_missing" if ls is None else None),
          method("engine", "Motor Estatístico Agro MRO", qlt + qr if qlt is not None and qr is not None else None,
                 "Q_NS(LT) + Q_NS(R)", "complete_lead_or_review_window_missing" if policy_ready else None)]
    em_s = scenarios(em)
    selected, max_source = choose(em, em_s, manual_maximum_stock)
    maximum = selected
    conflict = selected is not None and reorder is not None and selected < reorder
    if conflict:
        maximum = None if manual_maximum_stock is not None else apply_quantity(reorder, qp)
    horizon = lead_time_days + review_period_days if review_period_days is not None and lead_time_days is not None else None
    comparison_ready = policy_ready and horizon is not None
    es_h = decimal_value(protection_safety_stock)
    protection_ok = horizon is not None and es_h is not None and es_h >= 0 and bool(protection_reference and protection_reference.strip()) and protection_horizon_days == horizon
    integer_counts = qp["nature"] == "inteiro" and all(q == q.to_integral_value() for m, q in zip(chosen, quantities) if m.direction == "OUT")
    additional = [method("periodic_es", "Revisão periódica + ES", mu * horizon + es_h if comparison_ready and protection_ok else None,
                         "μ × H + ES_H", "protection_horizon_or_reference_missing" if not protection_ok else None, "comparison_only"),
                  method("normal_fixed", "Normal — prazo fixo", mu * horizon + z * sigma * Decimal(horizon).sqrt() if comparison_ready else None,
                         "μ × H + Z × σ × √H", scope="comparison_only"),
                  method("normal_variable", "Normal — prazo variável", mu * horizon + z * (horizon * sigma ** 2 + mu ** 2 * ls ** 2).sqrt() if comparison_ready and ls is not None else None,
                         "μ × H + Z × √(H × σ² + μ² × σLT²)", "lead_time_deviation_missing" if ls is None else None, "comparison_only"),
                  method("poisson_unit", "Poisson unitária", poisson_quantile(float(mu * horizon), ns) if comparison_ready and integer_counts else None,
                         "min s: F_Poisson(μ × H)(s) ≥ NS", "unit_nature_or_poisson_capacity_unavailable" if policy_ready else None, "comparison_only")]
    for row in additional:
        if horizon is None and not physical_only:
            row['reason'] = 'review_period_missing'
        row.update(horizon_days=horizon, warnings=["Statistical applicability not evaluated"],
                   effective_if_selected=max(row["value"], reorder) if row["value"] is not None and reorder is not None else row["value"])
        if row["key"] == "poisson_unit":
            row.update(capacity_units=POISSON_CAPACITY, dispersion_ratio=sigma ** 2 / mu if mu else None)
    warnings = {}
    for family, rows, manual in (("safety_stock", ss, manual_safety_stock), ("reorder_point", pp, manual_reorder_point), ("maximum_stock", em, manual_maximum_stock)):
        warning = manual_warning(manual, qp)
        if warning:
            warnings[family] = warning
        rows.append({"key": "client", "label": "Valor do cliente", "raw_value": float(manual) if manual is not None else None,
                     "value": float(manual) if manual is not None else None, "available": manual is not None,
                     "reason": warning if manual is not None else "not_declared", "formula": "manual exato", "selection_scope": "manual_override"})
    value = official * cost if official is not None and cost is not None and cost >= 0 else None
    result = {"calculation_version": VERSION, "calculation_family": FAMILY,
            "status": "calculated" if policy_ready and qp["quantum"] is not None and not (conflict and manual_maximum_stock is not None) else "insufficient_data",
            "reason": "manual_maximum_below_reorder" if conflict and manual_maximum_stock is not None else policy_reason or qp["reason"],
            "analysis_period": {"start": period_start.isoformat(), "end": as_of.isoformat(), "days": days, "boundary": "inclusive", "source": "master_data"},
            "incoming_quantity": float(incoming), "outgoing_quantity": float(outgoing),
            "opening_declared": float(declared) if declared is not None else None,
            "inferred_opening": float(inferred) if inferred is not None else None, "opening_used": float(opening) if opening is not None else None,
            "opening_origin": "reverse_from_official_final" if inferred is not None else "declared_opening" if declared is not None else "not_calculated",
            "stock_quantity": float(official) if official is not None else None, "stock_source": "master_official_final" if official is not None else "unavailable",
            "reconstructed_final_from_declared": float(reconstructed) if reconstructed is not None else None,
            "reconciliation_delta": float(reconstructed - official) if reconstructed is not None and official is not None else None,
            "stock_value": float(value) if value is not None else None, "accounting_price": float(cost) if cost is not None else None,
            "price_source": "master_accounting" if cost is not None else "unavailable", "currency_contract": "BRL_same_stock_unit",
            "average_daily_consumption": mu, "daily_demand_std_dev": sigma, "average_stock": float(average) if average is not None else None,
            "turnover": round(mu * 365 / average, 2) if mu is not None and average is not None and average > 0 else None,
            "coverage_days": round(official / mu, 1) if official is not None and mu else None,
            "observation_days": days, "annualized_consumption": mu * 365 if mu is not None else None,
            "maximum_daily_consumption": max(series) if series else None, "tmea_days": tmea,
            "service_factor": z, "B_days": b, "lead_time_demand": mu * lead_time_days if mu is not None and lead_time_days is not None else None,
            "lead_time_std_dev": ls, "service_level_resolution": service_level_resolution,
            "safety_stock": safety, "reorder_point": reorder, "maximum_selected": selected, "maximum_stock": maximum,
            "manual_conflict": bool(conflict and manual_maximum_stock is not None), "manual_warnings": warnings,
            "selected_scenario": selected_scenario, "selected_sources": {"safety_stock": ss_source, "reorder_point": pp_source, "maximum_stock": max_source},
            "calculation_methods": {"safety_stock": ss, "reorder_point": pp, "maximum_stock": em}, "additional_maximum_methods": additional,
            "scenarios": {k: {"safety_stock": ss_s[k], "reorder_point": pp_s[k], "maximum_stock": em_s[k]} for k in ss_s},
            "quantity_policy": qp, "source_completeness": "customer_declared_not_independently_proven" if source_complete else "not_proven",
            "pipeline_used": False, "applicability": "not_evaluated"}

    if physical_only:
        result['physical_only'] = True
    return numeric_result(result)


def numeric_result(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: numeric_result(v) for k, v in value.items()}
    if isinstance(value, list):
        return [numeric_result(v) for v in value]
    return value
