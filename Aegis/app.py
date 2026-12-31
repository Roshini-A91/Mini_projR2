"""Aegis runs on loopback. Start with python app.py from the project directory."""

import os

for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[key] = "1"
import csv
import io
import json
import shutil
import threading
from pathlib import Path
from urllib.parse import urlsplit

import joblib
import sklearn
from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from ml.csv_import import explain_rows, score_csv
from ml.predictor import Predictor
from ml.schema import FEATURES, FIELDS, as_dict, columns, labelled_csv, machine_id
from ml.store import Store
from ml.training import DATA, MODELS, NAME, bundled, save, train

METHODS = {"shap", "lime", "counterfactual"}


def load_model(folder=MODELS):
    meta = json.loads((folder / "versions.json").read_text(encoding="utf8"))
    if meta["versions"]["scikit-learn"] != sklearn.__version__:
        raise ValueError("Stored scikit-learn version differs.")
    m = joblib.load(folder / NAME)
    if m["versions"]["scikit-learn"] != sklearn.__version__:
        raise ValueError("Incompatible estimator version.")
    ev = json.loads((folder / "evaluation.json").read_text(encoding="utf8"))
    return Predictor(m, ev)


class Registry:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.lock = threading.Lock()
        self.backup = self.folder / "backup"
        self.status = {"stage": "Ready", "progress": 0, "running": False}
        try:
            self.active = load_model(self.folder)
        except (OSError, ValueError, ImportError, AttributeError, KeyError, EOFError) as e:
            print("Building compatible compact model.", e, flush=True)
            if (self.folder / NAME).exists():
                self.snapshot(self.folder / "incompatible")
            m, ev = train(bundled(), True)
            save(m, ev, self.folder)
            self.active = Predictor(m, ev)

    def snapshot(self, dest):
        dest.mkdir(parents=True, exist_ok=True)
        for name in (NAME, "evaluation.json", "versions.json"):
            if (self.folder / name).exists():
                shutil.copy2(self.folder / name, dest / name)

    def update(self, stage, progress):
        self.status = dict(self.status, stage=stage, progress=progress)

    def start(self, xy):
        if not self.lock.acquire(blocking=False):
            return False
        self.status = {
            "stage": "Checking training data",
            "progress": 1,
            "running": True,
            "before": summary(self.active),
        }

        def run():
            try:
                m, ev = train(xy, False, self.update, "uploaded")
                candidate = Predictor(m, ev)
                self.snapshot(self.backup)
                save(m, ev, self.folder)
                self.active = candidate
                self.status = dict(
                    self.status,
                    stage="Complete",
                    progress=100,
                    after=summary(candidate),
                    running=False,
                )
            except Exception as e:  # noqa: BLE001 - background task must always report failure
                self.status = dict(
                    self.status, stage="Training failed", error=str(e), running=False
                )
            finally:
                self.lock.release()

        threading.Thread(target=run, daemon=True).start()
        return True

    def restore(self):
        if not self.lock.acquire(blocking=False):
            return False
        try:
            old = load_model(self.backup)
            if not old.evaluation:
                raise ValueError("Backup evaluation is missing or stale.")
            save(old.m, old.evaluation, self.folder)
            self.active = old
            self.status = {"stage": "Restored", "progress": 100, "running": False}
            return True
        finally:
            self.lock.release()


def summary(engine):
    if engine.evaluation:
        return {k: engine.evaluation["after"][k] for k in ("accuracy", "roc_auc", "ece", "f1")}


