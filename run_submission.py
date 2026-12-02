"""Start an isolated local EVM and run the packaged acceptance and historical studies."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from time import monotonic, sleep
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
BOOTSTRAP = ROOT / "node_modules/hardhat/internal/cli/bootstrap.js"


def run(script, *arguments):
    subprocess.run([sys.executable, "-B", str(ROOT / "python" / script), *map(str, arguments)],
                   cwd=ROOT, check=True)


def chain_checks(output, script="demo_submission.py"):
    node = shutil.which("node")
    if not node or not BOOTSTRAP.is_file() or not shutil.which("openssl"):
        raise RuntimeError("Install Node.js and OpenSSL, then run npm ci from the project directory")
    with socket.socket() as candidate:
        candidate.bind(("127.0.0.1", 0))
        port = candidate.getsockname()[1]
    rpc = f"http://127.0.0.1:{port}"
    with (output / "hardhat.log").open("wb") as log:
        process = subprocess.Popen([node, str(BOOTSTRAP), "node", "--hostname", "127.0.0.1",
                                    "--port", str(port)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        try:
            request = Request(rpc, b'{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}',
                              {"Content-Type": "application/json"})
            deadline = monotonic() + 30
            while True:
                try:
                    with urlopen(request, timeout=1) as response:
                        if b"0x7a69" in response.read():
                            break
                except OSError:
                    pass
                if process.poll() is not None or monotonic() >= deadline:
                    raise RuntimeError(f"Hardhat startup failed. See {output / 'hardhat.log'}")
                sleep(0.2)
            run(script, output, "--rpc", rpc)
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "runs/latest",
                        help="new directory for this run")
    parser.add_argument("--only", choices=("all", "chain", "historical", "paper-replay"), default="all")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    if args.only in {"all", "chain"}:
        chain_checks(output)
    if args.only in {"all", "historical"}:
        run("reproduce_frozen.py", output / "reproduction.json")
        run("study_sensitivity.py", output / "sensitivity")
    if args.only == "paper-replay":
        chain_checks(output, "paper_replay.py")
