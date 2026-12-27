# AdAgentBench development record

[简体中文](演进记录.md) · [Project overview](../README.md)

## v0.1

1. **Independent delivery, reporting, and receipts.** Treating all three as one event would prevent the simulation from representing spend during a reporting gap or a charge whose receipt arrives late. The environment now replays seeded opportunities, records spend before publishing observations, and enforces the budget and business-key uniqueness at submission.  
   Verification: the first 10 environment tests passed, followed by ledger checks across 1,792 synthetic episodes.
2. **Scoring with matching counterfactuals.** A missing conversion count and a confirmed zero can lead to different decisions, as seed 0 in `conversion_delay` demonstrates. The policies use current observations, and the evaluator uses settled results plus same-budget replays to measure conversion loss and false stops.  
   Verification: 21 tests passed, including JSON exchange, deterministic output, and reconciliation of retry events with the ledger.
3. **Read-only reproduction.** The regular test run did not prove that reproduction worked without write access, so verification used a project copy that denied file creation and modification. Added regression checks for identical JSON histories before incident outcomes are visible, retries at the exact budget cap, and byte-for-byte equality between the example report and fresh CLI output.  
   Verification: 23 tests passed in the read-only copy, and the 24 result rows reproduced exactly.

```sh
python3.12 -B -m unittest discover -s tests
python3.12 -B -m adagentbench --json --seeds 3
```
