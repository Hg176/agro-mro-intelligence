"""Auditable input preparation. No statistical formulas or database writes live here."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import hashlib
import json
import math


CONTEXT_VERSION = "agro-mro-analysis-context-1.0.0"
MASTER_FIELDS = ("registered_on", "initial_stock", "initial_stock_date", "opening_balance_timing",
                 "final_stock", "final_stock_date", "maximum_stock", "average_price", "customer_abc",
                 "xyz_criticality", "xyz_source", "purchasability", "purchasability_source", "lead_time_days")
PARAMETER_FIELDS = ("lead_time_days", "service_level", "service_level_source", "review_period_days",
                    "package_multiple", "lead_time_std_dev", "manual_safety_stock", "manual_reorder_point",
                    "manual_maximum_stock", "selected_scenario")
MOVEMENT_FIELDS = ("id", "material_id", "workspace_id", "occurred_on", "direction", "quantity",
                   "unit_price", "source", "external_system", "external_type", "mapping_version", "fingerprint")


def plain(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def fields(row, names):
    return {name: plain(getattr(row, name, None)) for name in names}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), default=str).encode()).hexdigest()


def period_validation(master):
    start = getattr(master, "initial_stock_date", None)
    end = getattr(master, "final_stock_date", None)
    issues = []
    for key, value, label in (("initial_stock_date", start, "Data inicial do saldo"),
                              ("final_stock_date", end, "Data final do saldo")):
        if not isinstance(value, date):
            issues.append({"code": "missing_date" if value is None else "invalid_date", "field": key,
                           "message": f"Corrija {label} em Dados Mestres."})
    if not issues and start > end:
        issues.append({"code": "inverted_dates", "field": "final_stock_date",
                       "message": "Em Dados Mestres, a Data final do saldo deve ser igual ou posterior à Data inicial do saldo."})
    return (start, end) if not issues else None, issues


def parameter_origins(master, parameter):
    def entry(value, source, precedence, version=None):
        return {"value": plain(value), "source": source, "precedence": precedence,
                "availability": "available" if value is not None else "not_declared", "rule_version": version}
    result = {name: entry(getattr(master, name, None), "master_data", "declared")
              for name in MASTER_FIELDS if name not in {"xyz_source", "purchasability_source"}}
    result["customer_abc"]["display"] = getattr(master, "customer_abc", None) or "ND"
    for name, source_name in (("xyz_criticality", "xyz_source"), ("purchasability", "purchasability_source")):
        result[name]["source"] = getattr(master, source_name, None) or "legacy_unconfirmed"
        result[name]["precedence"] = "persisted_value; no implicit replacement"
    for name in PARAMETER_FIELDS:
        if name == "service_level_source":
            continue
        result[name] = entry(getattr(parameter, name, None), "planning_parameter" if parameter else "not_declared",
                             "stored_parameter; origin not recorded" if parameter else "unavailable")
    if parameter is not None:
        result["service_level"]["source"] = getattr(parameter, "service_level_source", None) or "legacy_unconfirmed"
    # Keep both MD and planning lead times, without silently overwriting their provenance.
    result["master_lead_time_days"] = entry(getattr(master, "lead_time_days", None), "master_data", "declared")
    return result


@dataclass(frozen=True)
class AnalysisContext:
    identity: dict
    period: dict | None
    movements: tuple
    exclusions: tuple
    prior_outputs: tuple
    issues: tuple
    parameters: dict
    source_version: str

    @property
    def available(self):
        return not self.issues

    def metadata(self, effective_parameters=None, *, overrides=None):
        result = {"contract_version": CONTEXT_VERSION, "identity": self.identity,
                  "status": "available" if self.available else "unavailable", "period": self.period,
                  "source_version": self.source_version, "version_kind": "content_sha256_not_import_receipt",
                  "parameters": self.parameters, "issues": list(self.issues),
                  "eligible_movement_ids": [getattr(m, "id", None) for m in self.movements],
                  "excluded_movements": list(self.exclusions),
                  "prior_output_ids": [getattr(m, "id", None) for m in self.prior_outputs],
                  "source_completeness": "not_proven", "movement_unit": self.identity["unit"],
                  "movement_unit_origin": "material; transaction unit not stored"}
        if effective_parameters is not None:
            result["effective_parameters"] = {k: plain(v) for k, v in effective_parameters.items()}
            origins = {}
            for name, value in effective_parameters.items():
                original_name = {"opening_stock": "initial_stock", "declared_average_price": "average_price",
                                 "period_start": "initial_stock_date", "as_of": "final_stock_date"}.get(name, name)
                original = self.parameters.get(original_name, {})
                origins[name] = {"value": plain(value), "source": original.get("source", "derived_metadata"),
                                 "availability": "available" if value is not None else "not_declared",
                                 "precedence": original.get("precedence", "existing_engine_contract"),
                                 "rule_version": original.get("rule_version")}
                if original.get("value") is None and value is not None and name in {"opening_stock", "selected_scenario"}:
                    origins[name].update(source="legacy_engine_default", precedence="applied_only_without_stored_value")
                if name.startswith("manual_") and value is not None:
                    origins[name].update(source="customer_override", precedence="explicit_override")
                if name in (overrides or {}):
                    origins[name].update(source="simulation", precedence="scenario_override_not_persisted")
            service = effective_parameters.get("service_level_resolution") or {}
            if service:
                origins["service_level"].update(source=service.get("source"),
                    precedence=service.get("status"), rule_version=service.get("version"))
            result["effective_parameter_origins"] = origins
            result["calculation_version"] = digest([self.source_version, result["effective_parameters"]])
            if overrides:
                result["simulation_overrides"] = overrides
        return result


def prepare_analysis(material, master, movements, parameter=None, *, require_parameters=False):
    """Select immutable references to the original rows; never correct or delete them.

    The existing model stores direction, not ERP consumption semantics. External ERP
    types require an approved eligibility contract before definitive demand analysis.
    """
    identity = fields(material, ("workspace_id", "id", "code", "location", "unit"))
    window, issues = period_validation(master)
    if require_parameters and parameter is None:
        issues.append({"code": "missing_parameters", "field": "planning_parameter",
                       "message": "Informe os parâmetros de planejamento deste SKU + Local."})
    if any(identity[key] in (None, "") for key in ("workspace_id", "id", "code", "location")):
        issues.append({"code": "missing_identity", "field": "identity", "message": "Informe Workspace, SKU e Local da análise."})
    for row, label in ((master, "master_data"), (parameter, "planning_parameter")):
        if row is not None and (getattr(row, "workspace_id", None) != identity["workspace_id"] or
                                getattr(row, "material_id", None) != identity["id"]):
            issues.append({"code": "identity_mismatch", "field": label,
                           "message": "Cadastro ou parâmetro não pertence ao Workspace + SKU + Local."})
    selected, excluded, prior, originals = [], [], [], []
    for move in sorted(movements, key=lambda m: (str(getattr(m, "occurred_on", "")), getattr(m, "id", 0) or 0)):
        if (getattr(move, "workspace_id", None) != identity["workspace_id"] or
                getattr(move, "material_id", None) != identity["id"]):
            # No identifiers or private values from another identity in the response.
            excluded.append({"id": None, "reason": "outside_identity"})
            continue
        originals.append(fields(move, MOVEMENT_FIELDS))
        reason = None
        day = getattr(move, "occurred_on", None)
        if getattr(move, "source", None) == "homologation_initial_stock":
            reason = "synthetic_opening_balance"
        elif window is None:
            reason = "period_unavailable"
        elif not isinstance(day, date):
            reason = "invalid_movement_date"
        elif day < window[0]:
            reason = "before_period"
            if move.direction == "OUT" and getattr(move, "external_system", None) in (None, "standard"):
                prior.append(move)
        elif day > window[1]:
            reason = "after_period"
        elif move.direction not in {"IN", "OUT"}:
            reason = "unrecognized_direction"
        elif getattr(move, "external_system", None) not in (None, "standard"):
            reason = "movement_semantics_unconfirmed"
        else:
            try:
                valid_quantity = math.isfinite(float(move.quantity)) and float(move.quantity) > 0
            except (TypeError, ValueError):
                valid_quantity = False
            if not valid_quantity:
                reason = "invalid_quantity"
        if reason:
            excluded.append({"id": move.id, "reason": reason})
            if reason in {"invalid_movement_date", "unrecognized_direction", "movement_semantics_unconfirmed", "invalid_quantity"}:
                issues.append({"code": reason, "field": "movements", "movement_id": move.id,
                               "message": "Movimentação inválida ou sem regra de elegibilidade estatística homologada; revise a origem antes de calcular."})
        else:
            selected.append(move)
    period = {"start": window[0].isoformat(), "end": window[1].isoformat(),
              "days": (window[1] - window[0]).days + 1, "source": "master_data", "boundary": "inclusive"} if window else None
    # Invalid linked records never expose their parameters in the public context.
    wrong_identity = any(i["code"] == "identity_mismatch" for i in issues)
    origins = {} if wrong_identity else parameter_origins(master, parameter)
    version = digest({"contract": CONTEXT_VERSION, "identity": identity, "period": period,
                      "master": {} if wrong_identity else fields(master, MASTER_FIELDS),
                      "parameters": origins, "movements": originals})
    return AnalysisContext(identity, None if wrong_identity else period, tuple(selected), tuple(excluded), tuple(prior),
                           tuple(issues), origins, version)
