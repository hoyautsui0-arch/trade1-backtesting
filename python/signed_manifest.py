"""Off-chain comparison using trusted publisher and timestamp-witness keys."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

from preregister import canonical
from registry_v2 import digest, read_bundle


def openssl(*args):
    return subprocess.run(["openssl", *map(str, args)], capture_output=True, check=False)


def stamp(bundle, output, publisher_key, witness_key):
    read_bundle(bundle, allow_hidden_code=False)
    output.mkdir(exist_ok=False)
    manifest = bundle / "manifest.json"
    signature = output / "manifest.sig"
    statement = output / "timestamp.json"
    witness = output / "timestamp.sig"
    openssl("dgst", "-sha256", "-sign", publisher_key, "-out", signature, manifest).check_returncode()
    statement.write_bytes(canonical({
        "format": "trade1.local-time-witness.v1",
        "manifest_hash": digest(manifest.read_bytes()),
        "signature_hash": digest(signature.read_bytes()),
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
    }))
    openssl("dgst", "-sha256", "-sign", witness_key, "-out", witness, statement).check_returncode()


def verify_stamp(bundle, evidence, publisher_public, witness_public):
    _, hashes, scope = read_bundle(bundle, allow_hidden_code=True)
    manifest = bundle / "manifest.json"
    signature = evidence / "manifest.sig"
    statement = evidence / "timestamp.json"
    for key, sig, message in (
        (publisher_public, signature, manifest),
        (witness_public, evidence / "timestamp.sig", statement),
    ):
        if openssl("dgst", "-sha256", "-verify", key, "-signature", sig, message).returncode:
            raise ValueError(f"Invalid signature: {sig.name}")
    data = json.loads(statement.read_bytes())
    if (data["format"] != "trade1.local-time-witness.v1"
            or data["manifest_hash"] != hashes["resultsHash"]
            or data["signature_hash"] != digest(signature.read_bytes())):
        raise ValueError("Timestamp statement does not match the signed manifest")
    return {"ok": True, "scope": scope, **data}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("stamp", "verify"))
    for arg in ("bundle", "evidence", "publisher_key", "witness_key"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    if args.command == "stamp":
        stamp(args.bundle, args.evidence, args.publisher_key, args.witness_key)
    else:
        print(json.dumps(verify_stamp(args.bundle, args.evidence, args.publisher_key,
                                      args.witness_key), indent=2))


if __name__ == "__main__":
    main()
