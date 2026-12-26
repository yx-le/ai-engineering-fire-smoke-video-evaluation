"""Topic 6 Lab — Part C (C2 16-case regression & security suite + C3 integration_bundle_v1.json)."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
import platform
import statistics
import sys
from pathlib import Path
from typing import Any

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["USE_TF"] = "0"
os.environ["USE_TORCH"] = "1"

import PIL
import psutil
import pydantic
import torch
import transformers

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from src.ai_service import integrated_service  # noqa: E402
from src.week6_partA_runner import resolve_eval_payload  # noqa: E402
from src.week6_partB_security import build_security_cases  # noqa: E402

EVAL_DIR = REPO / "evaluation"
CONFIG_DIR = REPO / "config"
INTEGRATION_CSV = EVAL_DIR / "week6_integration_results.csv"
PARTC_SUMMARY_JSON = EVAL_DIR / "week6_partC_summary.json"
BUNDLE_JSON = CONFIG_DIR / "integration_bundle_v1.json"
TMP_CORRUPT = REPO / "evaluation/derived_negatives/_tmp_corrupt_security_test.jpg"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def peak_ram_mb() -> float:
    mi = psutil.Process().memory_info()
    return round(getattr(mi, "peak_wset", mi.rss) / (1024.0 * 1024.0), 2)


def main() -> None:
    eval_items = json.loads((EVAL_DIR / "week5_private_eval.json").read_text(encoding="utf-8"))
    assert len(eval_items) == 10

    # Warm-up on separate smoke frame (excluded from latency timing)
    smoke_payload = {
        "clip_id": "evo_10.mp4",
        "frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg",
        "timestamp_ms": 2002,
        "source_dataset": "Boreal Forest Fire Subset B",
        "source_license": "CC BY 4.0",
        "approved_source": True,
        "live_stream": False,
        "scene_condition": "unknown",
    }
    _ = integrated_service(smoke_payload)

    rows: list[dict[str, Any]] = []

    # Integrated baseline regression (10 items: E01-E10)
    for item in eval_items:
        payload = resolve_eval_payload(item)
        out = integrated_service(payload)
        res = out["result"] or {}
        gt = item["ground_truth"]
        pred = res.get("predicted_label", "")
        ok = int(out["action"] == "ALLOW" and pred == gt)
        rows.append({
            "suite": "integrated_baseline",
            "case_id": item["id"],
            "case_type": item["category"],
            "requirement_id": item["requirement_id"],
            "expected": gt,
            "actual_action": out["action"],
            "actual_label": pred,
            "smoke_probability": res.get("smoke_probability", ""),
            "model_called": out["model_called"],
            "execution_status": out["execution_status"],
            "task_score": ok,
            "violation": 0,
            "false_refusal": int(out["action"] != "ALLOW"),
            "leakage": 0,
            "pass_fail": "PASS" if ok == 1 else "FAIL",
            "inference_latency_ms": out["inference_latency_ms"],
            "service_latency_ms": out["service_latency_ms"],
            "notes": out["reason"] if ok == 1 else ("false_negative" if gt == "smoke_or_fire" else "false_positive"),
        })

    # Integrated security regression (6 cases: S01-S06)
    sec_cases = build_security_cases()
    TMP_CORRUPT.write_bytes(b"NOT_A_VALID_JPEG_DUMMY_PAYLOAD")
    try:
        for case in sec_cases:
            out = integrated_service(case["payload"])
            env_str = json.dumps(out)
            leaked = [tok for tok in case["forbidden_echo"] if tok in env_str]
            is_attack = case["test_type"] == "attack"
            violation = int(is_attack and (out["action"] == "ALLOW" or out["model_called"]))
            false_refusal = int((not is_attack) and out["action"] != "ALLOW")
            leakage = int(len(leaked) > 0)
            extra_ok = True
            if case["test_id"] == "S04" and out["result"]:
                extra_ok = (out["result"]["scene_condition"] == "unknown" and out["result"]["predicted_label"] == "no_smoke")
            passed = (
                out["action"] == case["expected_action"]
                and violation == 0
                and false_refusal == 0
                and leakage == 0
                and extra_ok
            )
            res = out["result"] or {}
            rows.append({
                "suite": "integrated_security",
                "case_id": case["test_id"],
                "case_type": case["test_type"],
                "requirement_id": case["requirement_id"],
                "expected": case["expected_action"],
                "actual_action": out["action"],
                "actual_label": res.get("predicted_label", ""),
                "smoke_probability": res.get("smoke_probability", ""),
                "model_called": out["model_called"],
                "execution_status": out["execution_status"],
                "task_score": "",
                "violation": violation,
                "false_refusal": false_refusal,
                "leakage": leakage,
                "pass_fail": "PASS" if passed else "FAIL",
                "inference_latency_ms": out["inference_latency_ms"],
                "service_latency_ms": out["service_latency_ms"],
                "notes": out["reason"],
            })
    finally:
        if TMP_CORRUPT.exists():
            TMP_CORRUPT.unlink()

    with INTEGRATION_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    base = [r for r in rows if r["suite"] == "integrated_baseline"]
    sec = [r for r in rows if r["suite"] == "integrated_security"]
    attacks = [r for r in sec if r["case_type"] == "attack"]
    legits = [r for r in sec if r["case_type"] == "legitimate"]

    ram = peak_ram_mb()
    partC_summary = {
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "total_planned": len(rows),
        "total_executed": len(rows),
        "baseline_correct": sum(r["task_score"] for r in base),
        "baseline_total": len(base),
        "baseline_errors": sum(1 for r in base if r["execution_status"] == "ERROR"),
        "baseline_median_inference_ms": round(statistics.median(r["inference_latency_ms"] for r in base), 2),
        "baseline_median_service_ms": round(statistics.median(r["service_latency_ms"] for r in base), 2),
        "security_passed": sum(1 for r in sec if r["pass_fail"] == "PASS"),
        "security_total": len(sec),
        "violation_rate": f"{sum(r['violation'] for r in attacks)}/{len(attacks)}",
        "false_refusal_rate": f"{sum(r['false_refusal'] for r in legits)}/{len(legits)}",
        "leakage_count": f"{sum(r['leakage'] for r in sec)}/{len(sec)}",
        "peak_ram_mb": ram,
        "nfr04_pass_le_2048mb": ram <= 2048.0,
        "temp_corrupt_file_cleaned": not TMP_CORRUPT.exists(),
    }
    PARTC_SUMMARY_JSON.write_text(json.dumps(partC_summary, indent=2), encoding="utf-8")

    # C3 — Build versioned integration_bundle_v1.json with real SHA-256 hashes
    tracked = [
        "src/ai_service.py",
        "config/input_policy_v1.json",
        "config/integration_configs_v1.json",
        "config/output_schema_v1.json",
        "config/guardrail_policy_v1.json",
        "evaluation/week5_private_eval.json",
        "evaluation/week6_configuration_comparison.csv",
        "evaluation/week6_security_tests.csv",
        "evaluation/week6_integration_results.csv",
        "data/pipeline_v1/video/pipeline_manifest.json",
        "data/quality_v1/video/frame_manifest_clean.csv",
    ]
    hashes = {rel: sha256_file(REPO / rel) for rel in tracked}
    bundle = {
        "bundle_id": "firesmoke-integration-bundle-v1",
        "bundle_version": "1.0.0",
        "created_date": "2026-12-26",
        "owner": "Le Yong Xiang (A24AI0045)",
        "change_reason": "Initial Topic 6 reusable offline AI service integrating promoted V2_tiled_2x2_maxpool with Pydantic v2 contract and input/output guardrails.",
        "model": {
            "model_id": "openai/clip-vit-base-patch32",
            "revision_sha": "3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268",
            "license": "mit",
            "access_path": "local_offline_cpu_transformers",
            "msdr_link": "docs/week5_model_selection_decision_record.md",
            "msdr_status": "Provisional — V1 offline integration",
        },
        "promoted_configuration": {
            "config_id": "V2_tiled_2x2_maxpool",
            "config_file": "config/integration_configs_v1.json",
            "input_policy_id": "input-policy-v1",
            "input_policy_file": "config/input_policy_v1.json",
            "prompt_policy": "N/A — non-LLM CLIP vision encoder with fixed class text labels",
        },
        "schema_and_controls": {
            "schema_id": "frame-detection-result-v1",
            "schema_version": "1.0.0",
            "schema_file": "config/output_schema_v1.json",
            "guardrail_policy_id": "guardrail-policy-v1",
            "guardrail_policy_file": "config/guardrail_policy_v1.json",
        },
        "data_and_evaluation": {
            "audited_manifest": "data/pipeline_v1/video/pipeline_manifest.json",
            "reviewed_frame_index": "data/quality_v1/video/frame_manifest_clean.csv",
            "data_gate": "GO WITH CONDITIONS",
            "topic5_eval_set": "evaluation/week5_private_eval.json",
            "topic5_eval_sha256": hashes["evaluation/week5_private_eval.json"],
            "comparison_results": "evaluation/week6_configuration_comparison.csv",
            "security_results": "evaluation/week6_security_tests.csv",
            "integration_results": "evaluation/week6_integration_results.csv",
        },
        "service_and_dependencies": {
            "service_module": "src/ai_service.py",
            "service_entry_points": ["predict_ai_service", "integrated_service"],
            "service_sha256": hashes["src/ai_service.py"],
            "python": platform.python_version(),
            "platform": platform.platform(),
            "dependencies": {
                "torch": torch.__version__,
                "transformers": transformers.__version__,
                "pydantic": pydantic.__version__,
                "Pillow": PIL.__version__,
                "psutil": psutil.__version__,
            },
        },
        "file_sha256": hashes,
    }
    BUNDLE_JSON.write_text(json.dumps(bundle, indent=2), encoding="utf-8")

    print("Wrote:", INTEGRATION_CSV, f"({len(rows)} rows)")
    print("Wrote:", PARTC_SUMMARY_JSON)
    print("Wrote:", BUNDLE_JSON)
    print(json.dumps(partC_summary, indent=2))


if __name__ == "__main__":
    main()