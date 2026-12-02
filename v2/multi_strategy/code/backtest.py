from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from fetch_prices import load_meta
from market_data import COLUMNS, load_market_data

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "btc_eth_daily.csv"

FEE_RATE = 0.001
FAST_MA = 10
SLOW_MA = 30
MOMENTUM_WINDOW = 20
MEANREV_MA = 20
INITIAL_EQUITY = 1.0
SUBACCOUNT_CAPITAL = 1.0
FILL_PRICE = "next_day_close"
SIGNAL_TIMING = "same_day_close"
REBALANCE = "none"


def load_prices(data_path: Path | None = None) -> pd.DataFrame:
  path = Path(data_path) if data_path is not None else DATA_PATH
  if tuple(pd.read_csv(path, nrows=0).columns) == COLUMNS:
    rows = load_market_data(path)
    prices = pd.DataFrame(rows)
    if set(prices["symbol"]) != {"BTC", "ETH"} or set(prices["quote_currency"]) != {"USD"}:
      raise ValueError("This backtest requires BTC and ETH quoted in USD")
    prices = prices.pivot(index="date", columns="symbol", values="close")
    prices.index = pd.to_datetime(prices.index)
    prices.index.name = "date"
    prices.columns = ["btc", "eth"]
    prices = prices.astype(float)
    if prices.isna().any().any() or not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any():
      raise ValueError("Each date requires a usable BTC and ETH close")
    return prices
  prices = pd.read_csv(path, parse_dates=["date"])
  return prices.set_index("date")[["btc", "eth"]].astype(float)


def _signals_to_weights(signals: pd.DataFrame) -> pd.DataFrame:
  flags = signals.fillna(False).astype(bool)
  n_long = flags.sum(axis=1).astype(float)
  weight = pd.DataFrame(0.0, index=flags.index, columns=["btc", "eth", "cash"])
  active = n_long > 0
  weight.loc[active, "btc"] = flags.loc[active, "btc"].astype(float) / n_long.loc[active]
  weight.loc[active, "eth"] = flags.loc[active, "eth"].astype(float) / n_long.loc[active]
  weight["cash"] = 1.0 - weight["btc"] - weight["eth"]
  return weight


def ma_crossover_weights(prices: pd.DataFrame) -> pd.DataFrame:
  fast = prices.rolling(FAST_MA).mean()
  slow = prices.rolling(SLOW_MA).mean()
  return _signals_to_weights(fast > slow)


def momentum_weights(prices: pd.DataFrame) -> pd.DataFrame:
  return _signals_to_weights(prices.pct_change(MOMENTUM_WINDOW) > 0)


def mean_reversion_weights(prices: pd.DataFrame) -> pd.DataFrame:
  return _signals_to_weights(prices < prices.rolling(MEANREV_MA).mean())


def buy_and_hold_weights(prices: pd.DataFrame) -> pd.DataFrame:
  weight = pd.DataFrame(0.0, index=prices.index, columns=["btc", "eth", "cash"])
  weight["btc"] = 0.5
  weight["eth"] = 0.5
  return weight


def simulate(prices: pd.DataFrame, weights: pd.DataFrame, name: str) -> tuple[pd.Series, pd.DataFrame]:
  """Signal at close T becomes target weight; trade at close T+1 (no same-day fill)."""
  asset_ret = prices.pct_change().fillna(0.0)
  target = weights.reindex(prices.index).fillna({"btc": 0.0, "eth": 0.0, "cash": 1.0})
  # Holdings during day T are yesterday's target; day 0 stays in cash.
  held = target.shift(1)
  held.iloc[0] = {"btc": 0.0, "eth": 0.0, "cash": 1.0}
  # After close T we rebalance toward target[T]; turnover charged at T.
  turnover = (target[["btc", "eth"]] - held[["btc", "eth"]]).abs().sum(axis=1)
  port_ret = (
    held["btc"] * asset_ret["btc"]
    + held["eth"] * asset_ret["eth"]
    - turnover * FEE_RATE
  )
  equity = (1.0 + port_ret).cumprod() * INITIAL_EQUITY
  equity.name = name

  logs = pd.DataFrame(
    {
      "strategy": name,
      "btc_w": held["btc"],
      "eth_w": held["eth"],
      "cash_w": held["cash"],
      "target_btc_w": target["btc"],
      "target_eth_w": target["eth"],
      "turnover": turnover,
      "return": port_ret,
      "equity": equity,
    }
  )
  logs.index.name = "date"
  return equity, logs.reset_index()


