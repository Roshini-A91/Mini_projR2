"""Make reproducible software test data. No physical failure times are implied."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit

DATA = Path(__file__).resolve().parents[1] / "data"
COLUMNS = [
    "machine_id",
    "machine_type",
    "air_temperature",
    "process_temperature",
    "rotational_speed",
    "torque",
    "tool_wear",
    "vibration",
    "operating_hours",
]


def generate(n=24000, seed=1729, signal=2.6):
    r = np.random.default_rng(seed)
    cls = r.choice(3, n, p=[0.5, 0.32, 0.18])
    age = r.normal(size=n)
    load = r.normal(size=n)
    air = r.normal(300, 4, n)
    gap = 10 + 1.6 * r.normal(size=n) + 0.75 * load
    rpm = (1550 - 140 * load + r.normal(0, 180, n)).clip(400, 4200)
    torque = (41 + 10 * load + r.normal(0, 6, n)).clip(2, 130)
    wear = (123 + 47 * age + r.normal(0, 51, n)).clip(0, 430)
    vib = (3.6 + 0.65 * age + 0.64 * load + r.normal(0, 1.25, n)).clip(0.1, 17)
    hours = (12000 + 3600 * age + r.normal(0, 4700, n)).clip(10, 55000)

    def z(x):
        return (x - x.mean()) / x.std()

    latent = (
        1.65 * z(wear)
        + 1.45 * z(vib)
        + 1.15 * z(torque)
        + 0.75 * z(gap - 10)
        + 0.55 * z(hours)
        + np.choose(cls, [-0.42, 0, 0.5])
    )
    noise = r.normal(size=n) * np.choose(cls, [0.6, 0.8, 1.2])
    stress = signal * (latent + noise)
    lo, hi = -100, 100
    for _ in range(80):
        b = (lo + hi) / 2
        if expit(stress + b).mean() < 0.15:
            lo = b
        else:
            hi = b
    df = pd.DataFrame(
        dict(
            zip(
                COLUMNS,
                [
                    [f"TRN-{i:05d}" for i in range(n)],
                    np.choose(cls, list("LMH")),
                    air,
                    air + gap,
                    rpm,
                    torque,
                    wear,
                    vib,
                    hours,
                ],
            )
        )
    )
    df["failure"] = r.binomial(1, expit(stress + b))
    return df.round(5)


def fleet(seed=1729):
    r = np.random.default_rng(seed + 1)
    rows = []
    for i in range(24):
        pattern = ("healthy", "degrading", "failing")[i % 3]
        end = [0.18, 0.48, 0.81][i % 3] + r.uniform(-0.19, 0.12)
        air = r.uniform(295, 305)
        base = r.uniform(2000, 18000)
        for t in range(48):
            d = end * (t / 47) ** (1 if i % 3 != 2 else 2) + r.normal(0, 0.03)
            a = air + r.normal(0, 0.55)
            rows.append(
                [
                    f"MX-{101 + i}",
                    "LMH"[(i + i // 3) % 3],
                    a,
                    a + 9 + 4.2 * d + r.normal(0, 0.45),
                    1690 - 330 * d + r.normal(0, 70),
                    34 + 28 * d + r.normal(0, 2.6),
                    48 + 175 * max(0, d) + r.uniform(0, 12),
                    max(0.1, 2.3 + 4.0 * d + r.normal(0, 0.4)),
                    base + t / 4,
                    t,
                    pattern,
                ]
            )
    return pd.DataFrame(rows, columns=COLUMNS + ["step", "scenario"]).round(3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--signal", type=float, default=2.6)
    args = parser.parse_args()
    DATA.mkdir(exist_ok=True)
    df, demo = generate(seed=args.seed, signal=args.signal), fleet(args.seed)
    df.to_csv(DATA / "maintenance_data.csv", index=False)
    demo.to_csv(DATA / "demo_fleet.csv", index=False)
    assert len(df) == 24000 and df.machine_id.is_unique and 0.13 < df.failure.mean() < 0.17
    assert demo.groupby("machine_id").size().eq(48).all() and demo.machine_id.nunique() == 24
    print(len(df), "training corpus rows, failure rate", df.failure.mean(), "demo rows", len(demo))
