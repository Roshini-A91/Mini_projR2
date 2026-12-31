"""Reusable training for bundled data, uploads and compact startup fallback."""

import hashlib
import json
import os
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

import joblib
import numpy as np

from .explain import Explain
from .pipeline import SEED, fill, fit_stack, probability, split
from .schema import FIELDS, as_dict, labelled_csv
from .trust import fit_trust

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
DATA = ROOT / "data"
NAME = "predictive_maintenance.joblib"


def prepare(data, compact, progress, source, stack=None):
    (xt, yt), (xc, yc), (xv, yv) = split(*data)
    m = stack if stack is not None else fit_stack((xt, yt), (xc, yc), compact, progress)
    missing = np.isnan(m["med"])
    m["med"] = fill(m["med"], m["med"])
    xt, xc, xv = [fill(a, m["med"]) for a in [xt, xc, xv]]
    rng = np.random.default_rng(SEED)
    ids = rng.permutation(len(xt))
    m.update(
        source=source,
        trained_at=datetime.now(UTC).isoformat(),
        compact=compact,
        versions={
            k: metadata.version(k)
            for k in ["scikit-learn", "shap", "lime", "numpy", "scipy", "pandas", "joblib", "flask"]
        },
        counts=[len(yt), len(yc), len(yv)],
        absent=[FIELDS[i] for i in np.flatnonzero(missing)],
        background=xt[ids[:30]],
        lime_data=xt[ids[:2000]],
        std=xt.std(0),
        healthy=xt[yt == 0].mean(0),
        mad=np.median(abs(xt - m["med"]), axis=0),
        lo=xt.min(0),
        hi=xt.max(0),
    )
    progress("Measuring feature importance", 62)
    e = Explain(m)
    m["importance"] = np.mean(abs(e.phi(xt[ids[: 80 if compact else 240]])), axis=0)
    m["order"] = np.argsort(-m["importance"])
    fit_trust(m, e, xc, yc, progress, compact)
    pc = probability(m, xc)
    m["samples"] = {
        k: as_dict(xc[np.argmin(abs(pc - v))])
        for k, v in [("healthy", 0.035), ("borderline", 0.5), ("high", 0.94)]
    }
    return m, (xv, yv)


def save(m, ev, folder=MODELS):
    folder.mkdir(exist_ok=True, parents=True)
    joblib.dump(m, folder / (NAME + ".tmp"), compress=3)
    for name, value in [
        ("evaluation.json", ev),
        ("versions.json", {"trained_at": m["trained_at"], "versions": m["versions"]}),
    ]:
        (folder / (name + ".tmp")).write_text(
            json.dumps(value, indent=2, allow_nan=False), encoding="utf8"
        )
    for name in ("evaluation.json", "versions.json", NAME):
        os.replace(folder / (name + ".tmp"), folder / name)


def train(data, compact=False, progress=print, source="synthetic"):
    from .evaluation import evaluate

    m, test = prepare(data, compact, progress, source)
    return m, evaluate(m, *test, progress)


def bundled():
    return labelled_csv((DATA / "maintenance_data.csv").read_bytes())


def demo_key(m):
    return hashlib.sha256(
        m["trained_at"].encode() + (DATA / "demo_fleet.csv").read_bytes()
    ).hexdigest()
