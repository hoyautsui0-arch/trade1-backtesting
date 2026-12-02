from __future__ import annotations

import json
from pathlib import Path

from web3 import Web3

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
ARTIFACT = (
  REPO
  / "artifacts"
  / "contracts"
  / "ExperimentRegistry.sol"
  / "ExperimentRegistry.json"
)
DEFAULT_RPC = "http://127.0.0.1:8545"


def connect(rpc: str = DEFAULT_RPC) -> Web3:
  w3 = Web3(Web3.HTTPProvider(rpc))
  if not w3.is_connected():
    raise SystemExit(
      f"Cannot reach Hardhat node at {rpc}. Start it with: npx hardhat node"
    )
  return w3


def load_artifact() -> dict:
  if not ARTIFACT.exists():
    raise SystemExit("Missing contract artifact. Run: npx hardhat build")
  return json.loads(ARTIFACT.read_text(encoding="utf-8"))


def deploy_registry(w3: Web3) -> str:
  artifact = load_artifact()
  sender = w3.eth.accounts[0]
  contract = w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
  tx_hash = contract.constructor().transact({"from": sender})
  receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
  return receipt.contractAddress


def register(w3: Web3, address: str, hashes: dict) -> str:
  artifact = load_artifact()
  sender = w3.eth.accounts[0]
  contract = w3.eth.contract(address=address, abi=artifact["abi"])
  tx_hash = contract.functions.register(
    hashes["experimentId"].encode("utf-8").ljust(32, b"\0"),
    Web3.to_bytes(hexstr=hashes["dataHash"]),
    Web3.to_bytes(hexstr=hashes["codeHash"]),
    Web3.to_bytes(hexstr=hashes["paramsHash"]),
    Web3.to_bytes(hexstr=hashes["logsHash"]),
    Web3.to_bytes(hexstr=hashes["resultsHash"]),
  ).transact({"from": sender})
  w3.eth.wait_for_transaction_receipt(tx_hash)
  return tx_hash.to_0x_hex()
