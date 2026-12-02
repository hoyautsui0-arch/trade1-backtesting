"""Run final Trade1 acceptance using a disposable Hardhat chain."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from shutil import copytree
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from anchor import connect, deploy_registry, register
from preregister import create, midnight, protocol_hashes, verify_submission
from registry_v2 import build, digest, dump_json, read_bundle, verify
from signed_manifest import openssl, stamp, verify_stamp
from submission_acceptance import alert_cases, integrity_cases, register_archives, rehash

ROOT = Path(__file__).resolve().parents[1]
BUNDLES = ROOT / "v2"
ARCHIVES = ROOT / "evidence/archived"
EXPECTED = {
    "clean": None,
    "changed_fee": "evaluation_rules_changed",
    "omitted_losing_window": "test_schedule_incomplete_or_changed",
    "missing_window_file": "walk_forward_windows.json",
    "late_protocol": "protocol_registered_late",
}


def move_clock(w3, timestamp):
    for method, args in (("evm_setNextBlockTimestamp", [int(timestamp)]), ("evm_mine", [])):
        response = w3.provider.make_request(method, args)
        if "error" in response:
            raise RuntimeError(response["error"])


def local_outcome(check):
    try:
        return check()
    except (ValueError, FileNotFoundError) as error:
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}


def prereg_demo(output, w3, registry):
    source = BUNDLES / "long_history"
    archived = json.loads((source / "walk_forward_windows.json").read_bytes())
    first = archived["windows"][0]["train_start"]
    protocols = {case: create(f"plan-{case}", f"result-{case}", first, 120, 40, len(archived["windows"]))
                 for case in EXPECTED}
    schedule = protocols["clean"]["schedule"]
    if w3.eth.get_block("latest").timestamp >= midnight(schedule[0]["test_start"]):
        raise ValueError("Use a fresh submission node with the supplied simulated initial date")
    early = [case for case in EXPECTED if case != "late_protocol"]
    transactions = {case: register(w3, registry, protocol_hashes(protocols[case])) for case in early}
    move_clock(w3, midnight(schedule[-1]["test_end"]) + 86401)
    transactions["late_protocol"] = register(w3, registry, protocol_hashes(protocols["late_protocol"]))
    output.mkdir()
    for case, protocol in protocols.items():
        dump_json(output / f"{case}_protocol.json", protocol)

    with TemporaryDirectory() as directory:
        temp = Path(directory)
        clean = temp / "clean"
        build(clean, protocols["clean"]["result_id"], source / "data/market.csv",
              "Frozen Yahoo Finance BTC/ETH historical closes; simulated registration clock",
              False, walk_forward=(120, 40))
        results = {}
        for case, reason in EXPECTED.items():
            bundle = clean if case == "clean" else temp / case
            protocol = protocols[case]
            if case != "clean":
                copytree(clean, bundle)
                manifest_file = bundle / "manifest.json"
                manifest = json.loads(manifest_file.read_bytes())
                manifest["experimentId"] = protocol["result_id"]
                dump_json(manifest_file, manifest)
            removed = None
            if case == "changed_fee":
                filename = "params.json"
                data = json.loads((bundle / filename).read_bytes())
                data["costs_bps"]["base"]["commission"] = 1
                dump_json(bundle / filename, data)
                rehash(bundle, filename)
            if case == "omitted_losing_window":
                filename = "walk_forward_windows.json"
                data = json.loads((bundle / filename).read_bytes())
                loss = min((row for row in data["results"]
                            if row["scenario"] == "base" and row["strategy"] == "rolling_ma"),
                           key=lambda row: row["total_return"])
                if loss["total_return"] >= 0:
                    raise ValueError("Expected a losing rolling window")
                removed = loss
                data["windows"] = [row for row in data["windows"] if row["fold"] != loss["fold"]]
                data["results"] = [row for row in data["results"] if row["fold"] != loss["fold"]]
                dump_json(bundle / filename, data)
                rehash(bundle, filename)
            _, hashes, _ = read_bundle(bundle, allow_hidden_code=False)
            tx = register(w3, registry, hashes)
            if case == "missing_window_file":
                (bundle / "walk_forward_windows.json").unlink()
            integrity = local_outcome(lambda: verify(bundle, w3, registry))
            verdict = local_outcome(lambda: verify_submission(protocol, bundle, w3, registry))
            matches = (verdict["ok"] if reason is None else
                       not verdict["ok"] and (reason in verdict.get("errors", [])
                                              or reason in verdict.get("error", "")))
            if not matches or integrity["ok"] != (case != "missing_window_file"):
                raise RuntimeError(f"Unexpected preregistration outcome for {case}: {verdict}")
            results[case] = {"expected_rejection": reason, "protocol_tx": transactions[case],
                             "result_tx": tx, "integrity": integrity, "protocol_verification": verdict,
                             "omitted_window": removed, "passed": True}
        copytree(clean, output / "clean_result")
    dump_json(output / "cases.json", {"clock": "Simulated local Hardhat clock", "registry": registry,
                                     "chain_id": w3.eth.chain_id, "cases": results})


def witness_demo(output, w3, registry, registration):
    source, public = (BUNDLES / name for name in ("long_history", "long_history_public"))
    output.mkdir()
    receipt = output / "signed_receipt"
    keys = [output / f"{role}_public.pem" for role in ("publisher", "witness")]
    with TemporaryDirectory() as directory:
        temp = Path(directory)
        private_keys = [temp / f"{role}.pem" for role in ("publisher", "witness")]
        for private, public_key in zip(private_keys, keys):
            openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                    "-out", private).check_returncode()
            openssl("pkey", "-in", private, "-pubout", "-out", public_key).check_returncode()
        start = perf_counter()
        stamp(source, receipt, *private_keys)
        signing_seconds = perf_counter() - start
        paths = {"chain": lambda: verify(public, w3, registry),
                 "witness": lambda: verify_stamp(public, receipt, *keys)}
        timings = {name: [] for name in paths}
        clean = {}
        for _ in range(11):
            for name, check in paths.items():
                start = perf_counter()
                clean[name] = check()
                timings[name].append(perf_counter() - start)
        if any(result["scope"] != "code-withheld" for result in clean.values()):
            raise RuntimeError("Both verifiers must accept the same code-withheld public bundle")
        probe = temp / "changed_metrics"
        copytree(public, probe)
        metrics = json.loads((probe / "metrics.json").read_bytes())
        metrics[0]["total_return"] += 1
        dump_json(probe / "metrics.json", metrics)
        rehash(probe, "metrics.json")
        read_bundle(probe, allow_hidden_code=True)
        tampered = {
            "chain": local_outcome(lambda: verify(probe, w3, registry)),
            "witness": local_outcome(lambda: verify_stamp(probe, receipt, *keys)),
        }
        if ("Registry hash mismatch" not in tampered["chain"].get("error", "")
                or "Invalid signature" not in tampered["witness"].get("error", "")):
            raise RuntimeError(f"Rehashed metrics must be rejected by both verifiers: {tampered}")
        modified_receipt = temp / "changed_witness"
        copytree(receipt, modified_receipt)
        statement = modified_receipt / "timestamp.json"
        claim = json.loads(statement.read_bytes())
        claim["observed_at_utc"] = "2000-01-01T00:00:00Z"
        dump_json(statement, claim)
        wrong_time = local_outcome(lambda: verify_stamp(public, modified_receipt, *keys))
        if "Invalid signature: timestamp.sig" not in wrong_time.get("error", ""):
            raise RuntimeError("Altered witness time must fail its signature check")
    dump_json(output / "comparison.json", {
        "bundle": "v2/long_history_public",
        "manifest_hash": digest((public / "manifest.json").read_bytes()),
        "clean": clean, "rehashed_tampered_metrics": tampered, "altered_witness_time": wrong_time,
        "trust": {
            "chain": "Known registry address and correct RPC state. The local operator controls the test clock.",
            "witness": "Authentic publisher and witness keys, honest witness clock and uncompromised keys.",
        },
        "timing": {"description": "11 local verifications per method, wall-clock seconds",
                   "seconds": timings, "median_seconds": {key: median(values) for key, values in timings.items()},
                   "signature_stamp_seconds": signing_seconds, "chain_registration_gas": registration["gas_used"],
                   "receipt_bytes": sum(path.stat().st_size for path in receipt.iterdir())},
    })


def run(output, rpc):
    w3 = connect(rpc)
    if w3.eth.chain_id != 31337:
        raise ValueError("Use the disposable Hardhat network with chain ID 31337")
    output.mkdir(parents=True, exist_ok=True)
    registry = deploy_registry(w3)
    prereg_demo(output / "preregistration", w3, registry)
    registrations = register_archives(BUNDLES, w3, registry)
    witness_demo(output / "witness", w3, registry, registrations["long_history"])
    missing = json.loads((ARCHIVES / "Trade1_Missing_Files_Validation(2).json").read_bytes())
    alerts = json.loads((ARCHIVES / "Trade1_Alert_Validation(2).json").read_bytes())
    dump_json(output / "integrity_rerun.json", integrity_cases(BUNDLES, w3, registry, missing, registrations))
    dump_json(output / "alert_rerun.json", alert_cases(BUNDLES, w3, registry, alerts, registrations["long_history"]))
    print("Preregistration: 5 cases. Integrity: 73 cases. Alerts: 6 boundary cases and 76 historical comparisons.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rpc", default="http://127.0.0.1:8545")
    args = parser.parse_args()
    run(args.output, args.rpc)
