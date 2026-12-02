from __future__ import annotations

import json
from pathlib import Path

from package_experiment import experiment_dir
from verify import local_category_hashes, manifest_checks


def _restore(path: Path, original: bytes | None, existed: bool) -> None:
  if existed:
    assert original is not None
    path.write_bytes(original)
  elif path.exists():
    path.unlink()


def _tamper_file(path: Path, suffix: bytes = b"\n# tampered\n") -> tuple[bytes, bool]:
  existed = path.exists()
  original = path.read_bytes() if existed else b""
  if existed:
    path.write_bytes(original + suffix)
  return original, existed


def run_tamper_matrix(experiment_id: str = "experiment_001") -> dict:
  """Exercise分工方案 acceptance: clean pass, per-file tamper locate, missing file error."""
  exp = experiment_dir(experiment_id)
  cases: list[dict] = []

  # Clean package should pass manifest + category hash generation.
  clean_manifest = manifest_checks(experiment_id)
  clean_local = local_category_hashes(experiment_id)
  cases.append(
    {
      "name": "clean_package",
      "ok": clean_manifest["ok"] and bool(clean_local),
      "detail": {"manifest_ok": clean_manifest["ok"], "categories": list(clean_local)},
    }
  )

  # Tamper trades / params / data and expect detectable mismatch.
  targets = [
    ("trades.csv", "logsHash", "trades.csv"),
    ("params.json", "paramsHash", "params.json"),
    ("data/btc_eth_daily.csv", "dataHash", "data/btc_eth_daily.csv"),
  ]
  baseline = local_category_hashes(experiment_id)
  for rel, category, manifest_key in targets:
    path = exp / rel
    original, existed = _tamper_file(path)
    try:
      man = manifest_checks(experiment_id)
      local = local_category_hashes(experiment_id)
      category_hit = local.get(category) != baseline.get(category)
      file_hit = any(
        m.get("file") == manifest_key and m.get("reason") == "hash_mismatch"
        for m in man.get("mismatches", [])
      )
      ok = (not man["ok"]) and category_hit and file_hit
      cases.append(
        {
          "name": f"tamper_{rel.replace('/', '_')}",
          "ok": ok,
          "expected_category": category,
          "category_hit": category_hit,
          "file_hit": file_hit,
          "mismatches": man.get("mismatches", []),
        }
      )
    finally:
      _restore(path, original, existed)

  # Missing file should raise with a clear message.
  missing_path = exp / "metrics.json"
  original, existed = _tamper_file(missing_path)  # just to capture bytes
  _restore(missing_path, original, existed)
  original = missing_path.read_bytes()
  missing_path.unlink()
  missing_ok = False
  missing_msg = ""
  try:
    try:
      local_category_hashes(experiment_id)
    except FileNotFoundError as exc:
      missing_ok = "Missing experiment files" in str(exc) or "metrics.json" in str(exc)
      missing_msg = str(exc)
    man = manifest_checks(experiment_id)
    missing_ok = missing_ok and (not man["ok"]) and any(
      m.get("file") == "metrics.json" and m.get("reason") == "missing"
      for m in man.get("mismatches", [])
    )
  finally:
    missing_path.write_bytes(original)

  cases.append(
    {
      "name": "missing_metrics_json",
      "ok": missing_ok,
      "detail": missing_msg,
    }
  )

  # Ensure package restored clean.
  final_clean = manifest_checks(experiment_id)["ok"]
  report = {
    "ok": all(c["ok"] for c in cases) and final_clean,
    "final_clean": final_clean,
    "cases": cases,
  }
  out = exp / "tamper_matrix.json"
  out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
  return report


if __name__ == "__main__":
  import sys

  exp_id = sys.argv[1] if len(sys.argv) > 1 else "experiment_001"
  result = run_tamper_matrix(exp_id)
  print(json.dumps(result, indent=2))
  if not result["ok"]:
    raise SystemExit("Tamper matrix failed")
