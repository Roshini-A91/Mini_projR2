"""Local telemetry and version-aware fleet summaries."""

import csv
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from .schema import FIELDS
from .training import DATA, MODELS, demo_key


class Store:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.status = "idle"
        self.message = ""
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS readings(
                    id INTEGER PRIMARY KEY,machine_id TEXT NOT NULL,ts TEXT NOT NULL,
                    machine_type TEXT,air_temperature REAL,process_temperature REAL,
                    rotational_speed REAL,torque REAL,tool_wear REAL,vibration REAL,
                    operating_hours REAL,prob REAL,trust_score REAL,tier TEXT,
                    risk_level TEXT,predicted INTEGER,top_driver TEXT,source TEXT,trained_at TEXT);
                CREATE INDEX IF NOT EXISTS by_machine ON readings(machine_id,ts DESC,id DESC);
                CREATE TABLE IF NOT EXISTS flags(key TEXT PRIMARY KEY, value TEXT);
            """)
            self.new = db.execute("SELECT 1 FROM flags WHERE key='demo'").fetchone() is None

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def insert(self, rows, source, replace_demo=False):
        values = []
        for r in rows:
            if not r["machine_id"]:
                r["machine_id"] = "ASSET-" + uuid.uuid4().hex[:10].upper()
            pred = r["prediction"]
            values.append(
                [
                    r["machine_id"],
                    r["timestamp"],
                    *[r["input"][f] for f in FIELDS],
                    pred["failure_probability"],
                    r["trust"]["score"],
                    r["trust"]["tier"],
                    pred["risk_level"],
                    pred["predicted_failure"],
                    r["top_driver"],
                    source,
                    r["trained_at"],
                ]
            )
        with self.db() as db:
            if replace_demo:
                db.execute("DELETE FROM readings WHERE source='demo'")
                db.execute("INSERT OR REPLACE INTO flags VALUES ('demo','loaded')")
            db.executemany("INSERT INTO readings VALUES(NULL," + ",".join(["?"] * 18) + ")", values)

    def insert_risks(self, rows, version):
        """Save the whole batch atomically. A missing trust score has no routing tier."""
        with self.db() as db:
            for r in rows:
                if not r["machine_id"]:
                    r["machine_id"] = "ASSET-" + uuid.uuid4().hex[:10].upper()
                params = [
                    r["machine_id"],
                    r.pop("_ts"),
                    *[r["input"][k] for k in FIELDS],
                    r["probability"],
                    None,
                    None,
                    r["risk_level"],
                    int(r["probability"] >= 0.5),
                    None,
                    "upload",
                    version,
                ]
                cursor = db.execute(
                    "INSERT INTO readings VALUES(NULL," + ",".join(["?"] * 18) + ")", params
                )
                r["reading_id"] = cursor.lastrowid

    def add_details(self, items):
        # Only update a matching upload. A reused row ID must not alter an unrelated record.
        where = " AND ".join(f"{k}=?" for k in FIELDS)
        with self.db() as db:
            for rid, r in items:
                args = [
                    r["trust"]["score"],
                    r["trust"]["tier"],
                    r["top_driver"],
                    rid,
                    r["trained_at"],
                    r["machine_id"],
                    *[r["input"][k] for k in FIELDS],
                ]
                changed = db.execute(
                    "UPDATE readings SET trust_score=?,tier=?,top_driver=? "
                    "WHERE id=? AND trained_at=? AND machine_id=? AND source='upload' AND " + where,
                    args,
                )
                if not changed.rowcount:
                    raise ValueError(
                        "The saved upload has changed or was cleared. Import the file again."
                    )

    def clear(self, source):
        with self.db() as db:
            if source in ("all", "demo"):
                db.execute("INSERT OR REPLACE INTO flags VALUES ('demo','cleared')")
            return db.execute(
                "DELETE FROM readings WHERE source=? OR ?='all'", (source, source)
            ).rowcount

    def seeding(self, engine, background=True):
        if not self.lock.acquire(blocking=False):
            return False
        self.status = "loading"
        self.message = ""

        def run():
            try:
                file = MODELS / "demo_scores.json"
                cached = json.loads(file.read_text(encoding="utf8")) if file.exists() else {}
                if cached.get("key") == demo_key(engine.m):
                    rows = cached["readings"]
                else:
                    with (DATA / "demo_fleet.csv").open(encoding="utf8") as stream:
                        rows = [
                            engine.score(r, require_id=True, from_csv=True)
                            for r in csv.DictReader(stream)
                        ]
                end = datetime.now(UTC)
                for i, r in enumerate(rows):
                    r["timestamp"] = (end - timedelta(minutes=15 * (47 - i % 48))).isoformat(
                        timespec="microseconds"
                    )
                self.insert(rows, "demo", True)
                self.status = "ready"
            except Exception as err:  # noqa: BLE001 - expose any background load failure to the UI
                self.status, self.message = "error", str(err)
            finally:
                self.lock.release()

        if background:
            threading.Thread(target=run, daemon=True).start()
        else:
            run()
        return True

    def history(self, mid):
        with self.db() as db:
            rows = db.execute(
                "SELECT * FROM readings WHERE machine_id=? ORDER BY ts DESC,id DESC LIMIT 200",
                (mid,),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def fleet(self, version):
        with self.db() as db:
            series = db.execute("""SELECT * FROM (SELECT *, ROW_NUMBER() OVER
                 (PARTITION BY machine_id ORDER BY ts DESC,id DESC) AS rn FROM readings)
                 WHERE rn<=48 ORDER BY machine_id,rn DESC""")
            machines = {}
            for r in series:
                mid = r["machine_id"]
                if mid not in machines:
                    machines[mid] = {"sparkline": []}
                machines[mid]["sparkline"].append(r["prob"])
                if r["rn"] == 1:
                    machines[mid].update(dict(r))
            alerts = [
                dict(r)
                for r in db.execute(
                    "SELECT machine_id,ts,risk_level,prob,top_driver,source FROM readings WHERE prob>=.5 ORDER BY ts DESC,id DESC LIMIT 12"
                )
            ]
            sources = dict(db.execute("SELECT source,count(*) FROM readings GROUP BY source"))
        rows = sorted(machines.values(), key=lambda a: -a["prob"])
        n = len(rows)
        risks = [a["prob"] for a in rows]
        hist = [0] * 10
        for p in risks:
            hist[min(9, int(p * 10))] += 1
        by_class = {}
        for c in "LMH":
            ps = [a["prob"] for a in rows if a["machine_type"] == c]
            by_class[c] = {"count": len(ps), "average": sum(ps) / len(ps) if ps else None}
        tiers = {k: sum(a["tier"] == k for a in rows) for k in ("High", "Medium", "Low")}
        pending = n - sum(tiers.values())
        if pending:
            tiers["Unscored"] = pending
        return {
            "machines": rows,
            "count": n,
            "at_risk": sum(p >= 0.5 for p in risks),
            "critical": sum(p >= 0.8 for p in risks),
            "average_risk": sum(risks) / n if n else None,
            "tiers": tiers,
            "histogram": hist,
            "classes": by_class,
            "alerts": alerts,
            "sources": sources,
            "older_model_count": sum(a["trained_at"] != version for a in rows),
            "demo_status": self.status,
            "demo_message": self.message,
        }
