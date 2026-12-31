"""Confidence, local stability and class precision are different signals."""

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import roc_auc_score

from .pipeline import SEED, probability

ACTIONS = {
    "High": "Auto-schedule",
    "Medium": "Lightweight expert review",
    "Low": "Withhold for full diagnostic review",
}


def fit_weights(parts, correct):
    grid = []
    for a in range(10, -1, -1):
        for b in range(10 - a, -1, -1):
            w = np.array([a, b, 10 - a - b]) / 10
            auc = roc_auc_score(correct, parts @ w) if np.unique(correct).size == 2 else 0.5
            grid.append((auc, w))

    def choose(condition):
        return max((g for g in grid if condition(g[1])), key=lambda g: g[0])[1]

    return {
        "C only": np.array([1.0, 0.0, 0.0]),
        "C+S": choose(lambda w: w[2] == 0),
        "C+R": choose(lambda w: w[1] == 0),
        "C+S+R free": choose(lambda w: True),
        "Deployed": choose(lambda w: w.min() >= 0.1),
    }


def components(m, x, p, s):
    return np.column_stack(
        (
            abs(2 * np.atleast_1d(p) - 1),
            np.atleast_1d(s),
            m["reliability"][np.atleast_2d(x)[:, 0].astype(int)],
        )
    )


def fit_trust(m, e, x, y, progress, compact=False):
    p = probability(m, x)
    m["reliability"] = np.array(
        [
            (1 + y[mask].sum()) / (2 + mask.sum())
            for mask in [(x[:, 0] == i) & (p >= 0.5) for i in range(3)]
        ]
    )
    ids = np.random.default_rng(SEED + 2).choice(
        len(y), min(len(y), 80 if compact else 480), replace=False
    )
    correct = ((p[ids] >= 0.5) == y[ids]).astype(int)
    s = []
    for j, i in enumerate(ids):
        if j % 20 == 0:
            progress("Calibrating trust", 65 + int(12 * j / len(ids)))
        s.append(e.signals(x[i])[1])
    parts = components(m, x[ids], p[ids], s)
    weights = fit_weights(parts, correct)
    m["variants"] = weights
    scores = (parts * weights["Deployed"]).sum(1).clip(0, 1)
    # Ties must stay together. Disable the high tier if no cutoff qualifies.
    high = next((t for t in np.unique(scores) if (1 - correct[scores >= t]).mean() <= 0.02), None)
    low = min(np.quantile(scores, 0.1), 1 if high is None else high)
    m["thresholds"] = {"tau_l": float(low), "tau_h": None if high is None else float(high)}
    m["trust_iso"] = IsotonicRegression(out_of_bounds="clip").fit(scores, correct)
    m["trust_sample"] = len(ids)
    m["trust_errors"] = int((1 - correct).sum())


def tier(m, t):
    h = m["thresholds"]["tau_h"]
    if h is not None and t >= h:
        return "High"
    return "Medium" if t >= m["thresholds"]["tau_l"] else "Low"


def assess(m, x, p, s):
    parts = components(m, x, p, s)[0]
    w = m["variants"]["Deployed"]
    score = float(np.clip(np.sum(parts * w), 0, 1))
    name = tier(m, score)
    return {
        "score": score,
        "tier": name,
        "tier_label": name + " trust",
        "action": ACTIONS[name],
        "estimated_probability_correct": float(m["trust_iso"].predict([score])[0]),
        "components": dict(zip(["confidence", "stability", "reliability"], map(float, parts))),
        "weights": w.tolist(),
        "thresholds": m["thresholds"],
    }
