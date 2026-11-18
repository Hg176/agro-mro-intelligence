"""Approved N/cost policy with unchanged ABC/PQR formulas and P1 selection."""
from datetime import date
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction

from .analysis_context import digest, prepare_analysis
from .approved_quantity import decimal_value
from .classifications import DEFAULT_CLASSIFICATION_SETTINGS, is_new_item, pqr_frequency

VERSION = "agro-mro-approved-classification-v3-1.0.1"


def approved_abc(rows, *, cut_a, cut_b, new_item_days):
    """Exact cumulative boundaries for declared decimal quantities/prices.

    The approved 80/95 rule and deterministic tie order are unchanged. Rational
    daily values avoid binary64 moving an exact 95% boundary into class C.
    This adapter leaves the legacy/SIO comparison implementation untouched.
    """
    measured = [(row, Fraction(row['outgoing_quantity']) * Fraction(row['unit_cost']) / row['window_days'])
                for row in rows]
    measured.sort(key=lambda pair: (-pair[1], str(pair[0]['code']), str(pair[0]['location']), pair[0]['material_id']))
    total = sum((value for _, value in measured), Fraction(0))
    accumulated = Fraction(0)
    result = {}
    for row, value in measured:
        accumulated += value
        share = accumulated / total if total else None
        grade = 'D' if value == 0 else 'A' if share <= Fraction(str(cut_a)) else 'B' if share <= Fraction(str(cut_b)) else 'C'
        if is_new_item(row['registered_on'], row['as_of'], new_item_days):
            grade = 'N'
        result[row['material_id']] = {'grade': grade, 'daily_consumption_value': round(float(value), 4),
                                     'cumulative_share': round(float(share), 6) if share is not None and value > 0 else None}
    return result


def consumption_evidence(context):
    return tuple(m for m in (*context.prior_outputs, *context.movements)
                 if m.direction == "OUT" and isinstance(m.occurred_on, date)
                 and m.occurred_on <= date.fromisoformat(context.period["end"])
                 and getattr(m, "external_system", None) in (None, "standard")
                 and getattr(m, "source", None) != "homologation_initial_stock"
                 and decimal_value(m.quantity) is not None and decimal_value(m.quantity) > 0)


def classify_approved(materials, masters, movements, settings=None, *, historical_consumption=None):
    if len({m.workspace_id for m in materials}) > 1:
        raise ValueError("Classification population must be workspace-isolated")
    settings = settings or DEFAULT_CLASSIFICATION_SETTINGS
    contexts = {m.id: prepare_analysis(m, masters.get(m.id), movements.get(m.id, [])) for m in materials}
    results, population = {}, []
    for item in materials:
        context, master = contexts[item.id], masters.get(item.id)
        result = {"classification_version": VERSION, "output_grade": None, "entry_grade": None,
                  "abc_consumption": None, "status": "unavailable", "analysis_context": context.metadata(),
                  "n_evidence_ids": [], "n_state": "unavailable", "cost_source": "master_accounting"}
        results[item.id] = result
        if not context.available or not context.movements:
            result["reason"] = "analysis_unavailable" if not context.available else "movements_insufficient"
            continue
        evidence = consumption_evidence(context)
        historical = (historical_consumption or {}).get(item.id, [])
        registered = None if evidence or historical else master.registered_on
        result.update(n_evidence_ids=[m.id for m in evidence],
                      n_historical_evidence=historical,
                      n_state="released_by_consumption" if evidence else "released_by_preserved_consumption" if historical else "age_policy_without_consumption_evidence")
        start, end = date.fromisoformat(context.period["start"]), date.fromisoformat(context.period["end"])
        days = (end - start).days + 1
        cost = decimal_value(master.average_price)
        result.update(pqr_frequency(entries=sum(m.direction == "IN" for m in context.movements),
            outputs=sum(m.direction == "OUT" for m in context.movements), window_days=days,
            registered_on=registered, as_of=end, entry_q=settings["pqr_entry_q"], entry_p=settings["pqr_entry_p"],
            output_q=settings["pqr_output_q"], output_p=settings["pqr_output_p"], new_item_days=settings["new_item_days"]))
        result["classification_version"] = VERSION
        if cost is None or cost < 0:
            result.update(reason="accounting_cost_missing_or_invalid")
            continue
        outgoing = sum((decimal_value(m.quantity) for m in context.movements if m.direction == "OUT"), Decimal(0))
        population.append({"material_id": item.id, "code": item.code, "location": item.location,
                           "outgoing_quantity": outgoing, "unit_cost": cost, "window_days": days,
                           "as_of": end, "registered_on": registered})
        result.update(status="available", reason=None)
    # V3 ABC_PQR!P groups the Pareto denominator by equal declared start/end.
    # A known member with an unavailable consumption base blocks that cohort;
    # an incomplete population must not silently redistribute its percentages.
    cohorts = defaultdict(list)
    for item in materials:
        period = contexts[item.id].period
        if period:
            cohorts[(period['start'], period['end'])].append(item.id)
    indexed = {row['material_id']: row for row in population}
    abc = {}
    for period, members in cohorts.items():
        complete = all(i in indexed for i in members)
        for i in members:
            results[i].update(cohort_period={'start':period[0],'end':period[1]},cohort_members=members,
                              cohort_status='eligible' if complete else 'incomplete')
        if not complete:
            for i in members:
                results[i].update(status='unavailable',reason='abc_cohort_incomplete')
            continue
        rows = [indexed[i] for i in members]
        abc.update(approved_abc(rows,
            cut_a=settings['abc_a'], cut_b=settings['abc_b'], new_item_days=settings['new_item_days']))
    version = digest({"version": VERSION, "settings": settings, "population": population,
                      "n_evidence": {k: v["n_evidence_ids"] for k, v in results.items()},
                      "historical_consumption": historical_consumption or {},
                      "input_versions": {k: c.source_version for k, c in contexts.items()}})
    for item_id, result in results.items():
        result.update(cohort_version=version, cohort_size=len(population), excluded_positions=len(materials) - len(population))
        if item_id in abc:
            result.update(abc_consumption=abc[item_id]["grade"], abc_daily_value=abc[item_id]["daily_consumption_value"],
                          cumulative_share=abc[item_id]["cumulative_share"])
    return results
