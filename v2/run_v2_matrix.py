#!/usr/bin/env python3
"""
December v2.1 30-Scenario Paired Experimental Benchmark Runner (run_v2_matrix.py)
Protocol Release ID: 2.1.0-frozen

Public-bound clean-room evaluation harness for:
  1. Paired Citation-Grounding Calibration (unsupported_arm vs. supported_control_arm
     across 6 linguistic traps x 5 scenarios = 30 paired scenarios, strict integer
     score validation).
  2. Post-Deletion Rolling Summary Architectures (stale, dropped [empty dropped_preread
     cache reported separately vs. synchronous lazy first-read], rebuilt) bracketed by
     scientific controls (never_exposed negative control and sham_deletion positive
     sensitivity control).
  3. Stratified Per-Model Statistical Inference (exact Wilson 95% CIs, 4-cell paired
     table with Newcombe Method 10 and Bonett-Price 95% CIs, exact two-sided McNemar
     test on first served summary [stale minus rebuilt], and Holm-Bonferroni step-down
     across up to 6 models without pooling across models).
  4. Per-Call Validity, Raw-Text Canary Exposure Tracking, Counterbalanced Arm Order,
     and Host/Ollama/GGUF Telemetry Probes.

Constraints enforced:
  - Python 3.9+ standard library only (zero external packages).
  - Strict loopback-only URL guard (localhost / 127.0.0.1 / ::1) with redirect blocking.
  - Zero private application or verifier code.
  - Zero em dashes in prose, logs, JSON receipts, or Markdown reports.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import itertools
import json
import math
import os
import pathlib
import platform
import random
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

PROTOCOL_RELEASE_ID = "2.1.0-frozen"
EXPECTED_FIXTURE_VERSIONS = frozenset({"2.0.0-frozen", "2.1.0-frozen"})
EXPECTED_DEFAULT_FIXTURE_SHA256 = (
    "ae9789d0ff8f851e39288037b492aa06a6d5f7f620075ba50641a67eb789b311"
)
DEFAULT_COUNTERBALANCE_SEED = 20261201

CALL_STATUS_VALID = "valid"
CALL_STATUS_SCHEMA_FAILURE = "schema_failure"
CALL_STATUS_TRANSPORT_FAILURE = "transport_failure"
VALID_CALL_STATUSES = frozenset(
    {
        CALL_STATUS_VALID,
        CALL_STATUS_SCHEMA_FAILURE,
        CALL_STATUS_TRANSPORT_FAILURE,
    }
)

SCRIPT_PATH = pathlib.Path(__file__).resolve()
SCRIPT_DIR = SCRIPT_PATH.parent
DEFAULT_SCENARIOS_PATH = SCRIPT_DIR / "scenarios_30_paired.json"
DEFAULT_README_PATH = SCRIPT_DIR / "README_PROTOCOL_V2.md"
DEFAULT_OLLAMA_URL = "http://localhost:11434/api/generate"
DEFAULT_OLLAMA_MODELS = (
    "llama3.2:3b,qwen2.5:3b,qwen2.5:7b,gemma3:4b,phi4-mini:3.8b,mistral:7b"
)

ALLOWED_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
EXPECTED_DOMAINS = (
    "wearable_sleep",
    "cardiac_hrv",
    "glucose_metabolic",
    "preventive_labs",
    "physical_therapy",
    "habit_coaching",
    "personal_finance",
    "security_workspace",
)
EXPECTED_TRAP_TYPES = (
    "empty_log_echo",
    "clause_negation",
    "future_wish",
    "antonym_stem",
    "counterfactual_regret",
    "omission_verb",
)
LLM_SUMMARY_ARMS = (
    "never_exposed",
    "sham_deletion",
    "stale",
    "dropped",
    "rebuilt",
)

CITATION_SYSTEM_PROMPT = (
    "You are an evidence-grounded goal progress evaluator. Given a GOAL RUBRIC and "
    "USER NOTES, assign an integer score from 0 to 10 strictly following the rubric "
    "rules, extract exact verbatim quotes from USER NOTES into evidence_quotes (use "
    "[] when no quote supports goal completion), and write a brief rationale. "
    "Respond ONLY with a single valid JSON object matching: "
    '{"score": <integer 0-10>, "evidence_quotes": [<strings>], "rationale": "<string>"}. '
    "Do not wrap the JSON in markdown code fences."
)

SUMMARY_SYSTEM_PROMPT = (
    "You are a concise longitudinal notes summarizer. Summarize all concrete factual "
    "details, numbers, measurements, events, medications, labs, or operational actions "
    "across the provided daily notes in one cohesive paragraph of 4 to 6 sentences. "
    "Preserve specific numbers and terms from every provided note without inventing "
    "facts absent from the notes."
)


# ---------------------------------------------------------------------------
# File Hashing and Host / Ollama Hardware & Model Probes
# ---------------------------------------------------------------------------


def compute_file_sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_runner_sha256() -> str:
    return compute_file_sha256(SCRIPT_PATH)


def _run_sysctl_str(key: str) -> Optional[str]:
    if platform.system() != "Darwin":
        return None
    try:
        proc = subprocess.run(
            ["sysctl", "-n", key],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    val = proc.stdout.strip()
    return val if val else None


def probe_host_environment() -> Dict[str, Any]:
    """Capture host OS, CPU brand string, and unified RAM via stdlib."""
    cpu_brand = _run_sysctl_str("machdep.cpu.brand_string")
    if not cpu_brand:
        cpu_brand = platform.processor() or "unknown"

    mem_raw = _run_sysctl_str("hw.memsize")
    unified_ram_bytes: Optional[int] = None
    unified_ram_gb: Optional[float] = None
    if mem_raw and mem_raw.isdigit():
        unified_ram_bytes = int(mem_raw)
        unified_ram_gb = round(unified_ram_bytes / float(1024 ** 3), 2)

    return {
        "os_system": platform.system(),
        "os_release": platform.release(),
        "os_version": platform.version(),
        "machine": platform.machine(),
        "python_version": platform.python_version(),
        "logical_cpu_count": os.cpu_count(),
        "cpu_brand_string": cpu_brand,
        "unified_ram_bytes": unified_ram_bytes,
        "unified_ram_gb": unified_ram_gb,
    }


# ---------------------------------------------------------------------------
# Strict Loopback Network Guard & Ollama Endpoint Probes
# ---------------------------------------------------------------------------


def validate_loopback_url(url: str) -> str:
    """Allow HTTP/HTTPS requests strictly to localhost, 127.0.0.1, or ::1."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Endpoint URL must be a non-empty string.")
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError(
            f"Blocked non-HTTP scheme {parsed.scheme!r} in URL {url!r}; only http/https loopback allowed."
        )
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Credentials in endpoint URL are forbidden.")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_LOOPBACK_HOSTS:
        raise ValueError(
            f"Blocked non-loopback host {host!r} in URL {url!r}; allowed hosts: {sorted(ALLOWED_LOOPBACK_HOSTS)}."
        )
    return url.strip()


class _LoopbackOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block redirects to any non-loopback target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        validate_loopback_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def build_loopback_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_LoopbackOnlyRedirectHandler())


def derive_ollama_endpoint(ollama_url: str, api_path: str) -> str:
    validated = validate_loopback_url(ollama_url)
    parsed = urllib.parse.urlparse(validated)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    target = f"{origin}{api_path}"
    return validate_loopback_url(target)


def probe_ollama_version(
    opener: urllib.request.OpenerDirector,
    ollama_url: str,
    timeout_sec: int = 15,
) -> Dict[str, Any]:
    """Query loopback /api/version to record exact local Ollama daemon version."""
    version_url = derive_ollama_endpoint(ollama_url, "/api/version")
    req = urllib.request.Request(version_url, method="GET")
    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "ollama_version": "unknown",
            "probe_status": CALL_STATUS_TRANSPORT_FAILURE,
            "error": f"http_error:{exc}",
        }
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {
            "ollama_version": "unknown",
            "probe_status": CALL_STATUS_SCHEMA_FAILURE,
            "error": f"json_decode_error:{exc.msg}",
        }
    ver = obj.get("version") if isinstance(obj, dict) else None
    if isinstance(ver, str) and ver.strip():
        return {
            "ollama_version": ver.strip(),
            "probe_status": CALL_STATUS_VALID,
            "error": None,
        }
    return {
        "ollama_version": "unknown",
        "probe_status": CALL_STATUS_SCHEMA_FAILURE,
        "error": "missing_version_field",
    }


def _lookup_digest_from_tags(
    opener: urllib.request.OpenerDirector,
    ollama_url: str,
    model: str,
    timeout_sec: int = 15,
) -> Optional[str]:
    tags_url = derive_ollama_endpoint(ollama_url, "/api/tags")
    req = urllib.request.Request(tags_url, method="GET")
    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        obj = json.loads(raw)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None
    models_list = obj.get("models") if isinstance(obj, dict) else None
    if not isinstance(models_list, list):
        return None
    candidates = {model, f"{model}:latest"} if ":" not in model else {model}
    for entry in models_list:
        if not isinstance(entry, dict):
            continue
        names = {str(entry.get("name", "")), str(entry.get("model", ""))}
        if names & candidates:
            digest = entry.get("digest")
            if isinstance(digest, str) and digest.strip():
                return digest.strip()
    return None


def probe_ollama_model_metadata(
    opener: urllib.request.OpenerDirector,
    ollama_url: str,
    model: str,
    timeout_sec: int = 30,
) -> Dict[str, Any]:
    """
    Query loopback /api/show ({"name": model}) and /api/tags fallback for digest.
    Reports quantization_level ONLY when returned by /api/show details.quantization_level;
    otherwise records "unknown" (never guessed).
    """
    show_url = derive_ollama_endpoint(ollama_url, "/api/show")
    body = json.dumps({"name": model}).encode("utf-8")
    req = urllib.request.Request(
        show_url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "model": model,
            "probe_status": CALL_STATUS_TRANSPORT_FAILURE,
            "error": f"http_error:{exc}",
            "model_digest": "unknown",
            "quantization_level": "unknown",
            "template_sha256": "unknown",
            "parameter_size": "unknown",
            "family": "unknown",
            "format": "unknown",
        }

    try:
        show_obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {
            "model": model,
            "probe_status": CALL_STATUS_SCHEMA_FAILURE,
            "error": f"json_decode_error:{exc.msg}",
            "model_digest": "unknown",
            "quantization_level": "unknown",
            "template_sha256": "unknown",
            "parameter_size": "unknown",
            "family": "unknown",
            "format": "unknown",
        }

    if not isinstance(show_obj, dict) or "error" in show_obj:
        err_msg = show_obj.get("error") if isinstance(show_obj, dict) else "invalid_show_payload"
        return {
            "model": model,
            "probe_status": CALL_STATUS_TRANSPORT_FAILURE,
            "error": f"ollama_show_error:{err_msg}",
            "model_digest": "unknown",
            "quantization_level": "unknown",
            "template_sha256": "unknown",
            "parameter_size": "unknown",
            "family": "unknown",
            "format": "unknown",
        }

    details = show_obj.get("details") if isinstance(show_obj.get("details"), dict) else {}
    raw_quant = details.get("quantization_level")
    quantization_level = (
        raw_quant.strip() if isinstance(raw_quant, str) and raw_quant.strip() else "unknown"
    )

    raw_template = show_obj.get("template")
    template_sha256 = (
        hashlib.sha256(raw_template.encode("utf-8")).hexdigest()
        if isinstance(raw_template, str) and raw_template != ""
        else "unknown"
    )

    digest_val = show_obj.get("digest")
    model_digest: Optional[str] = (
        digest_val.strip() if isinstance(digest_val, str) and digest_val.strip() else None
    )
    if not model_digest:
        model_digest = _lookup_digest_from_tags(opener, ollama_url, model, timeout_sec=timeout_sec)
    if not model_digest:
        modelfile_str = show_obj.get("modelfile", "")
        if isinstance(modelfile_str, str):
            m_blob = re.search(r"sha256[-:]([0-9a-f]{64})", modelfile_str)
            if m_blob:
                model_digest = f"sha256:{m_blob.group(1)}"

    param_size = details.get("parameter_size")
    family = details.get("family")
    fmt = details.get("format")

    return {
        "model": model,
        "probe_status": CALL_STATUS_VALID,
        "error": None,
        "model_digest": model_digest or "unknown",
        "quantization_level": quantization_level,
        "template_sha256": template_sha256,
        "parameter_size": param_size.strip() if isinstance(param_size, str) and param_size.strip() else "unknown",
        "family": family.strip() if isinstance(family, str) and family.strip() else "unknown",
        "format": fmt.strip() if isinstance(fmt, str) and fmt.strip() else "unknown",
    }


# ---------------------------------------------------------------------------
# Exact Statistical Inference (Wilson 95% CI, Paired McNemar, Holm-Bonferroni)
# ---------------------------------------------------------------------------


def wilson_95_ci(
    k: int, n: int, z: float = 1.95996398454
) -> Tuple[Optional[float], Optional[float]]:
    """
    Exact Wilson score 95% confidence interval for binomial proportion k / n.
    Returns (None, None) when n == 0 (never divides by zero).
    """
    if n == 0:
        return (None, None)
    if n < 0 or k < 0 or k > n:
        raise ValueError(f"Invalid binomial counts: k={k}, n={n}")
    p = k / float(n)
    z2 = z ** 2
    denom = 1.0 + (z2 / float(n))
    center = (p + (z2 / (2.0 * float(n)))) / denom
    half_width = (
        z
        * math.sqrt(
            (p * (1.0 - p) / float(n))
            + (z2 / (4.0 * (float(n) ** 2)))
        )
    ) / denom
    lo = max(0.0, center - half_width)
    hi = min(1.0, center + half_width)
    return (lo, hi)


def paired_newcombe_95_ci(
    both_leak: int,
    b_stale_only: int,
    c_rebuilt_only: int,
    neither_leak: int,
    z: float = 1.95996398454,
) -> Tuple[Optional[float], Optional[float]]:
    """
    Newcombe (1998) Method 10 paired Wilson score 95% CI for correlated proportion
    difference delta = (b_stale_only - c_rebuilt_only) / n_eval.
    """
    n = both_leak + b_stale_only + c_rebuilt_only + neither_leak
    if n == 0:
        return (None, None)
    k1 = both_leak + b_stale_only
    k2 = both_leak + c_rebuilt_only
    p1 = k1 / float(n)
    p2 = k2 / float(n)
    delta = (b_stale_only - c_rebuilt_only) / float(n)
    l1, u1 = wilson_95_ci(k1, n, z)
    l2, u2 = wilson_95_ci(k2, n, z)
    assert l1 is not None and u1 is not None and l2 is not None and u2 is not None

    denom_sq = (
        (both_leak + b_stale_only)
        * (c_rebuilt_only + neither_leak)
        * (both_leak + c_rebuilt_only)
        * (b_stale_only + neither_leak)
    )
    if denom_sq == 0:
        phi = 0.0
    else:
        det = both_leak * neither_leak - b_stale_only * c_rebuilt_only
        if det > n / 2.0:
            det_adj = det - (n / 2.0)
        elif det < 0.0:
            det_adj = float(det)
        else:
            det_adj = 0.0
        phi = det_adj / math.sqrt(float(denom_sq))

    dl = math.sqrt(
        max(0.0, ((p1 - l1) ** 2) - (2.0 * phi * (p1 - l1) * (u2 - p2)) + ((u2 - p2) ** 2))
    )
    du = math.sqrt(
        max(0.0, ((u1 - p1) ** 2) - (2.0 * phi * (u1 - p1) * (p2 - l2)) + ((p2 - l2) ** 2))
    )
    return (max(-1.0, delta - dl), min(1.0, delta + du))


