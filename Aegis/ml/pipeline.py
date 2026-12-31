"""Stacked classifiers, logistic margin and probability calibration."""

import numpy as np
from scipy.special import expit
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, train_test_split

from .schema import BOUNDS

SEED = 1729


def split(x, y):
    ids, other = train_test_split(np.arange(len(x)), test_size=0.4, stratify=y, random_state=SEED)
    c, t = train_test_split(other, test_size=0.5, stratify=y[other], random_state=SEED)
    return [(x[i].copy(), y[i]) for i in (ids, c, t)]


def median(x):
    return np.array([np.nanmedian(col) if np.isfinite(col).any() else np.nan for col in x.T])


def fill(x, med):
    # An entirely absent optional channel is constant during fitting.
    return np.where(np.isnan(x), np.where(np.isnan(med), np.mean(BOUNDS, axis=1), med), x)


def fit_pair(x, y, compact):
    gb = GradientBoostingClassifier(
        n_estimators=75 if compact else 260,
        max_depth=3,
        learning_rate=0.06,
        subsample=0.9,
        random_state=SEED,
    )
    rf = RandomForestClassifier(
        n_estimators=50 if compact else 150,
        max_depth=10,
        min_samples_leaf=5,
        random_state=SEED,
        n_jobs=1,
    )
    return gb.fit(x, y), rf.fit(x, y)


def margins(gb, rf, x):
    return np.column_stack((gb.decision_function(x), rf.predict_proba(x)[:, 1]))


def fit_stack(train, cal, compact, progress):
    x, y = train
    oof = np.zeros((len(x), 2))
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    for i, (a, b) in enumerate(folds.split(x, y)):
        progress(f"Fitting fold {i + 1} of 5", 5 + 10 * i)
        med = median(x[a])
        pair = fit_pair(fill(x[a], med), y[a], compact)
        oof[b] = margins(*pair, fill(x[b], med))
    progress("Fitting final ensemble", 55)
    lr = LogisticRegression(random_state=SEED).fit(oof, y)
    med = median(x)
    gb, rf = fit_pair(fill(x, med), y, compact)
    m = {"gb": gb, "rf": rf, "beta": np.r_[lr.intercept_, lr.coef_.ravel()], "med": med}
    xc, yc = cal
    m["iso"] = IsotonicRegression(out_of_bounds="clip").fit(expit(logits(m, fill(xc, med))), yc)
    return m


def logits(m, x):
    return margins(m["gb"], m["rf"], np.atleast_2d(x)) @ m["beta"][1:] + m["beta"][0]


def probability(m, x):
    return m["iso"].predict(expit(logits(m, x))).clip(1e-4, 1 - 1e-4)
