"""Compare recorded forward NAV to a verified historical baseline."""
from __future__ import annotations

from datetime import datetime, timezone
from io import StringIO
import json
import math
from pathlib import Path

import pandas as pd

from market_data import parse_date, positive_number, read_csv
from registry_v2 import digest, verify

NAV_COLUMNS = ("date", "strategy_nav", "benchmark_nav")
BENCHMARK = "buy_and_hold"


def performance(values: pd.DataFrame) -> dict:
    returns = values.iloc[-1] / values.iloc[0] - 1
    drawdowns = (values / values.cummax() - 1).min()
    return {
        "strategy_return": float(returns.iloc[0]),
        "benchmark_return": float(returns.iloc[1]),
        "excess_return": float(returns.iloc[0] - returns.iloc[1]),
        "strategy_max_drawdown": float(drawdowns.iloc[0]),
    }


def require_daily(index: pd.DatetimeIndex) -> None:
    if index.isna().any() or not (index.to_series().diff().iloc[1:] == pd.Timedelta(days=1)).all():
        raise ValueError("NAV window must contain consecutive, unique UTC dates in ascending order")


def audit(directory: Path, w3, address: str, nav: Path, strategy: str,
          source: str, mode: str, decay_threshold: float) -> dict:
    if strategy == BENCHMARK or not source.strip() or mode not in {"live", "paper", "synthetic"}:
        raise ValueError("Supply a strategy other than the benchmark and a valid NAV source and mode")
    if not math.isfinite(decay_threshold) or decay_threshold <= 0:
        raise ValueError("Decay threshold must be a finite positive return fraction")
    receipt = verify(directory, w3, address)
    # Read a single snapshot for parsing and hashing, and confirm the baseline still
    # matches the manifest that was verified against the chain.
    manifest_bytes = (directory / "manifest.json").read_bytes()
    equity_bytes = (directory / "equity_curve.csv").read_bytes()
    if (digest(manifest_bytes) != receipt["manifest_hash"]
            or digest(equity_bytes) != json.loads(manifest_bytes)["files"]["equity_curve.csv"]):
        raise ValueError("Baseline changed during verification")
    equity = pd.read_csv(StringIO(equity_bytes.decode("utf-8")), index_col="date", parse_dates=True)
    if strategy not in equity.columns:
        raise ValueError(f"Unknown registered strategy: {strategy}")

    raw_nav = nav.read_bytes()
    rows = read_csv(nav, NAV_COLUMNS, raw=raw_nav)
    days = pd.DatetimeIndex([parse_date(row["date"]) for row in rows])
    if len(rows) < 3 or len(rows) > len(equity):
        raise ValueError("Supply at least 3 NAV observations and at most the registered baseline length")
    require_daily(days)
    if not equity.index.is_monotonic_increasing or not equity.index.is_unique or equity.index.isna().any():
        raise ValueError("Registered equity dates must be unique and in ascending order")
    window_ids = equity.index.to_series().diff().ne(pd.Timedelta(days=1)).cumsum()
    for _, window in reversed(list(equity.groupby(window_ids, sort=False))):
        if len(window) >= len(rows):
            baseline = window[[strategy, BENCHMARK]].tail(len(rows))
            break
    else:
        raise ValueError("No continuous registered baseline window matches the NAV length")
    if days[0] <= equity.index[-1]:
        raise ValueError("Forward observations must start after the registered backtest ends")
    forward = pd.DataFrame(
        [[float(positive_number(row[column])) for column in NAV_COLUMNS[1:]] for row in rows],
        index=days, columns=[strategy, BENCHMARK],
    )
    for values in (baseline, forward):
        if not all(math.isfinite(value) for value in values.to_numpy().flat) or (values <= 0).any().any():
            raise ValueError("NAV must be positive and finite")
    backtest_stats = performance(baseline)
    forward_stats = performance(forward)
    change = forward_stats["excess_return"] - backtest_stats["excess_return"]
    registered_date = datetime.fromtimestamp(receipt["registered_at_unix"], timezone.utc).date()
    return {
        "format": "trade1.performance-audit.v1", "baseline_registry": receipt,
        "strategy": strategy, "benchmark": BENCHMARK, "return_intervals": len(rows) - 1,
        "registered_backtest_end": str(equity.index[-1].date()),
        "backtest": {"start": str(baseline.index[0].date()), "end": str(baseline.index[-1].date()),
                     **backtest_stats},
        "forward": {"start": rows[0]["date"], "end": rows[-1]["date"], "source": source, "mode": mode,
                    "nav_sha256": digest(raw_nav), **forward_stats},
        "registration_precedes_forward_window": registered_date < days[0].date(),
        "excess_return_change": change, "decay_threshold": decay_threshold,
        "decay_signal": change <= -decay_threshold,
    }
