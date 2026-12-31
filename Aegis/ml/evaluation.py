"""Holdout metrics. Nothing in this module selects models or changes the fit."""

import time

import numpy as np
from scipy.special import expit
from scipy.stats import rankdata
from sklearn import metrics as sk

from .explain import Explain, pairwise, top
from .pipeline import SEED, logits, probability
from .schema import FIELDS
from .trust import ACTIONS, components, tier


def metrics(y, p):
    if not len(y):
        return None
    pred = (p >= 0.5).astype(int)
    bins = np.minimum((p * 15).astype(int), 14)
    rel = []
    for k in np.unique(bins):
        ix = bins == k
        rel.append([float(p[ix].mean()), float(y[ix].mean()), int(ix.sum())])
    ece = sum(abs(a - b) * count for a, b, count in rel) / len(y)
    auc = pr = None
    roc = []
    if len(np.unique(y)) == 2:
        fpr, tpr, _ = sk.roc_curve(y, p)
        roc = np.column_stack((fpr, tpr)).tolist()
        auc = float(sk.roc_auc_score(y, p))
        prec, rec, _ = sk.precision_recall_curve(y, p)
        pr = float(sk.auc(rec, prec))
    return {
        "n": len(y),
        "accuracy": float(sk.accuracy_score(y, pred)),
        "precision": float(sk.precision_score(y, pred, zero_division=0)),
        "recall": float(sk.recall_score(y, pred, zero_division=0)),
        "f1": float(sk.f1_score(y, pred, zero_division=0)),
        "roc_auc": auc,
        "pr_auc": pr,
        "brier": float(np.mean((p - y) ** 2)),
        "log_loss": float(sk.log_loss(y, p, labels=[0, 1])),
        "ece": ece,
        "reliability": rel,
        "roc": roc,
        "histogram": np.histogram(p, bins=10, range=(0, 1))[0].tolist(),
        "confusion": sk.confusion_matrix(y, pred, labels=[0, 1]).tolist(),
    }


def interval(a, stat=np.mean):
    if not len(a):
        return None
    values = np.asarray(a)
    resamples = np.random.default_rng(SEED).choice(values, (1000, len(values)))
    return {
        "value": float(stat(values)),
        "ci": np.quantile(stat(resamples, axis=1), [0.025, 0.975]).tolist(),
        "n": len(a),
    }


def p95(a, axis=None):
    return np.percentile(a, 95, axis=axis)


def rank_metrics(scores, correct):
    # AUROC with midranks and tie-invariant AURC using expected errors within each tie.
    a = rankdata(scores)
    n = len(a)
    pos = int(correct.sum())
    auc = None if pos in (0, n) else float((a @ correct - pos * (pos + 1) / 2) / (pos * (n - pos)))
    _, ix = np.unique(-scores, return_inverse=True)
    err = np.bincount(ix, weights=1 - correct) / np.bincount(ix)
    aurc = np.mean(np.cumsum(err[np.sort(ix)]) / np.arange(1, n + 1))
    return auc, float(aurc)


def ablation(m, parts, correct):
    result = {}
    ids = np.random.default_rng(SEED).integers(0, len(correct), (1000, len(correct)))
    for name, w in m["variants"].items():
        t = (parts * w).sum(1).clip(0, 1)
        auc, aurc = rank_metrics(t, correct)
        boot = np.array([rank_metrics(t[i], correct[i]) for i in ids], float)
        result[name] = {
            "weights": w.tolist(),
            "auroc": auc,
            "aurc": aurc,
            "auroc_ci": np.nanquantile(boot[:, 0], [0.025, 0.975]).tolist()
            if auc is not None
            else None,
            "aurc_ci": np.quantile(boot[:, 1], [0.025, 0.975]).tolist(),
        }
    return result


def timed(func, *args):
    start = time.perf_counter()
    result = func(*args)
    return result, (time.perf_counter() - start) * 1000


