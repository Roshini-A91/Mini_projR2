"""Pre-score the unmodified demo with the trained model for quick local startup."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import csv
import json
from concurrent.futures import ProcessPoolExecutor

import joblib

from ml.predictor import Predictor
from ml.training import DATA, MODELS, NAME, demo_key


def init(model):
    global engine
    engine = Predictor(model, {})


def score(row):
    return engine.score(row, require_id=True, from_csv=True)


def build(model, workers=2):
    with (DATA / "demo_fleet.csv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    with ProcessPoolExecutor(workers, initializer=init, initargs=(model,)) as pool:
        result = []
        for i, r in enumerate(pool.map(score, rows, chunksize=8)):
            result.append(r)
            if i % 100 == 0:
                print("Cached", i, "of", len(rows))
    path = MODELS / "demo_scores.json"
    path.write_text(
        json.dumps({"key": demo_key(model), "readings": result}, allow_nan=False), encoding="utf8"
    )
    print("Cache complete", len(result))


if __name__ == "__main__":
    build(joblib.load(MODELS / NAME))
