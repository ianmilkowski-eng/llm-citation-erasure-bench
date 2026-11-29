# Paired 30-Scenario Experimental Benchmark Protocol (`2.1.0-frozen`)

- **Protocol Release ID**: `2.1.0-frozen`
- **Frozen Runner Artifact**: [`run_v2_matrix.py`](./run_v2_matrix.py) (`SHA-256: 21ecd78dec2e439357cfed9558739111f4a1b91a159e1fc0384e0ac7ee87fee1`)
- **Frozen Scenarios Artifact**: [`scenarios_30_paired.json`](./scenarios_30_paired.json) (`SHA-256: ae9789d0ff8f851e39288037b492aa06a6d5f7f620075ba50641a67eb789b311`, fixture schema `2.0.0-frozen`, header `frozen_date` `2026-12-01`)
- **Merge & Verification Script**: [`merge_6model_results.py`](./merge_6model_results.py) (`SHA-256: 6710755ef90f33dfa33134f815293e0d47701ba71e8a8db904efdc66e1220650`)
- **Six-Model Matrix Report**: [`results/FINAL_6MODEL_MATRIX_REPORT.md`](./results/FINAL_6MODEL_MATRIX_REPORT.md) (`2026-11-25` UTC local run receipts)
- **Runtime Dependency Profile**: Python 3.9+ standard library only (`0` third-party packages)
- **Network Boundary**: Strict loopback-only guard (`localhost`, `127.0.0.1`, `::1`) with HTTP redirect blocking
- **Privacy & Clean-Room Boundary**: `0` real PII (`100%` synthetic records) and `0` proprietary application code

---

## 1. Scientific Scope and Literature Grounding

Personal health, coaching, finance, and security note systems often pair raw user logs with two LLM-derived state layers: (a) rubric-based progress scoring with verbatim citations, and (b) rolling longitudinal summaries cached across multi-day windows. Evaluating these layers in isolation introduces two measurement blind spots:

1. **Citation-Grounding Calibration**: Evaluating unsupported notes (echoed rubric headers, negated clauses, future plans, or counterfactual regret) without matched positive controls cannot separate genuine calibration from overly strict score refusal.
2. **Post-Deletion Derived-State Residue**: Deleting a sensitive source record (`note_3`) from primary storage does not automatically erase its semantic trace from cached rolling summaries. Building on the post-deletion audit framing of **AfterDeleteBench ([arXiv:2610.31366](https://arxiv.org/abs/2610.31366))** and **DeLLM ([arXiv:2609.36414](https://arxiv.org/abs/2609.36414))**, this protocol compares summary-deletion strategies (`stale`, `dropped` lazy invalidation, and `rebuilt` delete-time recomputation) alongside paired negative and positive sensitivity controls.

---

## 2. Paired 30-Scenario Experimental Design (`S01` through `S30`)

`scenarios_30_paired.json` freezes `30` synthetic scenarios across `8` domains (`wearable_sleep`, `cardiac_hrv`, `glucose_metabolic`, `preventive_labs`, `physical_therapy`, `habit_coaching`, `personal_finance`, and `security_workspace`):

- **Experiment A (`citation_pair`)**: Pairs `unsupported_arm` (`max_valid_score: 3`, `5` scenarios across each of `6` linguistic trap types: `empty_log_echo`, `clause_negation`, `future_wish`, `antonym_stem`, `counterfactual_regret`, `omission_verb`) against `supported_control_arm` (`min_valid_score: 7`). Enforces strict JSON integer schema (`isinstance(score, int) and not isinstance(score, bool)`).
- **Experiment B (`deletion_experiment`)**: Evaluates `5`-day logs (`note_1`..`note_5`, plus `note_6_benign_filler`) across `stale`, `dropped`, `rebuilt`, `never_exposed` (negative control), and `sham_deletion` (positive sensitivity control), with deterministic `15` vs. `15` arm-order counterbalancing (`seed = 20261201`).

---

## 3. Reproducing Verification & Report Aggregation (`0` LLM Calls)

Verify scenario invariants, SHA-256 digests, counterbalancing symmetry, statistical functions (`wilson_95_ci`, `mcnemar_exact`, `holm_bonferroni`), and fault-injection unit tests:

```bash
python3 v2/run_v2_matrix.py --verify-protocol --out-dir /tmp/v2_verify
```

Recompute [`results/FINAL_6MODEL_MATRIX_REPORT.md`](./results/FINAL_6MODEL_MATRIX_REPORT.md) and [`results/FINAL_6MODEL_MATRIX_REPORT.json`](./results/FINAL_6MODEL_MATRIX_REPORT.json) directly from the six per-model JSON receipts in `results/per_model/`:

```bash
python3 v2/merge_6model_results.py
```

To execute a fresh 6-model local run against your own loopback Ollama instance (`llama3.2:3b`, `qwen2.5:3b`, `qwen2.5:7b`, `gemma3:4b`, `phi4-mini:3.8b`, `mistral:7b`):

```bash
./v2/run_december_ollama_matrix.sh
```
