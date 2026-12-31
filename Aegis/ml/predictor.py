from time import perf_counter

import numpy as np

from .explain import Explain, jaccard, top
from .pipeline import probability
from .schema import FIELDS, as_dict, parse
from .trust import assess


def level(p):
    return "critical" if p >= 0.8 else "high" if p >= 0.5 else "moderate" if p >= 0.25 else "low"


class Predictor:
    def __init__(self, m, evaluation):
        self.m = m
        self.engine = Explain(m)
        self.evaluation = evaluation if evaluation.get("trained_at") == m["trained_at"] else None

    def score(self, row, methods=(), require_id=False, from_csv=False):
        start = perf_counter()
        m = self.m
        x, imputed, mid, ts = parse(row, m["med"], require_id=require_id, from_csv=from_csv)
        warnings = reading_warnings(m, imputed, np.flatnonzero((x < m["lo"]) | (x > m["hi"])))
        p = float(probability(m, x)[0])
        phi, s = self.engine.signals(x)
        trust = assess(m, x, p, s)
        exp = {}
        if "shap" in methods:
            exp["shap"] = self.engine.shap(x, phi)
        if "lime" in methods:
            exp["lime"] = self.engine.lime(x)
        if "counterfactual" in methods:
            exp["counterfactual"] = self.engine.counterfactual(x, p)
        if "shap" in exp and "lime" in exp:
            exp["agreement"] = jaccard(
                top(exp["shap"]["contributions"]), top(exp["lime"]["weights"])
            )
        advice = trust["action"]
        if trust["tier"] == "High":
            advice += " a maintenance inspection." if p >= 0.5 else " a routine monitoring check."
        else:
            advice += (
                " before scheduling maintenance."
                if p >= 0.5
                else " before returning to routine monitoring."
            )
        return {
            "machine_id": mid,
            "timestamp": ts,
            "input": as_dict(x),
            "imputed": imputed,
            "warnings": warnings,
            "prediction": {
                "failure_probability": p,
                "predicted_failure": int(p >= 0.5),
                "label": "Failure predicted" if p >= 0.5 else "No failure predicted",
                "risk_level": level(p),
            },
            "top_driver": FIELDS[int(np.argmax(abs(phi)))],
            "trust": trust,
            "explanations": exp,
            "recommendation": advice,
            "trained_at": m["trained_at"],
            "latency_ms": (perf_counter() - start) * 1000,
        }


def reading_warnings(m, imputed, outside_indices):
    warnings = []
    if imputed:
        warnings.append(
            "Imputed from training medians where available: " + ", ".join(imputed) + "."
        )
    if m["absent"]:
        warnings.append(
            "No training observations for "
            + ", ".join(m["absent"])
            + ". These channels use a constant fallback and have no learned effect."
        )
    outside = [FIELDS[i] for i in outside_indices if FIELDS[i] not in m["absent"]]
    if outside:
        warnings.append(
            "Outside the observed training range: " + ", ".join(outside) + ". Review before use."
        )
    return warnings
