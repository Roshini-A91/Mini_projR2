import shutil
import tempfile
import time
import unittest
from pathlib import Path

from app import DATA, MODELS, NAME, Registry, create_app


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name)
        for f in (NAME, "evaluation.json", "versions.json"):
            shutil.copy2(MODELS / f, path / f)
        cls.registry = Registry(path)
        cls.sample = cls.registry.active.m["samples"]["high"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.app = create_app(
            Path(self.tmpdir.name) / "test.db", seed=False, registry=self.registry
        )
        self.client = self.app.test_client()
        self.post = self.client.post

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_status(self):
        for url, keys in {
            "health": ["status"],
            "model-info": ["evaluation", "trust", "samples", "metrics", "features"],
            "paper": ["accuracy", "tiers", "ablation"],
            "evaluation": ["after", "before", "benchmark"],
            "fleet": ["count", "histogram"],
            "retrain/status": ["progress", "running"],
        }.items():
            r = self.client.get("/api/" + url)
            self.assertEqual(r.status_code, 200)
            self.assertTrue(all(k in r.json for k in keys))
        self.assertEqual(self.client.get("/api/template.csv").status_code, 200)
        self.assertIn(b"machine_id", self.client.get("/api/template.csv").data)
        a = self.post("/api/columns", json={"columns": ["Type", "RPM"]})
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.json["matched"]["RPM"], "rotational_speed")

    def test_bad_readings(self):
        for val in [True, {}, [], None, "3", float("inf"), float("nan"), -1, 151, 10**400]:
            r = self.post("/api/predict", json=dict(self.sample, torque=val))
            self.assertEqual(r.status_code, 400)
            self.assertIn("torque", r.json["error"])
        for data in [
            [],
            {},
            dict(self.sample, machine_type=""),
            dict(self.sample, timestamp="garbage"),
        ]:
            self.assertEqual(self.post("/api/predict", json=data).status_code, 400)
        self.assertEqual(self.post("/api/predict?methods=bad", json=self.sample).status_code, 400)
        self.assertEqual(
            self.post("/api/predict", data="{", content_type="application/json").status_code, 400
        )
        self.assertEqual(self.post("/api/ingest", json=self.sample).status_code, 400)
        self.assertEqual(self.client.delete("/api/fleet").status_code, 400)
        self.assertEqual(self.client.get("/api/machines/missing/history").status_code, 404)

    def test_examples(self):
        row = {k: v for k, v in self.sample.items() if k not in ("vibration", "operating_hours")}
        a = self.post("/api/predict?methods=none", json=row)
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.json["imputed"], ["vibration", "operating_hours"])
        self.assertIn("vibration", a.json["warnings"][0])
        self.assertEqual(a.json["explanations"], {})
        r = self.post("/api/explain?methods=shap,lime,counterfactual", json=self.sample)
        self.assertEqual(r.status_code, 200)
        self.assertIn("trust", r.json)
        self.assertIn("agreement", r.json["explanations"])
        a = self.post("/api/predict?save=1", json=self.sample)
        self.assertEqual(a.status_code, 200)
        self.assertTrue(a.json["machine_id"])
        self.assertIn("recommendation", a.json)

    def test_batch(self):
        r = self.post("/api/batch-predict?save=1&source=upload", json=[self.sample, {}, None])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json["invalid"], 2)
        self.assertTrue(r.json["results"][0]["ok"])
        self.assertEqual(self.client.get("/api/fleet").json["count"], 1)
        self.assertEqual(self.post("/api/batch-predict", json=[self.sample] * 501).status_code, 400)

    def test_ingest(self):
        row = dict(self.sample, machine_id="P-52")
        r = self.post("/api/ingest", json=row)
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.json["alert"])
        r = self.post("/api/ingest", json=[row, row])
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json["alerts"], 2)
        self.assertEqual(self.client.get("/api/fleet").json["at_risk"], 1)
        history = self.client.get("/api/machines/P-52/history")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json["history"]), 3)
        r = self.client.delete("/api/fleet?source=ingest")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json["deleted"], 3)

    def test_demo(self):
        self.assertEqual(self.post("/api/demo/load").status_code, 202)
        while self.client.get("/api/health").json["demo_status"] == "loading":
            time.sleep(0.05)
        f = self.client.get("/api/fleet").json
        self.assertEqual(f["count"], 24)
        self.assertEqual(len(f["machines"][0]["sparkline"]), 48)
        self.assertEqual(self.client.delete("/api/fleet?source=demo").json["deleted"], 1152)

    def test_bad_csv(self):
        lines = (DATA / "maintenance_data.csv").read_bytes().splitlines()
        zeros = [v for v in lines if v.endswith(b",0")]
        for data in [
            b"",
            b"abc",
            b"\xff",
            b"\n".join(lines[:30]),
            b"\n".join([lines[0]] + zeros[:350]),
        ]:
            self.assertEqual(
                self.post("/api/retrain", data=data, content_type="text/csv").status_code, 400
            )
        self.assertEqual(self.post("/api/retrain/restore").status_code, 404)

    def test_z_retrain_and_restore(self):
        before = self.client.get("/api/health").json["trained_at"]
        lines = (DATA / "maintenance_data.csv").read_bytes().splitlines()
        r = self.post("/api/retrain", data=b"\n".join(lines[:401]), content_type="text/csv")
        self.assertEqual(r.status_code, 202)
        while (status := self.client.get("/api/retrain/status").json)["running"]:
            time.sleep(0.15)
        self.assertEqual(status["stage"], "Complete", status)
        self.assertNotEqual(self.client.get("/api/health").json["trained_at"], before)
        self.assertTrue(status["can_restore"])
        self.assertEqual(self.post("/api/retrain/restore").status_code, 200)
        self.assertEqual(self.client.get("/api/health").json["trained_at"], before)
