"""P-3: classifications.py (ABC de consumo e PQR por frequência, Baseline V1).

Portado de backend/tests/test_classifications.py (6b83059). Única mudança: o import
app.classifications -> app.motor.classifications. Valores esperados intactos.
"""
import unittest
from datetime import date

from app.motor.classifications import abc_consumption, pqr_frequency


class ClassificationTests(unittest.TestCase):
    def test_abc_daily_consumption_value_zero_and_new_item(self):
        rows = [
            {"material_id": 1, "code": "001", "location": "A", "outgoing_quantity": 70, "unit_cost": 1},
            {"material_id": 2, "code": "002", "location": "A", "outgoing_quantity": 20, "unit_cost": 1},
            {"material_id": 3, "code": "003", "location": "A", "outgoing_quantity": 10, "unit_cost": 1},
            {"material_id": 4, "code": "004", "location": "A", "outgoing_quantity": 0, "unit_cost": 1},
            {"material_id": 5, "code": "005", "location": "A", "outgoing_quantity": 0, "unit_cost": 1,
             "registered_on": date(2026, 9, 1)},
        ]
        result = abc_consumption(rows, as_of=date(2026, 10, 4), window_days=10)
        self.assertEqual([result[key]["grade"] for key in range(1, 6)], ["A", "B", "C", "D", "N"])
        self.assertEqual(result[1]["daily_consumption_value"], 7.0)
        self.assertEqual(result[1]["cumulative_share"], 0.7)

    def test_pqr_frequency_uses_transactions_not_abc_value(self):
        as_of = date(2026, 10, 4)
        results = [pqr_frequency(entries=n, outputs=n, window_days=365,
                                 registered_on=None, as_of=as_of) for n in (0, 2, 3, 12)]
        self.assertEqual([row["output_grade"] for row in results], ["S", "R", "Q", "P"])
        self.assertEqual(results[3]["tmea_days"], round(365 / 12, 4))
        recent = pqr_frequency(entries=50, outputs=50, window_days=365,
                               registered_on=date(2026, 9, 1), as_of=as_of)
        self.assertEqual((recent["entry_grade"], recent["output_grade"]), ("n", "N"))

    def test_customer_thresholds_change_letters_without_changing_default(self):
        rows = [
            {"material_id": 1, "code": "A", "location": "1", "outgoing_quantity": 70, "unit_cost": 1},
            {"material_id": 2, "code": "B", "location": "1", "outgoing_quantity": 30, "unit_cost": 1},
        ]
        default = abc_consumption(rows, as_of=date(2026, 10, 4), window_days=365)
        custom = abc_consumption(rows, as_of=date(2026, 10, 4), window_days=365,
                                 cut_a=.60, cut_b=.80)
        self.assertEqual((default[1]["grade"], custom[1]["grade"]), ("A", "B"))
        default_pqr = pqr_frequency(entries=5, outputs=5, window_days=365,
                                    registered_on=None, as_of=date(2026, 10, 4))
        custom_pqr = pqr_frequency(entries=5, outputs=5, window_days=365,
                                   registered_on=None, as_of=date(2026, 10, 4),
                                   entry_q=6, entry_p=20, output_q=4, output_p=5)
        self.assertEqual((default_pqr["entry_grade"], custom_pqr["entry_grade"]), ("q", "r"))
        self.assertEqual((default_pqr["output_grade"], custom_pqr["output_grade"]), ("Q", "P"))

    def test_same_new_item_window_applies_to_abc_and_both_pqr_directions(self):
        as_of = date(2026, 10, 4)
        rows = [{"material_id": 1, "code": "RECENT", "location": "A",
                 "outgoing_quantity": 10, "unit_cost": 1,
                 "registered_on": date(2026, 9, 1)}]
        assert abc_consumption(rows, as_of=as_of, window_days=365)[1]["grade"] == "N"
        assert abc_consumption(rows, as_of=as_of, window_days=365,
                               new_item_days=30)[1]["grade"] == "C"
        default = pqr_frequency(entries=12, outputs=12, window_days=365,
                                registered_on=date(2026, 9, 1), as_of=as_of)
        custom = pqr_frequency(entries=12, outputs=12, window_days=365,
                               registered_on=date(2026, 9, 1), as_of=as_of,
                               new_item_days=30)
        self.assertEqual((default["entry_grade"], default["output_grade"]), ("n", "N"))
        self.assertEqual((custom["entry_grade"], custom["output_grade"]), ("p", "P"))


if __name__ == "__main__":
    unittest.main()
