"""Commit and verify the evaluation protocol for a walk-forward experiment."""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, time, timedelta, timezone
from io import StringIO
import json
import math
from pathlib import Path

from registry_v2 import ZERO_HASH, check_id, digest, read_bundle, verify
from walkforward import BENCHMARK, CANDIDATES, COSTS, FIXED, ROLLING, rules

FILES = ("walkforward.py", "backtest.py", "market_data.py")
DATE_KEYS = ("fold", "train_start", "train_end", "test_start", "test_end")
ROOT = Path(__file__).resolve().parent


def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def planned_windows(train_start, train_rows, test_rows, folds):
    """Plan windows over consecutive UTC daily closes."""
    if train_rows < max(slow for _, slow in CANDIDATES) or test_rows < 2 or folds < 1:
        raise ValueError("Require at least 60 training days, 2 test days and one fold")
    start = date.fromisoformat(train_start)
    result = []
    for fold in range(folds):
        train = start + timedelta(days=fold * test_rows)
        test = train + timedelta(days=train_rows)
        result.append(dict(zip(DATE_KEYS, (
            fold + 1, train.isoformat(), (test - timedelta(days=1)).isoformat(),
            test.isoformat(), (test + timedelta(days=test_rows - 1)).isoformat(),
        ))))
    return result


def create(protocol_id, result_id, train_start, train_rows, test_rows, folds):
    check_id(protocol_id)
    check_id(result_id)
    if protocol_id == result_id:
        raise ValueError("Use distinct protocol and result IDs")
    return {
        "format": "trade1.preregistration.v1",
        "protocol_id": protocol_id,
        "result_id": result_id,
        "rules": json.loads(canonical(rules(train_rows, test_rows))),
        "schedule": planned_windows(train_start, train_rows, test_rows, folds),
        "code": {f"code/{name}": digest((ROOT / name).read_bytes()) for name in FILES},
        "required_metrics": ["total_return", "max_drawdown", "avg_turnover", "excess_return"],
    }


def protocol_hashes(protocol):
    check_id(protocol["protocol_id"])
    return {
        "experimentId": protocol["protocol_id"],
        "dataHash": ZERO_HASH, "codeHash": ZERO_HASH,
        "paramsHash": digest(canonical(protocol)),
        "logsHash": ZERO_HASH, "resultsHash": ZERO_HASH,
    }


def midnight(day):
    return datetime.combine(date.fromisoformat(day), time(), timezone.utc).timestamp()


