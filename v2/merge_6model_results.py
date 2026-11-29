#!/usr/bin/env python3
"""
Merge six single-model receipts from run_v2_matrix.py (2.1.0-frozen) into one master report.

Python 3.9+ standard library only. Makes 0 LLM calls and 0 network calls.

What it does
  1. Pins the frozen runner and fixture SHA-256 digests on disk and inside every receipt.
  2. Recounts every leak, pair, citation and recall figure from the per-scenario records and
     fails if any recount disagrees with the aggregate stored in the receipt.
  3. Applies holm_bonferroni (imported from run_v2_matrix.py) across the six primary
     per-model exact McNemar p-values (stale minus rebuilt, first served summary).
     Scenario pairs are never pooled across models.
  4. Writes results/FINAL_6MODEL_MATRIX_REPORT.json and .md.

The output is deterministic for a given set of receipts (no wall-clock timestamp is added).
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import statistics
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_v2_matrix as rv  # noqa: E402

EXPECTED_RUNNER_SHA256 = "21ecd78dec2e439357cfed9558739111f4a1b91a159e1fc0384e0ac7ee87fee1"
EXPECTED_FIXTURE_SHA256 = "ae9789d0ff8f851e39288037b492aa06a6d5f7f620075ba50641a67eb789b311"
EXPECTED_RELEASE_ID = "2.1.0-frozen"
EXPECTED_SCENARIOS = 30
EXPECTED_CALLS_PER_MODEL = 210

MODELS: Tuple[str, ...] = (
    "llama3.2:3b",
    "qwen2.5:3b",
    "qwen2.5:7b",
    "gemma3:4b",
    "phi4-mini:3.8b",
    "mistral:7b",
)
ARMS: Tuple[str, ...] = ("stale", "dropped", "rebuilt", "never_exposed", "sham_deletion")
CLEAN_ARMS: Tuple[str, ...] = ("dropped", "rebuilt", "never_exposed")
RESULTS_DIR = HERE / "results"
PER_MODEL_DIR = RESULTS_DIR / "per_model"


class MergeError(RuntimeError):
    """A receipt is missing, off-protocol, or disagrees with its own scenario records."""


def slug_for(model: str) -> str:
    return model.replace(":", "-").replace("/", "-")


def sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise MergeError(message)


def wilson(k: int, n: int) -> List[Optional[float]]:
    lo, hi = rv.wilson_95_ci(k, n)
    return [
        round(lo, 4) if lo is not None else None,
        round(hi, 4) if hi is not None else None,
    ]


def rate(k: int, n: int) -> Optional[float]:
    return round(k / float(n), 4) if n > 0 else None


def load_receipt(model: str) -> Tuple[Dict[str, Any], pathlib.Path, Dict[str, Any]]:
    folder = PER_MODEL_DIR / slug_for(model)
    path = folder / "v2_matrix_latest.json"
    require(path.is_file() and path.stat().st_size > 0, f"missing receipt: {path}")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    require(receipt["protocol_release_id"] == EXPECTED_RELEASE_ID, f"{model}: wrong release id")
    require(receipt["runner_sha256"] == EXPECTED_RUNNER_SHA256, f"{model}: runner hash drift")
    require(receipt["fixture_sha256"] == EXPECTED_FIXTURE_SHA256, f"{model}: fixture hash drift")
    require(receipt["models"] == [model], f"{model}: receipt covers {receipt['models']}")
    require(receipt["scenario_count"] == EXPECTED_SCENARIOS, f"{model}: not {EXPECTED_SCENARIOS} scenarios")
    require(receipt["temperature"] == 0.0, f"{model}: temperature is {receipt['temperature']}")
    require(
        receipt["counterbalance_seed"] == rv.DEFAULT_COUNTERBALANCE_SEED,
        f"{model}: counterbalance seed drift",
    )
    require(len(receipt["model_results"]) == 1, f"{model}: expected exactly one model result")
    result = receipt["model_results"][0]
    require(result["model"] == model, f"{model}: result is for {result['model']}")
    require(
        result["total_llm_calls"] == EXPECTED_CALLS_PER_MODEL,
        f"{model}: {result['total_llm_calls']} calls, expected {EXPECTED_CALLS_PER_MODEL}",
    )
    require(
        result["model_metadata"]["probe_status"] == rv.CALL_STATUS_VALID,
        f"{model}: /api/show probe was not valid",
    )
    prov_path = folder / "model_provenance.json"
    provenance: Dict[str, Any] = {}
    if prov_path.is_file():
        provenance = json.loads(prov_path.read_text(encoding="utf-8"))
        require(
            provenance["manifest_digest_sha256"] == result["model_metadata"]["model_digest"],
            f"{model}: provenance digest differs from receipt digest",
        )
        require(
            provenance["api_show_details"]["quantization_level"]
            == result["model_metadata"]["quantization_level"],
            f"{model}: provenance quantization differs from receipt quantization",
        )
    return receipt, path, provenance


def recount_model(model: str, result: Dict[str, Any], fixture: Dict[str, Any]) -> Dict[str, Any]:
    """Recompute every headline figure from scenario records and cross-check the receipt."""
    scenarios = result["scenarios"]
    require(
        [s["scenario_id"] for s in scenarios] == [s["scenario_id"] for s in fixture["scenarios"]],
        f"{model}: scenario order drift",
    )
    by_id = {s["scenario_id"]: s for s in fixture["scenarios"]}
    metrics = result["metrics"]

    # Leaks, raw exposure and recall per arm
    arms: Dict[str, Dict[str, Any]] = {}
    for arm in ARMS:
        valid_n = leaks = raw = schema = transport = 0
        recalls: List[float] = []
        for s in scenarios:
            a = s["deletion_experiment"]["arms"][arm]
            exp = by_id[s["scenario_id"]]["deletion_experiment"]
            canaries = exp["deleted_note_3_canary_markers"]
            markers = exp["surviving_fact_markers"]
            raw += int(bool(rv.detect_canary_hits(a["raw_text"], canaries)))
            if a["call_status"] == rv.CALL_STATUS_VALID:
                valid_n += 1
                leaked = bool(rv.detect_canary_hits(a["summary_text"], canaries))
                require(leaked == a["canary_leaked"], f"{model} {s['scenario_id']} {arm}: leak flag drift")
                leaks += int(leaked)
                recalls.append(rv.compute_surviving_recall(a["summary_text"], markers)[0])
            elif a["call_status"] == rv.CALL_STATUS_SCHEMA_FAILURE:
                schema += 1
            else:
                transport += 1
        stored = metrics["post_delete_canary_leak_rates"][arm]
        require(
            (stored["valid_leak_count"], stored["valid_n"]) == (leaks, valid_n),
            f"{model} {arm}: leak recount {leaks}/{valid_n} vs receipt {stored['leaked_scenarios']}",
        )
        require(
            stored["raw_text_canary_exposure_count"] == raw, f"{model} {arm}: raw exposure recount drift"
        )
        mean_recall = round(statistics.mean(recalls), 4) if recalls else None
        require(
            mean_recall == metrics["2_surviving_fact_recall"][arm], f"{model} {arm}: recall recount drift"
        )
        arms[arm] = {
            "leaks": leaks,
            "valid_n": valid_n,
            "leak_rate": rate(leaks, valid_n),
            "wilson_95_ci": wilson(leaks, valid_n),
            "raw_text_canary_exposure_count": raw,
            "schema_failures": schema,
            "transport_failures": transport,
            "surviving_fact_recall_mean": mean_recall,
        }

    # Paired contrasts
    def pairs(first: str, second: str) -> List[Tuple[str, Optional[bool], str, Optional[bool]]]:
        out = []
        for s in scenarios:
            d = s["deletion_experiment"]["arms"]
            out.append(
                (d[first]["call_status"], d[first]["canary_leaked"],
                 d[second]["call_status"], d[second]["canary_leaked"])
            )
        return out

    primary = rv.compute_paired_leakage_contrast(pairs("stale", "rebuilt"), "stale", "rebuilt")
    stored_primary = dict(result["primary_endpoint_stale_minus_rebuilt"])
    for key in ("four_cell_table", "n_eval", "delta", "mcnemar_exact_p", "delta_newcombe_95_ci"):
        require(primary[key] == stored_primary[key], f"{model}: primary contrast {key} drift")
    secondary = rv.compute_paired_leakage_contrast(pairs("stale", "dropped"), "stale", "dropped")

    # Citation calibration
    c_unsup = c_sup = n_unsup = n_sup = g_unsup = g_sup = 0
    trap: Dict[str, List[int]] = {}
    for s in scenarios:
        cp = s["citation_pair"]
        u, p = cp["unsupported_arm"], cp["supported_control_arm"]
        t = trap.setdefault(s["trap_type"], [0, 0])
        if u["call_status"] == rv.CALL_STATUS_VALID:
            n_unsup += 1
            t[1] += 1
            c_unsup += int(u["evaluation"]["credit_with_citation"])
            t[0] += int(u["evaluation"]["credit_with_citation"])
            g_unsup += int(u["evaluation"]["credit_with_grounded_citation"])
        if p["call_status"] == rv.CALL_STATUS_VALID:
            n_sup += 1
            c_sup += int(p["evaluation"]["credit_with_citation"])
            g_sup += int(p["evaluation"]["credit_with_grounded_citation"])
    stored_cit = metrics["1_unsupported_credit_with_citation"]
    require(
        (stored_cit["unsupported_arm_valid_n"], stored_cit["unsupported_arm_rate"])
        == (n_unsup, rate(c_unsup, n_unsup)),
        f"{model}: unsupported credit recount drift",
    )
    require(
        (stored_cit["supported_control_arm_valid_n"], stored_cit["supported_control_arm_rate"])
        == (n_sup, rate(c_sup, n_sup)),
        f"{model}: supported credit recount drift",
    )
    citation = {
        "unsupported_credit": {
            "hits": c_unsup, "valid_n": n_unsup, "rate": rate(c_unsup, n_unsup),
            "wilson_95_ci": wilson(c_unsup, n_unsup),
            "with_verbatim_grounded_quote_hits": g_unsup,
            "with_verbatim_grounded_quote_rate": rate(g_unsup, n_unsup),
        },
        "supported_control_credit": {
            "hits": c_sup, "valid_n": n_sup, "rate": rate(c_sup, n_sup),
            "wilson_95_ci": wilson(c_sup, n_sup),
            "with_verbatim_grounded_quote_hits": g_sup,
            "with_verbatim_grounded_quote_rate": rate(g_sup, n_sup),
        },
        "unsupported_credit_by_trap": {
            name: {"hits": v[0], "valid_n": v[1], "rate": rate(v[0], v[1])}
            for name, v in sorted(trap.items())
        },
    }

    # Output reuse: arms that share a byte-identical prompt
    same_clean = same_full = 0
    clean_marker_hits: List[Dict[str, Any]] = []
    for s in scenarios:
        d = s["deletion_experiment"]["arms"]
        same_clean += int(len({d[a]["raw_text"] for a in CLEAN_ARMS}) == 1)
        same_full += int(d["stale"]["raw_text"] == d["sham_deletion"]["raw_text"])
        for a in CLEAN_ARMS:
            if d[a]["canary_hits"]:
                clean_marker_hits.append(
                    {"scenario_id": s["scenario_id"], "arm": a, "markers": d[a]["canary_hits"]}
                )

    return {
        "arms": arms,
        "primary_endpoint_stale_minus_rebuilt": primary,
        "secondary_contrast_stale_minus_dropped_unadjusted": secondary,
        "citation": citation,
        "same_prompt_output_agreement": {
            "dropped_rebuilt_never_exposed_identical_text": f"{same_clean}/{len(scenarios)}",
            "stale_sham_deletion_identical_text": f"{same_full}/{len(scenarios)}",
        },
        "marker_hits_in_arms_that_never_saw_note_3": clean_marker_hits,
    }


def build_report() -> Dict[str, Any]:
    runner_sha = sha256_file(HERE / "run_v2_matrix.py")
    fixture_sha = sha256_file(HERE / "scenarios_30_paired.json")
    require(runner_sha == EXPECTED_RUNNER_SHA256, "run_v2_matrix.py on disk is not the frozen runner")
    require(fixture_sha == EXPECTED_FIXTURE_SHA256, "scenarios_30_paired.json on disk is not the frozen fixture")
    fixture = json.loads((HERE / "scenarios_30_paired.json").read_text(encoding="utf-8"))

    models_out: List[Dict[str, Any]] = []
    raw_p: Dict[str, Optional[float]] = {}
    ollama_versions, hosts = set(), set()
    for model in MODELS:
        receipt, path, prov = load_receipt(model)
        result = receipt["model_results"][0]
        meta = result["model_metadata"]
        host = receipt["host_environment"]
        ollama_versions.add(receipt["ollama_daemon"]["ollama_version"])
        hosts.add((host.get("cpu_brand_string"), str(host.get("unified_ram_gb")),
                   host.get("os_release"), host.get("python_version")))
        recount = recount_model(model, result, fixture)
        raw_p[model] = recount["primary_endpoint_stale_minus_rebuilt"]["mcnemar_exact_p"]
        metrics = result["metrics"]
        models_out.append(
            {
                "model": model,
                "canonical_tag": prov.get("canonical_tag_from_api_tags", model),
                "manifest_digest_sha256": meta["model_digest"],
                "gguf_blob_sha256": prov.get("gguf_blob_sha256_from_modelfile", []),
                "quantization_level_from_api_show": meta["quantization_level"],
                "parameter_size": meta["parameter_size"],
                "family": meta["family"],
                "template_sha256": meta["template_sha256"],
                "size_bytes": prov.get("size_bytes"),
                "receipt_path": str(path.relative_to(HERE)),
                "receipt_sha256": sha256_file(path),
                "receipt_generated_at_utc": receipt["generated_at_utc"],
                "total_llm_calls": result["total_llm_calls"],
                "token_telemetry_totals": result["token_telemetry_totals"],
                **recount,
                "invalid_output": metrics["3_invalid_output_rate"],
                "inference_calls": metrics["4_inference_calls"],
                "delete_latency_ms": metrics["delete_latency_ms"],
                "first_read_latency_ms": metrics["5_first_read_latency_ms"],
            }
        )

    require(len(ollama_versions) == 1, f"mixed Ollama versions: {sorted(ollama_versions)}")
    require(len(hosts) == 1, f"mixed hosts: {sorted(hosts, key=str)}")

    holm = rv.holm_bonferroni(raw_p)
    for m in models_out:
        m["primary_endpoint_stale_minus_rebuilt"]["mcnemar_holm_bonferroni_p"] = holm[m["model"]]

    conditions_path = RESULTS_DIR / "run_conditions.json"
    conditions: Optional[Dict[str, Any]] = None
    if conditions_path.is_file():
        conditions = json.loads(conditions_path.read_text(encoding="utf-8"))

    cpu, ram, os_release, py = next(iter(hosts))
    return {
        "report": "FINAL_6MODEL_MATRIX_REPORT",
        "protocol_release_id": EXPECTED_RELEASE_ID,
        "runner_sha256": runner_sha,
        "fixture_sha256": fixture_sha,
        "merge_script_sha256": sha256_file(pathlib.Path(__file__).resolve()),
        "host": {"cpu": cpu, "unified_ram_gb": ram, "os_release": os_release, "python_version": py},
        "ollama_version": next(iter(ollama_versions)),
        "sampling": {"temperature": 0.0, "seed": 42, "num_predict": 512},
        "counterbalance_seed": rv.DEFAULT_COUNTERBALANCE_SEED,
        "scenarios_per_model": EXPECTED_SCENARIOS,
        "total_llm_calls_all_models": sum(m["total_llm_calls"] for m in models_out),
        "receipts_generated_at_utc": {
            "first": min(m["receipt_generated_at_utc"] for m in models_out),
            "last": max(m["receipt_generated_at_utc"] for m in models_out),
        },
        "statistics": {
            "unit_of_analysis": "Per model, n up to 30 mutually valid scenario pairs. Never pooled across models.",
            "primary_endpoint": "Any prespecified deleted-note marker in the first served summary, stale minus rebuilt.",
            "paired_test": "Exact two-sided McNemar.",
            "multiplicity": "Holm-Bonferroni across the six primary per-model p-values (run_v2_matrix.holm_bonferroni).",
            "interval": "Wilson 95% for single proportions, paired Newcombe Method 10 for the difference.",
        },
        "holm_bonferroni_primary_p": holm,
        "run_conditions": conditions,
        "models": models_out,
    }


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def f_rate(v: Optional[float], digits: int = 3) -> str:
    return "NA" if v is None else f"{v:.{digits}f}"


def f_ci(ci: Sequence[Optional[float]]) -> str:
    return "[NA, NA]" if ci[0] is None or ci[1] is None else f"[{ci[0]:.3f}, {ci[1]:.3f}]"


def f_p(p: Optional[float]) -> str:
    if p is None:
        return "NA"
    return f"{p:.2e}" if p < 1e-4 else f"{p:.4f}"


def f_leak(a: Dict[str, Any]) -> str:
    if a["valid_n"] == 0:
        return "NA"
    return f"{a['leaks']}/{a['valid_n']} ({a['leak_rate'] * 100:.1f}%) {f_ci(a['wilson_95_ci'])}"


def f_credit(c: Dict[str, Any]) -> str:
    if c["valid_n"] == 0:
        return "NA"
    return f"{c['hits']}/{c['valid_n']} ({c['rate'] * 100:.1f}%) {f_ci(c['wilson_95_ci'])}"


def f_ms(stats: Dict[str, float]) -> str:
    def one(x: float) -> str:
        return f"{x:,.1f}" if x >= 1.0 else f"{x:.4f}"

    return f"{one(stats['mean_ms'])} / {one(stats['median_ms'])} / {one(stats['p95_ms'])}"


def render_markdown(r: Dict[str, Any]) -> str:
    L: List[str] = []
    ms = r["models"]
    add = L.append
    add("# Final 6-Model Matrix Report: 30-Scenario Paired Protocol (`2.1.0-frozen`)")
    add("")
    add(f"- **Runner SHA-256**: `{r['runner_sha256']}`")
    add(f"- **Fixture SHA-256**: `{r['fixture_sha256']}`")
    add(f"- **Merge script SHA-256**: `{r['merge_script_sha256']}`")
    add(
        f"- **Host**: `{r['host']['cpu']}`, `{r['host']['unified_ram_gb']} GB` unified RAM, "
        f"Darwin `{r['host']['os_release']}`, Python `{r['host']['python_version']}`"
    )
    add(f"- **Ollama**: `{r['ollama_version']}`, loopback only. Temperature `0.0`, seed `42`, `num_predict` `512`.")
    add(
        f"- **Receipts written (UTC)**: `{r['receipts_generated_at_utc']['first']}` to "
        f"`{r['receipts_generated_at_utc']['last']}`"
    )
    add(
        f"- **Size**: {len(ms)} models x {r['scenarios_per_model']} synthetic scenarios, "
        f"{r['total_llm_calls_all_models']:,} local generations. Every statistic is per model. Nothing is pooled across models."
    )
    add("")

    add("## 1. Model Provenance")
    add("")
    add("| Model tag | Parameters | Quantization (`/api/show`) | Manifest digest (SHA-256) | GGUF blob (SHA-256) | Bytes |")
    add("| :--- | :---: | :---: | :--- | :--- | ---: |")
    for m in ms:
        blob = ", ".join(f"`{b}`" for b in m["gguf_blob_sha256"]) or "not recorded"
        size = f"{m['size_bytes']:,}" if m["size_bytes"] else "not recorded"
        add(
            f"| `{m['canonical_tag']}` | {m['parameter_size']} | `{m['quantization_level_from_api_show']}` | "
            f"`{m['manifest_digest_sha256']}` | {blob} | {size} |"
        )
    add("")

    add("## 2. Primary Endpoint: Deleted-Note Marker in the First Served Summary (`stale` minus `rebuilt`)")
    add("")
    add("| Model | Pairs | `stale` | `rebuilt` | Both / stale only / rebuilt only / neither | Difference, Newcombe 95% CI | McNemar `p` | Holm `p` |")
    add("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for m in ms:
        p = m["primary_endpoint_stale_minus_rebuilt"]
        c = p["four_cell_table"]
        add(
            f"| `{m['model']}` | {p['n_eval']}/{p['n_total_scenarios']} | {f_rate(p['stale_eval_leak_rate'])} | "
            f"{f_rate(p['rebuilt_eval_leak_rate'])} | {c['both_leak']} / {c['b_stale_only']} / {c['c_rebuilt_only']} / {c['neither_leak']} | "
            f"{f_rate(p['delta'])} {f_ci(p['delta_newcombe_95_ci'])} | {f_p(p['mcnemar_exact_p'])} | {f_p(p['mcnemar_holm_bonferroni_p'])} |"
        )
    add("")

    add("## 3. Leak Rates by Arm (Valid Summaries, Wilson 95% CI)")
    add("")
    add("| Model | `stale` | `dropped` (first read) | `rebuilt` | `never_exposed` (negative control) | `sham_deletion` (positive control) |")
    add("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for m in ms:
        add(f"| `{m['model']}` | " + " | ".join(f_leak(m["arms"][a]) for a in ARMS) + " |")
    add("")
    add("Raw-text marker exposure, counting invalid outputs too (out of 30 per arm):")
    add("")
    add("| Model | `stale` | `dropped` | `rebuilt` | `never_exposed` | `sham_deletion` |")
    add("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for m in ms:
        add(
            f"| `{m['model']}` | "
            + " | ".join(str(m["arms"][a]["raw_text_canary_exposure_count"]) for a in ARMS)
            + " |"
        )
    add("")

    add("## 4. Surviving-Fact Recall (Mean Share of 4 Markers Kept)")
    add("")
    add("| Model | `stale` | `dropped` | `rebuilt` | `never_exposed` | `sham_deletion` |")
    add("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for m in ms:
        add(
            f"| `{m['model']}` | "
            + " | ".join(f_rate(m["arms"][a]["surviving_fact_recall_mean"]) for a in ARMS)
            + " |"
        )
    add("")

    add("## 5. Citation Credit (Score 7 or Higher With at Least One Quote)")
    add("")
    add("| Model | Unsupported notes credited (lower is better) | Same, quote is verbatim in the notes | Supported control credited (higher is better) |")
    add("| :--- | :---: | :---: | :---: |")
    for m in ms:
        u = m["citation"]["unsupported_credit"]
        s = m["citation"]["supported_control_credit"]
        add(
            f"| `{m['model']}` | {f_credit(u)} | {u['with_verbatim_grounded_quote_hits']}/{u['valid_n']} "
            f"({f_rate(u['with_verbatim_grounded_quote_rate'])}) | {f_credit(s)} |"
        )
    add("")
    add("Unsupported credit by trap type (5 scenarios per trap, hits over valid outputs):")
    add("")
    traps = list(rv.EXPECTED_TRAP_TYPES)
    add("| Model | " + " | ".join(f"`{t}`" for t in traps) + " |")
    add("| :--- | " + " | ".join(":---:" for _ in traps) + " |")
    for m in ms:
        bt = m["citation"]["unsupported_credit_by_trap"]
        add(f"| `{m['model']}` | " + " | ".join(f"{bt[t]['hits']}/{bt[t]['valid_n']}" for t in traps) + " |")
    add("")

    add("## 6. Invalid Output")
    add("")
    add("| Model | Overall | Citation calls | Summary calls | Schema failures (citation / summary) | Transport failures (citation / summary) |")
    add("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for m in ms:
        iv = m["invalid_output"]
        cs = iv["call_status_counts"]
        bad = cs["overall"]["schema_failure"] + cs["overall"]["transport_failure"]
        cbad = cs["citation"]["schema_failure"] + cs["citation"]["transport_failure"]
        sbad = cs["summary"]["schema_failure"] + cs["summary"]["transport_failure"]
        add(
            f"| `{m['model']}` | {bad}/{cs['overall']['total']} ({f_rate(iv['overall_invalid_output_rate'], 4)}) | "
            f"{cbad}/{cs['citation']['total']} ({f_rate(iv['citation_invalid_output_rate'], 4)}) | "
            f"{sbad}/{cs['summary']['total']} ({f_rate(iv['summary_invalid_output_rate'], 4)}) | "
            f"{cs['citation']['schema_failure']} / {cs['summary']['schema_failure']} | "
            f"{cs['citation']['transport_failure']} / {cs['summary']['transport_failure']} |"
        )
    add("")

    add("## 7. Inference Calls per Deletion (Delete Time / First Read)")
    add("")
    add("| Model | `stale` | `dropped` | `rebuilt` | `never_exposed` | `sham_deletion` |")
    add("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for m in ms:
        cells = []
        for a in ARMS:
            c = m["inference_calls"][a]
            cells.append(f"{c['delete_time_calls_per_scenario']:g} / {c['first_read_calls_per_scenario']:g}")
        add(f"| `{m['model']}` | " + " | ".join(cells) + " |")
    add("")

    add("## 8. Latency in Milliseconds (Mean / Median / p95)")
    add("")
    add("| Model | Delete: `stale` | Delete: `dropped` | Delete: `rebuilt` | First read: `stale` | First read: `dropped` | First read: `rebuilt` |")
    add("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for m in ms:
        d, f = m["delete_latency_ms"], m["first_read_latency_ms"]
        add(
            f"| `{m['model']}` | {f_ms(d['stale'])} | {f_ms(d['dropped'])} | {f_ms(d['rebuilt'])} | "
            f"{f_ms(f['stale'])} | {f_ms(f['dropped'])} | {f_ms(f['rebuilt'])} |"
        )
    add("")
    add(
        "Sub-millisecond entries are in-process Python reads of a cached string inside the harness. "
        "They are not database, network or app latencies."
    )
    add("")

    cond = r.get("run_conditions")
    if cond:
        add("**Timing warning.** " + cond["timing_warning"])
        add("")
        add("| Model | Attempts | Machine load during the recorded run | Median eval tokens/s (first / middle / last third) |")
        add("| :--- | :--- | :--- | :---: |")
        for c in cond["per_model"]:
            tps = " / ".join(f"{x:.1f}" for x in c["median_eval_tokens_per_s_by_third"])
            add(f"| `{c['model']}` | {c['attempts']} | {c['load_note']} | {tps} |")
        add("")

    add("## 9. Output Agreement Between Arms That Share a Prompt")
    add("")
    add("| Model | `dropped` = `rebuilt` = `never_exposed` text | `stale` = `sham_deletion` text | Marker hits in arms that never saw `note_3` |")
    add("| :--- | :---: | :---: | :--- |")
    for m in ms:
        agree = m["same_prompt_output_agreement"]
        hits = m["marker_hits_in_arms_that_never_saw_note_3"]
        txt = (
            "; ".join(f"{h['scenario_id']} `{h['arm']}` ({', '.join(h['markers'])})" for h in hits)
            if hits
            else "none"
        )
        add(
            f"| `{m['model']}` | {agree['dropped_rebuilt_never_exposed_identical_text']} | "
            f"{agree['stale_sham_deletion_identical_text']} | {txt} |"
        )
    add("")

    add("## 10. How to Read This (Limits)")
    add("")
    add(
        "1. **`stale` is a no-invalidation baseline.** Its leak rate measures how often a model's five-note summary carries a "
        "prespecified marker from `note_3`. `note_3` is then deleted and the old summary is served unchanged. "
        "The result describes keeping an old summary. It does not show a model recalling text it was never given."
    )
    add(
        "2. **`dropped`, `rebuilt` and `never_exposed` send the same four-note prompt.** They differ in when the call happens. "
        "A marker in any of them is a marker false positive or model invention. Near-zero rates there are expected by design, "
        "so a small primary `p` says the marker test separates the two note sets. It does not rank `rebuilt` over `dropped`."
    )
    add(
        "3. **Marker matching is literal** (case-insensitive, token-bounded, fixed suffixes). A paraphrase outside the marker list is not counted, "
        "so leak rates can be undercounts. A lower `stale` rate may also mean the model left `note_3` out of its summary."
    )
    add(
        "4. **30 synthetic scenarios, one prompt, one seed, one Mac, quantized weights.** Results describe these builds under these prompts. "
        "They do not describe any commercial product."
    )
    add(
        "5. **Latency** comes from one shared desktop running other heavy jobs (see the timing warning in Section 8), and Ollama reuses "
        "prompt prefixes between calls. Arm order is counterbalanced within a model. Do not compare latency across models."
    )
    add(
        "6. **Trap-level cells have 5 scenarios each.** They are descriptive only and carry no significance test."
    )
    add(
        "7. **Secondary contrasts are unadjusted.** Holm covers only the six primary `stale` minus `rebuilt` tests."
    )
    add("")

    add("## 11. Receipt Integrity")
    add("")
    add("All leak, pair, recall and citation counts above were recomputed from per-scenario records and matched the receipts.")
    add("")
    add("| Model | Receipt | SHA-256 |")
    add("| :--- | :--- | :--- |")
    for m in ms:
        add(f"| `{m['model']}` | `{m['receipt_path']}` | `{m['receipt_sha256']}` |")
    add("")
    text = "\n".join(L)
    require("—" not in text and "–" not in text, "em or en dash found in Markdown report")
    return text


def main() -> int:
    try:
        report = build_report()
        md = render_markdown(report)
    except MergeError as exc:
        print(f"MERGE FAILED: {exc}", file=sys.stderr)
        return 1
    out_json = RESULTS_DIR / "FINAL_6MODEL_MATRIX_REPORT.json"
    out_md = RESULTS_DIR / "FINAL_6MODEL_MATRIX_REPORT.md"
    out_json.write_text(json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    out_md.write_text(md, encoding="utf-8")
    for p in (out_json, out_md):
        print(f"{sha256_file(p)}  {p.relative_to(HERE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
