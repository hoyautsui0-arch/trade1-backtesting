from __future__ import annotations

import hashlib
import importlib.metadata
import json
import shutil
from pathlib import Path

from backtest import ROOT, run_backtest
from fetch_prices import load_meta

EXPERIMENTS_ROOT = ROOT / "experiments"
# Backward-compatible alias used by older scripts.
EXPERIMENTS = EXPERIMENTS_ROOT

CODE_FILES = [
  ROOT / "backtest.py",
  ROOT / "market_data.py",
  ROOT / "package_experiment.py",
  ROOT / "anchor.py",
  ROOT / "verify.py",
  ROOT / "verify_cases.py",
  ROOT / "fetch_prices.py",
  ROOT / "plot_results.py",
  ROOT / "dashboard.py",
  ROOT / "sepolia_anchor.py",
  ROOT / "run_prototype.py",
  ROOT / "reproduce.py",
  ROOT / "app_streamlit.py",
]

DEP_PACKAGES = ["pandas", "numpy", "web3", "matplotlib", "streamlit"]


def collect_deps() -> dict:
  versions = {}
  for name in DEP_PACKAGES:
    try:
      versions[name] = importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
      versions[name] = None
  return {
    "python_packages": versions,
    "requirements_file": "python/requirements.txt",
  }


def sha256_bytes(data: bytes) -> bytes:
  return hashlib.sha256(data).digest()


def sha256_file(path: Path) -> bytes:
  return sha256_bytes(path.read_bytes())


def sha256_files(paths: list[Path]) -> bytes:
  h = hashlib.sha256()
  for path in sorted(paths, key=lambda p: str(p).replace("\\", "/")):
    h.update(path.name.encode())
    h.update(path.read_bytes())
  return h.digest()


def experiment_dir(experiment_id: str = "experiment_001") -> Path:
  return EXPERIMENTS_ROOT / experiment_id


def write_experiment(experiment_id: str = "experiment_001") -> dict:
  """Write a self-contained package matching the team分工方案 layout."""
  equity, logs, stats, params = run_backtest()
  out = experiment_dir(experiment_id)
  if out.exists():
    shutil.rmtree(out)
  data_dir = out / "data"
  code_dir = out / "code"
  data_dir.mkdir(parents=True)
  code_dir.mkdir(parents=True)

  src_csv = ROOT / "data" / "btc_eth_daily.csv"
  dst_csv = data_dir / "btc_eth_daily.csv"
  shutil.copy2(src_csv, dst_csv)
  source_meta = ROOT / "data" / "source.json"
  if source_meta.exists():
    shutil.copy2(source_meta, data_dir / "source.json")

  for path in CODE_FILES:
    if path.exists():
      shutil.copy2(path, code_dir / path.name)

  params_path = out / "params.json"
  trades_path = out / "trades.csv"
  metrics_path = out / "metrics.json"
  equity_path = out / "equity_curve.csv"
  deps_path = out / "deps.json"
  manifest_path = out / "manifest.json"
  hashes_path = out / "onchain_hashes.json"

  params_path.write_text(json.dumps(params, indent=2) + "\n", encoding="utf-8")
  logs.to_csv(trades_path, index=False)
  metrics_path.write_text(
    stats.reset_index().to_json(orient="records", indent=2) + "\n",
    encoding="utf-8",
  )
  equity.to_csv(equity_path)
  deps_path.write_text(json.dumps(collect_deps(), indent=2) + "\n", encoding="utf-8")

  # Per-file hashes for manifest (manifest itself excluded).
  relative_files = [
    "data/btc_eth_daily.csv",
    "params.json",
    "trades.csv",
    "metrics.json",
    "equity_curve.csv",
    "deps.json",
  ] + [f"code/{p.name}" for p in CODE_FILES if (code_dir / p.name).exists()]

  file_hashes = {}
  for rel in relative_files:
    file_hashes[rel] = "0x" + sha256_file(out / rel).hex()

  manifest = {
    "experimentId": experiment_id,
    "algorithm": "sha256",
    "files": file_hashes,
    "run": {
      "command": "python run_prototype.py",
      "data_source": load_meta(),
    },
  }
  manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

  # Five category hashes registered on-chain (project book +分工方案).
  hashes = {
    "experimentId": experiment_id,
    "dataHash": "0x" + sha256_file(dst_csv).hex(),
    "codeHash": "0x" + sha256_files(sorted(code_dir.glob("*.py"))).hex(),
    "paramsHash": "0x" + sha256_file(params_path).hex(),
    "logsHash": "0x" + sha256_file(trades_path).hex(),
    "resultsHash": "0x" + sha256_file(metrics_path).hex(),
    "manifestHash": "0x" + sha256_file(manifest_path).hex(),
  }
  hashes_path.write_text(json.dumps(hashes, indent=2) + "\n", encoding="utf-8")

  # Convenience copies for dashboard / older scripts.
  EXPERIMENTS_ROOT.mkdir(parents=True, exist_ok=True)
  (EXPERIMENTS_ROOT / "hashes.json").write_text(
    json.dumps(hashes, indent=2) + "\n",
    encoding="utf-8",
  )
  (EXPERIMENTS_ROOT / "latest_experiment.txt").write_text(experiment_id + "\n", encoding="utf-8")
  return hashes
