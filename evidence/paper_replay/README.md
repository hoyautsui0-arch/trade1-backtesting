# Paper-trading replay on a historical holdout

This supplemental run exercises registration, daily NAV generation and the decay audit together. It uses the frozen Yahoo Finance BTC/USD and ETH/USD closes already included in the submission. Fills and registration time are simulated. The historical prices had already been collected by the actual execution date.

The reference backtest ends on 5 October 2026. In the replay, the local Hardhat clock registers its manifest and the evaluation plan on 6 October before the first NAV mark on 7 October. The plan selects 15/45 moving averages using the preceding 120 closes through 5 October. The strategy uses the prior close signal, trades at the next close and pays 15 bps one way. The portfolio and an equal-initial-capital BTC/ETH buy-and-hold benchmark both start in cash. The 41 NAV marks through 16 November contain 40 daily return intervals, including first-fill costs. The registered reference uses the final 40 daily return intervals of its existing continuous walk-forward portfolio.

| Cumulative result | Registered reference | Historical replay |
| --- | ---: | ---: |
| Strategy | +8.38% | −3.74% |
| Benchmark | +8.44% | −23.61% |
| Excess return | −0.06 percentage points | +19.87 percentage points |

Excess return rose by 19.93 percentage points between the two periods. The audit therefore returned `decay_signal = false` at the 5 percentage point drop threshold. The strategy still lost 3.74% in the replay. The reference carries holdings into its comparison window. The replay starts in cash with the preselected MA pair. The replay also overlaps the final test window of the submitted long-sample study. It exercises the workflow on a temporal split, and the result is neither a separate independent evaluation nor a record of prospective paper trades.

- `baseline_bundle/` contains the registered reference and its manifest.
- `plan.json` contains the rules and selected MA pair committed on the local chain.
- `holdout_market.csv` contains the closes after the reference cutoff. The 6 October close is available as prior price history.
- `nav.csv` contains the 41 daily marks.
- `audit.json` contains the registration transaction IDs, data digests, audit result and wall-clock execution date.

After installing the dependencies listed in the root README, use the same Python environment to run `python run_submission.py --only paper-replay --output runs/paper-replay`. The output directory must be new. The node exists during reproduction, so the recorded transaction IDs describe the local run.