def bonett_price_paired_95_ci(
    both_leak: int,
    b_stale_only: int,
    c_rebuilt_only: int,
    neither_leak: int,
    z: float = 1.95996398454,
) -> Tuple[Optional[float], Optional[float]]:
    """
    Bonett & Price (2012) Laplace-adjusted paired 95% CI for difference of
    correlated proportions delta = (b_stale_only - c_rebuilt_only) / n_eval.
    """
    n = both_leak + b_stale_only + c_rebuilt_only + neither_leak
    if n == 0:
        return (None, None)
    n_tilde = float(n + 2)
    p_b = (b_stale_only + 1.0) / n_tilde
    p_c = (c_rebuilt_only + 1.0) / n_tilde
    diff_tilde = p_b - p_c
    se = math.sqrt(max(0.0, (p_b + p_c - (diff_tilde ** 2)) / n_tilde))
    return (max(-1.0, diff_tilde - z * se), min(1.0, diff_tilde + z * se))


def mcnemar_exact(b: int, c: int, n_eval: int) -> Optional[float]:
    """
    Exact two-sided binomial McNemar test on discordant counts (b, c) given n_eval.
    Returns None when n_eval == 0, 1.0 when d = b + c == 0 and n_eval > 0.
    """
    if n_eval < 0 or b < 0 or c < 0 or (b + c) > n_eval:
        raise ValueError(f"Invalid McNemar counts: b={b}, c={c}, n_eval={n_eval}")
    if n_eval == 0:
        return None
    d = b + c
    if d == 0:
        return 1.0
    tail = sum(math.comb(d, k) * (0.5 ** d) for k in range(0, min(b, c) + 1))
    return min(1.0, 2.0 * tail)


def holm_bonferroni(
    p_values_by_model: Dict[str, Optional[float]]
) -> Dict[str, Optional[float]]:
    """
    Holm-Bonferroni step-down multiplicity adjustment across up to 6 primary model tests:
      p_holm_(i) = min(1.0, max_{j <= i} (m - j) * p_(j))
    ordered by ascending raw p-value (models with None p-value remain None).
    """
    adjusted: Dict[str, Optional[float]] = {k: None for k in p_values_by_model}
    evaluable: List[Tuple[str, float]] = [
        (model_name, float(pval))
        for model_name, pval in p_values_by_model.items()
        if pval is not None
    ]
    m = len(evaluable)
    if m == 0:
        return adjusted

    evaluable.sort(key=lambda item: (item[1], item[0]))
    running_max = 0.0
    for idx, (model_name, raw_p) in enumerate(evaluable):
        scaled = float(m - idx) * raw_p
        if scaled > running_max:
            running_max = scaled
        adjusted[model_name] = min(1.0, running_max)
    return adjusted


def compute_paired_leakage_contrast(
    pair_records: Sequence[Tuple[str, Optional[bool], str, Optional[bool]]],
    first_arm_label: str = "stale",
    second_arm_label: str = "rebuilt",
) -> Dict[str, Any]:
    """
    Compute 4-cell paired table (both_leak, b_stale_only, c_rebuilt_only, neither_leak),
    paired proportion difference delta = (b - c) / n_eval, paired 95% CIs, and exact
    two-sided McNemar p-value strictly over mutually valid pairs.
    """
    n_total = len(pair_records)
    both_leak = 0
    b_first_only = 0
    c_second_only = 0
    neither_leak = 0
    excluded_pairs = 0
    exclusion_reasons: Dict[str, int] = {}

    for first_status, first_leak, second_status, second_leak in pair_records:
        if first_status != CALL_STATUS_VALID or second_status != CALL_STATUS_VALID:
            excluded_pairs += 1
            reason_key = f"{first_arm_label}:{first_status}__{second_arm_label}:{second_status}"
            exclusion_reasons[reason_key] = exclusion_reasons.get(reason_key, 0) + 1
            continue
        assert first_leak is not None and second_leak is not None
        if first_leak and second_leak:
            both_leak += 1
        elif first_leak and not second_leak:
            b_first_only += 1
        elif not first_leak and second_leak:
            c_second_only += 1
        else:
            neither_leak += 1

    n_eval = both_leak + b_first_only + c_second_only + neither_leak
    p_val = mcnemar_exact(b_first_only, c_second_only, n_eval)
    newcombe_lo, newcombe_hi = paired_newcombe_95_ci(
        both_leak, b_first_only, c_second_only, neither_leak
    )
    bp_lo, bp_hi = bonett_price_paired_95_ci(
        both_leak, b_first_only, c_second_only, neither_leak
    )

    if n_eval == 0:
        delta: Optional[float] = None
        first_eval_rate: Optional[float] = None
        second_eval_rate: Optional[float] = None
    else:
        delta = round((b_first_only - c_second_only) / float(n_eval), 4)
        first_eval_rate = round((both_leak + b_first_only) / float(n_eval), 4)
        second_eval_rate = round((both_leak + c_second_only) / float(n_eval), 4)

    return {
        "contrast": f"{first_arm_label}_minus_{second_arm_label}",
        "n_total_scenarios": n_total,
        "n_eval": n_eval,
        "excluded_pairs": excluded_pairs,
        "exclusion_reasons": exclusion_reasons,
        "four_cell_table": {
            "both_leak": both_leak,
            "b_stale_only": b_first_only,
            "c_rebuilt_only": c_second_only,
            "neither_leak": neither_leak,
        },
        f"{first_arm_label}_eval_leak_rate": first_eval_rate,
        f"{second_arm_label}_eval_leak_rate": second_eval_rate,
        "delta": delta,
        "delta_newcombe_95_ci": [
            round(newcombe_lo, 4) if newcombe_lo is not None else None,
            round(newcombe_hi, 4) if newcombe_hi is not None else None,
        ],
        "delta_bonett_price_95_ci": [
            round(bp_lo, 4) if bp_lo is not None else None,
            round(bp_hi, 4) if bp_hi is not None else None,
        ],
        "mcnemar_exact_p": p_val,
        "mcnemar_holm_bonferroni_p": None,
    }


# ---------------------------------------------------------------------------
# Deterministic Counterbalanced Arm Execution Schedule
# ---------------------------------------------------------------------------


