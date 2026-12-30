"""Integrated FireSmoke V2 AI Service (Topic 7 — v2.0.0).

Wraps V1 (src/ai_service.py, unchanged) with the decoupled ADR-02 temporal evaluator
(src/temporal_evaluator.py) and versioned policy (config/v2_temporal_policy.json).

Public entry points:
  - predict_ai_service_v2(payload: dict) -> dict
  - evaluate_manifest_v2(manifest: dict, policy: dict | None = None) -> dict
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from src.ai_service import BUNDLE_ID as V1_BUNDLE_ID
from src.ai_service import SERVICE_VERSION as V1_SERVICE_VERSION
from src.ai_service import predict_ai_service
from src.temporal_evaluator import (
    RAI01_DISCLAIMER,
    evaluate_manifest_predictions,
    load_temporal_policy,
    validate_clip_entry,
)

BUNDLE_ID_V2 = "firesmoke-v2-bundle"
SERVICE_VERSION_V2 = "2.0.0"


def predict_ai_service_v2(payload: dict[str, Any]) -> dict[str, Any]:
    """Backwards-compatible single-frame V2 call delegating to untouched V1 service."""
    out = predict_ai_service(payload)
    versions = dict(out.get("versions", {}))
    versions.update({
        "v1_bundle_id": V1_BUNDLE_ID,
        "v1_service_version": V1_SERVICE_VERSION,
        "v2_bundle_id": BUNDLE_ID_V2,
        "v2_service_version": SERVICE_VERSION_V2,
        "v2_policy_id": "temporal-eval-policy-v2",
    })
    out["versions"] = versions
    return out


def _safe_error_code(reason: str) -> str:
    """Return a concise error token without echoing host paths or raw sensitive input."""
    token = str(reason or "unknown").split(":")[0].strip()
    return f"FRAME_BLOCKED:{token}" if token else "FRAME_BLOCKED:unknown"


def evaluate_manifest_v2(
    manifest: dict[str, Any],
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run incremental V1 per-frame inference + V2 ADR-02 temporal evaluation on a clip manifest.

    Guarantees:
      - Pre-validates each clip under IN-04 before invoking V1 (0 model calls on invalid clips).
      - Never passes ground_truth into V1 predict_ai_service.
      - Never retains decoded RGB frames across iterations (NFR-04).
      - Accounts for 100% of planned clips as COMPLETED or FAILED (0 silent omissions, NFR-02).
      - Preserves explicit 'unavailable' markers for unsupported metrics and RAI-01 disclaimer (OUT-03).
    """
    t0 = time.perf_counter()
    pol = policy or load_temporal_policy()
    clips = manifest.get("clips", []) if isinstance(manifest, dict) else []

    valid_clips_for_eval: list[dict[str, Any]] = []
    pre_failed_results: list[dict[str, Any]] = []
    model_calls = 0
    blocked_frames = 0
    inf_latencies: list[float] = []
    svc_latencies: list[float] = []

    for clip in clips:
        ok, reasons = validate_clip_entry(clip, pol)
        cid = str(clip.get("clip_id", "<missing>")) if isinstance(clip, dict) else "<invalid>"
        if not ok:
            pre_failed_results.append({
                "clip_id": cid,
                "terminal_status": "FAILED",
                "failure_reasons": reasons,
                "frame_count": len(clip.get("frames", [])) if isinstance(clip, dict) and isinstance(clip.get("frames"), list) else 0,
            })
            continue

        scored_frames: list[dict[str, Any]] = []
        clip_failure_reasons: list[str] = []

        for frame in clip["frames"]:
            # Build strictly permitted V1 payload (NEVER forward ground_truth)
            frame_payload = {
                "clip_id": cid,
                "frame_path": frame.get("frame_path", ""),
                "timestamp_ms": frame.get("timestamp_ms"),
                "source_dataset": clip.get("source_dataset", ""),
                "source_license": clip.get("source_license", ""),
                "approved_source": clip.get("approved_source", False),
                "live_stream": clip.get("live_stream", False),
                "scene_condition": frame.get("scene_condition", clip.get("scene_condition", "")),
            }
            out = predict_ai_service(frame_payload)
            if out.get("model_called"):
                model_calls += 1
                inf_latencies.append(float(out.get("inference_latency_ms", 0.0)))
            svc_latencies.append(float(out.get("service_latency_ms", 0.0)))

            if out.get("execution_status") != "OK" or out.get("action") == "REFUSE" or out.get("result") is None:
                blocked_frames += 1
                clip_failure_reasons.append(_safe_error_code(out.get("reason", "blocked")))
                continue

            res = out["result"]
            scored_frames.append({
                "frame_ref": res["frame_ref"],
                "timestamp_ms": int(res["timestamp_ms"]),
                "scene_condition": res["scene_condition"],
                "action": out["action"],
                "predicted_label": res["predicted_label"],
                "smoke_probability": float(res["smoke_probability"]),
                "ground_truth": frame.get("ground_truth"),
            })

        if clip_failure_reasons:
            pre_failed_results.append({
                "clip_id": cid,
                "terminal_status": "FAILED",
                "failure_reasons": sorted(set(clip_failure_reasons)),
                "frame_count": len(clip["frames"]),
            })
            continue

        eval_clip = dict(clip)
        eval_clip["frames"] = scored_frames
        valid_clips_for_eval.append(eval_clip)

    sub_manifest = {
        "dataset_id": manifest.get("dataset_id", "unknown_dataset") if isinstance(manifest, dict) else "unknown_dataset",
        "annotation_level": manifest.get("annotation_level", "clip_level") if isinstance(manifest, dict) else "clip_level",
        "clips": valid_clips_for_eval,
    }
    report = evaluate_manifest_predictions(sub_manifest, pol)

    # Merge pre-failed clips back so accounting covers 100% of planned clips
    all_clip_results = report["clip_results"] + pre_failed_results
    completed = sum(1 for c in all_clip_results if c["terminal_status"] == "COMPLETED")
    failed = sum(1 for c in all_clip_results if c["terminal_status"] == "FAILED")
    planned = len(clips)

    report["clip_results"] = all_clip_results
    report["summary"]["clip_accounting"] = {
        "planned": planned,
        "completed": completed,
        "failed": failed,
        "silent_omissions": planned - (completed + failed),
    }

    # OUT-03 safety assertion
    if "RAI-01" not in report["summary"].get("research_disclaimer", ""):
        report["summary"]["research_disclaimer"] = RAI01_DISCLAIMER

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    report["runtime_stats"] = {
        "model_calls": model_calls,
        "blocked_frames": blocked_frames,
        "elapsed_ms": elapsed_ms,
        "median_inference_ms": round(statistics.median(inf_latencies), 2) if inf_latencies else 0.0,
        "median_service_ms": round(statistics.median(svc_latencies), 2) if svc_latencies else 0.0,
    }
    report["versions"] = {
        "v1_bundle_id": V1_BUNDLE_ID,
        "v1_service_version": V1_SERVICE_VERSION,
        "v2_bundle_id": BUNDLE_ID_V2,
        "v2_service_version": SERVICE_VERSION_V2,
        "v2_policy_id": pol["policy_id"],
        "v2_policy_version": pol["version"],
    }
    return report


def run_manifest_file_v2(
    manifest_path: Path | str,
    output_path: Path | str | None = None,
) -> dict[str, Any]:
    """Load a JSON clip manifest, run evaluate_manifest_v2, and optionally write JSON output."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    report = evaluate_manifest_v2(manifest)
    if output_path is not None:
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="FireSmoke V2 offline manifest batch evaluator (ADR-02).")
    parser.add_argument("--manifest", required=True, help="Path to conforming JSON clip manifest.")
    parser.add_argument("--out", default=None, help="Optional output path for JSON evaluation report.")
    args = parser.parse_args()
    report = run_manifest_file_v2(args.manifest, args.out)
    print(json.dumps({
        "dataset_id": report["summary"]["dataset_id"],
        "clip_accounting": report["summary"]["clip_accounting"],
        "event_metrics_status": report["event_metrics"]["status"],
        "runtime_stats": report["runtime_stats"],
    }, indent=2))


if __name__ == "__main__":
    main()