def deletion(m, x, sh, lm, rng):
    # Paired random baseline for both rankings. Estimate it with 20 size-matched masks.
    ids = [[FIELDS.index(v["feature"]) for v in items[:5]] for items in (sh, lm)]
    ids.extend(rng.choice(8, 5, replace=False) for _ in range(20))
    rows = np.tile(x, (len(ids), 1))
    for row, subset in zip(rows, ids):
        row[subset] = m["med"][subset]
    p = probability(m, rows)
    return p[2:].mean() - p[:2]


def benchmark(m, x, y, p, progress):
    e = Explain(m)
    rng = np.random.default_rng(SEED + 3)
    times = {k: [] for k in ("TreeSHAP", "LIME", "Counterfactual")}
    fs, fl, ss, sl, sc, valid, size, resids = [], [], [], [], [], [], [], []
    for j, v in enumerate(x):
        if j % 5 == 0:
            progress("Benchmarking explanations", 78 + int(18 * j / len(y)))
        sh, t = timed(e.shap, v)
        times["TreeSHAP"].append(t)
        resids.append(sh["residual"])
        lm, t = timed(e.lime, v)
        times["LIME"].append(t)
        d = deletion(m, v, sh["contributions"], lm["weights"], rng)
        fs.append(d[0])
        fl.append(d[1])
        ss.append(e.signals(v)[1])
        sl.append(
            pairwise(
                [top(lm["weights"])] + [top(e.lime(v, SEED + k)["weights"]) for k in range(1, 5)]
            )
        )
        if p[j] >= 0.5:
            cf, t = timed(e.counterfactual, v, float(p[j]))
            times["Counterfactual"].append(t)
            valid.append(int(cf["valid"]))
            if cf["valid"]:
                size.append(len(cf["edits"]))
                sets = []
                for sample in e.perturb(v):
                    alt = e.counterfactual(sample)
                    if alt and alt["valid"]:
                        sets.append({a["feature"] for a in alt["edits"]})
                if len(sets) >= 2:
                    sc.append(pairwise(sets))
    summary = {}
    for k, f, s, b in [
        ("TreeSHAP", fs, ss, [5] * len(x)),
        ("LIME", fl, sl, [8] * len(x)),
        ("Counterfactual", [], sc, size),
    ]:
        summary[k] = {
            "deletion": interval(f),
            "stability": interval(s),
            "size": interval(b),
            "validity": interval(valid) if k == "Counterfactual" else None,
            "median_ms": interval(times[k], np.median),
            "p95_ms": interval(times[k], p95),
        }
    correct = ((p >= 0.5) == y).astype(int)
    parts = components(m, x, p, ss)
    tiers = np.array([tier(m, t) for t in (parts * m["variants"]["Deployed"]).sum(1).clip(0, 1)])
    shares = {
        k: {
            "share": interval((tiers == k).astype(float)),
            "accuracy": interval(correct[tiers == k]),
            "n": int((tiers == k).sum()),
        }
        for k in ACTIONS
    }
    progress("Bootstrapping trust comparisons", 97)
    return {
        "n": len(y),
        "errors": int((1 - correct).sum()),
        "explainers": summary,
        "tiers": shares,
        "max_residual": max(resids),
        "ablation": ablation(m, parts, correct),
    }


def evaluate(m, x, y, progress=print):
    progress("Evaluating held-out machines", 77)
    raw = expit(logits(m, x))
    p = probability(m, x)
    out = {"trained_at": m["trained_at"], "source": m["source"], "counts": m["counts"]}
    for name, s in [("before", raw), ("after", p)]:
        out[name] = metrics(y, s)
        out[name]["classes"] = {
            c: metrics(y[x[:, 0] == i], s[x[:, 0] == i]) for i, c in enumerate("LMH")
        }
    size = min(50, int(y.sum()), len(y) - int(y.sum()))
    rng = np.random.default_rng(SEED + 4)
    ids = np.hstack([rng.choice(np.flatnonzero(y == j), size, replace=False) for j in (0, 1)])
    rng.shuffle(ids)
    out["benchmark"] = benchmark(m, x[ids], y[ids], p[ids], progress)
    progress("Evaluation complete", 99)
    return out
