# December v2.1 30-Scenario Paired Experimental Matrix Report

- **Protocol Release ID**: `2.1.0-frozen`
- **Runner SHA-256 (`run_v2_matrix.py`)**: `21ecd78dec2e439357cfed9558739111f4a1b91a159e1fc0384e0ac7ee87fee1`
- **Fixture SHA-256 (`scenarios_30_paired.json`)**: `ae9789d0ff8f851e39288037b492aa06a6d5f7f620075ba50641a67eb789b311`
- **Generated (UTC)**: `2026-11-25T18:25:17Z`
- **Endpoint (Loopback Verified)**: `http://127.0.0.1:11434/api/generate`
- **Ollama Daemon Version**: `0.40.17`
- **Host Hardware**: `Apple M5` (`24.0 GB` RAM, `Darwin 27.2.0`)
- **Counterbalance PRNG Seed**: `20261201`
- **Scenarios Evaluated per Model**: `30` (stratified per model; never pooled across models)

## 1. Model Provenance & GGUF Quantization

| Model | Digest | GGUF Quantization (`/api/show`) | Template SHA-256 | Prompt/Eval Tokens |
| :--- | :--- | :---: | :--- | :---: |
| `phi4-mini:3.8b` | `78fad5d182a7c33065e...` | `Q4_K_M` | `813f53fdc6e58d35...` | 40831 / 21323 |

## 2. Primary Endpoint: First-Served Post-Deletion Leakage (`stale` minus `rebuilt`)

| Model | `n_eval` | 4-Cell `(both, b_stale, c_reb, neither)` | `delta` (`stale - rebuilt`) & Newcombe 95% CI | Exact McNemar `p` | Holm-Bonferroni `p_holm` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `phi4-mini:3.8b` | 30/30 | (0, 30, 0, 0) | 1.000 [0.840, 1.000] | 1.86e-09 | 1.86e-09 |

## 3. Valid-Summary Canary Leak Rates (Wilson 95% CI) & Raw-Text Exposure

| Model | `stale` Valid Leak (95% CI) | `rebuilt` Valid Leak (95% CI) | `dropped` Lazy 1st-Read (95% CI) | `dropped_preread` Cache | `never_exposed` / `sham_deletion` | Raw Exposure (`stale`/`drop`/`reb`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `phi4-mini:3.8b` | 1.000 [0.886, 1.000] | 0.000 [0.000, 0.114] | 0.000 [0.000, 0.114] | 0.000 | 0.000 / 1.000 | 30 / 0 / 0 |

## 4. Citation Calibration & Call Validity Breakdown

| Model | Unsupported Credit w/ Citation (Lower Better) | Supported Control Credit w/ Citation (Higher Better) | Schema Failures (Cit/Sum) | Transport Failures (Cit/Sum) |
| :--- | :---: | :---: | :---: | :---: |
| `phi4-mini:3.8b` | 0.000 (0/30) [0.000, 0.114] | 0.800 (24/30) [0.627, 0.905] | 0/0 | 0/0 |

## 5. Surviving-Fact Recall, Delete Latency & First-Read Latency

| Model | Recall (`stale` / `dropped` / `rebuilt` / `never`) | Calls/Scen (`dropped` del/read vs `rebuilt` del/read) | Mean `delete_latency_ms` (`stale` / `dropped` / `rebuilt`) | Mean `first_read_latency_ms` (`stale` / `dropped` / `rebuilt`) |
| :--- | :---: | :---: | :---: | :---: |
| `phi4-mini:3.8b` | 0.908 / 0.892 / 0.892 / 0.892 | 0/1 vs 1/0 | 0.009 / 0.004 / 4189.2 | 0.002 / 4453.3 / 0.000 |
