from __future__ import annotations

import json
from pathlib import Path

from web3 import Web3

from anchor import load_artifact
from package_experiment import EXPERIMENTS_ROOT, experiment_dir, sha256_file

ROOT = Path(__file__).resolve().parent


def experiment_id_bytes(experiment_id: str) -> bytes:
  raw = experiment_id.encode("utf-8")
  if len(raw) > 32:
    raise ValueError(f"experimentId too long for bytes32: {experiment_id}")
  return raw.ljust(32, b"\0")


def load_onchain_hashes(experiment_id: str) -> dict:
  path = experiment_dir(experiment_id) / "onchain_hashes.json"
  if not path.exists():
    path = EXPERIMENTS_ROOT / "hashes.json"
  return json.loads(path.read_text(encoding="utf-8"))


def local_category_hashes(experiment_id: str) -> dict[str, str]:
  exp = experiment_dir(experiment_id)
  if not exp.exists():
    raise FileNotFoundError(f"Missing experiment directory: {exp}")

  code_files = sorted((exp / "code").glob("*.py"))
  from package_experiment import sha256_files

  required = {
    "dataHash": exp / "data" / "btc_eth_daily.csv",
    "paramsHash": exp / "params.json",
    "logsHash": exp / "trades.csv",
    "resultsHash": exp / "metrics.json",
  }
  missing = [str(p) for p in required.values() if not p.exists()]
  if missing:
    raise FileNotFoundError("Missing experiment files:\n" + "\n".join(missing))

  return {
    "dataHash": "0x" + sha256_file(required["dataHash"]).hex(),
    "codeHash": "0x" + sha256_files(code_files).hex(),
    "paramsHash": "0x" + sha256_file(required["paramsHash"]).hex(),
    "logsHash": "0x" + sha256_file(required["logsHash"]).hex(),
    "resultsHash": "0x" + sha256_file(required["resultsHash"]).hex(),
  }


def manifest_checks(experiment_id: str) -> dict:
  exp = experiment_dir(experiment_id)
  manifest_path = exp / "manifest.json"
  if not manifest_path.exists():
    raise FileNotFoundError(f"Missing manifest: {manifest_path}")
  manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
  file_checks = {}
  mismatches = []
  for rel, expected in manifest.get("files", {}).items():
    path = exp / rel
    if not path.exists():
      file_checks[rel] = False
      mismatches.append({"file": rel, "reason": "missing"})
      continue
    actual = "0x" + sha256_file(path).hex()
    ok = actual == expected
    file_checks[rel] = ok
    if not ok:
      mismatches.append({"file": rel, "reason": "hash_mismatch", "expected": expected, "actual": actual})
  return {
    "ok": len(mismatches) == 0,
    "file_checks": file_checks,
    "mismatches": mismatches,
    "manifestHash": "0x" + sha256_file(manifest_path).hex(),
  }


def onchain_hashes(w3: Web3, address: str, experiment_id: str) -> dict:
  artifact = load_artifact()
  contract = w3.eth.contract(address=address, abi=artifact["abi"])
  rec = contract.functions.get(experiment_id_bytes(experiment_id)).call()
  keys = ["dataHash", "codeHash", "paramsHash", "logsHash", "resultsHash"]
  out = {key: "0x" + rec[i].hex() for i, key in enumerate(keys)}
  out["submitter"] = rec[5]
  out["timestamp"] = rec[6]
  return out


def compare(experiment_id: str, w3: Web3, address: str) -> dict:
  local = local_category_hashes(experiment_id)
  chain = onchain_hashes(w3, address, experiment_id)
  checks = {key: local[key] == chain[key] for key in local}
  mismatched = [k for k, ok in checks.items() if not ok]
  man = manifest_checks(experiment_id)
  return {
    "ok": all(checks.values()),
    "checks": checks,
    "mismatched_categories": mismatched,
    "local": local,
    "chain": chain,
    "manifest": man,
  }