def verify_submission(protocol, bundle, w3, address):
    from verify import onchain_hashes

    if protocol["format"] != "trade1.preregistration.v1":
        raise ValueError("Unsupported protocol format")
    record = onchain_hashes(w3, address, protocol["protocol_id"])
    expected = protocol_hashes(protocol)
    if not record["timestamp"] or any(
        record[key] != hash_value for key, hash_value in expected.items() if key != "experimentId"
    ):
        raise ValueError("Protocol commitment missing or different")
    result = verify(bundle, w3, address)
    manifest, _, _ = read_bundle(bundle, allow_hidden_code=True)
    if result["manifest_hash"] != digest((bundle / "manifest.json").read_bytes()):
        raise ValueError("Result manifest changed during verification")

    def committed_bytes(name):
        raw = (bundle / name).read_bytes()
        if manifest["files"][name] != digest(raw):
            raise ValueError(f"Committed file changed: {name}")
        return raw

    def committed_json(name):
        return json.loads(committed_bytes(name))

    params = committed_json("params.json")
    windows = committed_json("walk_forward_windows.json")
    metrics = committed_json("metrics.json")
    schedule = protocol["schedule"]
    codes = protocol["code"]
    errors = []
    if (result["experimentId"] != protocol["result_id"]
            or result["submitter"].lower() != record["submitter"].lower()):
        errors.append("result_id_or_submitter")
    if record["timestamp"] >= midnight(schedule[0]["test_start"]):
        errors.append("protocol_registered_late")
    if result["registered_at_unix"] < midnight(schedule[-1]["test_end"]) + 86400:
        errors.append("result_registered_before_window_closed")
    if record["timestamp"] >= result["registered_at_unix"]:
        errors.append("registration_order")
    if any(params.get(key) != value for key, value in protocol["rules"].items()):
        errors.append("evaluation_rules_changed")
    if any(manifest["files"].get(name) != value for name, value in codes.items()):
        errors.append("implementation_commitment_changed")
    reported = [{key: window[key] for key in DATE_KEYS} for window in windows["windows"]]
    if reported != schedule:
        errors.append("test_schedule_incomplete_or_changed")
    equity = csv.DictReader(StringIO(committed_bytes("equity_curve.csv").decode("utf-8")))
    equity_days = [row["date"] for row in equity]
    first = date.fromisoformat(schedule[0]["test_start"])
    last = date.fromisoformat(schedule[-1]["test_end"])
    expected_days = [(first + timedelta(days=offset)).isoformat()
                     for offset in range(-1, (last - first).days + 1)]
    if equity_days != expected_days:
        errors.append("equity_calendar_incomplete_or_changed")
    candidates = {f"{fast}/{slow}": (fast, slow) for fast, slow in CANDIDATES}
    for window in windows["windows"]:
        scores = window["training_net_returns"]
        if scores.keys() != candidates.keys() or not all(math.isfinite(score) for score in scores.values()):
            errors.append("invalid_candidate_scores")
            break
        best = min(candidates, key=lambda key: (-scores[key], candidates[key]))
        if (window["fast"], window["slow"]) != candidates[best]:
            errors.append("parameter_selection_mismatch")
            break
    pairs = [(scenario, strategy) for scenario in COSTS for strategy in (FIXED, ROLLING, BENCHMARK)]
    expected_rows = [(scenario, strategy, fold["fold"])
                     for scenario, strategy in pairs for fold in schedule]
    window_rows = [(r["scenario"], r["strategy"], r["fold"]) for r in windows["results"]]
    metric_rows = [(r["scenario"], r["strategy"]) for r in metrics]
    if sorted(window_rows) != sorted(expected_rows) or sorted(metric_rows) != sorted(pairs):
        errors.append("incomplete_metrics_grid")
    if any(not all(isinstance(row.get(key), (int, float)) and math.isfinite(row[key])
                   for key in protocol["required_metrics"])
           for row in metrics + windows["results"]):
        errors.append("missing_or_invalid_metrics")
    return {
        "ok": not errors, "errors": errors,
        "protocol_id": protocol["protocol_id"], "protocol_timestamp": record["timestamp"],
        "result": result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("protocol", type=Path)
    prepare.add_argument("--id", required=True)
    prepare.add_argument("--result-id", required=True)
    prepare.add_argument("--train-start", required=True)
    prepare.add_argument("--train-rows", type=int, default=120)
    prepare.add_argument("--test-rows", type=int, default=40)
    prepare.add_argument("--folds", type=int, default=1)
    for name in ("register", "verify"):
        action = commands.add_parser(name)
        action.add_argument("protocol", type=Path)
        action.add_argument("--registry", required=name == "verify")
        action.add_argument("--rpc", default="http://127.0.0.1:8545")
        if name == "verify":
            action.add_argument("bundle", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        protocol = create(args.id, args.result_id, args.train_start, args.train_rows,
                          args.test_rows, args.folds)
        with args.protocol.open("xb") as file:
            file.write(canonical(protocol))
        return
    from anchor import connect, deploy_registry, register
    from web3 import Web3

    protocol = json.loads(args.protocol.read_bytes())
    w3 = connect(args.rpc)
    address = Web3.to_checksum_address(args.registry) if args.registry else deploy_registry(w3)
    if args.command == "register":
        print(json.dumps({"registry": address, "tx": register(w3, address, protocol_hashes(protocol))}))
    else:
        report = verify_submission(protocol, args.bundle, w3, address)
        print(json.dumps(report, indent=2))
        if not report["ok"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
