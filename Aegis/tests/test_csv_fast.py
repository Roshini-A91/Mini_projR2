import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app import DATA, MODELS, Registry, create_app
from ml.pipeline import probability
from ml.schema import FIELDS, as_dict, parse


class CsvImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = Registry(MODELS)

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.client = create_app(
            Path(t.name) / "db", registry=self.registry, seed=False
        ).test_client()
        self.header = "Product ID,UDI,Type,Air temperature [K],Process temperature [K],RPM,Torque [Nm],Tool wear [min]\r\n"
        self.data = self.header + "A-1,1,M,302,312,1580,40,65\r\nA-2,2,L,300,310,1652,36,46"

    def upload(self, text, save=False):
        return self.client.post(
            "/api/import-csv?save=" + str(int(save)), data=text, content_type="text/csv"
        )

    def test_all_probabilities(self):
        raw = (DATA / "maintenance_data.csv").read_bytes()
        e = self.registry.active
        with patch.object(e.engine, "signals", side_effect=AssertionError("Blocking SHAP call")):
            result = self.upload(raw)
        self.assertEqual(result.status_code, 200)
        actual = result.json["results"]
        # Compare with the original ensemble from the independent JSON input path.
        reader = csv.DictReader(io.StringIO(raw.decode()))
        x = np.array([parse(r, e.m["med"], from_csv=True)[0] for r in reader])
        self.assertEqual(len(actual), len(x))
        np.testing.assert_allclose(
            [r["probability"] for r in actual], probability(e.m, x), rtol=0, atol=1e-12
        )
        for i in [0, len(x) // 2, len(x) - 1]:
            single = self.client.post("/api/predict?methods=none", json=as_dict(x[i])).json
            self.assertAlmostEqual(
                single["prediction"]["failure_probability"], actual[i]["probability"], places=12
            )
            self.assertEqual(single["prediction"]["risk_level"], actual[i]["risk_level"])

    def test_save_details_and_validation(self):
        v = self.upload("\ufeff" + self.data, True).json
        r = v["results"][0]
        self.assertEqual(r["machine_id"], "A-1")
        self.assertEqual(r["imputed"], FIELDS[-2:])
        self.assertEqual(self.client.get("/api/fleet").json["tiers"]["Unscored"], 2)
        original = {k: x for k, x in r["input"].items() if k not in r["imputed"]}
        original["machine_id"] = r["machine_id"]
        details = {
            "trained_at": v["trained_at"],
            "rows": [{"input": original, "reading_id": r["reading_id"]}],
        }
        direct = self.client.post("/api/predict?methods=none", json=original).json
        self.assertEqual(r["warnings"], direct["warnings"])
        self.assertEqual(
            self.client.post(
                "/api/import-details", json=dict(details, trained_at="stale")
            ).status_code,
            409,
        )
        returned = self.client.post("/api/import-details", json=details).json["results"][0]
        self.assertEqual(returned["trust"], direct["trust"]["score"])
        self.assertEqual(returned["tier"], direct["trust"]["tier"])
        self.assertEqual(returned["top_driver"], direct["top_driver"])
        hist = self.client.get("/api/machines/A-1/history").json["history"]
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["trust_score"], direct["trust"]["score"])
        self.assertEqual(self.client.get("/api/fleet").json["tiers"]["Unscored"], 1)
        original["torque"] += 10
        self.assertEqual(self.client.post("/api/import-details", json=details).status_code, 400)

    def test_bad_rows(self):
        bad = "\nC,3,M,302,312,1580,nan,65\nD,4,M,302,312,1580,61,599\nToo,short"
        v = self.upload(self.data + bad).json
        self.assertEqual((v["valid"], v["invalid"]), (2, 3))
        self.assertEqual([r["row"] for r in v["results"]], [1, 2, 3, 4, 5])
        self.assertIn("torque", v["results"][2]["error"])
        self.assertIn("tool_wear", v["results"][3]["error"])
        self.assertEqual(self.client.get("/api/fleet").json["count"], 0)
        for data in [
            "",
            b"\xff",
            self.header,
            "Type,Hours\nL,200",
            "Type,Type\nL,L",
            self.data + '\n"oops',
        ]:
            self.assertEqual(self.upload(data).status_code, 400)

    def test_csv_quoted_and_outside(self):
        data = self.header.strip() + ',Notes\r\n"C-1",7,L,271,310,1200,45,52,"two,\r\nlines"'
        result = self.upload(data).json
        self.assertEqual(result["valid"], 1)
        self.assertIn("air_temperature", result["results"][0]["warnings"][-1])
