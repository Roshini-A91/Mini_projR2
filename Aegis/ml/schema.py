"""One canonical contract shared by JSON, CSV and training."""

import csv
import io
import math
import re
from datetime import UTC, datetime

import numpy as np

FIELDS = [
    "machine_type",
    "air_temperature",
    "process_temperature",
    "rotational_speed",
    "torque",
    "tool_wear",
    "vibration",
    "operating_hours",
]
OPTIONAL = FIELDS[-2:]
ACTIONABLE = [2, 3, 4, 5, 6]
UNITS = ["", "K", "K", "rpm", "Nm", "min", "mm/s", "h"]
BOUNDS = [(0, 2), (270, 330), (280, 350), (300, 5000), (0, 150), (0, 500), (0, 25), (0, 60000)]
LABELS = [
    "Machine type",
    "Air temperature",
    "Process temperature",
    "Rotational speed",
    "Torque",
    "Tool wear",
    "Vibration",
    "Operating hours",
]
FEATURES = [
    {
        "name": k,
        "label": LABELS[i],
        "unit": UNITS[i],
        "min": a,
        "max": b,
        "optional": k in OPTIONAL,
        "actionable": i in ACTIONABLE,
    }
    for i, (k, (a, b)) in enumerate(zip(FIELDS, BOUNDS))
]
ALIASES = {
    "machine_id": ["productid", "udi", "assetid", "id", "machine"],
    "machine_type": ["type", "class", "assetclass"],
    "air_temperature": ["airtemp", "ambienttemperature", "airtemperaturek", "airtempk"],
    "process_temperature": ["processtemp", "processtemperaturek", "processtempk"],
    "rotational_speed": ["rpm", "speed", "rotationalspeedrpm", "speedrpm"],
    "torque": ["torquenm"],
    "tool_wear": ["wear", "toolwearmin", "toolwearminutes"],
    "vibration": ["vibrationrms", "vibrationmms", "vibrationrmsmms", "rms"],
    "operating_hours": ["hours", "hoursh", "operatinghoursh", "operatinghourshr", "runtime"],
    "failure": ["machinefailure", "label", "target"],
    "timestamp": ["ts", "time", "datetime"],
}
LOOKUP = {a: k for k, v in ALIASES.items() for a in [k.replace("_", ""), *v]}


def canonical(name):
    return LOOKUP.get(re.sub("[^a-z0-9]", "", str(name).lower()))


def columns(headers):
    if not isinstance(headers, list) or not all(isinstance(h, str) for h in headers):
        raise ValueError("columns must be a list of header names.")
    mapped = {h: canonical(h) for h in headers if canonical(h)}
    all_names = [canonical(h) for h in headers if canonical(h)]
    duplicates = {k for k in all_names if all_names.count(k) > 1 and k != "machine_id"}
    if duplicates:
        raise ValueError("Duplicate fields: " + ", ".join(sorted(duplicates)))
    return {
        "matched": mapped,
        "missing": [k for k in FIELDS[:-2] if k not in all_names],
        "imputed": [k for k in OPTIONAL if k not in all_names],
        "ignored": [h for h in headers if h not in mapped],
    }


def normalize(row):
    if not isinstance(row, dict):
        raise ValueError("Each reading must be a JSON object.")  # noqa: TRY004 - invalid client payload
    mapped = columns(list(row))["matched"]
    out = {k: row[h] for h, k in mapped.items()}
    # Prefer an explicit ID, then a product ID over a row index (UDI).
    for h in sorted(
        row,
        key=lambda h: {"machineid": 0, "assetid": 1, "productid": 2}.get(
            re.sub("[^a-z0-9]", "", h.lower()), 3
        ),
    ):
        if mapped.get(h) == "machine_id":
            out["machine_id"] = row[h]
            break
    return out


def machine_id(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (str, int))
        or not re.fullmatch(r"[\w.-][\w .:-]{0,79}", str(value).strip())
        or str(value).strip() in {".", ".."}
    ):
        raise ValueError(
            "machine_id must be 1–80 letters, numbers, spaces, dots, colons, underscores or hyphens."
        )
    return str(value).strip()


