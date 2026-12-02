from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
CSV_PATH = DATA_DIR / "btc_eth_daily.csv"
SYNTHETIC_PATH = DATA_DIR / "btc_eth_synthetic.csv"
META_PATH = DATA_DIR / "source.json"
UA = {"User-Agent": "Mozilla/5.0 Trade1Prototype/0.3"}


def _get_json(url: str) -> dict:
  req = urllib.request.Request(url, headers=UA)
  with urllib.request.urlopen(req, timeout=20) as resp:
    return json.loads(resp.read().decode("utf-8"))


def _yahoo_close(symbol: str, range_spec: str = "1y") -> pd.Series:
  url = (
    "https://query1.finance.yahoo.com/v8/finance/chart/"
    f"{symbol}?interval=1d&range={range_spec}"
  )
  payload = _get_json(url)
  result = payload["chart"]["result"][0]
  ts = pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert(None).normalize()
  close = result["indicators"]["quote"][0]["close"]
  series = pd.Series(close, index=ts, name=symbol).dropna()
  series.index = series.index.date
  series.index = pd.to_datetime(series.index)
  return series


def _coingecko_close(coin_id: str, days: int = 365) -> pd.Series:
  url = (
    "https://api.coingecko.com/api/v3/coins/"
    f"{coin_id}/market_chart?vs_currency=usd&days={days}&interval=daily"
  )
  payload = _get_json(url)
  frame = pd.DataFrame(payload["prices"], columns=["ts", "price"])
  frame["date"] = pd.to_datetime(frame["ts"], unit="ms", utc=True).dt.tz_convert(None).dt.normalize()
  return frame.groupby("date")["price"].last()


def _download() -> tuple[pd.DataFrame, str]:
  try:
    btc = _yahoo_close("BTC-USD")
    eth = _yahoo_close("ETH-USD")
    source = "yahoo_finance_1y"
  except (urllib.error.URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError):
    btc = _coingecko_close("bitcoin")
    eth = _coingecko_close("ethereum")
    source = "coingecko_1y"
  prices = pd.concat([btc.rename("btc"), eth.rename("eth")], axis=1).dropna().sort_index()
  if len(prices) < 60:
    raise RuntimeError("downloaded series too short")
  prices.index.name = "date"
  return prices, source


def _backup_synthetic() -> None:
  if CSV_PATH.exists() and not SYNTHETIC_PATH.exists():
    SYNTHETIC_PATH.write_bytes(CSV_PATH.read_bytes())


def _write_meta(prices: pd.DataFrame, source: str) -> dict:
  meta = {
    "source": source,
    "start": str(prices.index.min().date()),
    "end": str(prices.index.max().date()),
    "n_rows": int(len(prices)),
  }
  META_PATH.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
  return meta


def load_meta() -> dict:
  if META_PATH.exists():
    return json.loads(META_PATH.read_text(encoding="utf-8"))
  return {"source": "unknown", "start": "", "end": "", "n_rows": 0}


def refresh_prices() -> dict:
  DATA_DIR.mkdir(parents=True, exist_ok=True)
  try:
    prices, source = _download()
    _backup_synthetic()
    prices.to_csv(CSV_PATH)
    return _write_meta(prices, source)
  except Exception as exc:
    if CSV_PATH.exists():
      prices = pd.read_csv(CSV_PATH, parse_dates=["date"], index_col="date")
      meta = _write_meta(prices, f"cached_fallback ({exc.__class__.__name__})")
      meta["warning"] = str(exc)
      META_PATH.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
      return meta
    raise


def ensure_prices(refresh: bool = False) -> dict:
  """Default: reuse frozen CSV so experiments stay reproducible."""
  if refresh or not CSV_PATH.exists() or not META_PATH.exists():
    return refresh_prices()
  meta = load_meta()
  meta["frozen"] = True
  return meta


if __name__ == "__main__":
  import sys

  do_refresh = "--refresh" in sys.argv
  print(json.dumps(ensure_prices(refresh=do_refresh), indent=2))
