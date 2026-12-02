from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from backtest import run_backtest
from package_experiment import experiment_dir


def reproduce(experiment_id: str = "experiment_001", atol: float = 1e-10) -> dict:
  """Re-run backtest from a frozen experiment package and compare outputs.

  Hash consistency and re-execution reproducibility are checked separately,
  as required by the team分工方案.
  """
  exp = experiment_dir(experiment_id)
  data_path = exp / "data" / "btc_eth_daily.csv"
  metrics_path = exp / "metrics.json"
  equity_path = exp / "equity_curve.csv"
  if not data_path.exists():
    raise FileNotFoundError(f"Missing frozen data: {data_path}")

  equity, _logs, stats, _params = run_backtest(data_path=data_path)
  saved_metrics = pd.read_json(metrics_path).set_index("strategy")
  saved_equity = pd.read_csv(equity_path, parse_dates=["date"], index_col="date")

  metric_ok = True
  metric_diff = {}
  for col in ["total_return", "ann_return", "ann_vol", "sharpe", "max_drawdown"]:
    a = stats[col].astype(float)
    b = saved_metrics[col].astype(float)
    close = np.allclose(a.reindex(b.index), b, atol=atol, rtol=0.0, equal_nan=True)
    metric_diff[col] = bool(close)
    metric_ok = metric_ok and close

  aligned = equity.reindex(saved_equity.index)[saved_equity.columns]
  equity_ok = bool(
    np.allclose(aligned.to_numpy(dtype=float), saved_equity.to_numpy(dtype=float), atol=atol)
  )

  result = {
    "experimentId": experiment_id,
    "ok": metric_ok and equity_ok,
    "metrics_match": metric_ok,
    "equity_match": equity_ok,
    "metric_columns": metric_diff,
    "n_days": int(len(saved_equity)),
  }
  out = exp / "reproduce_report.json"
  out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
  return result


if __name__ == "__main__":
  import sys

  exp_id = sys.argv[1] if len(sys.argv) > 1 else "experiment_001"
  report = reproduce(exp_id)
  print(json.dumps(report, indent=2))
  if not report["ok"]:
    raise SystemExit("Reproduction mismatch")
