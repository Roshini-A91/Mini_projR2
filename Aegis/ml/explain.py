"""All explanations use one frozen predictor. SHAP explains z, LIME explains p."""

from itertools import combinations

import numpy as np
import shap
from lime.lime_tabular import LimeTabularExplainer

from .pipeline import SEED, logits, probability
from .schema import ACTIONABLE, FIELDS, LABELS, UNITS


def ranked(values):
    return [
        {"feature": FIELDS[i], "value": float(values[i])}
        for i in np.argsort(-abs(values), kind="stable")
    ]


def jaccard(a, b):
    return len(a & b) / len(a | b) if a or b else 1.0


def pairwise(sets):
    return float(np.mean([jaccard(a, b) for a, b in combinations(sets, 2)]))


def top(items):
    return {item["feature"] for item in items[:5]}


class Explain:
    def __init__(self, m):
        self.m = m
        self.gb = shap.TreeExplainer(
            m["gb"], m["background"], feature_perturbation="interventional", model_output="raw"
        )
        self.rf = shap.TreeExplainer(
            m["rf"],
            m["background"],
            feature_perturbation="interventional",
            model_output="probability",
        )
        a, b, c = m["beta"]
        self.base = float(
            a + b * np.ravel(self.gb.expected_value)[0] + c * np.ravel(self.rf.expected_value)[1]
        )

    def phi(self, x):
        # Match the float32 feature representation used by sklearn's trees.
        x = np.atleast_2d(x).astype(np.float32)
        g = self.gb.shap_values(x, check_additivity=False)
        f = self.rf.shap_values(x, check_additivity=False)
        return self.m["beta"][1] * g + self.m["beta"][2] * f[:, :, 1]

    def shap(self, x, phi=None):
        if phi is None:
            phi = self.phi(x)[0]
        z = float(logits(self.m, x)[0])
        return {
            "base": self.base,
            "output": z,
            "contributions": ranked(phi),
            "residual": float(abs(z - self.base - phi.sum())),
        }

    def perturb(self, x):
        m = self.m
        noise = np.random.default_rng(SEED).normal(size=(10, len(x))) * m["std"] * 0.05
        noise[:, m["order"][:4]] = 0
        samples = x + noise
        # Asset class remains categorical, even when it ranks in the lower half.
        samples[:, 0] = np.rint(samples[:, 0]).clip(0, 2)
        return samples

    def signals(self, x):
        values = self.phi(np.vstack((x, self.perturb(x))))
        sets = [set(ids[:5]) for ids in np.argsort(-abs(values[1:]), axis=1, kind="stable")]
        return values[0], pairwise(sets)

    def lime(self, x, seed=SEED):
        def classify(rows):
            p = probability(self.m, rows)
            return np.column_stack((1 - p, p))

        # A new explainer makes concurrent requests independent and repeatable.
        obj = LimeTabularExplainer(
            self.m["lime_data"],
            feature_names=FIELDS,
            class_names=["normal", "failure"],
            categorical_features=[0],
            categorical_names={0: list("LMH")},
            random_state=seed,
            mode="classification",
            discretize_continuous=False,
            sample_around_instance=True,
        )
        e = obj.explain_instance(x, classify, labels=(1,), num_features=8, num_samples=1500)
        weights = np.zeros(8)
        for i, v in e.local_exp[1]:
            weights[i] = v
        return {
            "weights": ranked(weights),
            "r2": float(e.score),
            "intercept": float(e.intercept[1]),
        }

    def counterfactual(self, x, p=None):
        m = self.m
        if p is None:
            p = float(probability(m, x)[0])
        if p < 0.5:
            return None
        y = x.copy()
        py = p
        for _ in range(50):
            candidates = []
            costs = []
            for i in ACTIONABLE:
                gap = m["healthy"][i] - y[i]
                mad = m["mad"][i]
                if abs(gap) < 1e-9 or mad == 0:
                    continue
                for factor in (0.25, 0.5, 1, 2):
                    v = y.copy()
                    v[i] = np.clip(
                        v[i] + np.sign(gap) * min(abs(gap), mad * factor), m["lo"][i], m["hi"][i]
                    )
                    if abs(v[i] - y[i]) > 1e-9 and abs(v[i] - m["healthy"][i]) < abs(gap):
                        candidates.append(v)
                        costs.append(abs(v[i] - y[i]) / mad)
            if not candidates:
                break
            ps = probability(m, candidates)
            gains = (py - ps) / np.array(costs)
            k = np.argmax(gains)
            if gains[k] <= 0:
                break
            y, py = candidates[k], float(ps[k])
            if py <= 0.45:
                break
        if py > 0.45:
            return {
                "valid": False,
                "before": p,
                "after": None,
                "edits": [],
                "work_order": "No valid recourse found within the search limits. Request a diagnostic review.",
            }
        for i in np.flatnonzero(x != y):
            v = y.copy()
            v[i] = x[i]
            test = float(probability(m, v)[0])
            if test <= 0.45:
                y, py = v, test
        edits = []
        for i in np.flatnonzero(x != y):
            edits.append(
                {
                    "feature": FIELDS[i],
                    "from": float(x[i]),
                    "to": float(y[i]),
                    "change": float(y[i] - x[i]),
                    "text": f"{LABELS[i]} from {x[i]:.2f} to {y[i]:.2f} {UNITS[i]}",
                }
            )
        return {
            "valid": True,
            "before": p,
            "after": py,
            "edits": edits,
            "work_order": "Ask an engineer to assess these simulated changes: "
            + ", ".join(e["text"].lower() for e in edits)
            + ". Verify feasibility before any intervention.",
        }