def build_params(prices: pd.DataFrame) -> dict:
  meta = load_meta()
  return {
    "fee_rate": FEE_RATE,
    "fast_ma": FAST_MA,
    "slow_ma": SLOW_MA,
    "momentum_window": MOMENTUM_WINDOW,
    "meanrev_ma": MEANREV_MA,
    "initial_equity_per_strategy": INITIAL_EQUITY,
    "equal_mix_rule": "three_subaccounts_equal_capital_average_equity",
    "subaccount_capital": SUBACCOUNT_CAPITAL,
    "signal_timing": SIGNAL_TIMING,
    "fill_price": FILL_PRICE,
    "rebalance": REBALANCE,
    "btc_eth_allocation_when_long": "equal_among_active_assets_else_cash",
    "data": meta,
    "data_start": str(prices.index.min().date()),
    "data_end": str(prices.index.max().date()),
    "n_days": int(len(prices)),
  }


def summarize(equity: pd.DataFrame, logs: pd.DataFrame) -> pd.DataFrame:
  daily = equity.pct_change().fillna(0.0)
  rows = []
  span_days = max((equity.index[-1] - equity.index[0]).days, 1)
  years = span_days / 365.25
  for name in equity.columns:
    series = equity[name]
    ret = daily[name]
    total = float(series.iloc[-1] / series.iloc[0] - 1.0)
    ann_vol = float(ret.std(ddof=0) * (len(ret) / years) ** 0.5)
    ann_ret = float((1.0 + total) ** (1.0 / years) - 1.0)
    sharpe = float(ann_ret / ann_vol) if ann_vol > 1e-12 else 0.0
    max_dd = float((series / series.cummax() - 1.0).min())
    avg_to = float(logs.loc[logs["strategy"] == name, "turnover"].mean())
    rows.append(
      {
        "strategy": name,
        "total_return": total,
        "ann_return": ann_ret,
        "ann_vol": ann_vol,
        "sharpe": sharpe,
        "max_drawdown": max_dd,
        "avg_turnover": avg_to,
        "n_days": int(len(series)),
      }
    )
  return pd.DataFrame(rows).set_index("strategy")


def run_backtest(
  data_path: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
  prices = load_prices(data_path)
  strategies = {
    "ma_crossover": ma_crossover_weights(prices),
    "momentum": momentum_weights(prices),
    "mean_reversion": mean_reversion_weights(prices),
    "buy_and_hold": buy_and_hold_weights(prices),
  }

  equities = []
  logs_parts = []
  for name, weights in strategies.items():
    equity, logs = simulate(prices, weights, name)
    equities.append(equity)
    logs_parts.append(logs)

  equity_df = pd.concat(equities, axis=1)
  # Equal initial capital: three independent sub-accounts, then average equity.
  equal_mix = (
    equity_df["ma_crossover"]
    + equity_df["momentum"]
    + equity_df["mean_reversion"]
  ) / 3.0
  equal_mix.name = "equal_mix"
  equity_df["equal_mix"] = equal_mix
  mix_logs = logs_parts[0][["date"]].copy()
  mix_logs["strategy"] = "equal_mix"
  mix_logs["btc_w"] = np.nan
  mix_logs["eth_w"] = np.nan
  mix_logs["cash_w"] = np.nan
  mix_logs["target_btc_w"] = np.nan
  mix_logs["target_eth_w"] = np.nan
  mix_logs["turnover"] = (
    logs_parts[0]["turnover"] + logs_parts[1]["turnover"] + logs_parts[2]["turnover"]
  ) / 3.0
  mix_logs["return"] = equal_mix.pct_change().fillna(0.0).values
  mix_logs["equity"] = equal_mix.values
  logs_parts.append(mix_logs)

  logs = pd.concat(logs_parts, ignore_index=True)
  stats = summarize(equity_df, logs)
  params = build_params(prices)
  return equity_df, logs, stats, params
