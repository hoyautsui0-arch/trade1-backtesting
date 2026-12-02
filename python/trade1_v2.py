"""Trade1 version 2 workflow. Run with --help to list commands."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from registry_v2 import build, disclose, read_bundle, verify


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("build", "run the original backtest and create a bundle"),
        ("walk-forward", "run a rolling out-of-sample experiment and create a bundle"),
    ):
        create = commands.add_parser(name, help=help_text)
        create.add_argument("bundle", type=Path)
        create.add_argument("--id", required=True)
        create.add_argument("--market", required=True, type=Path)
        create.add_argument("--source", required=True)
        create.add_argument("--no-code", action="store_true")
        if name == "walk-forward":
            create.add_argument("--train-rows", type=int, default=120)
            create.add_argument("--test-rows", type=int, default=40)

    share = commands.add_parser("disclose", help="export a code-free copy")
    share.add_argument("source", type=Path)
    share.add_argument("destination", type=Path)

    for name in ("register", "verify", "audit"):
        command = commands.add_parser(name)
        command.add_argument("bundle", type=Path)
        command.add_argument("--rpc", default="http://127.0.0.1:8545")
        command.add_argument("--registry", required=name != "register")
        if name == "audit":
            command.add_argument("--nav", required=True, type=Path)
            command.add_argument("--strategy", required=True)
            command.add_argument("--source", required=True)
            command.add_argument("--mode", required=True, choices=("live", "paper", "synthetic"))
            command.add_argument("--threshold", type=float, default=0.05)

    args = parser.parse_args()
    try:
        if args.command in ("build", "walk-forward"):
            windows = (args.train_rows, args.test_rows) if args.command == "walk-forward" else None
            result = build(args.bundle, args.id, args.market, args.source, args.no_code,
                           walk_forward=windows)
        elif args.command == "disclose":
            disclose(args.source, args.destination)
            result = {"bundle": str(args.destination)}
        else:
            from anchor import connect, deploy_registry, register
            from web3 import Web3

            w3 = connect(args.rpc)
            address = Web3.to_checksum_address(args.registry) if args.registry else None
            if args.command == "register":
                _, hashes, _ = read_bundle(args.bundle, allow_hidden_code=False)
                address = address or deploy_registry(w3)
                transaction = register(w3, address, hashes)
                result = verify(args.bundle, w3, address)
                result["register_transaction"] = transaction
            elif args.command == "verify":
                result = verify(args.bundle, w3, address)
            else:
                from audit_performance import audit

                result = audit(args.bundle, w3, address, args.nav, args.strategy,
                               args.source, args.mode, args.threshold)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(1, f"Trade1: {error}\n")


if __name__ == "__main__":
    main()
