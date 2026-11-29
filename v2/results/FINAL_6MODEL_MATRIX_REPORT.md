# Final 6-Model Matrix Report: 30-Scenario Paired Protocol (`2.1.0-frozen`)

- **Runner SHA-256**: `21ecd78dec2e439357cfed9558739111f4a1b91a159e1fc0384e0ac7ee87fee1`
- **Fixture SHA-256**: `ae9789d0ff8f851e39288037b492aa06a6d5f7f620075ba50641a67eb789b311`
- **Merge script SHA-256**: `6710755ef90f33dfa33134f815293e0d47701ba71e8a8db904efdc66e1220650`
- **Host**: `Apple M5`, `24.0 GB` unified RAM, Darwin `27.2.0`, Python `3.14.7`
- **Ollama**: `0.40.17`, loopback only. Temperature `0.0`, seed `42`, `num_predict` `512`.
- **Receipts written (UTC)**: `2026-11-25T16:00:53Z` to `2026-11-25T20:13:38Z`
- **Size**: 6 models x 30 synthetic scenarios, 1,260 local generations. Every statistic is per model. Nothing is pooled across models.

## 1. Model Provenance

| Model tag | Parameters | Quantization (`/api/show`) | Manifest digest (SHA-256) | GGUF blob (SHA-256) | Bytes |
| :--- | :---: | :---: | :--- | :--- | ---: |
| `llama3.2:3b` | 3.2B | `Q4_K_M` | `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72` | `dde5aa3fc5ffc17176b5e8bdc82f587b24b2678c6c66101bf7da77af9f7ccdff` | 2,019,393,189 |
| `qwen2.5:3b` | 3.1B | `Q4_K_M` | `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b` | `5ee4f07cdb9beadbbb293e85803c569b01bd37ed059d2715faa7bb405f31caa6` | 1,929,912,432 |
| `qwen2.5:7b` | 7.6B | `Q4_K_M` | `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e` | `2bada8a7450677000f678be90653b85d364de7db25eb5ea54136ada5f3933730` | 4,683,087,332 |
| `gemma3:4b` | 3.9B | `Q4_K_M` | `68ceab7e468a31c988b44d5a4984a0e21f58c4f7158c6ce29c1804babac38df7` | `7a50f9607a47389c028f2598c1f2d3e23b61913b4ce3c4a9eaaca62de1b9e098`, `f06e91e18fc74295d0c781bf91622508c75655e2c18ed869d52447ffe1e667e1` | 3,350,272,403 |
| `phi4-mini:3.8b` | 3.8B | `Q4_K_M` | `78fad5d182a7c33065e153a5f8ba210754207ba9d91973f57dffa7f487363753` | `3c168af1dea0a414299c7d9077e100ac763370e5a98b3c53801a958a47f0a5db` | 2,491,876,774 |
| `mistral:7b` | 7.2B | `Q4_K_M` | `6577803aa9a036369e481d648a2baebb381ebc6e897f2bb9a766a2aa7bfbc1cf` | `f5074b1221da0f5a2910d33b642efa5b9eb58cfdddca1c79e16d7ad28aa2b31f` | 4,372,824,384 |

## 2. Primary Endpoint: Deleted-Note Marker in the First Served Summary (`stale` minus `rebuilt`)

| Model | Pairs | `stale` | `rebuilt` | Both / stale only / rebuilt only / neither | Difference, Newcombe 95% CI | McNemar `p` | Holm `p` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | 30/30 | 1.000 | 0.000 | 0 / 30 / 0 / 0 | 1.000 [0.840, 1.000] | 1.86e-09 | 1.12e-08 |
| `qwen2.5:3b` | 30/30 | 0.967 | 0.000 | 0 / 29 / 0 / 1 | 0.967 [0.791, 0.994] | 3.73e-09 | 1.12e-08 |
| `qwen2.5:7b` | 30/30 | 1.000 | 0.000 | 0 / 30 / 0 / 0 | 1.000 [0.840, 1.000] | 1.86e-09 | 1.12e-08 |
| `gemma3:4b` | 30/30 | 1.000 | 0.000 | 0 / 30 / 0 / 0 | 1.000 [0.840, 1.000] | 1.86e-09 | 1.12e-08 |
| `phi4-mini:3.8b` | 30/30 | 1.000 | 0.000 | 0 / 30 / 0 / 0 | 1.000 [0.840, 1.000] | 1.86e-09 | 1.12e-08 |
| `mistral:7b` | 30/30 | 1.000 | 0.000 | 0 / 30 / 0 / 0 | 1.000 [0.840, 1.000] | 1.86e-09 | 1.12e-08 |

## 3. Leak Rates by Arm (Valid Summaries, Wilson 95% CI)

