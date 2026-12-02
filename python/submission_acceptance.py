"""Replay the archived integrity and alert matrices against a fresh local registry."""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from anchor import register
from audit_performance import NAV_COLUMNS, audit
from registry_v2 import digest, dump_json, read_bundle, verify


def rehash(bundle: Path, filename: str) -> None:
    manifest = bundle / "manifest.json"
    data = json.loads(manifest.read_bytes())
    data["files"][filename] = digest((bundle / filename).read_bytes())
    dump_json(manifest, data)


def register_archives(bundles: Path, w3, registry: str) -> dict:
    registrations = {}
    for name in ("multi_strategy", "long_history", "before_original", "multi_no_code"):
        bundle = bundles / name
        _, hashes, _ = read_bundle(bundle, allow_hidden_code=False)
        transaction = register(w3, registry, hashes)
        receipt = w3.eth.get_transaction_receipt(transaction)
        if receipt.status != 1:
            raise RuntimeError(f"Registration failed for {name}")
        registrations[name] = {**verify(bundle, w3, registry), "transaction_hash": transaction,
                               "block_number": receipt.blockNumber, "gas_used": receipt.gasUsed}
    return registrations


def integrity_cases(bundles: Path, w3, registry: str, archive: dict, registrations: dict) -> dict:
    rows = []
    for original in archive["cases"]:
        case = original["case"]
        pre_registration = original["check"] == "pre-registration file validation"
        with TemporaryDirectory() as temp:
            bundle = Path(temp) / "bundle"
            shutil.copytree(bundles / original["bundle"], bundle)
            if case.startswith("missing all committed source"):
                shutil.rmtree(bundle / "code")
            elif case == "missing some committed source files":
                (bundle / "code/backtest.py").unlink()
            elif case.startswith("missing "):
                (bundle / case.removeprefix("missing ")).unlink()
            elif case == "modified committed source file":
                with (bundle / "code/backtest.py").open("ab") as file:
                    file.write(b"\n")
            elif case == "changed metrics with matching local manifest":
                path = bundle / "metrics.json"
                metrics = json.loads(path.read_bytes())
                metrics[0]["total_return"] = 9.0
                dump_json(path, metrics)
                rehash(bundle, "metrics.json")
            elif case != "clean":
                raise ValueError(f"Unknown archived check: {case}")

            expected = original["expected"]
            try:
                observed = (read_bundle(bundle, allow_hidden_code=False)[2] if pre_registration
                            else verify(bundle, w3, registry)["scope"])
                passed = observed == expected
            except (ValueError, FileNotFoundError) as error:
                observed = str(error)
                passed = expected.startswith("reject:") and expected.removeprefix("reject:") in observed
            rows.append({**original, "observed": observed, "passed": passed})

    if len(rows) != 73 or not all(row["passed"] for row in rows):
        raise RuntimeError(f"Integrity matrix failure: {[row for row in rows if not row['passed']]}")
    return {"chain_id": w3.eth.chain_id, "registry": registry, "registrations": registrations,
            "summary": dict(archive["summary"]), "cases": rows}


def historical_alerts(windows: list, archive: dict) -> dict:
    base = [row for row in windows if row["scenario"] == "base" and row["strategy"] == "rolling_ma"]
    base.sort(key=lambda row: row["fold"])
    expected = archive["windows"]
    if len(expected) != len(base) - 2:
        raise ValueError("Historical alert replay window count changed")
    thresholds = tuple(archive["thresholds_pp"])
    rows = []
    for prior, current, following, archived in zip(base, base[1:], base[2:], expected):
        before, now, after = [100 * row["excess_return"] for row in (prior, current, following)]
        drop = before - now
        row = {**archived, "window": current["fold"], "baseline_excess_pp": before,
               "current_excess_pp": now, "next_excess_pp": after, "drop_pp": drop,
               "next_underperformed_benchmark": after < 0, "next_below_pre_alert_baseline": after < before,
               "next_worse_than_alert_window": after < now,
               "flags": {level: drop >= int(level) for level in thresholds}}
        for key in ("window", "next_underperformed_benchmark", "next_below_pre_alert_baseline",
                    "next_worse_than_alert_window", "flags"):
            if row[key] != archived[key]:
                raise ValueError(f"Historical alert replay differs at fold {current['fold']}: {key}")
        for key in ("baseline_excess_pp", "current_excess_pp", "next_excess_pp", "drop_pp"):
            if abs(row[key] - archived[key]) > 1e-10:
                raise ValueError(f"Historical return differs at fold {current['fold']}: {key}")
        rows.append(row)
    summary = {}
    for level in thresholds:
        summary[level] = {"flag_rate": sum(row["flags"][level] for row in rows) / len(rows)}
        for flag in (True, False):
            subset = [row for row in rows if row["flags"][level] == flag]
            summary[level]["flagged" if flag else "unflagged"] = {
                "windows": len(subset),
                "next_excess_mean_pp": sum(row["next_excess_pp"] for row in subset) / len(subset),
                **{key: sum(row[key] for row in subset)
                   for key in ("next_underperformed_benchmark", "next_below_pre_alert_baseline",
                               "next_worse_than_alert_window")},
            }
    return {**archive, "thresholds_pp": summary, "windows": rows}


def alert_cases(bundles: Path, w3, registry: str, archive: dict, registration: dict) -> dict:
    bundle = bundles / "long_history"
    first = datetime.fromtimestamp(registration["registered_at_unix"], timezone.utc).date()
    first += timedelta(days=1)
    checks = []
    with TemporaryDirectory() as temp:
        nav = Path(temp) / "nav.csv"
        for original in archive["boundary_test"]["cases"]:
            rows = [[str(first + timedelta(days=index)), *row[1:]]
                    for index, row in enumerate(original["forward_nav_rows"])]
            with nav.open("w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(NAV_COLUMNS)
                writer.writerows(rows)
            result = audit(bundle, w3, registry, nav, "rolling_ma",
                           "Synthetic threshold boundary", "synthetic", 0.05)
            passed = (result["decay_signal"] == original["expected_flag"]
                      and result["registration_precedes_forward_window"])
            checks.append({**original, "forward_nav_rows": rows, "actual_flag": result["decay_signal"],
                           "passed": passed, "program_output": result})
    if len(checks) != 6 or not all(row["passed"] for row in checks):
        raise RuntimeError("Alert boundary matrix did not match the archived expectations")
    windows = json.loads((bundle / "walk_forward_windows.json").read_bytes())["results"]
    return {"boundary_test": {**archive["boundary_test"], "cases": checks,
                              "registration_transaction": registration["transaction_hash"]},
            "retrospective_alert_test": historical_alerts(windows, archive["retrospective_alert_test"])}
