"""Run the Research window comparison on the frozen, aligned long sample."""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from backtest import load_prices
from market_data import load_market_data
from registry_v2 import dump_json
from walkforward import COSTS, run

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ((120, 40), (90, 30), (120, 60))
START = 120


def study(market: Path, output: Path) -> None:
    load_market_data(market)
    prices = load_prices(market)
    # 120 is the least common multiple of the three test-window lengths.
    length = (len(prices) - START) // 120 * 120
    if not length:
        raise ValueError("A common interval of at least 120 test days is required")
    aligned = prices.iloc[:START + length]
    test_days = aligned.index[START:]
    if not test_days.equals(pd.date_range(test_days[0], periods=length, freq="D")):
        raise ValueError("The shared study interval must have uninterrupted daily closes")
    metrics, details = [], []
    for train, test in CONFIGS:
        equity, _, results, rules, windows = run(aligned, train, test, start_at=START)
        if not equity.index[1:].equals(test_days):
            raise ValueError("Window schedule is not aligned to the shared test interval")
        for result in results:
            metrics.append({
                "train_rows": train, "test_rows": test, **result,
                "cost_bps": sum(COSTS[result["scenario"]]),
                "annualized_net_return": (1 + result["total_return"]) ** (365.2425 / length) - 1,
                "winning_window_fraction": result["winning_windows"] / result["windows"],
            })
        details.append({"train_rows": train, "test_rows": test, "rules": rules, **windows})
    output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(metrics).to_csv(output / "metrics.csv", index=False)
    dump_json(output / "study.json", {
        "test_start": test_days[0].date().isoformat(), "test_end": test_days[-1].date().isoformat(),
        "observations": length, "excluded_tail_observations": len(prices) - len(aligned),
        "annualization": "(1 + total_return) ** (365.2425 / test_observations) - 1",
        "window_win": "Strictly positive net return difference versus buy-and-hold",
        "configurations": details,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--market", type=Path, default=ROOT / "v2/long_history/data/market.csv")
    args = parser.parse_args()
    study(args.market, args.output)