def timestamp(value=None):
    if value is None:
        dt = datetime.now(UTC)
    else:
        try:
            dt = datetime.fromisoformat(str(value))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            dt = dt.astimezone(UTC)
        except (ValueError, OverflowError):
            raise ValueError("timestamp must be an ISO 8601 date and time.") from None
    return dt.isoformat(timespec="microseconds")


def parse(row, medians=None, *, require_id=False, from_csv=False):
    return parse_normalized(normalize(row), medians, require_id=require_id, from_csv=from_csv)


def parse_normalized(v, medians=None, *, require_id=False, from_csv=False):
    """Validate canonical fields after either per-record or file-wide header mapping."""
    mid = v.get("machine_id")
    if mid is None or mid == "":
        if require_id:
            raise ValueError("machine_id is required.")
        mid = None
    else:
        mid = machine_id(mid)
    x, missing = [], []
    for i, k in enumerate(FIELDS):
        value = v.get(k)
        if value is None or (from_csv and value == ""):
            if k not in OPTIONAL:
                raise ValueError(f"{k} is required.")
            x.append(float(medians[i]) if medians is not None else np.nan)
            missing.append(k)
            continue
        if i == 0 and isinstance(value, str) and value.strip().upper() in ("L", "M", "H"):
            value = "LMH".index(value.strip().upper())
        if isinstance(value, bool) or (not from_csv and not isinstance(value, (int, float))):
            raise ValueError(
                f"{k} must be a number." if i else "machine_type must be L, M, H or 0, 1, 2."
            )
        if from_csv and isinstance(value, str) and "_" in value:
            raise ValueError(f"{k} must be a finite number.")
        try:
            value = float(value)
        except (ValueError, OverflowError, TypeError):
            raise ValueError(f"{k} must be a finite number.") from None
        lo, hi = BOUNDS[i]
        if not math.isfinite(value) or not lo <= value <= hi or (not i and not value.is_integer()):
            raise ValueError(
                f"{k} must be finite and between {lo} and {hi} {UNITS[i]}."
                if i
                else "machine_type must be L, M, H or 0, 1, 2."
            )
        x.append(value)
    return np.array(x), missing, mid, timestamp(v.get("timestamp"))


def as_dict(x):
    return dict(zip(FIELDS, ["LMH"[int(x[0])], *map(float, x[1:])]))


def column_plan(headers):
    """Select canonical columns once, with the same ID precedence as normalize()."""
    if len(set(headers)) != len(headers):
        raise ValueError("Duplicate header name.")
    mapped = columns(headers)["matched"]
    ids = [h for h, k in mapped.items() if k == "machine_id"]
    if ids:
        preferred = normalize({h: h for h in ids})["machine_id"]
        mapped = {h: k for h, k in mapped.items() if k != "machine_id" or h == preferred}
    return [(i, mapped[h]) for i, h in enumerate(headers) if h in mapped]


def labelled_csv(raw):
    try:
        data = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        report = columns(data.fieldnames or [])
        if report["missing"] or "failure" not in report["matched"].values():
            raise ValueError(
                "Missing columns: "
                + ", ".join(
                    report["missing"]
                    + ([] if "failure" in report["matched"].values() else ["failure"])
                )
            )
        headers = data.fieldnames or []
        plan = [(headers[i], k) for i, k in column_plan(headers)]
        xs, ys, ids = [], [], set()
        for n, row in enumerate(data, 2):
            if n > 100001:
                raise ValueError("Maximum 100,000 training rows.")
            try:
                if None in row:
                    raise ValueError("Unexpected extra column.")
                values = {k: row[h] for h, k in plan}
                x, _, mid, _ = parse_normalized(values, from_csv=True)
                label = values["failure"]
                if label not in ("0", "1"):
                    raise ValueError("failure must be 0 or 1.")
                if mid and mid in ids:
                    raise ValueError("Use one row per independent machine to avoid leakage.")
                ids.add(mid)
                xs.append(x)
                ys.append(int(label))
            except ValueError as e:
                raise ValueError(f"Row {n}: {e}") from None
    except (UnicodeDecodeError, csv.Error):
        raise ValueError("Provide a valid UTF-8 CSV file.") from None
    if len(xs) < 300 or min(ys.count(0), ys.count(1)) < 20:
        raise ValueError("Need at least 300 readings and at least 20 of each failure label.")
    return np.asarray(xs), np.asarray(ys)
