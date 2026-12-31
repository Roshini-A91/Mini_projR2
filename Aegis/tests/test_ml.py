import unittest

import numpy as np
from sklearn.metrics import roc_auc_score

from app import METHODS, load_model
from ml.evaluation import rank_metrics
from ml.pipeline import probability
from ml.predictor import Predictor, level
from ml.schema import ACTIONABLE, FIELDS, columns, parse
from ml.trust import tier


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_model()
        cls.m = cls.engine.m
        cls.data = {k: cls.engine.score(v, METHODS) for k, v in cls.m["samples"].items()}

    def test_probabilities(self):
        for r in self.data.values():
            p = r["prediction"]["failure_probability"]
            self.assertTrue(0.0001 <= p <= 0.9999)
            self.assertEqual(int(p >= 0.5), r["prediction"]["predicted_failure"])
        self.assertEqual(
            [level(p) for p in (0, 0.25, 0.5, 0.8)], ["low", "moderate", "high", "critical"]
        )

    def test_shap(self):
        for r in self.data.values():
            sh = r["explanations"]["shap"]
            self.assertEqual(len(sh["contributions"]), 8)
            self.assertLess(sh["residual"], 0.05)
            self.assertAlmostEqual(
                sh["base"] + sum(i["value"] for i in sh["contributions"]), sh["output"], delta=0.05
            )

    def test_lime(self):
        for r in self.data.values():
            exp = r["explanations"]
            self.assertTrue(np.isfinite(exp["lime"]["r2"]))
            self.assertEqual(len(exp["lime"]["weights"]), 8)
            self.assertTrue(0 <= exp["agreement"] <= 1)
        self.assertEqual(
            self.data["high"]["explanations"]["lime"],
            self.engine.score(self.m["samples"]["high"], {"lime"})["explanations"]["lime"],
        )

    def test_cf(self):
        self.assertIsNone(self.data["healthy"]["explanations"]["counterfactual"])
        r = self.data["high"]
        cf = r["explanations"]["counterfactual"]
        self.assertTrue(cf["valid"])
        row = r["input"].copy()
        for edit in cf["edits"]:
            self.assertIn(FIELDS.index(edit["feature"]), ACTIONABLE)
            row[edit["feature"]] = edit["to"]
        p = probability(self.m, parse(row)[0])[0]
        self.assertAlmostEqual(cf["after"], p)
        self.assertLessEqual(p, 0.45)

    def test_trust(self):
        for r in self.data.values():
            t = r["trust"]
            self.assertTrue(0 <= t["score"] <= 1 and 0 <= t["estimated_probability_correct"] <= 1)
            self.assertAlmostEqual(sum(t["weights"]), 1.0)
            self.assertGreaterEqual(min(t["weights"]), 0.1)
            self.assertEqual(tier(self.m, t["score"]), t["tier"])
            self.assertAlmostEqual(t["score"], np.dot(t["weights"], list(t["components"].values())))

    def test_aliases(self):
        headers = [
            "Product ID",
            "Type",
            "Air temperature [K]",
            "Process temperature [K]",
            "Rotational speed [rpm]",
            "Torque [Nm]",
            "Tool wear [min]",
            "Vibration RMS",
            "Hours",
            "Machine failure",
        ]
        self.assertEqual(
            list(columns(headers)["matched"].values()), ["machine_id", *FIELDS, "failure"]
        )
        self.assertEqual(columns(["UDI", "RPM", "asset_id"])["matched"]["RPM"], "rotational_speed")

    def test_metrics(self):
        a = self.engine.evaluation
        self.assertEqual(a["trained_at"], self.m["trained_at"])
        for mode in ["before", "after"]:
            stats = a[mode]
            self.assertAlmostEqual(np.trace(stats["confusion"]) / stats["n"], stats["accuracy"])
            self.assertEqual(sum(stats["histogram"]), stats["n"])
        y = np.array([0, 0, 1, 1])
        p = np.array([0.2, 0.6, 0.6, 0.9])
        self.assertAlmostEqual(rank_metrics(p, y)[0], roc_auc_score(y, p))
        self.assertIsNone(Predictor(self.m, dict(a, trained_at="stale")).evaluation)
