"""Rolling out-of-sample moving-average experiment for Trade1."""
from __future__ import annotations

import pandas as pd

from backtest import FAST_MA, SLOW_MA, _signals_to_weights

CANDIDATES = ((5, 20), (10, 30), (15, 45), (20, 60))
# (one-way commission, one-way slippage), in basis points.
COSTS = {"zero": (0, 0), "base": (10, 5), "stress": (25, 25)}
BENCHMARK = "buy_and_hold"
FIXED = "fixed_ma"
ROLLING = "rolling_ma"


def simulate(prices, targets, cost):
    """Execute queued targets at each observed close and carry actual holdings."""
    units = [0.0, 0.0]
    cash = 1.0
    rows = []
    for day, btc, eth in prices.itertuples():
        marks = (btc, eth)
        holdings = [unit * mark for unit, mark in zip(units, marks)]
        before = cash + sum(holdings)
        if day in targets.index:
            weights = targets.loc[day].to_numpy()
            # Solve post-trade NAV = pre-trade NAV minus one-way trading costs.
            low, high = 0.0, before
            for _ in range(45):
                value = (low + high) / 2
                notional = sum(abs(value * w - h) for w, h in zip(weights, holdings))
                if value + cost * notional > before:
                    high = value
                else:
                    low = value
            value = (low + high) / 2 if cost else before
            new_holdings = [float(value * weight) for weight in weights]
            notional = sum(abs(new - old) for new, old in zip(new_holdings, holdings))
            cash = before - cost * notional - sum(new_holdings)
            units = [holding / mark for holding, mark in zip(new_holdings, marks)]
        else:
            notional = 0.0
        nav = before - cost * notional
        rows.append((day, nav, notional / before, cost * notional))
    return pd.DataFrame(rows, columns=["date", "nav", "turnover", "cost"]).set_index("date")


def stats(values, start_nav):
    curve = pd.concat([pd.Series([start_nav]), values["nav"].reset_index(drop=True)],
                      ignore_index=True)
    return {
        "total_return": float(curve.iloc[-1] / start_nav - 1),
        "max_drawdown": float((curve / curve.cummax() - 1).min()),
        "avg_turnover": float(values["turnover"].mean()),
    }


def run(prices, train_rows, test_rows, *, start_at=None):
    start_at = train_rows if start_at is None else start_at
    if start_at < train_rows:
        raise ValueError("The first test observation needs a complete training window")
    if train_rows < max(slow for _, slow in CANDIDATES) or test_rows < 2:
        raise ValueError("Use at least 60 training observations and 2 test observations")
    count = (len(prices) - start_at) // test_rows
    if count < 1:
        raise ValueError("Need enough market observations for at least one complete test window")

    fixed = (FAST_MA, SLOW_MA)
    targets = {}
    for fast, slow in CANDIDATES:
        signals = prices.rolling(fast).mean() > prices.rolling(slow).mean()
        targets[fast, slow] = _signals_to_weights(signals)[["btc", "eth"]].shift(1).fillna(0.0)

    test_prices = prices.iloc[start_at:start_at + count * test_rows]
    base_cost = sum(COSTS["base"]) / 10_000
    rolling_targets = []
    windows = []
    for fold in range(count):
        start = start_at + fold * test_rows
        training = prices.iloc[start - train_rows:start]
        testing = prices.iloc[start:start + test_rows]
        scores = {
            pair: float(simulate(training, weights.loc[training.index], base_cost)["nav"].iloc[-1] - 1)
            for pair, weights in targets.items()
        }
        selected = min(scores, key=lambda pair: (-scores[pair], pair))
        rolling_targets.append(targets[selected].loc[testing.index])
        windows.append({
            "fold": fold + 1,
            "train_start": training.index[0].date().isoformat(),
            "train_end": training.index[-1].date().isoformat(),
            "test_start": testing.index[0].date().isoformat(),
            "test_end": testing.index[-1].date().isoformat(),
            "fast": selected[0],
            "slow": selected[1],
            "training_net_returns": {f"{f}/{s}": score for (f, s), score in scores.items()},
        })

    benchmark_targets = pd.DataFrame([[0.5, 0.5]], index=test_prices.index[:1],
                                     columns=["btc", "eth"])
    aligned_targets = {
        FIXED: targets[fixed].loc[test_prices.index],
        ROLLING: pd.concat(rolling_targets),
        BENCHMARK: benchmark_targets,
    }
    metrics = []
    logs = []
    window_results = []
    for scenario, (fee, slip) in COSTS.items():
        simulations = {
            name: simulate(test_prices, weights, (fee + slip) / 10_000)
            for name, weights in aligned_targets.items()
        }
        benchmark_return = stats(simulations[BENCHMARK], 1.0)["total_return"]
        for name, values in simulations.items():
            logs.append(values.assign(strategy=name, scenario=scenario).reset_index())
            wins = 0
            for fold, window in enumerate(windows):
                left = fold * test_rows
                right = left + test_rows
                start_nav = float(values["nav"].iloc[left - 1]) if left else 1.0
                bench = simulations[BENCHMARK]
                bench_start = float(bench["nav"].iloc[left - 1]) if left else 1.0
                result = stats(values.iloc[left:right], start_nav)
                excess = result["total_return"] - stats(bench.iloc[left:right], bench_start)["total_return"]
                wins += excess > 0
                window_results.append({
                    "scenario": scenario, "strategy": name, "fold": window["fold"],
                    **result, "excess_return": excess,
                })
            result = stats(values, 1.0)
            metrics.append({
                "scenario": scenario, "strategy": name, **result,
                "excess_return": result["total_return"] - benchmark_return,
                "winning_windows": wins, "windows": count,
            })
        if scenario == "base":
            equity = pd.DataFrame({name: values["nav"] for name, values in simulations.items()})
    equity.index.name = "date"
    # Include starting NAV so curve-based reports capture first-close entry costs.
    equity.loc[prices.index[start_at - 1]] = 1.0
    protocol = rules(train_rows, test_rows)
    protocol["unused_tail_observations"] = len(prices) - start_at - count * test_rows
    return equity.sort_index(), pd.concat(logs, ignore_index=True), metrics, protocol, {
        "windows": windows,
        "results": window_results,
    }


def rules(train_rows, test_rows):
    fixed = (FAST_MA, SLOW_MA)
    return {
        "experiment_type": "historical_walk_forward",
        "train_observations": train_rows,
        "test_observations": test_rows,
        "candidate_ma_pairs": CANDIDATES,
        "fixed_ma_pair": fixed,
        "costs_bps": {name: {"commission": fee, "slippage": slip}
                      for name, (fee, slip) in COSTS.items()},
        "selection": "highest net training return at base costs; ties choose smallest pair",
        "signal_and_fill": "signal at previous observed close; fill at current observed close",
        "warmup": "trailing history before each window may warm up signals",
        "benchmark": "enter 50/50 BTC/ETH once; hold units through all test windows",
        "capital": "training starts in cash per candidate; test starts in cash once and carries holdings",
        "calendar": "observed closes; missing dates are not imputed",
        "equity_scenario": "base",
    }
