# Trade1 | Blockchain-Anchored Portfolio Backtesting

**Group 23 · ZHENG Yaoxian, CHEN Yulang, TSUI Ho Yau**

Open [Trade1_Submission_Report.pdf](Trade1_Submission_Report.pdf) for the experiment design, results and limits. [Trade1_Final_Presentation.pptx](Trade1_Final_Presentation.pptx) contains the four-slide presentation with speaker notes. This package integrates the BTC/ETH backtest, reusable market-data format, artifact commitments, selective disclosure, preregistration and performance audit.

Here to edit or download Slide: https://canva.link/pxrzcga0z29wkj4

Here to edit or download Scripts: https://docs.google.com/document/d/1OaOJ27ovdV8iCGb8IUe592bf-OTnUXK_i5MVCIRh3d0/edit?usp=sharing

## Reproduce

Requirements are Python 3.12, Node.js with npm (Node 22 LTS recommended), and OpenSSL on PATH. An internet connection is required to install dependencies. The experiments use the included frozen data and precompiled contract, and run on a local node after installation.

From the extracted project directory, using Python 3.12:

```text
python -m venv .venv
```

On Windows PowerShell:

```text
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci
.venv\Scripts\python.exe run_submission.py
```

On macOS/Linux:

```sh
.venv/bin/python -m pip install -r requirements.txt
npm ci
.venv/bin/python run_submission.py
```

The runner starts a fresh local Hardhat node on loopback, runs the verification matrix, shuts down the node it started, and runs the historical studies. The first run writes to `runs/latest/`. To rerun, append `--output runs/second` or choose another new directory. Use `--only historical` for frozen-data reproduction and sensitivity, or `--only chain` for preregistration, witness, integrity and alert checks. The results checked into the ZIP are under `evidence/reproduced/`. Transaction IDs and timings may vary by run. The temporary Hardhat chain uses a simulated clock for the preregistration cases and does not require a wallet or external RPC.

To verify the saved off-chain receipt independently with OpenSSL and the two included demo public keys:

```text
python python/signed_manifest.py verify v2/long_history_public evidence/reproduced/witness/signed_receipt evidence/reproduced/witness/publisher_public.pem evidence/reproduced/witness/witness_public.pem
```

## Evidence index

| Path | Contents |
| --- | --- |
| `v2/long_history`, `v2/long_history_public`, `v2/multi_no_code` | Full commitment, code committed then withheld, and code never committed, respectively |
| `data/` | Frozen BTC/ETH data, raw Yahoo Finance responses, provenance and old-sample reconciliation |
| `comparison.csv`, `multi_strategy_comparison.csv` | Archived short/long and multi-strategy comparisons |
| `evidence/archived/` | Original missing-file and alert JSON reports, preserved byte for byte |
| `evidence/reproduced/integrity_rerun.json` | Fresh 73-case integrity matrix on the local registry |
| `evidence/reproduced/preregistration/` | Five protocols, verifier outcomes and the exact clean result bundle for the local timing simulation |
| `evidence/reproduced/witness/` | On-chain versus signed time-witness checks on the same long-sample public manifest, public keys and signed receipt |
| `evidence/reproduced/sensitivity/` | Aligned 120/40, 90/30 and 120/60 comparison, all three costs and all per-window results |
| `evidence/reproduced/reproduction.json` | Frozen-input rebuild of three archived v2 studies under a numerical tolerance |
| `evidence/reproduced/alert_rerun.json` | Six synthetic boundary checks and 76 historical alert comparisons |
| `reference/research_short_sample_metrics.csv` | Short-sample Research results used to compare direction changes |
| `contracts/`, `artifacts/`, `python/` | Solidity source, bundled registry ABI/bytecode and the runnable Python workflow. The original long-sample notes and legacy material document earlier experiments. Use the reproduction commands above for this submission. |

## Interpretation

- **Integrity and reproducibility.** A shared registry secures commitments to the data, parameters, code where included, logs and the complete results manifest. A manifest match establishes artifact integrity. A full-source rerun independently checks whether the frozen inputs reproduce the outputs.
- **Preregistration.** The 78-window protocol was exercised against historical prices with a simulated local clock. The workflow commits the test schedule, selection rule, implementation, costs and benchmark before the simulated test start, and checks the result after the scheduled close.
- **Window sensitivity.** All configurations cover 1 May 2018 through 14 November 2026, a common 3,120 daily test observations. Two terminal prices are outside the common complete-window grid. The fixed 10/30 and equal-initial-capital buy-and-hold controls use identical test dates and execution rules across configurations.
- **Performance audit.** The evaluation uses synthetic boundary checks and a historical replay. Adjacent reference/alert/follow-up triples share windows, and the replay uses the preceding window as its reference. The replay describes this sample. Prospective performance after registration remains untested.

## Supplemental paper-trading replay

The package also includes a historical BTC/ETH holdout replay that exercises the same performance audit using simulated trades and a simulated local registration clock. See [the replay notes](evidence/paper_replay/README.md) and the daily NAV and audit output under that directory. After installation, reproduce it with `python run_submission.py --only paper-replay --output runs/paper-replay` using the same Python environment. The replay overlaps the final window of the long-sample study and is supplemental evidence of the workflow.
