from __future__ import annotations

import json
import os
from pathlib import Path

from web3 import Web3

from anchor import load_artifact

SEPOLIA_CHAIN_ID = 11155111
ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv() -> None:
  env_path = ROOT / ".env"
  if not env_path.exists():
    return
  for line in env_path.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
      continue
    key, value = line.split("=", 1)
    os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def try_anchor_sepolia(hashes: dict) -> dict:
  _load_dotenv()
  rpc = os.environ.get("SEPOLIA_RPC_URL", "").strip()
  key = os.environ.get("SEPOLIA_PRIVATE_KEY", "").strip()
  if not rpc or not key:
    return {"status": "skipped_no_credentials"}

  w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 30}))
  if not w3.is_connected():
    return {"status": "skipped_rpc_unreachable", "rpc": rpc}
  if w3.eth.chain_id != SEPOLIA_CHAIN_ID:
    return {"status": "skipped_wrong_chain", "chainId": w3.eth.chain_id}

  account = w3.eth.account.from_key(key)
  existing = os.environ.get("SEPOLIA_REGISTRY_ADDRESS", "").strip()
  address = (
    Web3.to_checksum_address(existing)
    if existing
    else _deploy_signed(w3, account)
  )
  tx = _register_signed(w3, account, address, hashes)
  return {
    "status": "anchored",
    "registry": address,
    "registerTx": tx,
    "from": account.address,
  }


def _deploy_signed(w3: Web3, account) -> str:
  artifact = load_artifact()
  contract = w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
  tx = contract.constructor().build_transaction(
    {
      "from": account.address,
      "nonce": w3.eth.get_transaction_count(account.address),
      "chainId": w3.eth.chain_id,
    }
  )
  receipt = _send(w3, account, tx)
  return receipt["contractAddress"]


def _register_signed(w3: Web3, account, address: str, hashes: dict) -> str:
  artifact = load_artifact()
  contract = w3.eth.contract(address=address, abi=artifact["abi"])
  fn = contract.functions.register(
    hashes["experimentId"].encode("utf-8").ljust(32, b"\0"),
    Web3.to_bytes(hexstr=hashes["dataHash"]),
    Web3.to_bytes(hexstr=hashes["codeHash"]),
    Web3.to_bytes(hexstr=hashes["paramsHash"]),
    Web3.to_bytes(hexstr=hashes["logsHash"]),
    Web3.to_bytes(hexstr=hashes["resultsHash"]),
  )
  tx = fn.build_transaction(
    {
      "from": account.address,
      "nonce": w3.eth.get_transaction_count(account.address),
      "chainId": w3.eth.chain_id,
    }
  )
  receipt = _send(w3, account, tx)
  return receipt["transactionHash"].to_0x_hex()


def _send(w3: Web3, account, tx: dict):
  signed = w3.eth.account.sign_transaction(tx, account.key)
  raw = getattr(signed, "raw_transaction", None) or signed.rawTransaction
  tx_hash = w3.eth.send_raw_transaction(raw)
  return w3.eth.wait_for_transaction_receipt(tx_hash)


if __name__ == "__main__":
  from package_experiment import EXPERIMENTS

  hashes_path = EXPERIMENTS / "hashes.json"
  hashes = json.loads(hashes_path.read_text(encoding="utf-8"))
  print(json.dumps(try_anchor_sepolia(hashes), indent=2))