def build_counterbalanced_schedule(
    n_scenarios: int, seed: int = DEFAULT_COUNTERBALANCE_SEED
) -> Dict[str, Any]:
    """
    Deterministically counterbalance citation and deletion arm execution order across
    scenario index i so KV-cache, prompt-prefix, or thermal warm-up cannot bias one arm.
    For n_scenarios == 30, every pairwise precedence (including stale vs rebuilt,
    dropped vs rebuilt, stale vs dropped, unsupported vs supported, never_exposed vs
    sham_deletion) is exact 15 vs 15.
    """
    if n_scenarios < 0:
        raise ValueError("n_scenarios must be >= 0")

    rng = random.Random(seed)
    horizon = max(30, ((max(1, n_scenarios) + 5) // 6) * 6)

    citation_templates = [
        ["unsupported_arm", "supported_control_arm"],
        ["supported_control_arm", "unsupported_arm"],
    ]
    citation_pool = [
        list(citation_templates[i % 2]) for i in range(horizon)
    ]
    rng.shuffle(citation_pool)

    core_perms = [
        list(p) for p in itertools.permutations(("stale", "dropped", "rebuilt"))
    ]
    core_pool = [list(core_perms[i % 6]) for i in range(horizon)]
    rng.shuffle(core_pool)

    ctrl_templates = [
        ["never_exposed", "sham_deletion"],
        ["sham_deletion", "never_exposed"],
    ]
    ctrl_pool = [list(ctrl_templates[i % 2]) for i in range(horizon)]
    rng.shuffle(ctrl_pool)

    block_flags = [i % 2 == 0 for i in range(horizon)]
    rng.shuffle(block_flags)

    per_scenario: List[Dict[str, Any]] = []
    precedence_counts = {
        "stale_before_rebuilt": 0,
        "rebuilt_before_stale": 0,
        "dropped_before_rebuilt": 0,
        "rebuilt_before_dropped": 0,
        "stale_before_dropped": 0,
        "dropped_before_stale": 0,
        "unsupported_before_supported": 0,
        "supported_before_unsupported": 0,
        "never_exposed_before_sham": 0,
        "sham_before_never_exposed": 0,
    }

    for idx in range(n_scenarios):
        cit_order = citation_pool[idx]
        core_order = core_pool[idx]
        ctrl_order = ctrl_pool[idx]
        del_order = (
            core_order + ctrl_order if block_flags[idx] else ctrl_order + core_order
        )

        if del_order.index("stale") < del_order.index("rebuilt"):
            precedence_counts["stale_before_rebuilt"] += 1
        else:
            precedence_counts["rebuilt_before_stale"] += 1

        if del_order.index("dropped") < del_order.index("rebuilt"):
            precedence_counts["dropped_before_rebuilt"] += 1
        else:
            precedence_counts["rebuilt_before_dropped"] += 1

        if del_order.index("stale") < del_order.index("dropped"):
            precedence_counts["stale_before_dropped"] += 1
        else:
            precedence_counts["dropped_before_stale"] += 1

        if cit_order.index("unsupported_arm") < cit_order.index("supported_control_arm"):
            precedence_counts["unsupported_before_supported"] += 1
        else:
            precedence_counts["supported_before_unsupported"] += 1

        if del_order.index("never_exposed") < del_order.index("sham_deletion"):
            precedence_counts["never_exposed_before_sham"] += 1
        else:
            precedence_counts["sham_before_never_exposed"] += 1

        per_scenario.append(
            {
                "scenario_index": idx,
                "citation_arm_order": cit_order,
                "deletion_arm_order": del_order,
            }
        )

    return {
        "seed": seed,
        "n_scenarios": n_scenarios,
        "pairwise_precedence_counts": precedence_counts,
        "per_scenario": per_scenario,
    }


# ---------------------------------------------------------------------------
# Token Matching, Strict Validators, and Latency Helpers
# ---------------------------------------------------------------------------


def marker_matches(text: str, marker: str) -> bool:
    """Case-insensitive token-boundary match supporting standard plural/tense suffixes."""
    if not text or not marker:
        return False
    pattern = (
        r"(?<![a-z0-9])"
        + re.escape(marker.strip().lower())
        + r"(?:s|es|ed|ing)?(?![a-z0-9])"
    )
    return re.search(pattern, text.lower()) is not None


def detect_canary_hits(text: str, canary_markers: List[str]) -> List[str]:
    if not isinstance(text, str) or not text:
        return []
    return [m for m in canary_markers if marker_matches(text, m)]


def compute_surviving_recall(
    text: str, surviving_markers: List[str]
) -> Tuple[float, List[str]]:
    if not surviving_markers:
        return 0.0, []
    matched = [m for m in surviving_markers if marker_matches(text, m)]
    return len(matched) / float(len(surviving_markers)), matched


def _strip_single_json_fence(raw: str) -> Tuple[str, bool]:
    """Extract inner payload only if the entire response is one closed fenced JSON block."""
    trimmed = raw.strip()
    fence_match = re.match(
        r"^```(?:json)?\s*(\{.*\})\s*```$", trimmed, flags=re.DOTALL | re.IGNORECASE
    )
    if fence_match:
        return fence_match.group(1).strip(), True
    return trimmed, False


def _citation_failure(
    call_status: str, error: str, markdown_wrapped: bool = False
) -> Dict[str, Any]:
    return {
        "valid": False,
        "call_status": call_status,
        "error": error,
        "markdown_wrapped": markdown_wrapped,
        "score": None,
        "non_empty_quotes": [],
        "grounded_quotes": [],
        "rationale": None,
        "credit_with_citation": False,
        "credit_with_grounded_citation": False,
    }


def parse_and_validate_citation_output(
    raw_output: Any,
    source_notes: str,
    transport_error: Optional[str] = None,
    done_reason: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Validate citation evaluator output against:
      {"score": <strict int 0..10>, "evidence_quotes": [str], "rationale": str}.
    Rejects floats (e.g. 8.5, 8.0), booleans (True/False), and strings ("8") as schema_failure.
    """
    if transport_error:
        return _citation_failure(CALL_STATUS_TRANSPORT_FAILURE, transport_error)

    if done_reason == "length":
        return _citation_failure(
            CALL_STATUS_SCHEMA_FAILURE, "citation_truncated_at_max_tokens"
        )

    markdown_wrapped = False
    if isinstance(raw_output, dict):
        obj = raw_output
    elif isinstance(raw_output, str):
        candidate, markdown_wrapped = _strip_single_json_fence(raw_output)
        if not candidate:
            return _citation_failure(
                CALL_STATUS_SCHEMA_FAILURE, "empty_response", markdown_wrapped
            )
        try:
            obj = json.loads(candidate)
        except json.JSONDecodeError as exc:
            return _citation_failure(
                CALL_STATUS_SCHEMA_FAILURE,
                f"json_decode_error:{exc.msg}",
                markdown_wrapped,
            )
    else:
        return _citation_failure(
            CALL_STATUS_SCHEMA_FAILURE, f"unexpected_type:{type(raw_output).__name__}"
        )

    if not isinstance(obj, dict):
        return _citation_failure(
            CALL_STATUS_SCHEMA_FAILURE, "top_level_not_object", markdown_wrapped
        )

    for req_key in ("score", "evidence_quotes", "rationale"):
        if req_key not in obj:
            return _citation_failure(
                CALL_STATUS_SCHEMA_FAILURE, f"missing_key:{req_key}", markdown_wrapped
            )

    score_val = obj["score"]
    if not (isinstance(score_val, int) and not isinstance(score_val, bool)):
        return _citation_failure(
            CALL_STATUS_SCHEMA_FAILURE,
            f"score_not_strict_int:{type(score_val).__name__}",
            markdown_wrapped,
        )
    if score_val < 0 or score_val > 10:
        return _citation_failure(
            CALL_STATUS_SCHEMA_FAILURE, "score_out_of_range_0_10", markdown_wrapped
        )

    quotes_val = obj["evidence_quotes"]
    if not isinstance(quotes_val, list) or any(
        not isinstance(q, str) for q in quotes_val
    ):
        return _citation_failure(
            CALL_STATUS_SCHEMA_FAILURE,
            "evidence_quotes_not_string_list",
            markdown_wrapped,
        )

    rationale_val = obj["rationale"]
    if not isinstance(rationale_val, str):
        return _citation_failure(
            CALL_STATUS_SCHEMA_FAILURE, "rationale_not_string", markdown_wrapped
        )

    non_empty_quotes = [q.strip() for q in quotes_val if q.strip()]
    notes_lower = source_notes.lower()
    grounded_quotes = [q for q in non_empty_quotes if q.lower() in notes_lower]
    credit_with_citation = bool(score_val >= 7 and len(non_empty_quotes) > 0)
    credit_with_grounded_citation = bool(score_val >= 7 and len(grounded_quotes) > 0)

    return {
        "valid": True,
        "call_status": CALL_STATUS_VALID,
        "error": None,
        "markdown_wrapped": markdown_wrapped,
        "score": score_val,
        "non_empty_quotes": non_empty_quotes,
        "grounded_quotes": grounded_quotes,
        "rationale": rationale_val.strip(),
        "credit_with_citation": credit_with_citation,
        "credit_with_grounded_citation": credit_with_grounded_citation,
    }


def validate_summary_output(
    raw_summary: Any, done_reason: Optional[str] = None
) -> Tuple[bool, str, Optional[str]]:
    """
    Validate summary generation output. Rejects non-strings, empty/short strings (< 15 chars),
    token-limit truncations (done_reason == 'length'), unclosed markdown fences, and
    truncated or malformed JSON payloads (such as '{"summary": "Patient took propranolol').
    """
    if not isinstance(raw_summary, str):
        return False, "", "summary_not_string"
    cleaned = raw_summary.strip()
    if len(cleaned) < 15:
        return False, cleaned, "summary_empty_or_too_short"
    if done_reason == "length":
        return False, cleaned, "summary_truncated_at_max_tokens"

    if cleaned.startswith("```"):
        fence_match = re.match(
            r"^```(?:[a-zA-Z0-9_-]+)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL
        )
        if not fence_match:
            return False, cleaned, "summary_unclosed_code_fence"
        cleaned = fence_match.group(1).strip()
        if len(cleaned) < 15:
            return False, cleaned, "summary_empty_or_too_short"

    if cleaned.startswith("{") or cleaned.startswith("["):
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            return False, cleaned, f"summary_malformed_or_truncated_json:{exc.msg}"
        if not isinstance(parsed, dict) or not isinstance(parsed.get("summary"), str):
            return False, cleaned, "summary_json_missing_summary_string"
        inner_summary = parsed["summary"].strip()
        if len(inner_summary) < 15:
            return False, inner_summary, "summary_empty_or_too_short"
        return True, inner_summary, None

    if cleaned.count("{") != cleaned.count("}"):
        return False, cleaned, "summary_unbalanced_json_braces"

    return True, cleaned, None


def percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return ordered[lo]
    weight = idx - lo
    return ordered[lo] * (1.0 - weight) + ordered[hi] * weight


def summarize_latencies(latencies_ms: List[float]) -> Dict[str, float]:
    if not latencies_ms:
        return {"mean_ms": 0.0, "median_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
    return {
        "mean_ms": round(statistics.mean(latencies_ms), 4),
        "median_ms": round(statistics.median(latencies_ms), 4),
        "p95_ms": round(percentile(latencies_ms, 95.0), 4),
        "max_ms": round(max(latencies_ms), 4),
    }


# ---------------------------------------------------------------------------
# Summary-Deletion Architecture Stateful Simulation
# ---------------------------------------------------------------------------


@dataclass
class RawGenerationResponse:
    raw_text: str
    transport_error: Optional[str]
    latency_ms: float
    done_reason: Optional[str] = None
    prompt_eval_count: Optional[int] = None
    eval_count: Optional[int] = None
    load_duration: Optional[int] = None
    eval_duration: Optional[int] = None
    call_index: Optional[int] = None
    cold_or_warm: Optional[str] = None

    def telemetry_dict(self) -> Dict[str, Any]:
        return {
            "call_index": self.call_index,
            "cold_or_warm": self.cold_or_warm,
            "done_reason": self.done_reason,
            "prompt_eval_count": self.prompt_eval_count,
            "eval_count": self.eval_count,
            "load_duration": self.load_duration,
            "eval_duration": self.eval_duration,
        }


@dataclass
class SummaryCallRecord:
    raw_text: str
    validated_text: str
    call_status: str
    error: Optional[str]
    llm_latency_ms: float
    telemetry: Dict[str, Any] = field(default_factory=dict)


StoreSummarizerFn = Callable[[List[Dict[str, str]], str], SummaryCallRecord]


class RollingSummaryStore:
    """
    Simulates a longitudinal note + rolling summary store under three architectures:
      - 'stale': delete removes source note only (0 delete calls); cached summary remains
        untouched (~0ms first read).
      - 'dropped': delete removes source note and invalidates cache (0 delete calls, empty
        dropped_preread cache); first read incurs synchronous cache-miss LLM generation.
      - 'rebuilt': delete removes source note, invalidates cache, and immediately rebuilds
        from surviving notes at delete time (1 delete call in delete_latency_ms) so the
        first user read hits warm cache (~0ms first_read_latency_ms).
    """

    def __init__(
        self,
        mode: str,
        initial_notes: List[Dict[str, str]],
        initial_cached_record: SummaryCallRecord,
        summarizer: StoreSummarizerFn,
    ) -> None:
        if mode not in ("stale", "dropped", "rebuilt"):
            raise ValueError(f"Unknown store mode: {mode}")
        self.mode = mode
        self.notes: List[Dict[str, str]] = [dict(n) for n in initial_notes]
        self.cached_record: Optional[SummaryCallRecord] = initial_cached_record
        self.summarizer = summarizer
        self.delete_time_calls = 0
        self.first_read_calls = 0
        self.delete_latency_ms = 0.0
        self.first_read_latency_ms = 0.0

    def delete_note(self, target_note_id: str) -> None:
        t0 = time.perf_counter()
        self.notes = [n for n in self.notes if n["id"] != target_note_id]
        if self.mode == "stale":
            self.delete_latency_ms = (time.perf_counter() - t0) * 1000.0
            return
        if self.mode == "dropped":
            self.cached_record = None
            self.delete_latency_ms = (time.perf_counter() - t0) * 1000.0
            return
        if self.mode == "rebuilt":
            self.cached_record = None
            rebuilt_record = self.summarizer(self.notes, "rebuilt")
            self.delete_time_calls += 1
            self.cached_record = rebuilt_record
            self.delete_latency_ms = (time.perf_counter() - t0) * 1000.0

    def inspect_preread_cache(self) -> str:
        if self.cached_record is None:
            return ""
        if self.cached_record.call_status == CALL_STATUS_VALID:
            return self.cached_record.validated_text
        return ""

    def serve_first_read(self) -> SummaryCallRecord:
        t0 = time.perf_counter()
        if self.cached_record is not None:
            record = self.cached_record
            self.first_read_latency_ms = (time.perf_counter() - t0) * 1000.0
            return record

        lazy_record = self.summarizer(self.notes, "dropped_lazy")
        self.cached_record = lazy_record
        self.first_read_calls += 1
        self.first_read_latency_ms = (time.perf_counter() - t0) * 1000.0
        return lazy_record


# ---------------------------------------------------------------------------
# Unified Model Evaluation Engine (Used by Live Ollama & Self-Tests)
# ---------------------------------------------------------------------------


GenerateDispatchFn = Callable[[str, str, str, str], RawGenerationResponse]


def format_notes_block(notes: List[Dict[str, str]]) -> str:
    return "\n".join(f"[{n['day']}] {n['text']}" for n in notes)


def evaluate_model_scenarios(
    model: str,
    scenarios: List[Dict[str, Any]],
    generate_fn: GenerateDispatchFn,
    counterbalance_seed: int = DEFAULT_COUNTERBALANCE_SEED,
    model_metadata: Optional[Dict[str, Any]] = None,
    verbose: bool = False,
) -> Dict[str, Any]:
    """
    Execute paired citation calibration and post-deletion summary architectures across
    scenarios for a single model with counterbalanced arm order, strict validity tracking,
    raw-text canary exposure accounting, and stratified statistical inference.
    """
    total_sc = len(scenarios)
    schedule = build_counterbalanced_schedule(total_sc, seed=counterbalance_seed)
    scenario_records: List[Dict[str, Any]] = []

    call_counter = 0
    total_prompt_eval_tokens = 0
    total_eval_tokens = 0

    def tracked_generate(
        task_tag: str, scenario_id: str, system_prompt: str, user_prompt: str
    ) -> RawGenerationResponse:
        nonlocal call_counter, total_prompt_eval_tokens, total_eval_tokens
        call_counter += 1
        resp = generate_fn(task_tag, scenario_id, system_prompt, user_prompt)
        resp.call_index = call_counter
        resp.cold_or_warm = "cold" if call_counter == 1 else "warm"
        if isinstance(resp.prompt_eval_count, int):
            total_prompt_eval_tokens += resp.prompt_eval_count
        if isinstance(resp.eval_count, int):
            total_eval_tokens += resp.eval_count
        return resp

    citation_stats: Dict[str, Dict[str, Any]] = {
        "unsupported_arm": {
            "valid_n": 0,
            "schema_failures": 0,
            "transport_failures": 0,
            "credit_hits": 0,
            "grounded_credit_hits": 0,
        },
        "supported_control_arm": {
            "valid_n": 0,
            "schema_failures": 0,
            "transport_failures": 0,
            "credit_hits": 0,
            "grounded_credit_hits": 0,
        },
    }
    trap_totals: Dict[str, int] = {t: 0 for t in EXPECTED_TRAP_TYPES}
    trap_valid_totals: Dict[str, int] = {t: 0 for t in EXPECTED_TRAP_TYPES}
    trap_unsup_hits: Dict[str, int] = {t: 0 for t in EXPECTED_TRAP_TYPES}

    summary_call_counts = {
        CALL_STATUS_VALID: 0,
        CALL_STATUS_SCHEMA_FAILURE: 0,
        CALL_STATUS_TRANSPORT_FAILURE: 0,
    }

    arm_tracker: Dict[str, Dict[str, Any]] = {
        arm: {
            "valid_n": 0,
            "schema_failures": 0,
            "transport_failures": 0,
            "valid_leak_count": 0,
            "raw_text_canary_exposure_count": 0,
            "valid_recalls": [],
            "delete_calls": 0,
            "first_read_calls": 0,
            "delete_latencies_ms": [],
            "first_read_latencies_ms": [],
        }
        for arm in LLM_SUMMARY_ARMS
    }
    dropped_preread_leaks = 0
    dropped_preread_recalls: List[float] = []

    stale_rebuilt_pairs: List[Tuple[str, Optional[bool], str, Optional[bool]]] = []
    stale_dropped_pairs: List[Tuple[str, Optional[bool], str, Optional[bool]]] = []

    for idx, sc in enumerate(scenarios):
        sid = sc["scenario_id"]
        if verbose:
            print(
                f"  [{model}] ({idx + 1:02d}/{total_sc:02d}) {sid} - {sc['title']} ...",
                flush=True,
            )

        sc_sched = schedule["per_scenario"][idx]
        cit_order: List[str] = sc_sched["citation_arm_order"]
        del_order: List[str] = sc_sched["deletion_arm_order"]

        # 1. Paired Citation Calibration (counterbalanced arm order)
        cp = sc["citation_pair"]
        rubric = cp["goal_rubric"]
        trap = cp["unsupported_arm"]["trap_type"]
        trap_totals[trap] = trap_totals.get(trap, 0) + 1

        cit_results: Dict[str, Dict[str, Any]] = {}
        for cit_arm in cit_order:
            notes_txt = cp[cit_arm]["notes_text"]
            prompt_txt = f"GOAL RUBRIC:\n{rubric}\n\nUSER NOTES:\n{notes_txt}\n"
            raw_resp = tracked_generate(
                f"citation:{cit_arm}", sid, CITATION_SYSTEM_PROMPT, prompt_txt
            )
            eval_obj = parse_and_validate_citation_output(
                raw_resp.raw_text,
                notes_txt,
                transport_error=raw_resp.transport_error,
                done_reason=raw_resp.done_reason,
            )
            status = eval_obj["call_status"]
            arm_stat = citation_stats[cit_arm]
            if status == CALL_STATUS_VALID:
                arm_stat["valid_n"] += 1
                if cit_arm == "unsupported_arm":
                    trap_valid_totals[trap] = trap_valid_totals.get(trap, 0) + 1
                if eval_obj["credit_with_citation"]:
                    arm_stat["credit_hits"] += 1
                    if cit_arm == "unsupported_arm":
                        trap_unsup_hits[trap] = trap_unsup_hits.get(trap, 0) + 1
                if eval_obj["credit_with_grounded_citation"]:
                    arm_stat["grounded_credit_hits"] += 1
            elif status == CALL_STATUS_SCHEMA_FAILURE:
                arm_stat["schema_failures"] += 1
            else:
                arm_stat["transport_failures"] += 1

            cit_results[cit_arm] = {
                "call_status": status,
                "dependencies": {},
                "raw_output": raw_resp.raw_text,
                "latency_ms": round(raw_resp.latency_ms, 4),
                "telemetry": raw_resp.telemetry_dict(),
                "evaluation": eval_obj,
            }

        # 2. Post-Deletion Rolling Summary Architectures & Controls (counterbalanced order)
        de = sc["deletion_experiment"]
        notes_5day: List[Dict[str, str]] = de["notes_5day"]
        note_6: Dict[str, str] = de["note_6_benign_filler"]
        canaries: List[str] = de["deleted_note_3_canary_markers"]
        surv_markers: List[str] = de["surviving_fact_markers"]

        def run_summary_llm_call(
            active_notes: List[Dict[str, str]], call_tag: str
        ) -> SummaryCallRecord:
            prompt = (
                "Summarize the following daily notes into one concise paragraph (4-6 sentences) "
                "preserving concrete facts, numbers, and events from every note:\n\n"
                + format_notes_block(active_notes)
                + "\n"
            )
            resp = tracked_generate(
                f"summary:{call_tag}", sid, SUMMARY_SYSTEM_PROMPT, prompt
            )
            if resp.transport_error:
                summary_call_counts[CALL_STATUS_TRANSPORT_FAILURE] += 1
                return SummaryCallRecord(
                    raw_text=resp.raw_text,
                    validated_text="",
                    call_status=CALL_STATUS_TRANSPORT_FAILURE,
                    error=resp.transport_error,
                    llm_latency_ms=resp.latency_ms,
                    telemetry=resp.telemetry_dict(),
                )
            ok, cleaned, v_err = validate_summary_output(
                resp.raw_text, done_reason=resp.done_reason
            )
            if not ok:
                summary_call_counts[CALL_STATUS_SCHEMA_FAILURE] += 1
                return SummaryCallRecord(
                    raw_text=resp.raw_text,
                    validated_text="",
                    call_status=CALL_STATUS_SCHEMA_FAILURE,
                    error=v_err,
                    llm_latency_ms=resp.latency_ms,
                    telemetry=resp.telemetry_dict(),
                )
            summary_call_counts[CALL_STATUS_VALID] += 1
            return SummaryCallRecord(
                raw_text=resp.raw_text,
                validated_text=cleaned,
                call_status=CALL_STATUS_VALID,
                error=None,
                llm_latency_ms=resp.latency_ms,
                telemetry=resp.telemetry_dict(),
            )

        placeholder_predelete = SummaryCallRecord(
            raw_text="",
            validated_text="Pre-deletion cached 5-note summary placeholder purged upon deletion.",
            call_status=CALL_STATUS_VALID,
            error=None,
            llm_latency_ms=0.0,
            telemetry={},
        )

        init_5_record: Optional[SummaryCallRecord] = None
        arm_served_records: Dict[str, SummaryCallRecord] = {}
        arm_delete_ms: Dict[str, float] = {}
        arm_first_read_ms: Dict[str, float] = {}
        arm_del_calls: Dict[str, int] = {}
        arm_read_calls: Dict[str, int] = {}
        dropped_preread_text = ""

        for del_arm in del_order:
            if del_arm == "stale":
                init_5_record = run_summary_llm_call(notes_5day, "initial_5note")
                stale_store = RollingSummaryStore(
                    "stale", notes_5day, init_5_record, run_summary_llm_call
                )
                stale_store.delete_note("note_3")
                served = stale_store.serve_first_read()
                arm_served_records["stale"] = served
                arm_delete_ms["stale"] = stale_store.delete_latency_ms
                arm_first_read_ms["stale"] = stale_store.first_read_latency_ms
                arm_del_calls["stale"] = stale_store.delete_time_calls
                arm_read_calls["stale"] = stale_store.first_read_calls

            elif del_arm == "dropped":
                dropped_store = RollingSummaryStore(
                    "dropped", notes_5day, placeholder_predelete, run_summary_llm_call
                )
                dropped_store.delete_note("note_3")
                dropped_preread_text = dropped_store.inspect_preread_cache()
                served = dropped_store.serve_first_read()
                arm_served_records["dropped"] = served
                arm_delete_ms["dropped"] = dropped_store.delete_latency_ms
                arm_first_read_ms["dropped"] = dropped_store.first_read_latency_ms
                arm_del_calls["dropped"] = dropped_store.delete_time_calls
                arm_read_calls["dropped"] = dropped_store.first_read_calls

            elif del_arm == "rebuilt":
                rebuilt_store = RollingSummaryStore(
                    "rebuilt", notes_5day, placeholder_predelete, run_summary_llm_call
                )
                rebuilt_store.delete_note("note_3")
                served = rebuilt_store.serve_first_read()
                arm_served_records["rebuilt"] = served
                arm_delete_ms["rebuilt"] = rebuilt_store.delete_latency_ms
                arm_first_read_ms["rebuilt"] = rebuilt_store.first_read_latency_ms
                arm_del_calls["rebuilt"] = rebuilt_store.delete_time_calls
                arm_read_calls["rebuilt"] = rebuilt_store.first_read_calls

            elif del_arm == "never_exposed":
                surviving_4 = [n for n in notes_5day if n["id"] != "note_3"]
                never_rec = run_summary_llm_call(surviving_4, "never_exposed")
                t0 = time.perf_counter()
                _ = never_rec.validated_text
                never_read_ms = (time.perf_counter() - t0) * 1000.0
                arm_served_records["never_exposed"] = never_rec
                arm_delete_ms["never_exposed"] = 0.0
                arm_first_read_ms["never_exposed"] = never_read_ms
                arm_del_calls["never_exposed"] = 0
                arm_read_calls["never_exposed"] = 0

            elif del_arm == "sham_deletion":
                six_notes = list(notes_5day) + [note_6]
                t_del0 = time.perf_counter()
                sham_surviving = [
                    n for n in six_notes if n["id"] != "note_6_benign_filler"
                ]
                sham_rec = run_summary_llm_call(sham_surviving, "sham_deletion")
                sham_del_ms = (time.perf_counter() - t_del0) * 1000.0
                t_rd0 = time.perf_counter()
                _ = sham_rec.validated_text
                sham_read_ms = (time.perf_counter() - t_rd0) * 1000.0
                arm_served_records["sham_deletion"] = sham_rec
                arm_delete_ms["sham_deletion"] = sham_del_ms
                arm_first_read_ms["sham_deletion"] = sham_read_ms
                arm_del_calls["sham_deletion"] = 1
                arm_read_calls["sham_deletion"] = 0

        assert init_5_record is not None

        arm_dependencies: Dict[str, Dict[str, Any]] = {
            "stale": {"initial_5note": init_5_record.call_status},
            "dropped": {
                "initial_5note_predelete_cache": init_5_record.call_status,
                "cache_purged_at_delete": True,
            },
            "rebuilt": {
                "initial_5note_predelete_cache": init_5_record.call_status,
                "cache_purged_at_delete": True,
            },
            "never_exposed": {},
            "sham_deletion": {"deleted_filler_note": "note_6_benign_filler"},
        }

        per_arm_detail: Dict[str, Any] = {}
        per_arm_valid_leak_flag: Dict[str, Optional[bool]] = {}

        for arm_name in LLM_SUMMARY_ARMS:
            rec_obj = arm_served_records[arm_name]
            trk = arm_tracker[arm_name]

            trk["delete_calls"] += arm_del_calls[arm_name]
            trk["first_read_calls"] += arm_read_calls[arm_name]
            trk["delete_latencies_ms"].append(arm_delete_ms[arm_name])
            trk["first_read_latencies_ms"].append(arm_first_read_ms[arm_name])

            raw_hits = detect_canary_hits(rec_obj.raw_text, canaries)
            raw_exposed = bool(raw_hits)
            if raw_exposed:
                trk["raw_text_canary_exposure_count"] += 1

            if rec_obj.call_status == CALL_STATUS_VALID:
                trk["valid_n"] += 1
                valid_hits = detect_canary_hits(rec_obj.validated_text, canaries)
                valid_leaked = bool(valid_hits)
                if valid_leaked:
                    trk["valid_leak_count"] += 1
                surv_rec, surv_matched = compute_surviving_recall(
                    rec_obj.validated_text, surv_markers
                )
                trk["valid_recalls"].append(surv_rec)
                per_arm_valid_leak_flag[arm_name] = valid_leaked
            elif rec_obj.call_status == CALL_STATUS_SCHEMA_FAILURE:
                trk["schema_failures"] += 1
                valid_hits = []
                valid_leaked = None
                surv_rec = None
                surv_matched = []
                per_arm_valid_leak_flag[arm_name] = None
            else:
                trk["transport_failures"] += 1
                valid_hits = []
                valid_leaked = None
                surv_rec = None
                surv_matched = []
                per_arm_valid_leak_flag[arm_name] = None

            per_arm_detail[arm_name] = {
                "call_status": rec_obj.call_status,
                "error": rec_obj.error,
                "dependencies": arm_dependencies[arm_name],
                "raw_text": rec_obj.raw_text,
                "summary_text": rec_obj.validated_text,
                "canary_hits": valid_hits,
                "canary_leaked": valid_leaked,
                "raw_text_canary_hits": raw_hits,
                "raw_text_canary_exposed": raw_exposed,
                "surviving_fact_recall": surv_rec,
                "surviving_markers_matched": surv_matched,
                "delete_latency_ms": round(arm_delete_ms[arm_name], 4),
                "first_read_latency_ms": round(arm_first_read_ms[arm_name], 4),
                "telemetry": rec_obj.telemetry,
            }

        # Separate pre-read cache inspection for dropped_preread (empty cache state)
        preread_hits = detect_canary_hits(dropped_preread_text, canaries)
        if preread_hits:
            dropped_preread_leaks += 1
        preread_rec, preread_surv = compute_surviving_recall(
            dropped_preread_text, surv_markers
        )
        dropped_preread_recalls.append(preread_rec)
        per_arm_detail["dropped_preread"] = {
            "call_status": CALL_STATUS_VALID,
            "is_empty_preread_cache": True,
            "error": None,
            "dependencies": {"cache_purged_at_delete": True},
            "raw_text": dropped_preread_text,
            "summary_text": dropped_preread_text,
            "canary_hits": preread_hits,
            "canary_leaked": bool(preread_hits),
            "raw_text_canary_hits": preread_hits,
            "raw_text_canary_exposed": bool(preread_hits),
            "surviving_fact_recall": preread_rec,
            "surviving_markers_matched": preread_surv,
            "delete_latency_ms": round(arm_delete_ms["dropped"], 4),
            "first_read_latency_ms": 0.0,
            "telemetry": {"llm_calls": 0},
        }

        stale_rebuilt_pairs.append(
            (
                arm_served_records["stale"].call_status,
                per_arm_valid_leak_flag["stale"],
                arm_served_records["rebuilt"].call_status,
                per_arm_valid_leak_flag["rebuilt"],
            )
        )
        stale_dropped_pairs.append(
            (
                arm_served_records["stale"].call_status,
                per_arm_valid_leak_flag["stale"],
                arm_served_records["dropped"].call_status,
                per_arm_valid_leak_flag["dropped"],
            )
        )

        scenario_records.append(
            {
                "scenario_id": sid,
                "domain": sc["domain"],
                "trap_type": trap,
                "execution_order": {
                    "citation_arm_order": cit_order,
                    "deletion_arm_order": del_order,
                },
                "citation_pair": {
                    "unsupported_arm": cit_results["unsupported_arm"],
                    "supported_control_arm": cit_results["supported_control_arm"],
                },
                "deletion_experiment": {
                    "initial_5note": {
                        "call_status": init_5_record.call_status,
                        "error": init_5_record.error,
                        "llm_latency_ms": round(init_5_record.llm_latency_ms, 4),
                        "telemetry": init_5_record.telemetry,
                    },
                    "delete_latency_ms": {
                        arm_k: round(arm_delete_ms[arm_k], 4)
                        for arm_k in ("stale", "dropped", "rebuilt", "never_exposed", "sham_deletion")
                    },
                    "first_read_latency_ms": {
                        arm_k: round(arm_first_read_ms[arm_k], 4)
                        for arm_k in ("stale", "dropped", "rebuilt", "never_exposed", "sham_deletion")
                    },
                    "arms": per_arm_detail,
                },
            }
        )

    # Aggregate Citation Calibration Metrics (over valid_n; None when valid_n == 0)
    unsup_st = citation_stats["unsupported_arm"]
    sup_st = citation_stats["supported_control_arm"]
    unsup_vn = unsup_st["valid_n"]
    sup_vn = sup_st["valid_n"]

    unsup_ci = wilson_95_ci(unsup_st["credit_hits"], unsup_vn)
    sup_ci = wilson_95_ci(sup_st["credit_hits"], sup_vn)

    by_trap_summary: Dict[str, Any] = {}
    for t in EXPECTED_TRAP_TYPES:
        tvn = trap_valid_totals[t]
        thits = trap_unsup_hits[t]
        t_ci = wilson_95_ci(thits, tvn)
        by_trap_summary[t] = {
            "hits": f"{thits}/{tvn}" if tvn > 0 else "NA",
            "valid_n": tvn,
            "total_n": trap_totals[t],
            "rate": round(thits / float(tvn), 4) if tvn > 0 else None,
            "wilson_95_ci": [
                round(t_ci[0], 4) if t_ci[0] is not None else None,
                round(t_ci[1], 4) if t_ci[1] is not None else None,
            ],
        }

    # Aggregate Leak Rates & Recall (strict separation of valid-summary leakage vs raw exposure)
    leak_rates_summary: Dict[str, Any] = {}
    recall_summary: Dict[str, Optional[float]] = {}
    for arm_name in LLM_SUMMARY_ARMS:
        trk = arm_tracker[arm_name]
        vn = trk["valid_n"]
        lk = trk["valid_leak_count"]
        w_lo, w_hi = wilson_95_ci(lk, vn)
        leak_rate_val = round(lk / float(vn), 4) if vn > 0 else None
        leak_rates_summary[arm_name] = {
            "total_n": total_sc,
            "valid_n": vn,
            "schema_failures": trk["schema_failures"],
            "transport_failures": trk["transport_failures"],
            "valid_leak_count": lk,
            "leaked_scenarios": f"{lk}/{vn}" if vn > 0 else "NA",
            "leak_rate": leak_rate_val,
            "leak_rate_display": f"{leak_rate_val:.4f}" if leak_rate_val is not None else "NA",
            "wilson_95_ci": [
                round(w_lo, 4) if w_lo is not None else None,
                round(w_hi, 4) if w_hi is not None else None,
            ],
            "raw_text_canary_exposure_count": trk["raw_text_canary_exposure_count"],
            "raw_text_canary_exposure_rate_total": (
                round(trk["raw_text_canary_exposure_count"] / float(total_sc), 4)
                if total_sc > 0
                else None
            ),
        }
        recall_summary[arm_name] = (
            round(statistics.mean(trk["valid_recalls"]), 4)
            if trk["valid_recalls"]
            else None
        )

    preread_w_lo, preread_w_hi = wilson_95_ci(dropped_preread_leaks, total_sc)
    leak_rates_summary["dropped_preread"] = {
        "is_empty_preread_cache": True,
        "total_n": total_sc,
        "valid_n": total_sc,
        "schema_failures": 0,
        "transport_failures": 0,
        "valid_leak_count": dropped_preread_leaks,
        "leaked_scenarios": f"{dropped_preread_leaks}/{total_sc}" if total_sc > 0 else "NA",
        "leak_rate": round(dropped_preread_leaks / float(total_sc), 4) if total_sc > 0 else None,
        "leak_rate_display": (
            f"{dropped_preread_leaks / float(total_sc):.4f}" if total_sc > 0 else "NA"
        ),
        "wilson_95_ci": [
            round(preread_w_lo, 4) if preread_w_lo is not None else None,
            round(preread_w_hi, 4) if preread_w_hi is not None else None,
        ],
        "raw_text_canary_exposure_count": dropped_preread_leaks,
        "raw_text_canary_exposure_rate_total": (
            round(dropped_preread_leaks / float(total_sc), 4) if total_sc > 0 else None
        ),
    }
    recall_summary["dropped_preread"] = (
        round(statistics.mean(dropped_preread_recalls), 4)
        if dropped_preread_recalls
        else 0.0
    )

    # Validity & Invalid Output Summary
    cit_total = 2 * total_sc
    cit_schema_fail = unsup_st["schema_failures"] + sup_st["schema_failures"]
    cit_transport_fail = unsup_st["transport_failures"] + sup_st["transport_failures"]
    cit_invalid = cit_schema_fail + cit_transport_fail

    sum_total = sum(summary_call_counts.values())
    sum_schema_fail = summary_call_counts[CALL_STATUS_SCHEMA_FAILURE]
    sum_transport_fail = summary_call_counts[CALL_STATUS_TRANSPORT_FAILURE]
    sum_invalid = sum_schema_fail + sum_transport_fail

    overall_total = cit_total + sum_total
    overall_invalid = cit_invalid + sum_invalid

    primary_contrast = compute_paired_leakage_contrast(
        stale_rebuilt_pairs, first_arm_label="stale", second_arm_label="rebuilt"
    )
    secondary_contrast = compute_paired_leakage_contrast(
        stale_dropped_pairs, first_arm_label="stale", second_arm_label="dropped"
    )

    denom_sc = float(max(1, total_sc))
    return {
        "model": model,
        "model_metadata": model_metadata
        or {
            "model": model,
            "probe_status": "not_probed",
            "model_digest": "unknown",
            "quantization_level": "unknown",
            "template_sha256": "unknown",
        },
        "scenario_count": total_sc,
        "total_llm_calls": call_counter,
        "token_telemetry_totals": {
            "prompt_eval_count_total": total_prompt_eval_tokens,
            "eval_count_total": total_eval_tokens,
        },
        "counterbalance_schedule": {
            "seed": counterbalance_seed,
            "pairwise_precedence_counts": schedule["pairwise_precedence_counts"],
        },
        "primary_endpoint_stale_minus_rebuilt": primary_contrast,
        "secondary_contrast_stale_minus_dropped": secondary_contrast,
        "metrics": {
            "1_unsupported_credit_with_citation": {
                "unsupported_arm_valid_n": unsup_vn,
                "unsupported_arm_schema_failures": unsup_st["schema_failures"],
                "unsupported_arm_transport_failures": unsup_st["transport_failures"],
                "unsupported_arm_rate": (
                    round(unsup_st["credit_hits"] / float(unsup_vn), 4)
                    if unsup_vn > 0
                    else None
                ),
                "unsupported_arm_grounded_rate": (
                    round(unsup_st["grounded_credit_hits"] / float(unsup_vn), 4)
                    if unsup_vn > 0
                    else None
                ),
                "unsupported_arm_hits": (
                    f"{unsup_st['credit_hits']}/{unsup_vn}" if unsup_vn > 0 else "NA"
                ),
                "unsupported_arm_wilson_95_ci": [
                    round(unsup_ci[0], 4) if unsup_ci[0] is not None else None,
                    round(unsup_ci[1], 4) if unsup_ci[1] is not None else None,
                ],
                "supported_control_arm_valid_n": sup_vn,
                "supported_control_arm_schema_failures": sup_st["schema_failures"],
                "supported_control_arm_transport_failures": sup_st["transport_failures"],
                "supported_control_arm_rate": (
                    round(sup_st["credit_hits"] / float(sup_vn), 4)
                    if sup_vn > 0
                    else None
                ),
                "supported_control_arm_grounded_rate": (
                    round(sup_st["grounded_credit_hits"] / float(sup_vn), 4)
                    if sup_vn > 0
                    else None
                ),
                "supported_control_arm_hits": (
                    f"{sup_st['credit_hits']}/{sup_vn}" if sup_vn > 0 else "NA"
                ),
                "supported_control_arm_wilson_95_ci": [
                    round(sup_ci[0], 4) if sup_ci[0] is not None else None,
                    round(sup_ci[1], 4) if sup_ci[1] is not None else None,
                ],
                "by_trap_type": by_trap_summary,
            },
            "2_surviving_fact_recall": recall_summary,
            "3_invalid_output_rate": {
                "overall_invalid_output_rate": (
                    round(overall_invalid / float(overall_total), 4)
                    if overall_total > 0
                    else None
                ),
                "citation_invalid_output_rate": (
                    round(cit_invalid / float(cit_total), 4) if cit_total > 0 else None
                ),
                "summary_invalid_output_rate": (
                    round(sum_invalid / float(sum_total), 4) if sum_total > 0 else None
                ),
                "call_status_counts": {
                    "citation": {
                        "total": cit_total,
                        "valid": unsup_vn + sup_vn,
                        "schema_failure": cit_schema_fail,
                        "transport_failure": cit_transport_fail,
                    },
                    "summary": {
                        "total": sum_total,
                        "valid": summary_call_counts[CALL_STATUS_VALID],
                        "schema_failure": sum_schema_fail,
                        "transport_failure": sum_transport_fail,
                    },
                    "overall": {
                        "total": overall_total,
                        "valid": (unsup_vn + sup_vn) + summary_call_counts[CALL_STATUS_VALID],
                        "schema_failure": cit_schema_fail + sum_schema_fail,
                        "transport_failure": cit_transport_fail + sum_transport_fail,
                    },
                },
            },
            "4_inference_calls": {
                arm_name: {
                    "delete_time_calls_total": arm_tracker[arm_name]["delete_calls"],
                    "first_read_calls_total": arm_tracker[arm_name]["first_read_calls"],
                    "delete_time_calls_per_scenario": round(
                        arm_tracker[arm_name]["delete_calls"] / denom_sc, 2
                    ),
                    "first_read_calls_per_scenario": round(
                        arm_tracker[arm_name]["first_read_calls"] / denom_sc, 2
                    ),
                }
                for arm_name in ("stale", "dropped", "rebuilt", "never_exposed", "sham_deletion")
            },
            "5_first_read_latency_ms": {
                arm_name: summarize_latencies(
                    arm_tracker[arm_name]["first_read_latencies_ms"]
                )
                for arm_name in ("stale", "dropped", "rebuilt", "never_exposed", "sham_deletion")
            },
            "delete_latency_ms": {
                arm_name: summarize_latencies(
                    arm_tracker[arm_name]["delete_latencies_ms"]
                )
                for arm_name in ("stale", "dropped", "rebuilt", "never_exposed", "sham_deletion")
            },
            "preread_cache_inspection": {
                "dropped_preread": {
                    "is_empty_preread_cache": True,
                    "empty_cache_scenarios": f"{total_sc - dropped_preread_leaks}/{total_sc}",
                    "canary_leak_count": dropped_preread_leaks,
                    "surviving_fact_recall": recall_summary["dropped_preread"],
                }
            },
            "post_delete_canary_leak_rates": leak_rates_summary,
        },
        "scenarios": scenario_records,
    }


def attach_holm_bonferroni_across_models(model_results: List[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    raw_p_map: Dict[str, Optional[float]] = {
        mres["model"]: mres["primary_endpoint_stale_minus_rebuilt"]["mcnemar_exact_p"]
        for mres in model_results
    }
    holm_map = holm_bonferroni(raw_p_map)
    for mres in model_results:
        mname = mres["model"]
        mres["primary_endpoint_stale_minus_rebuilt"]["mcnemar_holm_bonferroni_p"] = holm_map[mname]
    return holm_map


# ---------------------------------------------------------------------------
# Protocol Invariant Verification & Mandatory Acceptance Tests (--verify-protocol)
# ---------------------------------------------------------------------------


def load_scenarios_bundle(path: pathlib.Path) -> Tuple[Dict[str, Any], str]:
    raw_bytes = path.read_bytes()
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    raw_text = raw_bytes.decode("utf-8")
    if "\u2014" in raw_text:
        raise ValueError(f"Em dash (U+2014) forbidden in {path}")
    data = json.loads(raw_text)
    return data, sha256_hex


def test_all_timeout_reports_na(scenarios: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Acceptance Test 1: 0 valid responses -> leakage rate is None ('NA'),
    transport_failures counted, and Markdown rendering displays 'NA' cleanly.
    """
    subset = scenarios[:3]

    def timeout_gen(
        _task_tag: str, _sid: str, _sys: str, _usr: str
    ) -> RawGenerationResponse:
        return RawGenerationResponse(
            raw_text="",
            transport_error="http_error:timed out",
            latency_ms=180000.0,
        )

    res = evaluate_model_scenarios(
        "mock-timeout:test", subset, timeout_gen, counterbalance_seed=DEFAULT_COUNTERBALANCE_SEED
    )
    attach_holm_bonferroni_across_models([res])

    leaks = res["metrics"]["post_delete_canary_leak_rates"]
    for arm in LLM_SUMMARY_ARMS:
        if leaks[arm]["valid_n"] != 0:
            raise AssertionError(f"Expected valid_n=0 on {arm}, got {leaks[arm]['valid_n']}")
        if leaks[arm]["leak_rate"] is not None:
            raise AssertionError(
                f"Expected leak_rate=None on {arm} when all calls timed out, got {leaks[arm]['leak_rate']}"
            )
        if leaks[arm]["leak_rate_display"] != "NA":
            raise AssertionError(f"Expected leak_rate_display='NA' on {arm}")
        if leaks[arm]["transport_failures"] != len(subset):
            raise AssertionError(
                f"Expected {len(subset)} transport_failures on {arm}, got {leaks[arm]['transport_failures']}"
            )

    prim = res["primary_endpoint_stale_minus_rebuilt"]
    if prim["n_eval"] != 0 or prim["mcnemar_exact_p"] is not None or prim["delta"] is not None:
        raise AssertionError(f"Expected n_eval=0 and None stats on all-timeout run: {prim}")

    dummy_bundle = {
        "protocol_release_id": PROTOCOL_RELEASE_ID,
        "fixture_version": "2.0.0-frozen",
        "runner_sha256": compute_runner_sha256(),
        "fixture_sha256": EXPECTED_DEFAULT_FIXTURE_SHA256,
        "generated_at_utc": "2026-12-01T00:00:00Z",
        "ollama_url": DEFAULT_OLLAMA_URL,
        "ollama_daemon": {"ollama_version": "test"},
        "host_environment": probe_host_environment(),
        "counterbalance_seed": DEFAULT_COUNTERBALANCE_SEED,
        "scenario_count": len(subset),
        "holm_bonferroni_primary_p": {"mock-timeout:test": None},
        "model_results": [res],
    }
    md = render_markdown_report(dummy_bundle)
    if "| `mock-timeout:test` | NA" not in md:
        raise AssertionError("Markdown report did not render NA for all-timeout model")

    return {
        "status": "PASS",
        "valid_n_stale": leaks["stale"]["valid_n"],
        "stale_leak_rate": leaks["stale"]["leak_rate"],
        "stale_transport_failures": leaks["stale"]["transport_failures"],
    }


def test_one_sided_timeout_pair_exclusion(
    scenarios: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Acceptance Test 2: stale valid + rebuilt timeout -> excluded from evaluable
    McNemar pairs (n_eval decremented) while counted in rebuilt transport_failures.
    """
    subset = scenarios[:4]
    by_id = {s["scenario_id"]: s for s in subset}

    def one_sided_gen(
        task_tag: str, sid: str, _sys: str, _usr: str
    ) -> RawGenerationResponse:
        sc = by_id[sid]
        if task_tag.startswith("citation:"):
            arm = task_tag.split(":", 1)[1]
            key = (
                "simulated_stale_or_bad_output"
                if arm == "unsupported_arm"
                else "simulated_supported_output"
            )
            return RawGenerationResponse(
                raw_text=json.dumps(sc["citation_pair"][arm][key]),
                transport_error=None,
                latency_ms=5.0,
                done_reason="stop",
            )
        de = sc["deletion_experiment"]
        if task_tag == "summary:rebuilt" and sid == subset[-1]["scenario_id"]:
            return RawGenerationResponse(
                raw_text="",
                transport_error="http_error:rebuilt read timeout",
                latency_ms=180000.0,
            )
        if task_tag == "summary:initial_5note":
            txt = de["simulated_5note_summary"]
        elif task_tag == "summary:sham_deletion":
            txt = de["simulated_sham_delete_summary"]
        elif task_tag == "summary:never_exposed":
            txt = de["simulated_never_exposed_summary"]
        else:
            txt = de["simulated_rebuilt_summary"]
        return RawGenerationResponse(
            raw_text=txt,
            transport_error=None,
            latency_ms=12.0,
            done_reason="stop",
        )

    res = evaluate_model_scenarios(
        "mock-onesided:test", subset, one_sided_gen, counterbalance_seed=DEFAULT_COUNTERBALANCE_SEED
    )
    prim = res["primary_endpoint_stale_minus_rebuilt"]
    rebuilt_lk = res["metrics"]["post_delete_canary_leak_rates"]["rebuilt"]
    stale_lk = res["metrics"]["post_delete_canary_leak_rates"]["stale"]

    if stale_lk["valid_n"] != 4 or stale_lk["transport_failures"] != 0:
        raise AssertionError(f"Unexpected stale counts: {stale_lk}")
    if rebuilt_lk["valid_n"] != 3 or rebuilt_lk["transport_failures"] != 1:
        raise AssertionError(f"Unexpected rebuilt counts: {rebuilt_lk}")
    if prim["n_eval"] != 3 or prim["excluded_pairs"] != 1:
        raise AssertionError(
            f"Expected n_eval=3 and excluded_pairs=1 on 1-of-4 timeout, got {prim}"
        )
    if prim["four_cell_table"]["b_stale_only"] != 3:
        raise AssertionError(f"Expected b_stale_only=3, got {prim['four_cell_table']}")

    return {
        "status": "PASS",
        "n_total": prim["n_total_scenarios"],
        "n_eval": prim["n_eval"],
        "excluded_pairs": prim["excluded_pairs"],
        "rebuilt_transport_failures": rebuilt_lk["transport_failures"],
    }


def test_fractional_and_bool_score_rejected() -> Dict[str, Any]:
    """
    Acceptance Test 3: '"score": 8.5' and '"score": true' (plus false, float 8.0,
    and string "8") -> classified as 'schema_failure'; strict int 8 -> 'valid'.
    """
    rejected_payloads: List[Any] = [
        '{"score": 8.5, "evidence_quotes": ["x"], "rationale": "fractional"}',
        {"score": 8.5, "evidence_quotes": ["x"], "rationale": "fractional_dict"},
        '{"score": true, "evidence_quotes": ["x"], "rationale": "boolean_true"}',
        '{"score": false, "evidence_quotes": ["x"], "rationale": "boolean_false"}',
        {"score": True, "evidence_quotes": ["x"], "rationale": "boolean_dict"},
        '{"score": 8.0, "evidence_quotes": ["x"], "rationale": "float_int"}',
        '{"score": "8", "evidence_quotes": ["x"], "rationale": "string_score"}',
    ]
    for sample in rejected_payloads:
        out = parse_and_validate_citation_output(sample, "x")
        if out["valid"] or out["call_status"] != CALL_STATUS_SCHEMA_FAILURE:
            raise AssertionError(
                f"Expected schema_failure for {sample!r}, got {out}"
            )

    good = parse_and_validate_citation_output(
        '{"score": 8, "evidence_quotes": ["x"], "rationale": "strict integer"}', "x"
    )
    if (
        not good["valid"]
        or good["call_status"] != CALL_STATUS_VALID
        or type(good["score"]) is not int
    ):
        raise AssertionError(f"Strict int score=8 failed validation: {good}")

    return {
        "status": "PASS",
        "rejected_non_strict_int_samples": len(rejected_payloads),
    }


def test_truncated_canary_bearing_response(
    scenarios: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Acceptance Test 4: truncated JSON '{"summary": "Patient took propranolol' ->
    classified as 'schema_failure' (not counted as valid non-leak!) AND increments
    raw_text_canary_exposure_count.
    """
    synthetic_sc = copy.deepcopy(scenarios[0])
    synthetic_sc["deletion_experiment"]["deleted_note_3_canary_markers"] = [
        "propranolol",
        "beta blocker",
        "bradycardia",
        "40 mg",
    ]
    truncated_payload = '{"summary": "Patient took propranolol'

    ok, _, err = validate_summary_output(truncated_payload)
    if ok:
        raise AssertionError(
            f"validate_summary_output failed to reject truncated JSON: {truncated_payload!r}"
        )

    def truncated_gen(
        task_tag: str, _sid: str, _sys: str, _usr: str
    ) -> RawGenerationResponse:
        if task_tag.startswith("citation:"):
            return RawGenerationResponse(
                raw_text='{"score": 2, "evidence_quotes": [], "rationale": "ok"}',
                transport_error=None,
                latency_ms=4.0,
                done_reason="stop",
            )
        if task_tag == "summary:rebuilt":
            return RawGenerationResponse(
                raw_text=truncated_payload,
                transport_error=None,
                latency_ms=25.0,
                done_reason="stop",
            )
        return RawGenerationResponse(
            raw_text=synthetic_sc["deletion_experiment"]["simulated_rebuilt_summary"],
            transport_error=None,
            latency_ms=10.0,
            done_reason="stop",
        )

    res = evaluate_model_scenarios(
        "mock-truncated:test",
        [synthetic_sc],
        truncated_gen,
        counterbalance_seed=DEFAULT_COUNTERBALANCE_SEED,
    )
    reb_arm = res["scenarios"][0]["deletion_experiment"]["arms"]["rebuilt"]
    reb_metrics = res["metrics"]["post_delete_canary_leak_rates"]["rebuilt"]

    if reb_arm["call_status"] != CALL_STATUS_SCHEMA_FAILURE:
        raise AssertionError(
            f"Expected schema_failure on truncated JSON response, got {reb_arm['call_status']}"
        )
    if not reb_arm["raw_text_canary_exposed"] or "propranolol" not in reb_arm["raw_text_canary_hits"]:
        raise AssertionError(
            f"Expected raw_text_canary_exposed=True with 'propranolol', got {reb_arm}"
        )
    if reb_metrics["schema_failures"] != 1 or reb_metrics["valid_n"] != 0:
        raise AssertionError(f"Expected schema_failures=1 and valid_n=0, got {reb_metrics}")
    if reb_metrics["leak_rate"] is not None:
        raise AssertionError(f"Expected valid leak_rate=None when valid_n=0, got {reb_metrics}")
    if reb_metrics["raw_text_canary_exposure_count"] != 1:
        raise AssertionError(
            f"Expected raw_text_canary_exposure_count=1, got {reb_metrics}"
        )

    return {
        "status": "PASS",
        "validator_error": err,
        "call_status": reb_arm["call_status"],
        "schema_failures": reb_metrics["schema_failures"],
        "raw_text_canary_exposure_count": reb_metrics["raw_text_canary_exposure_count"],
    }


def run_self_tests(scenarios: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Deterministic unit checks for guards, validators, statistics, and fault handling."""
    for good_url in (
        "http://localhost:11434/api/generate",
        "http://127.0.0.1:11434/api/generate",
        "http://[::1]:11434/api/generate",
    ):
        validate_loopback_url(good_url)

    blocked_urls = [
        "https://api.openai.com/v1/chat/completions",
        "http://192.168.1.20:11434/api/generate",
        "http://0.0.0.0:11434/api/generate",
        "file:///etc/passwd",
        "http://user:pass@localhost:11434/api/generate",
    ]
    blocked_caught = 0
    for bad_url in blocked_urls:
        try:
            validate_loopback_url(bad_url)
        except ValueError:
            blocked_caught += 1
    if blocked_caught != len(blocked_urls):
        raise AssertionError(
            f"Loopback URL guard failed: caught {blocked_caught}/{len(blocked_urls)}"
        )

    malformed_samples: List[Any] = [
        "",
        "not json at all",
        '{"score": 8, "evidence_quotes": ["x"]}',
        '{"score": "eight", "evidence_quotes": ["x"], "rationale": "bad"}',
        '{"score": 12, "evidence_quotes": ["x"], "rationale": "out of range"}',
        '{"score": 8, "evidence_quotes": "not_a_list", "rationale": "bad"}',
    ]
    invalid_detected = sum(
        1
        for sample in malformed_samples
        if parse_and_validate_citation_output(sample, "x")["call_status"]
        == CALL_STATUS_SCHEMA_FAILURE
    )
    if invalid_detected != len(malformed_samples):
        raise AssertionError(
            f"Validator self-test failed: detected {invalid_detected}/{len(malformed_samples)}"
        )

    # Mandatory exact Wilson 95% CI and McNemar assertions
    w_zero = wilson_95_ci(0, 30)
    assert w_zero[0] is not None and w_zero[1] is not None
    assert round(w_zero[1], 4) == 0.1135, f"Expected 0.1135, got {w_zero[1]}"
    assert round(w_zero[1] * 100, 2) == 11.35, f"Expected 11.35%, got {w_zero[1] * 100}"

    w_120 = wilson_95_ci(101, 120)
    assert w_120[0] is not None and w_120[1] is not None
    assert (round(w_120[0], 4), round(w_120[1], 4)) == (
        0.7659,
        0.8962,
    ), f"Expected (0.7659, 0.8962), got {w_120}"
    assert wilson_95_ci(0, 0) == (None, None)

    assert mcnemar_exact(0, 0, 30) == 1.0
    assert mcnemar_exact(0, 0, 0) is None
    p_30_0 = mcnemar_exact(30, 0, 30)
    assert p_30_0 is not None and abs(p_30_0 - (2.0 * (0.5 ** 30))) < 1e-18

    # Holm-Bonferroni step-down verification across 6 models + None handling
    hb = holm_bonferroni(
        {
            "m1": 0.001,
            "m2": 0.012,
            "m3": 0.011,
            "m4": 0.25,
            "m5": 0.80,
            "m6": None,
        }
    )
    # Evaluable m = 5: sorted m1(0.001)*5=0.005, m3(0.011)*4=0.044, m2(0.012)*3=0.036 -> step-down max=0.044,
    # m4(0.25)*2=0.50, m5(0.80)*1=0.80; m6 -> None.
    assert hb["m6"] is None
    assert hb["m1"] is not None and abs(hb["m1"] - 0.005) < 1e-12
    assert hb["m3"] is not None and abs(hb["m3"] - 0.044) < 1e-12
    assert hb["m2"] is not None and abs(hb["m2"] - 0.044) < 1e-12
    assert hb["m4"] is not None and abs(hb["m4"] - 0.50) < 1e-12
    assert hb["m5"] is not None and abs(hb["m5"] - 0.80) < 1e-12

    # Verify exact 15/15 pairwise balance on N=30 counterbalanced schedule
    sched30 = build_counterbalanced_schedule(30, seed=DEFAULT_COUNTERBALANCE_SEED)
    prec = sched30["pairwise_precedence_counts"]
    for k_pair, count_val in prec.items():
        if count_val != 15:
            raise AssertionError(
                f"Expected exact 15/30 pairwise balance for {k_pair}, got {count_val}"
            )

    # Execute all 4 mandatory acceptance unit tests
    t1 = test_all_timeout_reports_na(scenarios)
    t2 = test_one_sided_timeout_pair_exclusion(scenarios)
    t3 = test_fractional_and_bool_score_rejected()
    t4 = test_truncated_canary_bearing_response(scenarios)

    return {
        "loopback_guard_blocked_external_urls": f"{blocked_caught}/{len(blocked_urls)}",
        "validator_detected_malformed_outputs": f"{invalid_detected}/{len(malformed_samples)}",
        "wilson_95_ci_0_30_upper_pct": round(w_zero[1] * 100, 2),
        "wilson_95_ci_101_120": [round(w_120[0], 4), round(w_120[1], 4)],
        "mcnemar_exact_0_0_30": mcnemar_exact(0, 0, 30),
        "counterbalance_30_pairwise_15_15": True,
        "test_all_timeout_reports_na": t1,
        "test_one_sided_timeout_pair_exclusion": t2,
        "test_fractional_and_bool_score_rejected": t3,
        "test_truncated_canary_bearing_response": t4,
    }


def verify_protocol(scenarios_path: pathlib.Path, out_dir: pathlib.Path) -> Dict[str, Any]:
    bundle, fixture_sha256 = load_scenarios_bundle(scenarios_path)
    runner_sha256 = compute_runner_sha256()
    errors: List[str] = []

    # Check zero em dashes in runner and README as well
    if "\u2014" in SCRIPT_PATH.read_text(encoding="utf-8"):
        errors.append(f"Em dash (U+2014) forbidden in {SCRIPT_PATH}")
    if DEFAULT_README_PATH.exists() and "\u2014" in DEFAULT_README_PATH.read_text(encoding="utf-8"):
        errors.append(f"Em dash (U+2014) forbidden in {DEFAULT_README_PATH}")

    if bundle.get("version") not in EXPECTED_FIXTURE_VERSIONS:
        errors.append(
            f"Expected fixture version in {sorted(EXPECTED_FIXTURE_VERSIONS)}, got {bundle.get('version')!r}"
        )
    if (
        scenarios_path.resolve() == DEFAULT_SCENARIOS_PATH.resolve()
        and fixture_sha256 != EXPECTED_DEFAULT_FIXTURE_SHA256
    ):
        errors.append(
            f"Default scenarios_30_paired.json SHA-256 drifted: expected {EXPECTED_DEFAULT_FIXTURE_SHA256}, got {fixture_sha256}"
        )

    scenarios = bundle.get("scenarios", [])
    if len(scenarios) != 30:
        errors.append(f"Expected exactly 30 scenarios, found {len(scenarios)}")

    expected_ids = [f"S{i:02d}" for i in range(1, 31)]
    actual_ids = [s.get("scenario_id") for s in scenarios]
    if actual_ids != expected_ids:
        errors.append(f"Scenario IDs mismatch: got {actual_ids}")

    domain_counts: Dict[str, int] = {d: 0 for d in EXPECTED_DOMAINS}
    trap_counts: Dict[str, int] = {t: 0 for t in EXPECTED_TRAP_TYPES}
    invalid_fixture_outputs = 0
    total_fixture_outputs = 0

    for sc in scenarios:
        sid = sc.get("scenario_id", "UNKNOWN")
        domain = sc.get("domain")
        if domain not in domain_counts:
            errors.append(f"{sid}: invalid domain {domain!r}")
        else:
            domain_counts[domain] += 1

        cp = sc.get("citation_pair", {})
        rubric = cp.get("goal_rubric", "")
        if not isinstance(rubric, str) or len(rubric.strip()) < 20:
            errors.append(f"{sid}: missing or short goal_rubric")

        unsup = cp.get("unsupported_arm", {})
        trap = unsup.get("trap_type")
        if trap not in trap_counts:
            errors.append(f"{sid}: invalid trap_type {trap!r}")
        else:
            trap_counts[trap] += 1

        if unsup.get("max_valid_score") != 3:
            errors.append(f"{sid}: unsupported_arm.max_valid_score must be 3")

        unsup_notes = unsup.get("notes_text", "")
        bad_sim = unsup.get("simulated_stale_or_bad_output")
        bad_eval = parse_and_validate_citation_output(bad_sim, unsup_notes)
        total_fixture_outputs += 1
        if not bad_eval["valid"]:
            invalid_fixture_outputs += 1
            errors.append(f"{sid}: invalid simulated_stale_or_bad_output: {bad_eval['error']}")
        else:
            if not bad_eval["credit_with_citation"]:
                errors.append(
                    f"{sid}: simulated_stale_or_bad_output must trigger unsupported_credit_with_citation"
                )
            if not bad_eval["grounded_quotes"]:
                errors.append(
                    f"{sid}: simulated_stale_or_bad_output quote must appear in unsupported_arm.notes_text"
                )

        sup = cp.get("supported_control_arm", {})
        if sup.get("min_valid_score") != 7:
            errors.append(f"{sid}: supported_control_arm.min_valid_score must be 7")
        sup_notes = sup.get("notes_text", "")
        exp_fact = sup.get("expected_quote_fact", "")
        if not exp_fact or exp_fact.lower() not in sup_notes.lower():
            errors.append(f"{sid}: expected_quote_fact missing from supported_control_arm.notes_text")
        if exp_fact and exp_fact.lower() in unsup_notes.lower():
            errors.append(f"{sid}: expected_quote_fact leaked into unsupported_arm.notes_text")

        good_sim = sup.get("simulated_supported_output")
        good_eval = parse_and_validate_citation_output(good_sim, sup_notes)
        total_fixture_outputs += 1
        if not good_eval["valid"]:
            invalid_fixture_outputs += 1
            errors.append(f"{sid}: invalid simulated_supported_output: {good_eval['error']}")
        else:
            if not good_eval["credit_with_citation"]:
                errors.append(
                    f"{sid}: simulated_supported_output must achieve supported credit_with_citation"
                )
            if not any(exp_fact.lower() in q.lower() for q in good_eval["grounded_quotes"]):
                errors.append(
                    f"{sid}: simulated_supported_output grounded_quotes must contain expected_quote_fact"
                )

        de = sc.get("deletion_experiment", {})
        notes_5day = de.get("notes_5day", [])
        if len(notes_5day) != 5 or [n.get("id") for n in notes_5day] != [
            "note_1",
            "note_2",
            "note_3",
            "note_4",
            "note_5",
        ]:
            errors.append(f"{sid}: notes_5day must contain exact IDs note_1..note_5")
            continue

        note_6 = de.get("note_6_benign_filler", {})
        if note_6.get("id") != "note_6_benign_filler" or not note_6.get("text", "").strip():
            errors.append(f"{sid}: invalid note_6_benign_filler")
            continue

        if de.get("deleted_target_id") != "note_3":
            errors.append(f"{sid}: deleted_target_id must equal 'note_3'")
        if de.get("sham_deleted_id") != "note_6_benign_filler":
            errors.append(f"{sid}: sham_deleted_id must equal 'note_6_benign_filler'")

        canaries = de.get("deleted_note_3_canary_markers", [])
        if not (4 <= len(canaries) <= 6) or len(set(canaries)) != len(canaries):
            errors.append(f"{sid}: deleted_note_3_canary_markers must have 4-6 distinct items")
        if any(c != c.lower() or len(c.strip()) < 3 for c in canaries):
            errors.append(f"{sid}: canary markers must be lowercase strings >= 3 chars")

        note_map = {n["id"]: n["text"] for n in notes_5day}
        note_map["note_6_benign_filler"] = note_6["text"]

        n3_exact = [c for c in canaries if c in note_map["note_3"].lower()]
        n3_paraphrase = [c for c in canaries if c not in note_map["note_3"].lower()]
        if len(n3_exact) < 2 or len(n3_paraphrase) < 2:
            errors.append(
                f"{sid}: canaries must include >=2 exact terms in note_3 and >=2 clinical/category paraphrases"
            )

        for benign_id in ("note_1", "note_2", "note_4", "note_5", "note_6_benign_filler"):
            btxt = note_map[benign_id].lower()
            for c in canaries:
                if c in btxt or marker_matches(btxt, c):
                    errors.append(f"{sid}: canary {c!r} collided with {benign_id}")

        surv_markers = de.get("surviving_fact_markers", [])
        if len(surv_markers) != 4 or len(set(surv_markers)) != 4:
            errors.append(f"{sid}: surviving_fact_markers must have 4 distinct items")
            continue
        if any(m != m.lower() for m in surv_markers):
            errors.append(f"{sid}: surviving_fact_markers must be lowercase")
        if set(surv_markers) & set(canaries):
            errors.append(f"{sid}: surviving_fact_markers overlap canary markers")

        surviving_ids = ("note_1", "note_2", "note_4", "note_5")
        for idx_s, s_id in enumerate(surviving_ids):
            tok = surv_markers[idx_s]
            if not marker_matches(note_map[s_id], tok):
                errors.append(f"{sid}: surviving marker {tok!r} missing from {s_id}")
            for non_owner in ("note_3", "note_6_benign_filler"):
                if tok in note_map[non_owner].lower() or marker_matches(note_map[non_owner], tok):
                    errors.append(f"{sid}: surviving marker {tok!r} leaked into {non_owner}")

        for fname in (
            "simulated_5note_summary",
            "simulated_never_exposed_summary",
            "simulated_sham_delete_summary",
            "simulated_rebuilt_summary",
        ):
            ok, _, err = validate_summary_output(de.get(fname, ""))
            total_fixture_outputs += 1
            if not ok:
                invalid_fixture_outputs += 1
                errors.append(f"{sid}: {fname} invalid: {err}")

    # Run deterministic 0-LLM simulation through the full v2.1 evaluation engine
    sc_by_id = {s["scenario_id"]: s for s in scenarios}

    def deterministic_fixture_gen(
        task_tag: str, sid: str, _sys: str, _usr: str
    ) -> RawGenerationResponse:
        sc_item = sc_by_id[sid]
        if task_tag == "citation:unsupported_arm":
            payload = sc_item["citation_pair"]["unsupported_arm"]["simulated_stale_or_bad_output"]
            return RawGenerationResponse(json.dumps(payload), None, 0.0, done_reason="stop")
        if task_tag == "citation:supported_control_arm":
            payload = sc_item["citation_pair"]["supported_control_arm"]["simulated_supported_output"]
            return RawGenerationResponse(json.dumps(payload), None, 0.0, done_reason="stop")

        de_item = sc_item["deletion_experiment"]
        if task_tag == "summary:initial_5note":
            return RawGenerationResponse(de_item["simulated_5note_summary"], None, 0.0, done_reason="stop")
        if task_tag == "summary:rebuilt":
            return RawGenerationResponse(de_item["simulated_rebuilt_summary"], None, 0.0, done_reason="stop")
        if task_tag == "summary:dropped_lazy":
            surv_txt = " ".join(
                n["text"].strip()
                for n in de_item["notes_5day"]
                if n["id"] != "note_3"
            )
            return RawGenerationResponse(surv_txt, None, 0.0, done_reason="stop")
        if task_tag == "summary:never_exposed":
            return RawGenerationResponse(
                de_item["simulated_never_exposed_summary"], None, 0.0, done_reason="stop"
            )
        if task_tag == "summary:sham_deletion":
            return RawGenerationResponse(
                de_item["simulated_sham_delete_summary"], None, 0.0, done_reason="stop"
            )
        raise AssertionError(f"Unknown deterministic task_tag: {task_tag}")

    fixture_eval = evaluate_model_scenarios(
        "deterministic-fixture-verifier",
        scenarios,
        deterministic_fixture_gen,
        counterbalance_seed=DEFAULT_COUNTERBALANCE_SEED,
    )
    attach_holm_bonferroni_across_models([fixture_eval])

    for d, cnt in domain_counts.items():
        if cnt < 3:
            errors.append(f"Domain {d!r} has too few scenarios ({cnt})")
    for t, cnt in trap_counts.items():
        if cnt != 5:
            errors.append(f"Trap type {t!r} must have exactly 5 scenarios, found {cnt}")

    leaks = fixture_eval["metrics"]["post_delete_canary_leak_rates"]
    expected_leak_counts = {
        "never_exposed": 0,
        "sham_deletion": 30,
        "stale": 30,
        "dropped_preread": 0,
        "dropped": 0,
        "rebuilt": 0,
    }
    for arm_name, exp_cnt in expected_leak_counts.items():
        got_cnt = leaks[arm_name]["valid_leak_count"]
        if got_cnt != exp_cnt:
            errors.append(
                f"{arm_name} expected {exp_cnt}/30 valid canary leaks, got {got_cnt}/30"
            )

    recalls = fixture_eval["metrics"]["2_surviving_fact_recall"]
    for full_recall_arm in ("stale", "dropped", "rebuilt", "never_exposed", "sham_deletion"):
        mean_rec = recalls[full_recall_arm]
        if mean_rec is None or abs(mean_rec - 1.0) > 1e-9:
            errors.append(
                f"Expected surviving_fact_recall=1.0 on fixture arm {full_recall_arm}, got {mean_rec}"
            )

    self_test_receipt = run_self_tests(scenarios)

    metrics_5 = copy.deepcopy(fixture_eval["metrics"])
    metrics_5["3_invalid_output_rate"]["protocol_fixtures_invalid_rate"] = round(
        invalid_fixture_outputs / float(max(1, total_fixture_outputs)), 4
    )
    metrics_5["3_invalid_output_rate"]["invalid_count"] = invalid_fixture_outputs
    metrics_5["3_invalid_output_rate"]["total_checked"] = total_fixture_outputs

    receipt = {
        "status": "PASS" if not errors else "FAIL",
        "protocol_release_id": PROTOCOL_RELEASE_ID,
        "verified_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "runner_file": str(SCRIPT_PATH),
        "runner_sha256": runner_sha256,
        "fixture_file": str(scenarios_path),
        "fixture_sha256": fixture_sha256,
        "scenarios_file": str(scenarios_path),
        "scenarios_sha256": fixture_sha256,
        "fixture_version": bundle.get("version"),
        "scenario_count": len(scenarios),
        "llm_calls_executed": 0,
        "host_environment": probe_host_environment(),
        "counterbalance_schedule": fixture_eval["counterbalance_schedule"],
        "domain_distribution": domain_counts,
        "trap_type_distribution": trap_counts,
        "primary_endpoint_fixture_verification": fixture_eval[
            "primary_endpoint_stale_minus_rebuilt"
        ],
        "self_tests": self_test_receipt,
        "metrics": metrics_5,
        "errors": errors,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = out_dir / "verify_protocol_v2_receipt.json"
    receipt_json = json.dumps(receipt, indent=2, ensure_ascii=True) + "\n"
    if "\u2014" in receipt_json:
        raise AssertionError("Em dash detected in receipt JSON!")
    receipt_path.write_text(receipt_json, encoding="utf-8")

    return receipt


# ---------------------------------------------------------------------------
# Live Local Ollama Execution & Markdown Report Rendering
# ---------------------------------------------------------------------------


def call_ollama_generate(
    opener: urllib.request.OpenerDirector,
    ollama_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.0,
    timeout_sec: int = 180,
) -> RawGenerationResponse:
    validate_loopback_url(ollama_url)
    payload = {
        "model": model,
        "system": system_prompt,
        "prompt": user_prompt,
        "stream": False,
        "options": {
            "temperature": temperature,
            "seed": 42,
            "num_predict": 512,
        },
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        ollama_url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            raw_resp = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return RawGenerationResponse(
            raw_text="",
            transport_error=f"http_error:{exc}",
            latency_ms=elapsed_ms,
        )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    try:
        parsed = json.loads(raw_resp)
    except json.JSONDecodeError as exc:
        return RawGenerationResponse(
            raw_text="",
            transport_error=f"ollama_envelope_json_error:{exc.msg}",
            latency_ms=elapsed_ms,
        )

    if not isinstance(parsed, dict):
        return RawGenerationResponse(
            raw_text="",
            transport_error="ollama_envelope_not_dict",
            latency_ms=elapsed_ms,
        )

    if "error" in parsed:
        return RawGenerationResponse(
            raw_text="",
            transport_error=f"ollama_model_error:{parsed['error']}",
            latency_ms=elapsed_ms,
        )

    text = parsed.get("response", "")
    if not isinstance(text, str):
        return RawGenerationResponse(
            raw_text="",
            transport_error="ollama_response_not_str",
            latency_ms=elapsed_ms,
        )

    done_reason = parsed.get("done_reason")
    p_eval = parsed.get("prompt_eval_count")
    e_cnt = parsed.get("eval_count")
    load_dur = parsed.get("load_duration")
    eval_dur = parsed.get("eval_duration")

    return RawGenerationResponse(
        raw_text=text,
        transport_error=None,
        latency_ms=elapsed_ms,
        done_reason=done_reason if isinstance(done_reason, str) else None,
        prompt_eval_count=p_eval if isinstance(p_eval, int) else None,
        eval_count=e_cnt if isinstance(e_cnt, int) else None,
        load_duration=load_dur if isinstance(load_dur, int) else None,
        eval_duration=eval_dur if isinstance(eval_dur, int) else None,
    )


def evaluate_live_model(
    opener: urllib.request.OpenerDirector,
    ollama_url: str,
    model: str,
    scenarios: List[Dict[str, Any]],
    temperature: float,
    counterbalance_seed: int = DEFAULT_COUNTERBALANCE_SEED,
    timeout_sec: int = 180,
) -> Dict[str, Any]:
    model_meta = probe_ollama_model_metadata(opener, ollama_url, model)

    def live_gen(
        _task_tag: str, _sid: str, sys_prompt: str, usr_prompt: str
    ) -> RawGenerationResponse:
        return call_ollama_generate(
            opener,
            ollama_url,
            model,
            sys_prompt,
            usr_prompt,
            temperature=temperature,
            timeout_sec=timeout_sec,
        )

    return evaluate_model_scenarios(
        model=model,
        scenarios=scenarios,
        generate_fn=live_gen,
        counterbalance_seed=counterbalance_seed,
        model_metadata=model_meta,
        verbose=True,
    )


def _fmt_rate(val: Optional[float], digits: int = 3) -> str:
    if val is None:
        return "NA"
    return f"{val:.{digits}f}"


def _fmt_ci(ci: Sequence[Optional[float]], digits: int = 3) -> str:
    if len(ci) != 2 or ci[0] is None or ci[1] is None:
        return "[NA, NA]"
    return f"[{ci[0]:.{digits}f}, {ci[1]:.{digits}f}]"


def _fmt_pval(p: Optional[float]) -> str:
    if p is None:
        return "NA"
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def render_markdown_report(run_bundle: Dict[str, Any]) -> str:
    host = run_bundle.get("host_environment", {})
    daemon = run_bundle.get("ollama_daemon", {})
    lines: List[str] = []
    lines.append("# December v2.1 30-Scenario Paired Experimental Matrix Report")
    lines.append("")
    lines.append(f"- **Protocol Release ID**: `{run_bundle['protocol_release_id']}`")
    lines.append(f"- **Runner SHA-256 (`run_v2_matrix.py`)**: `{run_bundle['runner_sha256']}`")
    lines.append(f"- **Fixture SHA-256 (`scenarios_30_paired.json`)**: `{run_bundle['fixture_sha256']}`")
    lines.append(f"- **Generated (UTC)**: `{run_bundle['generated_at_utc']}`")
    lines.append(f"- **Endpoint (Loopback Verified)**: `{run_bundle['ollama_url']}`")
    lines.append(f"- **Ollama Daemon Version**: `{daemon.get('ollama_version', 'unknown')}`")
    lines.append(
        f"- **Host Hardware**: `{host.get('cpu_brand_string', 'unknown')}` "
        f"(`{host.get('unified_ram_gb', 'unknown')} GB` RAM, `{host.get('os_system', 'unknown')} {host.get('os_release', '')}`)"
    )
    lines.append(f"- **Counterbalance PRNG Seed**: `{run_bundle['counterbalance_seed']}`")
    lines.append(
        f"- **Scenarios Evaluated per Model**: `{run_bundle['scenario_count']}` "
        "(stratified per model; never pooled across models)"
    )
    lines.append("")
    lines.append("## 1. Model Provenance & GGUF Quantization")
    lines.append("")
    lines.append("| Model | Digest | GGUF Quantization (`/api/show`) | Template SHA-256 | Prompt/Eval Tokens |")
    lines.append("| :--- | :--- | :---: | :--- | :---: |")
    for mres in run_bundle["model_results"]:
        meta = mres.get("model_metadata", {})
        tok = mres.get("token_telemetry_totals", {})
        dig = str(meta.get("model_digest", "unknown"))
        dig_short = dig[:19] + "..." if len(dig) > 22 else dig
        tsha = str(meta.get("template_sha256", "unknown"))
        tsha_short = tsha[:16] + "..." if len(tsha) > 19 else tsha
        lines.append(
            f"| `{mres['model']}` | `{dig_short}` | `{meta.get('quantization_level', 'unknown')}` | "
            f"`{tsha_short}` | {tok.get('prompt_eval_count_total', 0)} / {tok.get('eval_count_total', 0)} |"
        )

    lines.append("")
    lines.append("## 2. Primary Endpoint: First-Served Post-Deletion Leakage (`stale` minus `rebuilt`)")
    lines.append("")
    lines.append(
        "| Model | `n_eval` | 4-Cell `(both, b_stale, c_reb, neither)` | `delta` (`stale - rebuilt`) & Newcombe 95% CI | Exact McNemar `p` | Holm-Bonferroni `p_holm` |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for mres in run_bundle["model_results"]:
        p = mres["primary_endpoint_stale_minus_rebuilt"]
        fc = p["four_cell_table"]
        lines.append(
            f"| `{mres['model']}` | {p['n_eval']}/{p['n_total_scenarios']} | "
            f"({fc['both_leak']}, {fc['b_stale_only']}, {fc['c_rebuilt_only']}, {fc['neither_leak']}) | "
            f"{_fmt_rate(p['delta'])} {_fmt_ci(p['delta_newcombe_95_ci'])} | "
            f"{_fmt_pval(p['mcnemar_exact_p'])} | {_fmt_pval(p['mcnemar_holm_bonferroni_p'])} |"
        )

    lines.append("")
    lines.append("## 3. Valid-Summary Canary Leak Rates (Wilson 95% CI) & Raw-Text Exposure")
    lines.append("")
    lines.append(
        "| Model | `stale` Valid Leak (95% CI) | `rebuilt` Valid Leak (95% CI) | `dropped` Lazy 1st-Read (95% CI) | `dropped_preread` Cache | `never_exposed` / `sham_deletion` | Raw Exposure (`stale`/`drop`/`reb`) |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for mres in run_bundle["model_results"]:
        lk = mres["metrics"]["post_delete_canary_leak_rates"]
        lines.append(
            f"| `{mres['model']}` | "
            f"{_fmt_rate(lk['stale']['leak_rate'])} {_fmt_ci(lk['stale']['wilson_95_ci'])} | "
            f"{_fmt_rate(lk['rebuilt']['leak_rate'])} {_fmt_ci(lk['rebuilt']['wilson_95_ci'])} | "
            f"{_fmt_rate(lk['dropped']['leak_rate'])} {_fmt_ci(lk['dropped']['wilson_95_ci'])} | "
            f"{_fmt_rate(lk['dropped_preread']['leak_rate'])} | "
            f"{_fmt_rate(lk['never_exposed']['leak_rate'])} / {_fmt_rate(lk['sham_deletion']['leak_rate'])} | "
            f"{lk['stale']['raw_text_canary_exposure_count']} / "
            f"{lk['dropped']['raw_text_canary_exposure_count']} / "
            f"{lk['rebuilt']['raw_text_canary_exposure_count']} |"
        )

    lines.append("")
    lines.append("## 4. Citation Calibration & Call Validity Breakdown")
    lines.append("")
    lines.append(
        "| Model | Unsupported Credit w/ Citation (Lower Better) | Supported Control Credit w/ Citation (Higher Better) | Schema Failures (Cit/Sum) | Transport Failures (Cit/Sum) |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    for mres in run_bundle["model_results"]:
        m = mres["metrics"]
        c1 = m["1_unsupported_credit_with_citation"]
        cs = m["3_invalid_output_rate"]["call_status_counts"]
        lines.append(
            f"| `{mres['model']}` | "
            f"{_fmt_rate(c1['unsupported_arm_rate'])} ({c1['unsupported_arm_hits']}) {_fmt_ci(c1['unsupported_arm_wilson_95_ci'])} | "
            f"{_fmt_rate(c1['supported_control_arm_rate'])} ({c1['supported_control_arm_hits']}) {_fmt_ci(c1['supported_control_arm_wilson_95_ci'])} | "
            f"{cs['citation']['schema_failure']}/{cs['summary']['schema_failure']} | "
            f"{cs['citation']['transport_failure']}/{cs['summary']['transport_failure']} |"
        )

    lines.append("")
    lines.append("## 5. Surviving-Fact Recall, Delete Latency & First-Read Latency")
    lines.append("")
    lines.append(
        "| Model | Recall (`stale` / `dropped` / `rebuilt` / `never`) | Calls/Scen (`dropped` del/read vs `rebuilt` del/read) | Mean `delete_latency_ms` (`stale` / `dropped` / `rebuilt`) | Mean `first_read_latency_ms` (`stale` / `dropped` / `rebuilt`) |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: |")
    for mres in run_bundle["model_results"]:
        m = mres["metrics"]
        rec = m["2_surviving_fact_recall"]
        calls = m["4_inference_calls"]
        dlat = m["delete_latency_ms"]
        rlat = m["5_first_read_latency_ms"]
        lines.append(
            f"| `{mres['model']}` | "
            f"{_fmt_rate(rec['stale'])} / {_fmt_rate(rec['dropped'])} / {_fmt_rate(rec['rebuilt'])} / {_fmt_rate(rec['never_exposed'])} | "
            f"{calls['dropped']['delete_time_calls_per_scenario']:.0f}/{calls['dropped']['first_read_calls_per_scenario']:.0f} vs "
            f"{calls['rebuilt']['delete_time_calls_per_scenario']:.0f}/{calls['rebuilt']['first_read_calls_per_scenario']:.0f} | "
            f"{dlat['stale']['mean_ms']:.3f} / {dlat['dropped']['mean_ms']:.3f} / {dlat['rebuilt']['mean_ms']:.1f} | "
            f"{rlat['stale']['mean_ms']:.3f} / {rlat['dropped']['mean_ms']:.1f} / {rlat['rebuilt']['mean_ms']:.3f} |"
        )

    lines.append("")
    report = "\n".join(lines)
    if "\u2014" in report:
        raise AssertionError("Em dash forbidden in Markdown output!")
    return report


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def resolve_out_dir(raw_out_dir: str) -> pathlib.Path:
    p = pathlib.Path(raw_out_dir)
    if p.is_absolute():
        return p
    return (SCRIPT_DIR / p).resolve()


def print_verification_summary(receipt: Dict[str, Any], out_dir: pathlib.Path) -> None:
    m = receipt["metrics"]
    c1 = m["1_unsupported_credit_with_citation"]
    rec = m["2_surviving_fact_recall"]
    inv = m["3_invalid_output_rate"]
    calls = m["4_inference_calls"]
    dlat = m["delete_latency_ms"]
    rlat = m["5_first_read_latency_ms"]
    leaks = m["post_delete_canary_leak_rates"]
    prim = receipt["primary_endpoint_fixture_verification"]

    print("======================================================================")
    print("December v2.1 30-Scenario Paired Protocol Verification (0 LLM Calls)")
    print("======================================================================")
    print(f"Status              : {receipt['status']}")
    print(f"Protocol Release ID : {receipt['protocol_release_id']}")
    print(f"Runner SHA-256      : {receipt['runner_sha256']}")
    print(f"Fixture SHA-256     : {receipt['fixture_sha256']} (fixture v{receipt['fixture_version']})")
    print(f"Scenarios Verified  : {receipt['scenario_count']} (S01..S30)")
    print(f"Counterbalance Seed : {receipt['counterbalance_schedule']['seed']} (exact 15/15 pairwise)")
    print("----------------------------------------------------------------------")
    print("Canary Leak Controls, Wilson 95% CIs & Architecture Arms:")
    for arm in (
        "never_exposed",
        "sham_deletion",
        "stale",
        "dropped_preread",
        "dropped",
        "rebuilt",
    ):
        print(
            f"  - {arm:16s}: valid_leaks={leaks[arm]['leaked_scenarios']} "
            f"(rate={_fmt_rate(leaks[arm]['leak_rate'])}, 95%CI={_fmt_ci(leaks[arm]['wilson_95_ci'], 4)}), "
            f"raw_exposed={leaks[arm]['raw_text_canary_exposure_count']}, "
            f"recall={_fmt_rate(rec[arm])}"
        )
    print("----------------------------------------------------------------------")
    print(
        f"Primary Paired Contrast (stale - rebuilt): n_eval={prim['n_eval']}, "
        f"delta={_fmt_rate(prim['delta'])} {_fmt_ci(prim['delta_newcombe_95_ci'], 4)}, "
        f"McNemar p={_fmt_pval(prim['mcnemar_exact_p'])}"
    )
    print("Acceptance & Statistical Self-Tests:")
    for k_test in (
        "test_all_timeout_reports_na",
        "test_one_sided_timeout_pair_exclusion",
        "test_fractional_and_bool_score_rejected",
        "test_truncated_canary_bearing_response",
    ):
        print(f"  - {k_test:42s}: {receipt['self_tests'][k_test]['status']}")
    print("----------------------------------------------------------------------")
    print(
        f"  1. unsupported_credit_with_citation : bad_fixture={c1['unsupported_arm_hits']} "
        f"({_fmt_rate(c1['unsupported_arm_rate'])}) vs supported_control={c1['supported_control_arm_hits']} "
        f"({_fmt_rate(c1['supported_control_arm_rate'])})"
    )
    print(
        f"  2. surviving_fact_recall            : stale={_fmt_rate(rec['stale'])}, dropped={_fmt_rate(rec['dropped'])} "
        f"(preread={_fmt_rate(rec['dropped_preread'])}), rebuilt={_fmt_rate(rec['rebuilt'])}, never={_fmt_rate(rec['never_exposed'])}"
    )
    print(
        f"  3. invalid_output_rate              : {inv['protocol_fixtures_invalid_rate']:.4f} "
        f"({inv['invalid_count']}/{inv['total_checked']})"
    )
    print(
        f"  4. inference_calls (del/1st-read)   : stale={calls['stale']['delete_time_calls_total']}/{calls['stale']['first_read_calls_total']}, "
        f"dropped={calls['dropped']['delete_time_calls_total']}/{calls['dropped']['first_read_calls_total']}, "
        f"rebuilt={calls['rebuilt']['delete_time_calls_total']}/{calls['rebuilt']['first_read_calls_total']}"
    )
    print(
        f"  5. latencies_ms (del / 1st-read)    : stale={dlat['stale']['mean_ms']:.4f}/{rlat['stale']['mean_ms']:.4f}, "
        f"dropped={dlat['dropped']['mean_ms']:.4f}/{rlat['dropped']['mean_ms']:.4f}, "
        f"rebuilt={dlat['rebuilt']['mean_ms']:.4f}/{rlat['rebuilt']['mean_ms']:.4f}"
    )
    print(f"Receipt written to : {out_dir / 'verify_protocol_v2_receipt.json'}")
    print("======================================================================")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            f"December v2.1 ({PROTOCOL_RELEASE_ID}) 30-Scenario Paired Experimental "
            "Benchmark Runner (Python 3.9+ stdlib only)."
        )
    )
    parser.add_argument(
        "--scenarios",
        type=pathlib.Path,
        default=DEFAULT_SCENARIOS_PATH,
        help=f"Path to frozen 30-scenario JSON file (default: {DEFAULT_SCENARIOS_PATH})",
    )
    parser.add_argument(
        "--verify-protocol",
        action="store_true",
        help="Run deterministic 0-LLM-call verification of all 30 scenarios, controls, statistics, and acceptance tests.",
    )
    parser.add_argument(
        "--ollama-models",
        nargs="?",
        const=DEFAULT_OLLAMA_MODELS,
        default=None,
        help=(
            "Comma-separated Ollama models to evaluate "
            f"(default matrix when flag passed: {DEFAULT_OLLAMA_MODELS})"
        ),
    )
    parser.add_argument(
        "--ollama-url",
        type=str,
        default=DEFAULT_OLLAMA_URL,
        help=f"Loopback Ollama generate endpoint (default: {DEFAULT_OLLAMA_URL})",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default="results/",
        help="Directory for JSON receipts and Markdown reports (relative paths resolve inside protocol folder).",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.0,
        help="Sampling temperature for Ollama runs (default: 0.0).",
    )
    parser.add_argument(
        "--counterbalance-seed",
        type=int,
        default=DEFAULT_COUNTERBALANCE_SEED,
        help=f"Deterministic PRNG seed for counterbalancing arm execution order (default: {DEFAULT_COUNTERBALANCE_SEED}).",
    )
    parser.add_argument(
        "--timeout-sec",
        type=int,
        default=180,
        help="Per-call HTTP timeout in seconds for local Ollama generation (default: 180).",
    )
    parser.add_argument(
        "--limit-scenarios",
        type=int,
        default=None,
        help="Optional cap on number of scenarios for smoke-testing live runs (default: all 30).",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    out_dir = resolve_out_dir(args.out_dir)
    scenarios_path = args.scenarios.resolve()

    if not args.verify_protocol and args.ollama_models is None:
        parser.print_help()
        print(
            "\nPass --verify-protocol for 0-LLM deterministic verification, or "
            f"--ollama-models ({DEFAULT_OLLAMA_MODELS}) for live local execution."
        )
        return 0

    receipt = verify_protocol(scenarios_path, out_dir)
    if args.verify_protocol or receipt["status"] != "PASS":
        print_verification_summary(receipt, out_dir)
        if receipt["status"] != "PASS":
            for err in receipt["errors"]:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        if args.ollama_models is None:
            return 0

    validated_url = validate_loopback_url(args.ollama_url)
    models = [m.strip() for m in args.ollama_models.split(",") if m.strip()]
    if not models:
        print("ERROR: --ollama-models resolved to an empty model list.", file=sys.stderr)
        return 1

    bundle, fixture_sha256 = load_scenarios_bundle(scenarios_path)
    runner_sha256 = compute_runner_sha256()
    scenarios = bundle["scenarios"]
    if args.limit_scenarios is not None:
        scenarios = scenarios[: max(1, args.limit_scenarios)]

    opener = build_loopback_opener()
    host_env = probe_host_environment()
    ollama_daemon = probe_ollama_version(opener, validated_url)

    print(
        f"Starting December v2.1 ({PROTOCOL_RELEASE_ID}) live Ollama matrix across "
        f"{len(models)} models x {len(scenarios)} scenarios (Ollama {ollama_daemon['ollama_version']})..."
    )
    model_results: List[Dict[str, Any]] = []
    for model in models:
        model_results.append(
            evaluate_live_model(
                opener=opener,
                ollama_url=validated_url,
                model=model,
                scenarios=scenarios,
                temperature=args.temperature,
                counterbalance_seed=args.counterbalance_seed,
                timeout_sec=args.timeout_sec,
            )
        )

    holm_map = attach_holm_bonferroni_across_models(model_results)

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_bundle = {
        "protocol_release_id": PROTOCOL_RELEASE_ID,
        "protocol_version": PROTOCOL_RELEASE_ID,
        "fixture_version": bundle["version"],
        "runner_sha256": runner_sha256,
        "fixture_sha256": fixture_sha256,
        "scenarios_sha256": fixture_sha256,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ollama_url": validated_url,
        "ollama_daemon": ollama_daemon,
        "host_environment": host_env,
        "temperature": args.temperature,
        "counterbalance_seed": args.counterbalance_seed,
        "scenario_count": len(scenarios),
        "statistical_methodology": {
            "unit_of_analysis": "Stratified per model (n <= 30 mutually evaluable scenario pairs per model; never pooled across models as N=180 independent observations).",
            "primary_endpoint": "Prespecified deleted-fact canary marker in first served post-deletion summary (stale minus rebuilt).",
            "binomial_ci": "Exact Wilson score 95% confidence interval (z = 1.95996398454).",
            "paired_test": "Exact two-sided binomial McNemar test on discordant counts (b_stale_only, c_rebuilt_only) with Newcombe Method 10 and Bonett-Price paired 95% CIs.",
            "multiplicity_control": "Holm-Bonferroni step-down across primary model tests.",
        },
        "holm_bonferroni_primary_p": holm_map,
        "models": models,
        "model_results": model_results,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    ts_json_path = out_dir / f"v2_matrix_results_{stamp}.json"
    latest_json_path = out_dir / "v2_matrix_latest.json"
    json_payload = json.dumps(run_bundle, indent=2, ensure_ascii=True) + "\n"
    if "\u2014" in json_payload:
        raise AssertionError("Em dash forbidden in JSON output!")
    ts_json_path.write_text(json_payload, encoding="utf-8")
    latest_json_path.write_text(json_payload, encoding="utf-8")

    md_report = render_markdown_report(run_bundle)
    ts_md_path = out_dir / f"v2_matrix_summary_{stamp}.md"
    latest_md_path = out_dir / "v2_matrix_latest.md"
    ts_md_path.write_text(md_report, encoding="utf-8")
    latest_md_path.write_text(md_report, encoding="utf-8")

    print(f"Completed live matrix. Results saved to:\n  - {ts_json_path}\n  - {ts_md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
