"""P-2: contrato P1 de preparação (app.motor.analysis_context).

Portados SEM MUDAR VALOR ESPERADO de backend/tests/test_analysis_context.py (6b83059):
- test_identity_isolation_provenance_and_fingerprint (linhas 79-98)
- test_unknown_erp_semantics_not_promoted_to_consumption (linhas 101-107)
- test_equal_values_keep_declared_default_and_simulated_origins_separate (linhas 128-144)

Ficaram de fora (usam o legado analytics.calculate_material ou workspace_rules.classify_workspace,
que não fazem parte do núcleo V3): test_inclusive_boundaries_blank_days_and_before_after_unchanged_engine,
test_invalid_dates_never_infer_period_or_classification, test_empty_period_not_proof_of_complete_source_and_same_day_valid,
test_explicit_report_period_cannot_override_master_data, test_classifier_rejects_mixed_workspaces_and_synthetic_opening_is_not_supply.
As partes de prepare_analysis desses testes (bordas inclusivas, datas inválidas, período de 1 dia,
abertura sintética) ficam cobertas pelos casos do Golden Master V3 (tools/golden_v3/casos.py).
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as Row

from app.motor.analysis_context import prepare_analysis
from tests.motor.apoio import inputs


def test_identity_isolation_provenance_and_fingerprint():
    material, master, moves = inputs()
    context = prepare_analysis(material, master, moves)
    foreign = Row(**vars(moves[1])); foreign.id=999; foreign.workspace_id=11
    local = Row(**vars(moves[1])); local.id=998; local.material_id=2
    mixed = prepare_analysis(material, master, moves+[foreign,local])
    assert mixed.movements == context.movements
    assert mixed.source_version == context.source_version
    assert mixed.exclusions[-2:] != ()
    assert "999" not in str(mixed.metadata()) and "998" not in str(mixed.metadata())
    assert context.parameters["customer_abc"]["display"] == "ND"
    assert context.parameters["xyz_criticality"]["source"] == "agro_mro_default"
    assert context.parameters["purchasability"]["source"] == "agro_mro_default"
    assert prepare_analysis(material,master,list(reversed(moves))).source_version == context.source_version
    moves[1].quantity=Decimal("4")
    assert prepare_analysis(material,master,moves).source_version != context.source_version
    wrong_param=Row(workspace_id=11,material_id=1,lead_time_days=987)
    mismatch=prepare_analysis(material,master,moves,wrong_param)
    assert not mismatch.available and mismatch.parameters == {}
    assert "987" not in str(mismatch.metadata())


def test_unknown_erp_semantics_not_promoted_to_consumption():
    material, master, moves = inputs()
    moves[1].external_system="sap"; moves[1].external_type="UNAPPROVED"
    context=prepare_analysis(material,master,moves)
    assert not context.available
    assert any(i["code"]=="movement_semantics_unconfirmed" for i in context.issues)
    assert moves[1].quantity==Decimal("2") and moves[1].direction=="OUT"


def test_equal_values_keep_declared_default_and_simulated_origins_separate():
    material,master,moves=inputs()
    defaults=prepare_analysis(material,master,moves)
    master.xyz_source="customer";master.purchasability_source="customer"
    parameter=Row(workspace_id=10,material_id=1,service_level=Decimal("0.95"),
                  service_level_source="default",manual_safety_stock=Decimal("0"))
    declared=prepare_analysis(material,master,moves,parameter)
    assert defaults.parameters['xyz_criticality']['value']==declared.parameters['xyz_criticality']['value']=='X'
    assert defaults.source_version!=declared.source_version
    assert declared.parameters['purchasability']['source']=='customer'
    assert declared.parameters['manual_safety_stock']['availability']=='available'
    metadata=declared.metadata({'manual_safety_stock':0,'lead_time_days':20,'service_level':.99,
        'service_level_resolution':{'source':'simulation','status':'manual','version':None}},
        overrides={'lead_time_days':20,'service_level':.99})
    assert metadata['effective_parameter_origins']['manual_safety_stock']['source']=='customer_override'
    assert metadata['effective_parameter_origins']['lead_time_days']['source']=='simulation'
    assert metadata['effective_parameter_origins']['service_level']['source']=='simulation'
