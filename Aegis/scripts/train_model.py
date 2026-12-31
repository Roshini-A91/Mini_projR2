import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.training import bundled, save, train
from scripts.cache_demo import build

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--skip-cache", action="store_true")
    args = parser.parse_args()
    model, evaluation = train(bundled(), args.compact)
    save(model, evaluation)
    print({k: v for k, v in evaluation["after"].items() if isinstance(v, (float, int))})
    if not args.skip_cache:
        build(model)