def info(engine):
    m = engine.m
    ev = engine.evaluation
    return {
        "trained_at": m["trained_at"],
        "source": m["source"],
        "features": FEATURES,
        "samples": m["samples"],
        "counts": m["counts"],
        "versions": m["versions"],
        "compact": m["compact"],
        "metrics": summary(engine),
        "evaluation": ev,
        "importance": m["importance"].tolist(),
        "configuration": {
            "gbdt": m["gb"].n_estimators,
            "rf": m["rf"].n_estimators,
            "gb_depth": m["gb"].max_depth,
            "rf_depth": m["rf"].max_depth,
            "beta": m["beta"].tolist(),
            "background": len(m["background"]),
            "lime_samples": 1500,
        },
        "trust": {
            "weights": m["variants"]["Deployed"].tolist(),
            "free": m["variants"]["C+S+R free"].tolist(),
            "thresholds": m["thresholds"],
            "reliability": m["reliability"].tolist(),
            "sample": m["trust_sample"],
            "errors": m["trust_errors"],
        },
        "absent": m["absent"],
        "medians": as_dict(m["med"]),
    }


def payload():
    if not request.is_json:
        raise ValueError("Expected application/json.")
    return request.get_json()


def records(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 500:
        raise ValueError("Provide between 1 and 500 readings.")
    return value


def create_app(db_path=DATA / "aegis.db", folder=MODELS, seed=True, registry=None):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=24 * 1024 * 1024)
    app.json.sort_keys = False
    reg = registry or Registry(folder)
    db = Store(db_path)
    app.extensions.update(registry=reg, store=db)
    if seed and db.new:
        db.seeding(reg.active)

    @app.before_request
    def local_only():
        if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
            return jsonify(error="Use localhost or 127.0.0.1."), 403
        origin = request.headers.get("Origin")
        if origin and request.method != "GET" and urlsplit(origin).netloc != request.host:
            return jsonify(error="Same-origin requests only."), 403

    @app.after_request
    def headers(res):
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["X-Frame-Options"] = "DENY"
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'"
        )
        if request.path.startswith("/api/"):
            res.headers["Cache-Control"] = "no-store"
        return res

    @app.errorhandler(ValueError)
    @app.errorhandler(OverflowError)
    @app.errorhandler(RecursionError)
    def invalid(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(HTTPException)
    def bad_request(e):
        return jsonify(error=e.description), e.code

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", trained_at=reg.active.m["trained_at"], demo_status=db.status)

    @app.get("/api/model-info")
    def model_info():
        return jsonify(info(reg.active))

    @app.get("/api/paper")
    def paper():
        return jsonify(json.loads((DATA / "paper.json").read_text(encoding="utf8")))

    @app.get("/api/evaluation")
    def evaluation():
        ev = reg.active.evaluation
        if not ev:
            return jsonify(error="No matching evaluation. Rebuild this model."), 409
        return jsonify(ev)

    @app.post("/api/columns")
    def headers_report():
        data = payload()
        return jsonify(columns(data.get("columns") if isinstance(data, dict) else data))

    @app.get("/api/template.csv")
    def template():
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=["machine_id", *FIELDS])
        writer.writeheader()
        for k, row in reg.active.m["samples"].items():
            writer.writerow(dict(machine_id="EX-" + k.upper(), **row))
        return Response(
            stream.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=aegis-template.csv"},
        )

    @app.post("/api/predict")
    @app.post("/api/explain")
    def predict():
        raw = request.args.get("methods", "shap,lime,counterfactual")
        methods = set() if raw == "none" else set(raw.split(","))
        if methods - METHODS:
            raise ValueError("Choose shap, lime, counterfactual or none.")
        r = reg.active.score(payload(), methods)
        if request.path.endswith("/explain"):
            return jsonify(
                {k: r[k] for k in ("trust", "explanations", "warnings", "imputed", "latency_ms")}
            )
        if request.args.get("save") == "1":
            db.insert([r], "manual")
        return jsonify(r)

    @app.post("/api/import-csv")
    def import_csv():
        if request.mimetype != "text/csv":
            raise ValueError("Submit UTF-8 CSV as text/csv.")
        engine = reg.active
        expected = request.headers.get("X-Aegis-Model")
        if expected and expected != engine.m["trained_at"]:
            return jsonify(error="Model changed during import. Restart the import."), 409
        return jsonify(
            score_csv(engine, request.get_data(), db if request.args.get("save") == "1" else None)
        )

    @app.post("/api/import-details")
    def import_details():
        data = payload()
        if not isinstance(data, dict):
            raise ValueError("Provide the imported rows and trained_at.")  # noqa: TRY004 - invalid JSON payload
        engine = reg.active
        if data.get("trained_at") != engine.m["trained_at"]:
            return jsonify(error="Model changed. Rescore the CSV before requesting details."), 409
        return jsonify(explain_rows(engine, records(data.get("rows")), db))

    @app.post("/api/batch-predict")
    def batch():
        data = payload()
        rows = records(data.get("rows") if isinstance(data, dict) else data)
        source = request.args.get("source", "upload")
        if source != "upload":
            raise ValueError("Batch source must be upload.")
        engine = reg.active
        valid, results = [], []
        for i, row in enumerate(rows, 1):
            try:
                r = engine.score(row)
                valid.append(r)
                results.append(
                    {
                        "ok": True,
                        "row": i,
                        "probability": r["prediction"]["failure_probability"],
                        "risk_level": r["prediction"]["risk_level"],
                        "tier": r["trust"]["tier"],
                        "trust": r["trust"]["score"],
                        "top_driver": r["top_driver"],
                        "imputed": r["imputed"],
                        "warnings": r["warnings"],
                        "input": r["input"],
                    }
                )
            except (ValueError, OverflowError) as e:
                results.append({"ok": False, "row": i, "error": str(e)})
        if request.args.get("save") == "1":
            db.insert(valid, source)
        for item, r in zip((i for i in results if i["ok"]), valid):
            item["machine_id"] = r["machine_id"]
        return jsonify(results=results, valid=len(valid), invalid=len(rows) - len(valid))

    @app.post("/api/ingest")
    def ingest():
        data = payload()
        single = isinstance(data, dict)
        source = request.args.get("source", "ingest")
        if source not in ("ingest", "simulation"):
            raise ValueError("Unknown ingest source.")
        engine = reg.active
        rows = [engine.score(v, require_id=True) for v in records([data] if single else data)]
        db.insert(rows, source)
        for row in rows:
            row["alert"] = bool(row["prediction"]["predicted_failure"])
        return jsonify(
            rows[0] if single else {"results": rows, "alerts": sum(r["alert"] for r in rows)}
        ), 201

    @app.get("/api/fleet")
    def fleet():
        return jsonify(db.fleet(reg.active.m["trained_at"]))

    @app.get("/api/machines/<mid>/history")
    def history(mid):
        rows = db.history(machine_id(mid))
        if not rows:
            return jsonify(error="Unknown machine."), 404
        return jsonify(machine_id=mid, history=rows)

    @app.post("/api/demo/load")
    def demo():
        if not db.seeding(reg.active):
            return jsonify(error="Demo is already loading."), 409
        return jsonify(status="loading"), 202

    @app.delete("/api/fleet")
    def clear():
        source = request.args.get("source")
        if source not in ("demo", "ingest", "simulation", "manual", "upload", "all"):
            raise ValueError("Specify a source to clear.")
        if source in ("demo", "all") and db.status == "loading":
            return jsonify(error="Wait for demo to finish loading."), 409
        return jsonify(deleted=db.clear(source))

    @app.post("/api/retrain")
    def retrain():
        raw = request.files["file"].read() if "file" in request.files else request.get_data()
        if not reg.start(labelled_csv(raw)):
            return jsonify(error="Training is already running."), 409
        return jsonify(reg.status), 202

    @app.get("/api/retrain/status")
    def status():
        return jsonify(**reg.status, can_restore=(reg.backup / NAME).exists())

    @app.post("/api/retrain/restore")
    def restore():
        if not (reg.backup / NAME).exists():
            return jsonify(error="No previous model available."), 404
        if not reg.restore():
            return jsonify(error="Training in progress."), 409
        return jsonify(status="restored", metrics=summary(reg.active))

    return app


if __name__ == "__main__":
    create_app().run(
        host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False, threaded=True
    )
