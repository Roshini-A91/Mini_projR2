"""Matrix inference for CSV uploads. Trust is computed separately from the original readings."""

import csv
import io
from time import perf_counter

import numpy as np

from .pipeline import probability
from .predictor import level, reading_warnings
from .schema import as_dict, column_plan, columns, parse_normalized


def score_csv(engine, raw, store=None):
    start = perf_counter()
    model = engine.m
    rows, good, features = [], [], []
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        headers = next(([s.strip() for s in row] for row in reader if any(row)), [])
        plan = column_plan(headers)
        missing = columns(headers)["missing"]
        if missing:
            raise ValueError("Missing columns: " + ", ".join(missing))
        for cols in reader:
            if not cols or not any(x.strip() for x in cols):
                continue
            if len(rows) >= 25000:
                raise ValueError("Send at most 25,000 readings per chunk.")
            rec = {"row": len(rows) + 1}
            rows.append(rec)
            if len(cols) != len(headers):
                rec.update(ok=False, error="Column count does not match headers.")
                continue
            values = {k: cols[i].strip() for i, k in plan if cols[i].strip()}
            try:
                x, imputed, mid, ts = parse_normalized(values, model["med"], from_csv=True)
            except (ValueError, OverflowError) as exc:
                rec.update(ok=False, error=str(exc))
                continue
            rec.update(ok=True, machine_id=mid, input=as_dict(x), imputed=imputed)
            if store is not None:
                rec["_ts"] = ts
            good.append(rec)
            features.append(x)
    except (csv.Error, UnicodeDecodeError) as exc:
        raise ValueError(
            "Use a valid comma-separated UTF-8 CSV. Check the quotes and encoding."
        ) from exc
    if not rows:
        raise ValueError("Include headers and at least one data row.")
    if good:
        x = np.asarray(features)
        # Keep the same model, calibration, thresholds and training medians as /predict.
        p = probability(model, x)
        outside = (x < model["lo"]) | (x > model["hi"])
        has_warning = outside.any(axis=1)
        for i, r in enumerate(good):
            v = float(p[i])
            r.update(
                probability=v,
                risk_level=level(v),
                warnings=reading_warnings(
                    model, r["imputed"], np.flatnonzero(outside[i]) if has_warning[i] else ()
                ),
            )
        if store is not None:
            store.insert_risks(good, model["trained_at"])
    return {
        "trained_at": model["trained_at"],
        "results": rows,
        "valid": len(good),
        "invalid": len(rows) - len(good),
        "latency_ms": (perf_counter() - start) * 1000,
    }


def explain_rows(engine, items, store):
    """Fill the trust columns on demand without inserting a second fleet reading."""
    updates, results = [], []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each detail request needs an input.")  # noqa: TRY004 - invalid JSON payload
        rid = item.get("reading_id")
        if rid is not None and (type(rid) is not int or not 0 < rid < 2**63):
            raise ValueError("Invalid reading ID.")
        r = engine.score(item.get("input"))
        if rid is not None:
            updates.append((rid, r))
        results.append(
            {
                "tier": r["trust"]["tier"],
                "trust": r["trust"]["score"],
                "top_driver": r["top_driver"],
            }
        )
    if updates:
        store.add_details(updates)
    return {"results": results}
