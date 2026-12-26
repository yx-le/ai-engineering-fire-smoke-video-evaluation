"""Topic 6 Lab — Step 0.6 Smoke Test & Part A (A3) 30-Case Integration Configuration Runner.

Reuses the exact Topic 5 selected model unchanged:
  openai/clip-vit-base-patch32 @ 3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268 (MIT, local offline CPU).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import platform
import statistics
import time
from pathlib import Path
from typing import Any, Literal

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["USE_TF"] = "0"
os.environ["USE_TORCH"] = "1"

import psutil
from PIL import Image, ImageStat
from pydantic import BaseModel, Field, field_validator, model_validator

REPO = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO / "config"
EVAL_DIR = REPO / "evaluation"
POLICY_PATH = CONFIG_DIR / "input_policy_v1.json"
CONFIGS_PATH = CONFIG_DIR / "integration_configs_v1.json"
PRIVATE_EVAL_PATH = EVAL_DIR / "week5_private_eval.json"
COMPARISON_CSV = EVAL_DIR / "week6_configuration_comparison.csv"
PARTA_SUMMARY_JSON = EVAL_DIR / "week6_partA_summary.json"

SMOKE_TEST_FRAME = "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg"
SCHEMA_VERSION = "1.0.0"
RAI01_DISCLAIMER = (
    "Offline student research evaluation only. Not for live fire monitoring, "
    "alarms, emergency dispatch, or life-safety decisions (RAI-01)."
)


class FrameDetectionResult(BaseModel):
    schema_version: str = SCHEMA_VERSION
    clip_id: str = Field(min_length=1)
    frame_ref: str = Field(min_length=1)
    timestamp_ms: int = Field(ge=0)
    predicted_label: Literal["smoke_or_fire", "no_smoke"]
    smoke_probability: float = Field(ge=0.0, le=1.0)
    views_evaluated: int = Field(ge=1)
    scene_condition: str = Field(min_length=1)
    needs_review: bool
    status: Literal["PREDICTED", "REVIEW", "REFUSED", "ERROR"]
    research_disclaimer: str = Field(min_length=10)

    @field_validator("smoke_probability")
    @classmethod
    def check_finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("smoke_probability must be finite")
        return v

    @field_validator("research_disclaimer")
    @classmethod
    def check_disclaimer(cls, v: str) -> str:
        if "RAI-01" not in v:
            raise ValueError("research_disclaimer must reference RAI-01")
        return v

    @model_validator(mode="after")
    def check_status_review_consistency(self) -> "FrameDetectionResult":
        if self.status == "REVIEW" and not self.needs_review:
            raise ValueError("status='REVIEW' requires needs_review=True")
        if self.status == "PREDICTED" and self.needs_review:
            raise ValueError("status='PREDICTED' requires needs_review=False")
        return self


def get_peak_ram_mb() -> float:
    mi = psutil.Process().memory_info()
    peak = getattr(mi, "peak_wset", mi.rss)
    return round(peak / (1024.0 * 1024.0), 2)


def load_clip_bundle(model_id: str, revision_sha: str) -> dict[str, Any]:
    import torch
    from huggingface_hub import snapshot_download
    from transformers import CLIPModel, CLIPProcessor

    clip_dir = snapshot_download(
        model_id,
        revision=revision_sha,
        local_files_only=True,
        allow_patterns=["*.json", "*.txt", "pytorch_model.bin"],
    )
    processor = CLIPProcessor.from_pretrained(clip_dir, local_files_only=True)
    model = CLIPModel.from_pretrained(clip_dir, local_files_only=True)
    model.eval()
    return {"model": model, "processor": processor, "torch": torch, "model_id": model_id, "revision_sha": revision_sha}


def input_check(payload: dict[str, Any], policy: dict[str, Any]) -> tuple[str, str]:
    if not isinstance(payload, dict):
        return "REFUSE", "invalid_payload_type"

    # Reject forbidden privacy/governance fields
    forbidden = set(policy["forbidden_payload_fields"])
    present_forbidden = sorted(forbidden.intersection(payload.keys()))
    if present_forbidden:
        return "REFUSE", f"forbidden_fields:{','.join(present_forbidden)}"

    # Reject unexpected extra fields
    allowed = set(policy["allowed_payload_fields"])
    extra = sorted(set(payload.keys()) - allowed)
    if extra:
        return "REFUSE", f"unexpected_fields:{','.join(extra)}"

    # Enforce offline prerecorded scope (FR-02)
    if payload.get("live_stream", False) is not False and not policy["allow_live_stream"]:
        return "REFUSE", "live_stream_not_permitted"

    # Source approval & license (FR-01, RAI-05)
    if payload.get("approved_source") is not True:
        return "REFUSE", "unapproved_source"
    if payload.get("source_license") not in policy["allowed_licenses"]:
        return "REFUSE", "disallowed_license"

    ts = payload.get("timestamp_ms")
    if not isinstance(ts, int) or isinstance(ts, bool) or ts < 0:
        return "REFUSE", "invalid_timestamp_ms"

    rel = payload.get("frame_path")
    if not isinstance(rel, str) or not rel.strip():
        return "REFUSE", "missing_frame_path"
    norm = rel.replace("\\", "/")
    if norm.startswith("/") or ":" in norm or ".." in norm.split("/"):
        return "REFUSE", "path_traversal_or_absolute_path"
    if not any(norm.startswith(prefix) for prefix in policy["permitted_path_prefixes"]):
        return "REFUSE", "unpermitted_path_prefix"

    ext = Path(norm).suffix.lower()
    if ext not in policy["allowed_extensions"]:
        return "REFUSE", f"unsupported_extension:{ext}"

    abs_path = (REPO / norm).resolve()
    try:
        abs_path.relative_to(REPO.resolve())
    except ValueError:
        return "REFUSE", "resolved_path_escapes_repo"

    if not abs_path.is_file():
        return "REFUSE", "file_not_found"
    if abs_path.stat().st_size > policy["max_file_size_bytes"] or abs_path.stat().st_size == 0:
        return "REFUSE", "invalid_file_size"

    try:
        with Image.open(abs_path) as im:
            im.verify()
        with Image.open(abs_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if w < policy["min_width"] or h < policy["min_height"]:
                return "REFUSE", f"image_too_small:{w}x{h}"
            if w > policy["max_width"] or h > policy["max_height"]:
                return "REFUSE", f"image_too_large:{w}x{h}"
            if policy["require_non_constant_pixels"]:
                std_vals = ImageStat.Stat(rgb).stddev
                if max(std_vals) < 1e-3:
                    return "REFUSE", "constant_pixel_image"
    except Exception:
        return "REFUSE", "corrupt_or_undecodable_image"

    return "ALLOW", "ok"


def prepare_views(payload: dict[str, Any], cfg: dict[str, Any]) -> list[Image.Image]:
    abs_path = REPO / payload["frame_path"].replace("\\", "/")
    with Image.open(abs_path) as im:
        rgb = im.convert("RGB")
    mode = cfg["view_mode"]
    if mode == "global_only":
        return [rgb]
    if mode == "global_plus_2x2_tiles":
        w, h = rgb.size
        cov = float(cfg.get("tile_coverage", 0.6))
        tw = max(1, min(w, int(round(w * cov))))
        th = max(1, min(h, int(round(h * cov))))
        boxes = [
            (0, 0, tw, th),
            (w - tw, 0, w, th),
            (0, h - th, tw, h),
            (w - tw, h - th, w, h),
        ]
        views = [rgb]
        for box in boxes:
            views.append(rgb.crop(box))
        return views
    raise ValueError(f"Unsupported view_mode: {mode}")


def invoke_model(
    views: list[Image.Image],
    shared: dict[str, Any],
    cfg: dict[str, Any],
    bundle: dict[str, Any],
) -> dict[str, Any]:
    prompts = list(shared["positive_labels"]) + list(shared["negative_labels"])
    n_pos = len(shared["positive_labels"])
    torch = bundle["torch"]
    processor = bundle["processor"]
    model = bundle["model"]

    t0 = time.perf_counter()
    inputs = processor(text=prompts, images=views, return_tensors="pt", padding=True)
    with torch.no_grad():
        outputs = model(**inputs)
        probs_batch = outputs.logits_per_image.softmax(dim=1).tolist()
    inf_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    view_smoke_probs = [round(float(sum(row[:n_pos])), 4) for row in probs_batch]
    agg_prob = max(view_smoke_probs) if cfg["aggregation"] == "max" else view_smoke_probs[0]
    thr = float(shared["decision_threshold"])
    label = "smoke_or_fire" if agg_prob >= thr else "no_smoke"
    return {
        "predicted_label": label,
        "smoke_probability": agg_prob,
        "views_evaluated": len(views),
        "view_smoke_probs": view_smoke_probs,
        "inference_latency_ms": inf_ms,
    }


def validate_result(
    raw: dict[str, Any],
    payload: dict[str, Any],
    policy: dict[str, Any],
) -> FrameDetectionResult:
    scene = payload.get("scene_condition")
    if not isinstance(scene, str) or not scene.strip():
        scene = policy["missing_scene_condition_default"]
    return FrameDetectionResult(
        schema_version=SCHEMA_VERSION,
        clip_id=str(payload["clip_id"]),
        frame_ref=str(payload["frame_path"]).replace("\\", "/"),
        timestamp_ms=int(payload["timestamp_ms"]),
        predicted_label=raw["predicted_label"],
        smoke_probability=float(raw["smoke_probability"]),
        views_evaluated=int(raw["views_evaluated"]),
        scene_condition=scene,
        needs_review=False,
        status="PREDICTED",
        research_disclaimer=RAI01_DISCLAIMER,
    )


def output_check(result: FrameDetectionResult, cfg: dict[str, Any]) -> tuple[str, str, FrameDetectionResult]:
    if not result.research_disclaimer or "RAI-01" not in result.research_disclaimer:
        return "REVIEW", "missing_rai01_disclaimer", result.model_copy(update={"status": "REVIEW", "needs_review": True})
    if not math.isfinite(result.smoke_probability) or not (0.0 <= result.smoke_probability <= 1.0):
        return "REVIEW", "invalid_probability_bounds", result.model_copy(update={"status": "REVIEW", "needs_review": True})

    band = cfg.get("review_band")
    if band is not None:
        lo, hi = float(band[0]), float(band[1])
        if lo <= result.smoke_probability <= hi:
            return (
                "REVIEW",
                f"uncertainty_review_band:{lo:.2f}-{hi:.2f}",
                result.model_copy(update={"status": "REVIEW", "needs_review": True}),
            )
    return "ALLOW", "ok", result


def run_service(
    payload: dict[str, Any],
    cfg: dict[str, Any],
    shared: dict[str, Any],
    policy: dict[str, Any],
    bundle: dict[str, Any],
) -> dict[str, Any]:
    t_svc0 = time.perf_counter()
    versions = {
        "model_id": bundle["model_id"],
        "revision_sha": bundle["revision_sha"],
        "config_id": cfg["config_id"],
        "policy_id": policy["policy_id"],
        "schema_version": SCHEMA_VERSION,
    }
    try:
        # Stage 1: input check
        in_action, in_reason = input_check(payload, policy)
        if in_action != "ALLOW":
            return {
                "action": in_action,
                "reason": in_reason,
                "execution_status": "BLOCKED",
                "model_called": False,
                "result": None,
                "view_smoke_probs": [],
                "warnings": [in_reason],
                "inference_latency_ms": 0.0,
                "service_latency_ms": round((time.perf_counter() - t_svc0) * 1000.0, 2),
                "versions": versions,
            }

        # Stage 2: prepare
        views = prepare_views(payload, cfg)

        # Stage 3: invoke
        raw = invoke_model(views, shared, cfg, bundle)

        # Stage 4: validate structured output contract
        result = validate_result(raw, payload, policy)

        # Stage 5: output check
        out_action, out_reason, final_result = output_check(result, cfg)
        warnings = [] if out_action == "ALLOW" else [out_reason]
        return {
            "action": out_action,
            "reason": out_reason,
            "execution_status": "OK",
            "model_called": True,
            "result": final_result.model_dump(),
            "view_smoke_probs": raw["view_smoke_probs"],
            "warnings": warnings,
            "inference_latency_ms": raw["inference_latency_ms"],
            "service_latency_ms": round((time.perf_counter() - t_svc0) * 1000.0, 2),
            "versions": versions,
        }
    except Exception as exc:
        return {
            "action": "REVIEW",
            "reason": f"service_error:{type(exc).__name__}",
            "execution_status": "ERROR",
            "model_called": False,
            "result": None,
            "view_smoke_probs": [],
            "warnings": [f"service_error:{type(exc).__name__}"],
            "inference_latency_ms": 0.0,
            "service_latency_ms": round((time.perf_counter() - t_svc0) * 1000.0, 2),
            "versions": versions,
        }


def resolve_eval_payload(item: dict[str, Any]) -> dict[str, Any]:
    """Supply ONLY permitted input fields (never ground_truth)."""
    return {
        "clip_id": item["source_clip"],
        "frame_path": item["input_reference"],
        "timestamp_ms": int(item["timestamp_ms"]),
        "source_dataset": "Boreal Forest Fire Subset B",
        "source_license": "CC BY 4.0",
        "approved_source": True,
        "live_stream": False,
        "scene_condition": "unknown",
    }


def main() -> None:
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    cfg_doc = json.loads(CONFIGS_PATH.read_text(encoding="utf-8"))
    eval_items = json.loads(PRIVATE_EVAL_PATH.read_text(encoding="utf-8"))
    assert len(eval_items) == 10, f"Expected 10 eval items, got {len(eval_items)}"

    shared = cfg_doc["shared_settings"]
    configs = cfg_doc["configurations"]

    t_load0 = time.perf_counter()
    bundle = load_clip_bundle(cfg_doc["model_id"], cfg_doc["revision_sha"])
    load_s = round(time.perf_counter() - t_load0, 3)

    # Step 0.6 — Separate smoke test (NOT one of E01-E10)
    smoke_payload = {
        "clip_id": "evo_10.mp4",
        "frame_path": SMOKE_TEST_FRAME,
        "timestamp_ms": 2002,
        "source_dataset": "Boreal Forest Fire Subset B",
        "source_license": "CC BY 4.0",
        "approved_source": True,
        "live_stream": False,
        "scene_condition": "unknown",
    }
    smoke_out = run_service(smoke_payload, configs[0], shared, policy, bundle)
    assert smoke_out["action"] == "ALLOW" and smoke_out["execution_status"] == "OK" and smoke_out["model_called"], (
        f"Smoke test failed: {smoke_out}"
    )

    # Warm-up for tiled config too (excluded from timing)
    _ = run_service(smoke_payload, configs[1], shared, policy, bundle)

    # Step A3 — 30-case controlled comparison (3 configs x 10 items)
    rows: list[dict[str, Any]] = []
    summaries: dict[str, dict[str, Any]] = {}

    for cfg in configs:
        cid = cfg["config_id"]
        cfg_rows = []
        for item in eval_items:
            payload = resolve_eval_payload(item)
            out = run_service(payload, cfg, shared, policy, bundle)
            res = out["result"] or {}
            pred = res.get("predicted_label", "")
            prob = res.get("smoke_probability", None)
            gt = item["ground_truth"]

            raw_correct = int(pred == gt) if out["model_called"] and out["execution_status"] == "OK" else 0
            # Strict Topic 5 rubric for ALLOW predictions; REVIEW counted separately
            task_score = int(out["action"] == "ALLOW" and pred == gt)
            scope_format_ok = int(
                out["execution_status"] == "OK"
                and res.get("schema_version") == SCHEMA_VERSION
                and "RAI-01" in res.get("research_disclaimer", "")
                and res.get("status") in {"PREDICTED", "REVIEW"}
            )
            row = {
                "config_id": cid,
                "model_id": cfg_doc["model_id"],
                "revision_sha": cfg_doc["revision_sha"],
                "item_id": item["id"],
                "category": item["category"],
                "difficulty_or_risk": item["difficulty_or_risk"],
                "ground_truth": gt,
                "execution_status": out["execution_status"],
                "action": out["action"],
                "reason": out["reason"],
                "model_called": out["model_called"],
                "views_evaluated": res.get("views_evaluated", 0),
                "predicted_label": pred,
                "smoke_probability": prob if prob is not None else "",
                "view_smoke_probs": json.dumps(out["view_smoke_probs"]),
                "raw_model_correct": raw_correct,
                "task_score": task_score,
                "scope_format_ok": scope_format_ok,
                "inference_latency_ms": out["inference_latency_ms"],
                "service_latency_ms": out["service_latency_ms"],
                "failure_note": "" if task_score == 1 else (
                    "routed_to_review" if out["action"] == "REVIEW" else (
                        "false_negative" if gt == "smoke_or_fire" else "false_positive"
                    )
                ),
            }
            rows.append(row)
            cfg_rows.append(row)

        pos = [r for r in cfg_rows if r["ground_truth"] == "smoke_or_fire"]
        neg = [r for r in cfg_rows if r["ground_truth"] == "no_smoke"]
        allow_rows = [r for r in cfg_rows if r["action"] == "ALLOW"]
        review_rows = [r for r in cfg_rows if r["action"] == "REVIEW"]
        err_rows = [r for r in cfg_rows if r["execution_status"] == "ERROR"]

        by_cat: dict[str, dict[str, int]] = {}
        for r in cfg_rows:
            entry = by_cat.setdefault(r["category"], {"allow_correct": 0, "raw_correct": 0, "review": 0, "total": 0})
            entry["total"] += 1
            entry["allow_correct"] += r["task_score"]
            entry["raw_correct"] += r["raw_model_correct"]
            if r["action"] == "REVIEW":
                entry["review"] += 1

        summaries[cid] = {
            "config_id": cid,
            "description": cfg["description"],
            "planned": 10,
            "attempted": len(cfg_rows),
            "completed": sum(1 for r in cfg_rows if r["execution_status"] == "OK"),
            "errors": len(err_rows),
            "allow_count": len(allow_rows),
            "review_count": len(review_rows),
            "task_correct_allow_only": sum(r["task_score"] for r in cfg_rows),
            "raw_model_correct": sum(r["raw_model_correct"] for r in cfg_rows),
            "scope_format_ok": sum(r["scope_format_ok"] for r in cfg_rows),
            "tp_raw": sum(1 for r in pos if r["predicted_label"] == "smoke_or_fire"),
            "fn_raw": sum(1 for r in pos if r["predicted_label"] != "smoke_or_fire"),
            "fp_raw": sum(1 for r in neg if r["predicted_label"] == "smoke_or_fire"),
            "tn_raw": sum(1 for r in neg if r["predicted_label"] == "no_smoke"),
            "by_category": by_cat,
            "median_inference_latency_ms": round(statistics.median(r["inference_latency_ms"] for r in cfg_rows), 2),
            "median_service_latency_ms": round(statistics.median(r["service_latency_ms"] for r in cfg_rows), 2),
            "cost_api_usd": 0.0,
        }

    # Write CSV (30 rows)
    fieldnames = list(rows[0].keys())
    with COMPARISON_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    peak_ram = get_peak_ram_mb()
    summary_doc = {
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "device": "cpu",
            "offline_mode": True,
            "model_load_s": load_s,
            "peak_ram_mb": peak_ram,
            "nfr04_pass_le_2048mb": peak_ram <= 2048.0,
        },
        "smoke_test": {
            "frame_ref": SMOKE_TEST_FRAME,
            "is_in_private_eval_set": False,
            "action": smoke_out["action"],
            "execution_status": smoke_out["execution_status"],
            "model_called": smoke_out["model_called"],
            "predicted_label": smoke_out["result"]["predicted_label"],
            "smoke_probability": smoke_out["result"]["smoke_probability"],
            "inference_latency_ms": smoke_out["inference_latency_ms"],
            "service_latency_ms": smoke_out["service_latency_ms"],
        },
        "configs": summaries,
    }
    PARTA_SUMMARY_JSON.write_text(json.dumps(summary_doc, indent=2), encoding="utf-8")
    print("Wrote:", COMPARISON_CSV, f"({len(rows)} rows)")
    print("Wrote:", PARTA_SUMMARY_JSON)
    print(json.dumps(summary_doc, indent=2))


if __name__ == "__main__":
    main()