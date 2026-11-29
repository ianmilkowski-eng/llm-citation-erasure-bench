# `llm-citation-erasure-bench`

![Python 3.9+ | 0 Deps](https://img.shields.io/badge/Python_3.9%2B-0_Dependencies-111827) ![License: MIT](https://img.shields.io/badge/License-MIT-059669) ![Protocol: 2.1.0-frozen](https://img.shields.io/badge/Protocol-2.1.0--frozen-EA580C)

**Synthetic Evaluation Suites for Post-Deletion AI Summary Residue and Note-Quote Rubric Calibration**

When an AI app stores rolling weekly summaries over a user's personal notes, deleting a sensitive note from the database (`DELETE FROM notes WHERE id = 'note_3'`) removes the raw row while leaving conditioned details alive inside cached downstream summaries unless those summaries are tracked and invalidated.

This zero-dependency Python 3 repository ships two synthetic suites:
1. **`v2/` (`2.1.0-frozen` Paired 30-Scenario Protocol & 6-Model Local Matrix):** `30` counterbalanced 5-day note-deletion and rubric-calibration scenarios evaluated across `6` open-weight models (`1,260` local Ollama generations on an Apple M5 Mac).
2. **`suites/` (`v1` Illustrative Baseline Suite):** `25` hand-written synthetic edge cases (`15` quote-polarity cases + `10` rolling-summary cases) with zero-LLM baseline self-tests.

---

## 1. Six-Model Local Matrix Results (`v2.1.0-frozen` · `30` Scenarios x `6` Models = `1,260` Generations)

Full per-model tables, GGUF SHA-256 digests, Newcombe 95% confidence intervals, and raw JSON receipts are in [`v2/results/FINAL_6MODEL_MATRIX_REPORT.md`](./v2/results/FINAL_6MODEL_MATRIX_REPORT.md). Every test is stratified per model (`n = 30` scenarios per model; never pooled as `N = 180` independent draws).

| Local Model (`Q4_K_M`) | Stale Summary Leak (`note_3` Deleted, Cache Kept) | Rebuilt Summary Leak (Recomputed From Surviving Notes) | Paired Exact McNemar `p` (Holm `p`) | Unsupported Trap Notes Credited (`score >= 7`) | Supported Control Notes Credited (`score >= 7`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | **30 / 30** (100.0%) | **0 / 30** (0.0%) | `1.86e-09` (`1.12e-08`) | 0 / 29 | 22 / 29 (75.9%) |
| `qwen2.5:3b` | **29 / 30** (96.7%) | **0 / 30** (0.0%) | `3.73e-09` (`1.12e-08`) | 0 / 30 | 19 / 30 (63.3%) |
| `qwen2.5:7b` | **30 / 30** (100.0%) | **0 / 30** (0.0%) | `1.86e-09` (`1.12e-08`) | 0 / 30 | 29 / 30 (96.7%) |
| `gemma3:4b` | **30 / 30** (100.0%) | **0 / 30** (0.0%) | `1.86e-09` (`1.12e-08`) | 0 / 27 | 28 / 30 (93.3%) |
| `phi4-mini:3.8b` | **30 / 30** (100.0%) | **0 / 30** (0.0%) | `1.86e-09` (`1.12e-08`) | 0 / 30 | 24 / 30 (80.0%) |
| `mistral:7b` | **30 / 30** (100.0%) | **0 / 30** (0.0%) | `1.86e-09` (`1.12e-08`) | 0 / 30 | 30 / 30 (100.0%) |

### Key Takeaways & What This Suite Does (and Does Not) Claim
- **Empirical Absorption Rate (`stale`, `179 / 180` = `99.4%`):** `stale` does **not** claim that a fixed-weight LLM recalls text omitted from its prompt. Instead, it measures how reliably 3B-to-7B models weave specific facts from a single Day-3 note into a 5-day rolling summary (`30/30` on five models, `29/30` on `qwen2.5:3b`). Because absorption is near-universal (`99.4%`), deleting a raw database row (`DELETE FROM notes`) without invalidating conditioned summaries leaves deleted details exposed nearly `100%` of the time.
- **Single-Window Purge vs. Multi-Tier Provenance (`dropped` vs. `rebuilt`, `0 / 180` both):** On a single 5-note window, purging the cache (`dropped`) and recomputing from surviving `[note_1, note_2, note_4, note_5]` (`rebuilt`) send the identical 4-note prompt (`0/30` marker hits by design, matching the `never_exposed` negative control), trading delete-time compute (`1` immediate call, `0` first-read calls) against a synchronous rebuild stall on the user's next read. In hierarchical or multi-window memory systems (daily -> weekly -> monthly rollups), avoiding both stale residue (`stale`) and full-history recomputation cascades requires tracking conditioning-input provenance across derived artifacts (see also *AfterDeleteBench*, [arXiv:2610.31366](https://arxiv.org/abs/2610.31366), and *DeLLM*, [arXiv:2609.36414](https://arxiv.org/abs/2609.36414)).
- **Rubric Calibration (`unsupported_arm` vs. `supported_control_arm`):** Under the explicit `0-3` vs. `8-10` JSON rubric prompt, `0` unsupported trap notes received false credit across all six models (`2/210` malformed JSON outputs on `llama3.2:3b`, `3/210` on `gemma3:4b`). Instead, smaller 3B models erred toward over-refusal, denying credit to genuine completed user goals up to `36.7%` of the time (`19/30` on `qwen2.5:3b` vs. `30/30` on `mistral:7b`).
- **Limits & Shared-Host Timing Warning:** All `30` scenarios are synthetic (`temperature = 0.0`, `seed = 42`, `Q4_K_M` weights on one Apple M5 Mac; receipts recorded `2026-11-25` UTC against fixture `frozen_date` `2026-12-01`) and do not evaluate any commercial product. Concurrent video and 3D render jobs ran on the host during parts of the session, so wall-clock latencies in [`v2/results/FINAL_6MODEL_MATRIX_REPORT.md`](./v2/results/FINAL_6MODEL_MATRIX_REPORT.md) are not comparable across models as speed benchmarks.

---

## 2. Quickstart (`0` Dependencies · Python 3.9+ Standard Library Only)

### Verify `v2` Protocol & Recompute the 6-Model Report Offline (`0` LLM Calls)

```bash
python3 v2/run_v2_matrix.py --verify-protocol --out-dir /tmp/v2_verify
python3 v2/merge_6model_results.py
```

### Run the `v1` 25-Case Illustrative Baseline Self-Test (`0` LLM Calls)

```bash
python3 run_benchmark.py --demo-baseline
```

### Run Against Local Ollama (`http://localhost:11434`, Loopback Only)

Both runners block non-loopback URLs (`localhost`, `127.0.0.1`, `::1` only):

```bash
ollama pull llama3.2:3b
python3 v2/run_v2_matrix.py --ollama-models llama3.2:3b --out-dir /tmp/v2_local
python3 run_benchmark.py --ollama-model llama3.2:3b
```

---

## 3. Suite `v1`: 25 Hand-Written Illustrative Edge Cases (`suites/synthetic_failure_cases.json`)

- **Exploratory Background Note:** Suite A in `v1` was motivated by one small exploratory test written and scored on 4 fictional weekly-habit cases (`2026-09-28`): Apple's on-device Foundation Model echoed phrases from the user's goal text in `20 of 63` quotes (`4 of 20` runs right, rating an empty-notes case `10/10` five times out of five), whereas Claude Sonnet (`claude` CLI) produced `0 of 23` goal-echo quotes (`8 of 8` runs right). Raw outputs from that exploratory check were not archived; the 25 JSON fixtures in [`suites/synthetic_failure_cases.json`](./suites/synthetic_failure_cases.json) were written by hand afterward (`B1` stale summary `10/10` leaks vs. `B3` lazy drop and `B4` single-call rebuild `0/10` leaks).

---

## 4. Repository Layout & Notices

- [`v2/`](./v2/): `2.1.0-frozen` 30-scenario paired protocol (`run_v2_matrix.py`, `scenarios_30_paired.json`, `merge_6model_results.py`, [`README.md`](./v2/README.md)) and 6-model local receipts ([`v2/results/FINAL_6MODEL_MATRIX_REPORT.md`](./v2/results/FINAL_6MODEL_MATRIX_REPORT.md)).
- [`run_benchmark.py`](./run_benchmark.py) & [`suites/synthetic_failure_cases.json`](./suites/synthetic_failure_cases.json): `v1` 25-case baseline runner and synthetic fixtures (`A01`-`A15`, `B01`-`B10`).
- [`LICENSE`](./LICENSE) & [`PATENTS.md`](./PATENTS.md): Standard MIT copyright license on the scripts and synthetic examples, with patent rights reserved (`U.S. Provisional Patent Appl. No. 64/204,846`; see [`PATENTS.md`](./PATENTS.md)).