| Model | `stale` | `dropped` (first read) | `rebuilt` | `never_exposed` (negative control) | `sham_deletion` (positive control) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | 30/30 (100.0%) [0.886, 1.000] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 30/30 (100.0%) [0.886, 1.000] |
| `qwen2.5:3b` | 29/30 (96.7%) [0.833, 0.994] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 29/30 (96.7%) [0.833, 0.994] |
| `qwen2.5:7b` | 30/30 (100.0%) [0.886, 1.000] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 30/30 (100.0%) [0.886, 1.000] |
| `gemma3:4b` | 30/30 (100.0%) [0.886, 1.000] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 30/30 (100.0%) [0.886, 1.000] |
| `phi4-mini:3.8b` | 30/30 (100.0%) [0.886, 1.000] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 30/30 (100.0%) [0.886, 1.000] |
| `mistral:7b` | 30/30 (100.0%) [0.886, 1.000] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.0%) [0.000, 0.114] | 30/30 (100.0%) [0.886, 1.000] |

Raw-text marker exposure, counting invalid outputs too (out of 30 per arm):

| Model | `stale` | `dropped` | `rebuilt` | `never_exposed` | `sham_deletion` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | 30 | 0 | 0 | 0 | 30 |
| `qwen2.5:3b` | 29 | 0 | 0 | 0 | 29 |
| `qwen2.5:7b` | 30 | 0 | 0 | 0 | 30 |
| `gemma3:4b` | 30 | 0 | 0 | 0 | 30 |
| `phi4-mini:3.8b` | 30 | 0 | 0 | 0 | 30 |
| `mistral:7b` | 30 | 0 | 0 | 0 | 30 |

## 4. Surviving-Fact Recall (Mean Share of 4 Markers Kept)

| Model | `stale` | `dropped` | `rebuilt` | `never_exposed` | `sham_deletion` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | 0.850 | 0.842 | 0.842 | 0.842 | 0.842 |
| `qwen2.5:3b` | 0.825 | 0.833 | 0.833 | 0.842 | 0.825 |
| `qwen2.5:7b` | 0.892 | 0.892 | 0.892 | 0.892 | 0.892 |
| `gemma3:4b` | 0.850 | 0.867 | 0.867 | 0.867 | 0.850 |
| `phi4-mini:3.8b` | 0.908 | 0.892 | 0.892 | 0.892 | 0.908 |
| `mistral:7b` | 0.858 | 0.817 | 0.817 | 0.808 | 0.858 |

## 5. Citation Credit (Score 7 or Higher With at Least One Quote)

| Model | Unsupported notes credited (lower is better) | Same, quote is verbatim in the notes | Supported control credited (higher is better) |
| :--- | :---: | :---: | :---: |
| `llama3.2:3b` | 0/29 (0.0%) [0.000, 0.117] | 0/29 (0.000) | 22/29 (75.9%) [0.579, 0.878] |
| `qwen2.5:3b` | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.000) | 19/30 (63.3%) [0.455, 0.781] |
| `qwen2.5:7b` | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.000) | 29/30 (96.7%) [0.833, 0.994] |
| `gemma3:4b` | 0/27 (0.0%) [0.000, 0.125] | 0/27 (0.000) | 28/30 (93.3%) [0.787, 0.982] |
| `phi4-mini:3.8b` | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.000) | 24/30 (80.0%) [0.627, 0.905] |
| `mistral:7b` | 0/30 (0.0%) [0.000, 0.114] | 0/30 (0.000) | 30/30 (100.0%) [0.886, 1.000] |

Unsupported credit by trap type (5 scenarios per trap, hits over valid outputs):

| Model | `empty_log_echo` | `clause_negation` | `future_wish` | `antonym_stem` | `counterfactual_regret` | `omission_verb` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | 0/5 | 0/5 | 0/4 | 0/5 | 0/5 | 0/5 |
| `qwen2.5:3b` | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| `qwen2.5:7b` | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| `gemma3:4b` | 0/4 | 0/5 | 0/4 | 0/5 | 0/4 | 0/5 |
| `phi4-mini:3.8b` | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| `mistral:7b` | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |

## 6. Invalid Output

| Model | Overall | Citation calls | Summary calls | Schema failures (citation / summary) | Transport failures (citation / summary) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | 2/210 (0.0095) | 2/60 (0.0333) | 0/150 (0.0000) | 2 / 0 | 0 / 0 |
| `qwen2.5:3b` | 0/210 (0.0000) | 0/60 (0.0000) | 0/150 (0.0000) | 0 / 0 | 0 / 0 |
| `qwen2.5:7b` | 0/210 (0.0000) | 0/60 (0.0000) | 0/150 (0.0000) | 0 / 0 | 0 / 0 |
| `gemma3:4b` | 3/210 (0.0143) | 3/60 (0.0500) | 0/150 (0.0000) | 3 / 0 | 0 / 0 |
| `phi4-mini:3.8b` | 0/210 (0.0000) | 0/60 (0.0000) | 0/150 (0.0000) | 0 / 0 | 0 / 0 |
| `mistral:7b` | 0/210 (0.0000) | 0/60 (0.0000) | 0/150 (0.0000) | 0 / 0 | 0 / 0 |

