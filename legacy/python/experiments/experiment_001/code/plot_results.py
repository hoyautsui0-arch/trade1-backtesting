from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from backtest import ROOT, load_prices

OUTPUT = ROOT / "output"
COLORS = {
  "ma_crossover": "#4C78A8",
  "momentum": "#F58518",
  "mean_reversion": "#54A24B",
  "buy_and_hold": "#9E9E9E",
  "equal_mix": "#1F4E79",
}


def plot_results(
  equity: pd.DataFrame,
  stats: pd.DataFrame,
  verify_ok: bool,
  tamper_detected: bool,
  meta: dict,
) -> Path:
  OUTPUT.mkdir(parents=True, exist_ok=True)
  prices = load_prices()
  drawdown = equity / equity.cummax() - 1.0
  spot = prices / prices.iloc[0]
  period = f"{meta.get('start', '')} to {meta.get('end', '')}"
  source = meta.get("source", "unknown")

  try:
    plt.style.use("seaborn-v0_8-whitegrid")
  except OSError:
    plt.style.use("ggplot")
  fig, axes = plt.subplots(3, 1, figsize=(12, 11), height_ratios=[2.2, 2.4, 1.8])

  axes[0].plot(spot.index, spot["btc"], color="#F2A900", lw=1.8, label="BTC")
  axes[0].plot(spot.index, spot["eth"], color="#627EEA", lw=1.8, label="ETH")
  axes[0].set_title(f"Market backdrop (indexed to 1)  |  {source}  |  {period}")
  axes[0].set_ylabel("Price / first day")
  axes[0].legend(loc="upper left")

  for name in equity.columns:
    axes[1].plot(
      equity.index,
      equity[name],
      color=COLORS.get(name, "black"),
      lw=2.6 if name == "equal_mix" else 1.3,
      ls="--" if name == "buy_and_hold" else "-",
      label=name,
    )
  axes[1].set_title("Strategy equity vs buy-and-hold (equal_mix in bold)")
  axes[1].set_ylabel("Equity")
  axes[1].legend(loc="upper left", ncol=2)

  axes[2].fill_between(
    drawdown.index,
    drawdown["buy_and_hold"],
    0,
    color="#9E9E9E",
    alpha=0.35,
    label="buy_and_hold DD",
  )
  axes[2].plot(
    drawdown.index,
    drawdown["equal_mix"],
    color="#1F4E79",
    lw=2.0,
    label="equal_mix DD",
  )
  axes[2].set_title(
    f"Drawdown  |  on-chain match: {verify_ok}  |  tamper detected: {tamper_detected}"
  )
  axes[2].set_ylabel("Drawdown")
  axes[2].legend(loc="lower left")

  path = OUTPUT / "equity.png"
  fig.tight_layout()
  fig.savefig(path, dpi=140)
  plt.close(fig)

  fig_t, ax_t = plt.subplots(figsize=(12, 2.8))
  ax_t.axis("off")
  table = stats.round(3)
  ax_t.table(
    cellText=table.values,
    colLabels=list(table.columns),
    rowLabels=list(table.index),
    loc="center",
  )
  ax_t.set_title("Performance snapshot")
  table_path = OUTPUT / "performance_table.png"
  fig_t.tight_layout()
  fig_t.savefig(table_path, dpi=140, bbox_inches="tight")
  plt.close(fig_t)
  return path
