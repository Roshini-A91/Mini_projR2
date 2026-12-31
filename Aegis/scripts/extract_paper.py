"""Extract reported values from the authors' Word files. Never trains or scores a model."""

import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile


def extract(file):
    with ZipFile(file) as f:
        root = ET.fromstring(f.read("word/document.xml"))
    body = root.find("{*}body")

    def text(e):
        return "".join(t.text or "" for t in e.iter() if t.tag.endswith("}t")).strip()

    lines = [text(p) for p in body.findall("{*}p") if text(p)]
    tables = [
        [[text(c) for c in r.findall("{*}tc")] for r in t.findall("{*}tr")]
        for t in body.findall("{*}tbl")
    ]
    calibration = next(s for s in lines if s.startswith("On all test windows"))
    vals = re.findall(r"\d+\.\d+", calibration)
    assert len(vals) == 7
    setup = next(s for s in lines if s.startswith("A synthetic data set"))
    expl = next(s for s in lines if "actionably-editable counterfactual for" in s)
    trust = next(s for s in lines if "test samples and" in s)
    v = re.search(r"for ([\d.]+)% .*? ([\d.]+)-([\d.]+)%", expl).groups()
    error_counts = re.search(r"(\d+)/(\d+) test samples and (\d+)/(\d+)", trust).groups()
    shares = re.search(r"(\d+%/\d+%/\d+%), with ([\d.]+%)", trust).groups()
    return {
        "title": lines[0],
        "assets": int(re.search(r"of (\d+) assets", setup)[1]),
        "accuracy": vals[0],
        "log_loss": vals[1:3],
        "brier": vals[3:5],
        "ece": vals[5:7],
        "validity": v,
        "errors": error_counts,
        "tiers": shares,
        "config": tables[3],
        "explainers": tables[4],
        "ablation": tables[5],
        "metadata": {
            "filename": Path(file).name,
            "sha256": hashlib.sha256(Path(file).read_bytes()).hexdigest(),
            "algorithms": len([s for s in lines if re.match(r"^Algorithm \d+ ", s)]),
            "references": max(int(m[1]) for s in lines if (m := re.match(r"^\[(\d+)\]", s))),
        },
    }


if __name__ == "__main__":
    first, second = map(extract, sys.argv[1:])
    for k in first:
        if k != "metadata" and first[k] != second[k]:
            raise ValueError("Mismatch in " + k)
    first["short_version"] = second["metadata"]
    dest = Path(__file__).resolve().parents[1] / "data" / "paper.json"
    dest.write_text(json.dumps(first, ensure_ascii=False, indent=2), encoding="utf8")
    print("Matched results and settings across both documents.", first)