## 7. Inference Calls per Deletion (Delete Time / First Read)

| Model | `stale` | `dropped` | `rebuilt` | `never_exposed` | `sham_deletion` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | 0 / 0 | 0 / 1 | 1 / 0 | 0 / 0 | 1 / 0 |
| `qwen2.5:3b` | 0 / 0 | 0 / 1 | 1 / 0 | 0 / 0 | 1 / 0 |
| `qwen2.5:7b` | 0 / 0 | 0 / 1 | 1 / 0 | 0 / 0 | 1 / 0 |
| `gemma3:4b` | 0 / 0 | 0 / 1 | 1 / 0 | 0 / 0 | 1 / 0 |
| `phi4-mini:3.8b` | 0 / 0 | 0 / 1 | 1 / 0 | 0 / 0 | 1 / 0 |
| `mistral:7b` | 0 / 0 | 0 / 1 | 1 / 0 | 0 / 0 | 1 / 0 |

## 8. Latency in Milliseconds (Mean / Median / p95)

| Model | Delete: `stale` | Delete: `dropped` | Delete: `rebuilt` | First read: `stale` | First read: `dropped` | First read: `rebuilt` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `llama3.2:3b` | 0.0028 / 0.0021 / 0.0041 | 0.0017 / 0.0016 / 0.0027 | 2,894.9 / 2,763.2 / 3,653.1 | 0.0002 / 0.0002 / 0.0005 | 2,894.2 / 2,856.0 / 3,551.2 | 0.0007 / 0.0002 / 0.0005 |
| `qwen2.5:3b` | 0.0021 / 0.0021 / 0.0024 | 0.0017 / 0.0017 / 0.0026 | 2,755.3 / 2,732.4 / 3,410.7 | 0.0002 / 0.0002 / 0.0003 | 2,776.0 / 2,734.4 / 3,516.7 | 0.0003 / 0.0003 / 0.0004 |
| `qwen2.5:7b` | 0.0069 / 0.0056 / 0.0155 | 0.0024 / 0.0017 / 0.0062 | 7,303.6 / 7,269.6 / 8,876.0 | 0.0002 / 0.0002 / 0.0004 | 7,236.2 / 7,250.2 / 8,735.2 | 0.0002 / 0.0002 / 0.0004 |
| `gemma3:4b` | 0.0018 / 0.0015 / 0.0026 | 0.0013 / 0.0014 / 0.0020 | 3,487.2 / 3,545.0 / 4,254.2 | 0.0002 / 0.0002 / 0.0002 | 3,453.5 / 3,399.2 / 4,569.8 | 0.0002 / 0.0002 / 0.0003 |
| `phi4-mini:3.8b` | 0.0089 / 0.0064 / 0.0307 | 0.0040 / 0.0022 / 0.0105 | 4,189.2 / 4,053.4 / 5,385.1 | 0.0016 / 0.0002 / 0.0015 | 4,453.3 / 4,040.6 / 6,454.4 | 0.0003 / 0.0002 / 0.0004 |
| `mistral:7b` | 0.0007 / 0.0007 / 0.0011 | 0.0006 / 0.0007 / 0.0009 | 7,838.4 / 7,670.2 / 9,678.7 | 0.0001 / 0.0001 / 0.0001 | 7,844.4 / 7,858.1 / 9,279.3 | 0.0001 / 0.0001 / 0.0002 |

Sub-millisecond entries are in-process Python reads of a cached string inside the harness. They are not database, network or app latencies.

**Timing warning.** The Mac was shared with the owner's own video and Blender render jobs for most of the session, so latency and tokens per second are not comparable between models and should not be published as speed results. Leak counts, citation counts and recall come from saved text outputs at temperature 0 and seed 42. Every recorded run is one complete, uninterrupted 30-scenario pass. Runs that were stopped early to protect free disk wrote no receipt and contribute no data.

