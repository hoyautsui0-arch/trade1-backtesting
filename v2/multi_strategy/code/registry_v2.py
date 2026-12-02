"""Build, register, disclose and verify version 2 experiment bundles."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from market_data import SCHEMA, load_market_data

FORMAT = "trade1.experiment.v2"
ZERO_HASH = "0x" + "00" * 32
DATA = "data/market.csv"
REQUIRED = {DATA, "params.json", "trades.csv", "metrics.json", "equity_curve.csv", "deps.json"}
WALK_FORWARD_FILES = {"walk_forward_windows.json"}
CODE_PATH = re.compile(r"code/[a-zA-Z0-9_]+\.py")
HEX_HASH = re.compile(r"0x[0-9a-f]{64}")


def digest(data: bytes) -> str:
    return "0x" + hashlib.sha256(data).hexdigest()


def dump_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def check_id(value: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", value):
        raise ValueError("Experiment ID must contain 1–32 ASCII letters, digits, underscores or hyphens")


def read_bundle(directory: Path, *, allow_hidden_code: bool) -> tuple[dict, dict, str]:
    raw = (directory / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    if manifest["format"] != FORMAT or manifest["data_schema"] != SCHEMA:
        raise ValueError("Unsupported experiment format or data schema")
    experiment_id = manifest["experimentId"]
    check_id(experiment_id)
    files = manifest["files"]
    code = set(files) - REQUIRED - WALK_FORWARD_FILES
    if not REQUIRED <= set(files) or not all(CODE_PATH.fullmatch(path) for path in code):
        raise ValueError("Invalid manifest file set")
    if manifest["scope"] not in ("full", "no-code") or bool(code) != (manifest["scope"] == "full"):
        raise ValueError("Invalid manifest scope")
    hidden = []
    for name, expected in files.items():
        if not HEX_HASH.fullmatch(expected):
            raise ValueError(f"Invalid file digest: {name}")
        path = directory / name
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != directory.parent):
            raise ValueError(f"Bundle contains a symbolic link: {name}")
        if name in code and allow_hidden_code and not path.exists():
            hidden.append(name)
            continue
        if not path.is_file() or digest(path.read_bytes()) != expected:
            raise ValueError(f"File missing or hash mismatch: {name}")
    if hidden and len(hidden) != len(code):
        raise ValueError("Supply all committed source files or omit the entire code directory")
    if (directory / "code").exists() and {
        f"code/{path.name}" for path in (directory / "code").iterdir()
    } != (code if not hidden else set()):
        raise ValueError("Unexpected file in code directory")
    code_digests = "".join(files[path] for path in sorted(code)).encode("ascii")
    hashes = {
        "experimentId": experiment_id,
        "dataHash": files[DATA],
        "codeHash": digest(code_digests) if code else ZERO_HASH,
        "paramsHash": files["params.json"],
        "logsHash": files["trades.csv"],
        "resultsHash": digest(raw),
    }
    scope = "code-withheld" if hidden else manifest["scope"]
    return manifest, hashes, scope


def build(directory: Path, experiment_id: str, market: Path, source: str, no_code: bool,
          *, walk_forward: tuple[int, int] | None = None) -> dict:
    from backtest import load_prices, run_backtest
    from package_experiment import CODE_FILES, collect_deps

    check_id(experiment_id)
    if not source.strip():
        raise ValueError("Supply a data source description")
    if directory.exists():
        raise FileExistsError(directory)
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory.parent) as temp:
        bundle = Path(temp) / "bundle"
        (bundle / "data").mkdir(parents=True)
        shutil.copyfile(market, bundle / DATA)
        load_market_data(bundle / DATA)
        code_files = CODE_FILES + [Path(__file__), Path(__file__).with_name("audit_performance.py"),
                                   Path(__file__).with_name("trade1_v2.py")]
        if walk_forward is None:
            equity, trades, stats, params = run_backtest(bundle / DATA)
            metrics = stats.reset_index().to_json(orient="records", indent=2) + "\n"
            params["fill_price"] = "same_day_close"
            params["rebalance"] = "daily_target_with_turnover_fee"
        else:
            from walkforward import run

            equity, trades, metrics, params, windows = run(load_prices(bundle / DATA), *walk_forward)
            dump_json(bundle / "walk_forward_windows.json", windows)
            code_files.append(Path(__file__).with_name("walkforward.py"))
        params["data"] = {"schema": SCHEMA, "source": source}
        dump_json(bundle / "params.json", params)
        dump_json(bundle / "deps.json", collect_deps())
        trades.to_csv(bundle / "trades.csv", index=False, lineterminator="\n")
        equity.to_csv(bundle / "equity_curve.csv", lineterminator="\n")
        if walk_forward is None:
            (bundle / "metrics.json").write_text(metrics, encoding="utf-8")
        else:
            dump_json(bundle / "metrics.json", metrics)
        if not no_code:
            (bundle / "code").mkdir()
            for path in code_files:
                shutil.copyfile(path, bundle / "code" / path.name)
        files = {path.relative_to(bundle).as_posix(): digest(path.read_bytes())
                 for path in bundle.rglob("*") if path.is_file()}
        dump_json(bundle / "manifest.json", {
            "experimentId": experiment_id, "format": FORMAT, "data_schema": SCHEMA,
            "scope": "no-code" if no_code else "full", "files": files,
        })
        _, hashes, _ = read_bundle(bundle, allow_hidden_code=False)
        bundle.rename(directory)
    return hashes


def disclose(source: Path, directory: Path) -> None:
    manifest, _, _ = read_bundle(source, allow_hidden_code=True)
    if directory.exists() or source.resolve() in directory.resolve().parents:
        raise ValueError("Disclosure destination must be a new directory outside the source bundle")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory.parent) as temp:
        bundle = Path(temp) / "bundle"
        for name in REQUIRED | (WALK_FORWARD_FILES & manifest["files"].keys()) | {"manifest.json"}:
            dst = bundle / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, dst)
        read_bundle(bundle, allow_hidden_code=True)
        bundle.rename(directory)


def verify(directory: Path, w3, address: str) -> dict:
    from verify import onchain_hashes

    _, hashes, scope = read_bundle(directory, allow_hidden_code=True)
    experiment_id = hashes.pop("experimentId")
    chain = onchain_hashes(w3, address, experiment_id)
    if not chain["timestamp"]:
        raise ValueError(f"Experiment is not registered: {experiment_id}")
    mismatches = [key for key, expected in hashes.items() if chain[key] != expected]
    if mismatches:
        raise ValueError(f"Registry hash mismatch: {', '.join(mismatches)}")
    return {
        "ok": True, "experimentId": experiment_id, "scope": scope, "registry": address,
        "chain_id": w3.eth.chain_id, "registered_at_unix": chain["timestamp"],
        "submitter": chain["submitter"], "manifest_hash": hashes["resultsHash"],
    }
