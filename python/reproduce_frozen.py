"""Rebuild three archived v2 studies from frozen inputs and compare their outputs."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from registry_v2 import build, dump_json, read_bundle

ROOT = Path(__file__).resolve().parents[1]
TOLERANCE = 1e-10


def equivalence(expected, observed):
    if type(expected) is not type(observed):
        return False
    if isinstance(expected, dict):
        return expected.keys() == observed.keys() and all(
            equivalence(expected[key], observed[key]) for key in expected)
    if isinstance(expected, list):
        return len(expected) == len(observed) and all(
            equivalence(left, right) for left, right in zip(expected, observed))
    if isinstance(expected, float):
        return math.isclose(expected, observed, rel_tol=0, abs_tol=TOLERANCE)
    return expected == observed


def reproduce(output):
    report = {}
    with TemporaryDirectory() as temporary:
        for name in ("multi_strategy", "long_history", "before_original"):
            original = ROOT / "v2" / name
            rebuilt = Path(temporary) / name
            manifest, hashes, _ = read_bundle(original, allow_hidden_code=False)
            params = json.loads((original / "params.json").read_bytes())
            has_windows = "walk_forward_windows.json" in manifest["files"]
            schedule = ((params["train_observations"], params["test_observations"])
                        if has_windows else None)
            build(rebuilt, hashes["experimentId"], original / "data/market.csv",
                  params["data"]["source"], False, walk_forward=schedule)
            old_curve, new_curve = [pd.read_csv(folder / "equity_curve.csv", index_col="date")
                                    for folder in (original, rebuilt)]
            pd.testing.assert_frame_equal(old_curve, new_curve, check_exact=False, rtol=0, atol=TOLERANCE)
            for filename in (["metrics.json", "walk_forward_windows.json"] if has_windows else ["metrics.json"]):
                old, new = [json.loads((folder / filename).read_bytes()) for folder in (original, rebuilt)]
                if not equivalence(old, new):
                    raise ValueError(f"Rebuilt output differs: {name}/{filename}")
            report[name] = {"equity_max_absolute_error": float(np.abs(old_curve - new_curve).max().max()),
                            "metrics_match": True, "window_results_match": True if has_windows else None}
    dump_json(output, {"absolute_tolerance": TOLERANCE, "studies": report})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    reproduce(parser.parse_args().output)