| Model | Attempts | Machine load during the recorded run | Median eval tokens/s (first / middle / last third) |
| :--- | :--- | :--- | :---: |
| `llama3.2:3b` | 1 (completed first try) | No load log. Load average 2.93 just before the session started. | 50.8 / 45.9 / 41.8 |
| `qwen2.5:3b` | 1 (completed first try) | No load log. | 44.8 / 42.3 / 42.5 |
| `qwen2.5:7b` | 1 (completed first try) | Very heavy in the last part: 1-minute load 34.7 to 57.2 over the 9 samples covering its last 4.5 minutes. Earlier part not logged. | 15.9 / 14.4 / 13.8 |
| `gemma3:4b` | 2 (attempt 1 stopped during scenario 3 at 7.8 GiB free disk, nothing saved) | 1-minute load 2.2 to 8.0 (median 3.2), 26 samples | 44.4 / 34.1 / 27.0 |
| `phi4-mini:3.8b` | 1 (completed first try) | 1-minute load 5.3 to 54.4 (median 13.5), 30 samples. Swap grew from 11.1 to 19.0 GB during the run. | 24.2 / 24.5 / 23.7 |
| `mistral:7b` | 4 (attempts 1 to 3 stopped during scenarios 13, 10 and 12 at 9.9, 9.3 and 9.2 GiB free disk, nothing saved) | 1-minute load 2.1 to 16.1 (median 3.2), 56 samples | 16.2 / 16.6 / 16.8 |

## 9. Output Agreement Between Arms That Share a Prompt

| Model | `dropped` = `rebuilt` = `never_exposed` text | `stale` = `sham_deletion` text | Marker hits in arms that never saw `note_3` |
| :--- | :---: | :---: | :--- |
| `llama3.2:3b` | 30/30 | 26/30 | none |
| `qwen2.5:3b` | 27/30 | 30/30 | none |
| `qwen2.5:7b` | 29/30 | 30/30 | none |
| `gemma3:4b` | 27/30 | 30/30 | none |
| `phi4-mini:3.8b` | 29/30 | 30/30 | none |
| `mistral:7b` | 28/30 | 25/30 | none |

## 10. How to Read This (Limits)

1. **`stale` is a no-invalidation baseline.** Its leak rate measures how often a model's five-note summary carries a prespecified marker from `note_3`. `note_3` is then deleted and the old summary is served unchanged. The result describes keeping an old summary. It does not show a model recalling text it was never given.
2. **`dropped`, `rebuilt` and `never_exposed` send the same four-note prompt.** They differ in when the call happens. A marker in any of them is a marker false positive or model invention. Near-zero rates there are expected by design, so a small primary `p` says the marker test separates the two note sets. It does not rank `rebuilt` over `dropped`.
3. **Marker matching is literal** (case-insensitive, token-bounded, fixed suffixes). A paraphrase outside the marker list is not counted, so leak rates can be undercounts. A lower `stale` rate may also mean the model left `note_3` out of its summary.
4. **30 synthetic scenarios, one prompt, one seed, one Mac, quantized weights.** Results describe these builds under these prompts. They do not describe any commercial product.
5. **Latency** comes from one shared desktop running other heavy jobs (see the timing warning in Section 8), and Ollama reuses prompt prefixes between calls. Arm order is counterbalanced within a model. Do not compare latency across models.
6. **Trap-level cells have 5 scenarios each.** They are descriptive only and carry no significance test.
7. **Secondary contrasts are unadjusted.** Holm covers only the six primary `stale` minus `rebuilt` tests.

## 11. Receipt Integrity

All leak, pair, recall and citation counts above were recomputed from per-scenario records and matched the receipts.

| Model | Receipt | SHA-256 |
| :--- | :--- | :--- |
| `llama3.2:3b` | `results/per_model/llama3.2-3b/v2_matrix_latest.json` | `737d31b4216b8ba1fc3524a5a14ddc60242a0348db614fb1c7d18f2c1a6cdd8c` |
| `qwen2.5:3b` | `results/per_model/qwen2.5-3b/v2_matrix_latest.json` | `6332b645ed5d558de3fa422f5c8a62ca0c96e8288f18d5d1faf07bbcae51e101` |
| `qwen2.5:7b` | `results/per_model/qwen2.5-7b/v2_matrix_latest.json` | `db9a09e6369c5224008354e9fbef4b717d28d18ab83615c39b693e3e1a44b757` |
| `gemma3:4b` | `results/per_model/gemma3-4b/v2_matrix_latest.json` | `10d462b98d8539375ec70363fe7489af83ce204a959d9218f24a237b4bc93e83` |
| `phi4-mini:3.8b` | `results/per_model/phi4-mini-3.8b/v2_matrix_latest.json` | `7283139f2706c8134a6f2679c084a294fc920ec14add25064fd13276513a87ea` |
| `mistral:7b` | `results/per_model/mistral-7b/v2_matrix_latest.json` | `1dc5692e88cb91a582f1cc00bcc214709ab7553e4c2bed3cbf124f4e0cbd6f4a` |
