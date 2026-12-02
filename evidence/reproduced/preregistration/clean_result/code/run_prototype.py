from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from anchor import DEFAULT_RPC, connect, deploy_registry, register
from backtest import run_backtest
from dashboard import write_dashboard
from fetch_prices import ensure_prices
from package_experiment import EXPERIMENTS_ROOT, experiment_dir, write_experiment
from plot_results import plot_results
from reproduce import reproduce
from sepolia_anchor import try_anchor_sepolia
from verify import compare
from verify_cases import run_tamper_matrix


def main() -> None:
  refresh = "--refresh" in sys.argv
  data_meta = ensure_prices(refresh=refresh)
  hashes = write_experiment("experiment_001")
  experiment_id = hashes["experimentId"]
  equity, _, stats, _params = run_backtest()

  w3 = connect(DEFAULT_RPC)
  address = deploy_registry(w3)
  tx = register(w3, address, hashes)
  clean = compare(experiment_id, w3, address)

  logs_path = experiment_dir(experiment_id) / "trades.csv"
  original = logs_path.read_text(encoding="utf-8")
  logs_path.write_text(original + "# tampered\n", encoding="utf-8")
  tampered = compare(experiment_id, w3, address)
  logs_path.write_text(original, encoding="utf-8")

  tamper_matrix = run_tamper_matrix(experiment_id)
  # Hash verification and re-execution reproducibility are separate checks.
  repro = reproduce(experiment_id)

  chart = plot_results(equity, stats, clean["ok"], not tampered["ok"], data_meta)
  sepolia = try_anchor_sepolia(hashes)
  summary = {
    "experimentId": experiment_id,
    "registry": address,
    "registerTx": tx,
    "cleanMatch": clean["ok"],
    "tamperDetected": not tampered["ok"],
    "tamperDetail": tampered.get("mismatched_categories")
    or tampered.get("manifest", {}).get("mismatches"),
    "tamperMatrixOk": tamper_matrix.get("ok"),
    "reproducible": repro.get("ok"),
    "reproduce": repro,
    "data": data_meta,
    "sepolia": sepolia,
    "chart": str(chart),
  }
  dashboard = write_dashboard(summary)
  summary["dashboard"] = str(dashboard)
  EXPERIMENTS_ROOT.mkdir(parents=True, exist_ok=True)
  (EXPERIMENTS_ROOT / "prototype_summary.json").write_text(
    json.dumps(summary, indent=2) + "\n",
    encoding="utf-8",
  )
  evidence = {
    "hash_consistency": {
      "ok": clean["ok"],
      "note": "on-chain hashes match local experiment package",
    },
    "tamper_detection": {
      "ok": not tampered["ok"],
      "detail": summary["tamperDetail"],
    },
    "tamper_matrix": tamper_matrix,
    "re_execution": {
      "ok": repro.get("ok"),
      "note": "same frozen data/code/params regenerate metrics and equity",
    },
    "sepolia": sepolia,
  }
  (EXPERIMENTS_ROOT / "acceptance_evidence.json").write_text(
    json.dumps(evidence, indent=2) + "\n",
    encoding="utf-8",
  )
  print(json.dumps(summary, indent=2))
  if (
    not clean["ok"]
    or tampered["ok"]
    or not repro.get("ok")
    or not tamper_matrix.get("ok")
  ):
    raise SystemExit("Prototype verification failed")


if __name__ == "__main__":
  main()
