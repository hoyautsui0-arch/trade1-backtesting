"""Audit simulated trading on a historical holdout using a local registry clock."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from anchor import connect, deploy_registry, register
from audit_performance import NAV_COLUMNS, audit, require_daily
from backtest import _signals_to_weights, load_prices
from demo_submission import move_clock
from market_data import COLUMNS, load_market_data
from preregister import midnight, protocol_hashes
from registry_v2 import build, digest, dump_json
from verify import onchain_hashes
from walkforward import BENCHMARK, CANDIDATES, COSTS, ROLLING, simulate

ROOT = Path(__file__).resolve().parents[1]
MARKET = ROOT / "data" / "yahoo_daily_btc_eth.csv"
SOURCE = "Frozen Yahoo Finance BTC/USD and ETH/USD daily UTC closes"
BASELINE_END = "2026-10-05"
REGISTRATION_DAY = "2026-10-06"
NAV_START = "2026-10-07"
NAV_END = "2026-11-16"
TRAIN_DAYS = 120
TEST_DAYS = 40
THRESHOLD = 0.05


def write_market(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def targets(prices, pair):
    fast, slow = pair
    signals = prices.rolling(fast).mean() > prices.rolling(slow).mean()
    return _signals_to_weights(signals)[["btc", "eth"]].shift(1).fillna(0.0)


def replay(output, rpc):
    rows = load_market_data(MARKET)
    baseline_market = output / "baseline_market.csv"
    write_market(baseline_market, (row for row in rows if row["date"] <= BASELINE_END))
    baseline_prices = load_prices(baseline_market)
    require_daily(baseline_prices.index)
    if baseline_prices.index[-1].date().isoformat() != BASELINE_END:
        raise ValueError("Baseline market data does not reach the planned cutoff")

    baseline = output / "baseline_bundle"
    hashes = build(baseline, "paper-replay-baseline", baseline_market, SOURCE, False,
                   walk_forward=(TRAIN_DAYS, TEST_DAYS))
    baseline_market.unlink()
    commission_bps, slippage_bps = COSTS["base"]
    cost = (commission_bps + slippage_bps) / 10_000
    training = baseline_prices.tail(TRAIN_DAYS)
    scores = {
        pair: float(simulate(training, targets(baseline_prices, pair), cost)["nav"].iloc[-1] - 1)
        for pair in CANDIDATES
    }
    selected = min(scores, key=lambda pair: (-scores[pair], pair))
    plan = {
        "format": "trade1.historical-paper-replay.v1",
        "protocol_id": "paper-replay-plan",
        "data_source": SOURCE,
        "clock": "Simulated local Hardhat clock",
        "baseline_manifest_hash": hashes["resultsHash"],
        "baseline_market_end": BASELINE_END,
        "training_start": training.index[0].date().isoformat(),
        "training_end": BASELINE_END,
        "training_net_returns": {f"{f}/{s}": score for (f, s), score in scores.items()},
        "selection_rule": "Highest net training return; ties choose the smallest MA pair",
        "strategy": ROLLING,
        "selected_ma": list(selected),
        "benchmark": "Enter 50/50 BTC/ETH once, then hold units",
        "signal_and_fill": "Previous UTC daily close signal; current UTC daily close fill",
        "initial_nav": 1.0,
        "commission_bps": commission_bps,
        "slippage_bps": slippage_bps,
        "starting_cash_mark": NAV_START,
        "first_fill_date": "2026-10-08",
        "last_mark": NAV_END,
        "threshold": THRESHOLD,
        "implementation_sha256": digest(Path(__file__).read_bytes()),
    }
    dump_json(output / "plan.json", plan)
    w3 = connect(rpc)
    registry = deploy_registry(w3)
    move_clock(w3, midnight(REGISTRATION_DAY) + 12 * 3600)
    baseline_tx = register(w3, registry, hashes)
    commitment = protocol_hashes(plan)
    plan_tx = register(w3, registry, commitment)
    plan_record = onchain_hashes(w3, registry, plan["protocol_id"])
    if (plan_record["paramsHash"] != commitment["paramsHash"]
            or plan_record["timestamp"] >= midnight(NAV_START)):
        raise RuntimeError("Replay plan was not committed before the holdout on the simulated clock")

    # Apply the committed pair to the later closes, with the starting mark in cash.
    later_market = output / "holdout_market.csv"
    write_market(later_market, (row for row in rows if BASELINE_END < row["date"] <= NAV_END))
    prices = pd.concat([baseline_prices, load_prices(later_market)])
    require_daily(prices.index)
    marks = prices.loc[NAV_START:NAV_END]
    if (len(marks) != TEST_DAYS + 1 or marks.index[0].date().isoformat() != NAV_START
            or marks.index[-1].date().isoformat() != NAV_END):
        raise ValueError("Holdout must contain the planned starting mark and 40 later closes")
    fills = marks.iloc[1:]
    benchmark_targets = pd.DataFrame([[0.5, 0.5]], index=fills.index[:1], columns=["btc", "eth"])
    nav = pd.DataFrame({
        "strategy_nav": simulate(fills, targets(prices, selected), cost)["nav"],
        "benchmark_nav": simulate(fills, benchmark_targets, cost)["nav"],
    })
    nav.loc[marks.index[0]] = plan["initial_nav"]
    nav_path = output / "nav.csv"
    nav.sort_index().to_csv(nav_path, columns=list(NAV_COLUMNS[1:]), index_label="date",
                            lineterminator="\n")

    move_clock(w3, midnight(NAV_END) + 86400)
    report = audit(baseline, w3, registry, nav_path, ROLLING,
                   SOURCE + "; retrospectively simulated fills, no broker execution", "paper", THRESHOLD)
    if (not report["registration_precedes_forward_window"]
            or report["registered_backtest_end"] != BASELINE_END
            or report["return_intervals"] != TEST_DAYS):
        raise RuntimeError("Audit did not verify the planned historical split")
    report["evaluation_type"] = "retrospective_holdout_replay"
    report["prospective_observations"] = False
    report["clock"] = plan["clock"]
    report["executed_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["baseline_transaction_hash"] = baseline_tx
    report["plan_transaction_hash"] = plan_tx
    report["plan_registered_at_utc"] = datetime.fromtimestamp(
        plan_record["timestamp"], timezone.utc
    ).isoformat()
    report["plan_hash"] = plan_record["paramsHash"]
    report["holdout_market_sha256"] = digest(later_market.read_bytes())
    dump_json(output / "audit.json", report)
    print(f"Paper-trading holdout replay: {report['return_intervals']} daily intervals, "
          f"decay signal = {report['decay_signal']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rpc", required=True)
    args = parser.parse_args()
    replay(args.output, args.rpc)
