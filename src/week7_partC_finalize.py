"""Topic 7 Lab — Part C (C1/C2): Standalone V2 clean-import/CLI check, repeatability & bundle v2.

Saves:
  - config/integration_bundle_v2.json
  - evaluation/week7_partC_summary.json
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import platform
import subprocess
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

from src.temporal_evaluator import evaluate_manifest_predictions, load_temporal_policy  # noqa: E402

CONFIG_DIR = REPO / "config"
EVAL_DIR = REPO / "evaluation"
BUNDLE_V1_PATH = CONFIG_DIR / "integration_bundle_v1.json"
BUNDLE_V2_PATH = CONFIG_DIR / "integration_bundle_v2.json"
PARTC_SUMMARY_JSON = EVAL_DIR / "week7_partC_summary.json"
TMP_MANIFEST = REPO / "evaluation/_tmp_partC_manifest.json"
TMP_OUT = REPO / "evaluation/_tmp_partC_out.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_clean_import_and_cli_checks() -> dict[str, Any]:
    env = os.environ.copy()
    env.update({
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "USE_TF": "0",
        "USE_TORCH": "1",
    })

    # (a) Pre-model stop check in clean subprocess
    stop_code = (
        "import json, sys; "
        f"sys.path.insert(0, {str(REPO)!r}); "
        "from src.ai_service_v2 import evaluate_manifest_v2; "
        "r = evaluate_manifest_v2({'dataset_id':'c_stop','annotation_level':'clip_level','clips':["
        "{'clip_id':'live','source_dataset':'Boreal','source_license':'CC BY 4.0','approved_source':True,'live_stream':True,"
        "'frames':[{'frame_path':'data/processed/week3_video/evo_10/evo_10_t000000_f000000.jpg','timestamp_ms':0}]}]}); "
        "print(json.dumps({'accounting':r['summary']['clip_accounting'],'reasons':r['clip_results'][0]['failure_reasons'],'model_calls':r['runtime_stats']['model_calls']}))"
    )
    p_stop = subprocess.run([sys.executable, "-c", stop_code], capture_output=True, text=True, env=env, check=True)
    stop_info = json.loads(p_stop.stdout.strip().splitlines()[-1])
    assert stop_info["accounting"]["failed"] == 1 and stop_info["model_calls"] == 0, f"Unexpected stop_info: {stop_info}"

    # (b) Permitted single-frame V2 call in clean subprocess
    ok_code = (
        "import json, sys; "
        f"sys.path.insert(0, {str(REPO)!r}); "
        "from src.ai_service_v2 import predict_ai_service_v2; "
        "r = predict_ai_service_v2({'clip_id':'evo_10.mp4','frame_path':'data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg',"
        "'timestamp_ms':2002,'source_dataset':'Boreal Forest Fire Subset B','source_license':'CC BY 4.0',"
        "'approved_source':True,'live_stream':False,'scene_condition':'unknown'}); "
        "print(json.dumps({'action':r['action'],'status':r['execution_status'],'label':r['result']['predicted_label'],"
        "'prob':r['result']['smoke_probability'],'v2_version':r['versions']['v2_service_version'],'svc_ms':r['service_latency_ms']}))"
    )
    p_ok = subprocess.run([sys.executable, "-c", ok_code], capture_output=True, text=True, env=env, check=True)
    ok_info = json.loads(p_ok.stdout.strip().splitlines()[-1])
    assert ok_info["action"] == "ALLOW" and ok_info["label"] == "smoke_or_fire" and ok_info["v2_version"] == "2.0.0"

    # (c) CLI --manifest smoke run on temp 2-frame Boreal manifest (cleaned in finally)
    tmp_manifest = {
        "dataset_id": "partC_cli_smoke",
        "annotation_level": "clip_level",
        "clips": [{
            "clip_id": "evo_10_smoke_cli",
            "source_dataset": "Boreal Forest Fire Subset B",
            "source_license": "CC BY 4.0",
            "approved_source": True,
            "live_stream": False,
            "scene_condition": "",
            "frames": [
                {"frame_path": "data/processed/week3_video/evo_10/evo_10_t000000_f000000.jpg", "timestamp_ms": 0, "ground_truth": "smoke_or_fire"},
                {"frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg", "timestamp_ms": 2002, "ground_truth": "smoke_or_fire"},
            ],
        }],
    }
    try:
        TMP_MANIFEST.write_text(json.dumps(tmp_manifest), encoding="utf-8")
        p_cli = subprocess.run(
            [sys.executable, str(REPO / "src/ai_service_v2.py"), "--manifest", str(TMP_MANIFEST), "--out", str(TMP_OUT)],
            capture_output=True,
            text=True,
            env=env,
            cwd=str(REPO),
            check=True,
        )
        cli_doc = json.loads(TMP_OUT.read_text(encoding="utf-8"))
        cli_info = {
            "returncode": p_cli.returncode,
            "clip_accounting": cli_doc["summary"]["clip_accounting"],
            "frame_accuracy": cli_doc["frame_metrics"]["accuracy"],
            "event_metrics_status": cli_doc["event_metrics"]["status"],
            "model_calls": cli_doc["runtime_stats"]["model_calls"],
            "rai01_present": "RAI-01" in cli_doc["summary"]["research_disclaimer"],
        }
        assert cli_info["clip_accounting"]["completed"] == 1 and cli_info["frame_accuracy"] == 1.0 and cli_info["rai01_present"]
    finally:
        for tmp in (TMP_MANIFEST, TMP_OUT):
            if tmp.exists():
                tmp.unlink()

    return {
        "pre_model_stop": stop_info,
        "permitted_single_frame": ok_info,
        "cli_manifest_run": cli_info,
        "temp_files_cleaned": (not TMP_MANIFEST.exists()) and (not TMP_OUT.exists()),
    }


def main() -> None:
    pol = load_temporal_policy()
    v1_bundle = json.loads(BUNDLE_V1_PATH.read_text(encoding="utf-8"))

    # Verify V1 untouched
    v1_sha_now = sha256_file(REPO / "src/ai_service.py")
    v1_sha_expected = v1_bundle["service_and_dependencies"]["service_sha256"]
    assert v1_sha_now == v1_sha_expected, f"V1 src/ai_service.py changed! {v1_sha_now} != {v1_sha_expected}"

    # Verify NFR-03 repeatability (3/3 byte-identical runs)
    m_rep = {
        "dataset_id": "nfr03_repeatability",
        "annotation_level": "event_intervals",
        "clips": [{
            "clip_id": "c_rep",
            "source_dataset": "synthetic_dev_fixture_v1",
            "source_license": "CC BY 4.0",
            "approved_source": True,
            "live_stream": False,
            "scene_condition": "daylight_uav",
            "evaluated_duration_ms": 24000,
            "reference_events": [
                {"event_id": "r1", "start_ms": 0, "end_ms": 4000},
                {"event_id": "r2", "start_ms": 20000, "end_ms": 24000},
            ],
            "frames": [
                {"frame_ref": "f0", "timestamp_ms": 0, "ground_truth": "smoke_or_fire", "predicted_label": "smoke_or_fire", "smoke_probability": 0.88, "action": "ALLOW"},
                {"frame_ref": "f2", "timestamp_ms": 2000, "ground_truth": "smoke_or_fire", "predicted_label": "smoke_or_fire", "smoke_probability": 0.91, "action": "ALLOW"},
                {"frame_ref": "f20", "timestamp_ms": 20000, "ground_truth": "smoke_or_fire", "predicted_label": "no_smoke", "smoke_probability": 0.12, "action": "ALLOW"},
            ],
        }],
    }
    rep_outs = [json.dumps(evaluate_manifest_predictions(m_rep, pol), sort_keys=True) for _ in range(3)]
    rep_ok = (rep_outs[0] == rep_outs[1] == rep_outs[2])
    assert rep_ok, "NFR-03 repeatability check failed!"

    # Run clean-import & CLI checks
    workflow_checks = run_clean_import_and_cli_checks()

    # Build integration_bundle_v2.json with 11 SHA-256 hashes
    tracked = [
        "src/ai_service.py",
        "src/temporal_evaluator.py",
        "src/ai_service_v2.py",
        "config/integration_bundle_v1.json",
        "config/v2_temporal_policy.json",
        "evaluation/week5_private_eval.json",
        "evaluation/week7_enhancement_checks.csv",
        "evaluation/week7_v2_results.csv",
        "evaluation/week7_boreal_batch_summary.json",
        "data/pipeline_v1/video/pipeline_manifest.json",
        "data/quality_v1/video/frame_manifest_clean.csv",
    ]
    hashes = {rel: sha256_file(REPO / rel) for rel in tracked}
    bundle_v2 = {
        "bundle_id": "firesmoke-v2-bundle",
        "bundle_version": "2.0.0",
        "created_date": "2026-12-30",
        "owner": "Le Yong Xiang (A24AI0045)",
        "change_reason": "Topic 7 V2 enhancement adding decoupled ADR-02 temporal event matcher, manifest-driven batch evaluator (IN-04/OUT-03), CLI entry point, and traceable research summary while preserving V1 untouched.",
        "rag_agentic_status": "N/A — non-LLM CLIP vision encoder; no external knowledge retrieval or LLM agent loop required.",
        "v1_preserved": {
            "bundle_id": v1_bundle["bundle_id"],
            "bundle_version": v1_bundle["bundle_version"],
            "service_module": "src/ai_service.py",
            "service_sha256": v1_sha_now,
            "model_id": v1_bundle["model"]["model_id"],
            "revision_sha": v1_bundle["model"]["revision_sha"],
            "promoted_config_id": v1_bundle["promoted_configuration"]["config_id"],
        },
        "v2_enhancement": {
            "temporal_module": "src/temporal_evaluator.py",
            "service_module": "src/ai_service_v2.py",
            "entry_points": ["predict_ai_service_v2", "evaluate_manifest_v2", "run_manifest_file_v2", "CLI --manifest"],
            "policy_id": pol["policy_id"],
            "policy_version": pol["version"],
            "policy_file": "config/v2_temporal_policy.json",
            "controls_added": ["IN-04", "OUT-03"],
        },
        "evidence_files": {
            "partA_checks": "evaluation/week7_enhancement_checks.csv",
            "partB_results": "evaluation/week7_v2_results.csv",
            "boreal_32_batch": "evaluation/week7_boreal_batch_summary.json",
            "partC_summary": "evaluation/week7_partC_summary.json",
        },
        "runtime_and_dependencies": {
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
    BUNDLE_V2_PATH.write_text(json.dumps(bundle_v2, indent=2), encoding="utf-8")

    partC_summary = {
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "v1_ai_service_untouched": True,
        "v1_ai_service_sha256_prefix": v1_sha_now[:12],
        "nfr03_repeatability_3_runs_identical": rep_ok,
        "workflow_checks": workflow_checks,
        "bundle_v2_id": bundle_v2["bundle_id"],
        "bundle_v2_version": bundle_v2["bundle_version"],
        "tracked_file_count": len(hashes),
    }
    PARTC_SUMMARY_JSON.write_text(json.dumps(partC_summary, indent=2), encoding="utf-8")
    print("Wrote:", BUNDLE_V2_PATH)
    print("Wrote:", PARTC_SUMMARY_JSON)
    print(json.dumps(partC_summary, indent=2))


if __name__ == "__main__":
    main()