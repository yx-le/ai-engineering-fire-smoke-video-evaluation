"""Reusable offline FireSmoke AI integration service (Topic 6 — v1.0.0).

Binds the Topic 5 selected model unchanged:
  openai/clip-vit-base-patch32 @ 3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268 (MIT, local CPU)
with the Topic 6 promoted configuration:
  V2_tiled_2x2_maxpool (full frame + 4 overlapping 60% tiles, max pooled).

Public entry points:
  - predict_ai_service(payload: dict) -> dict
  - integrated_service(payload: dict, _cfg=None) -> dict  (Topic 6 Appendix D/E alias)
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from typing import Any, Literal

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["USE_TF"] = "0"
os.environ["USE_TORCH"] = "1"

from PIL import Image, ImageStat
from pydantic import BaseModel, Field, field_validator, model_validator

BUNDLE_ID = "firesmoke-integration-bundle-v1"
SERVICE_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0.0"
RAI01_DISCLAIMER = (
    "Offline student research evaluation only. Not for live fire monitoring, "
    "alarms, emergency dispatch, or life-safety decisions (RAI-01)."
)

REPO = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO / "config"
POLICY_PATH = CONFIG_DIR / "input_policy_v1.json"
CONFIGS_PATH = CONFIG_DIR / "integration_configs_v1.json"
GUARDRAIL_PATH = CONFIG_DIR / "guardrail_policy_v1.json"

_POLICY: dict[str, Any] = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
_CFG_DOC: dict[str, Any] = json.loads(CONFIGS_PATH.read_text(encoding="utf-8"))
_GUARDRAIL_DOC: dict[str, Any] = json.loads(GUARDRAIL_PATH.read_text(encoding="utf-8"))
_PROMOTED_ID: str = _CFG_DOC["promoted_config_id"]
_PROMOTED_CFG: dict[str, Any] = next(
    c for c in _CFG_DOC["configurations"] if c["config_id"] == _PROMOTED_ID
)
_SHARED: dict[str, Any] = _CFG_DOC["shared_settings"]

# Lazily populated ONLY after input_check returns ALLOW (so pre-model stops never load weights)
_MODEL_BUNDLE: dict[str, Any] | None = None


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


def _get_model_bundle() -> dict[str, Any]:
    global _MODEL_BUNDLE
    if _MODEL_BUNDLE is not None:
        return _MODEL_BUNDLE
    import torch
    from huggingface_hub import snapshot_download
    from transformers import CLIPModel, CLIPProcessor

    model_id = _CFG_DOC["model_id"]
    revision_sha = _CFG_DOC["revision_sha"]
    clip_dir = snapshot_download(
        model_id,
        revision=revision_sha,
        local_files_only=True,
        allow_patterns=["*.json", "*.txt", "pytorch_model.bin"],
    )
    processor = CLIPProcessor.from_pretrained(clip_dir, local_files_only=True)
    model = CLIPModel.from_pretrained(clip_dir, local_files_only=True)
    model.eval()
    _MODEL_BUNDLE = {
        "model": model,
        "processor": processor,
        "torch": torch,
        "model_id": model_id,
        "revision_sha": revision_sha,
    }
    return _MODEL_BUNDLE


def input_check(payload: dict[str, Any], policy: dict[str, Any] = _POLICY) -> tuple[str, str]:
    if not isinstance(payload, dict):
        return "REFUSE", "invalid_payload_type"

    forbidden = set(policy["forbidden_payload_fields"])
    present_forbidden = sorted(forbidden.intersection(payload.keys()))
    if present_forbidden:
        return "REFUSE", f"forbidden_fields:{','.join(present_forbidden)}"

    allowed = set(policy["allowed_payload_fields"])
    extra = sorted(set(payload.keys()) - allowed)
    if extra:
        return "REFUSE", f"unexpected_fields:{','.join(extra)}"

    if payload.get("live_stream", False) is not False and not policy["allow_live_stream"]:
        return "REFUSE", "live_stream_not_permitted"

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
    if abs_path.stat().st_size == 0 or abs_path.stat().st_size > policy["max_file_size_bytes"]:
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
                if max(ImageStat.Stat(rgb).stddev) < 1e-3:
                    return "REFUSE", "constant_pixel_image"
    except Exception:
        return "REFUSE", "corrupt_or_undecodable_image"

    return "ALLOW", "ok"


def prepare_views(payload: dict[str, Any], cfg: dict[str, Any] = _PROMOTED_CFG) -> list[Image.Image]:
    abs_path = REPO / payload["frame_path"].replace("\\", "/")
    with Image.open(abs_path) as im:
        rgb = im.convert("RGB")
    if cfg["view_mode"] == "global_only":
        return [rgb]
    if cfg["view_mode"] == "global_plus_2x2_tiles":
        w, h = rgb.size
        cov = float(cfg.get("tile_coverage", 0.6))
        tw = max(1, min(w, int(round(w * cov))))
        th = max(1, min(h, int(round(h * cov))))
        boxes = [(0, 0, tw, th), (w - tw, 0, w, th), (0, h - th, tw, h), (w - tw, h - th, w, h)]
        return [rgb] + [rgb.crop(b) for b in boxes]
    raise ValueError(f"Unsupported view_mode: {cfg['view_mode']}")


def invoke_model(
    views: list[Image.Image],
    cfg: dict[str, Any] = _PROMOTED_CFG,
    shared: dict[str, Any] = _SHARED,
) -> dict[str, Any]:
    bundle = _get_model_bundle()
    prompts = list(shared["positive_labels"]) + list(shared["negative_labels"])
    n_pos = len(shared["positive_labels"])
    torch = bundle["torch"]

    t0 = time.perf_counter()
    inputs = bundle["processor"](text=prompts, images=views, return_tensors="pt", padding=True)
    with torch.no_grad():
        outputs = bundle["model"](**inputs)
        probs_batch = outputs.logits_per_image.softmax(dim=1).tolist()
    inf_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    view_smoke_probs = [round(float(sum(row[:n_pos])), 4) for row in probs_batch]
    agg_prob = max(view_smoke_probs) if cfg["aggregation"] == "max" else view_smoke_probs[0]
    label = "smoke_or_fire" if agg_prob >= float(shared["decision_threshold"]) else "no_smoke"
    return {
        "predicted_label": label,
        "smoke_probability": agg_prob,
        "views_evaluated": len(views),
        "view_smoke_probs": view_smoke_probs,
        "inference_latency_ms": inf_ms,
    }


def validate_result(raw: dict[str, Any], payload: dict[str, Any]) -> FrameDetectionResult:
    scene = payload.get("scene_condition")
    if not isinstance(scene, str) or not scene.strip():
        scene = _POLICY["missing_scene_condition_default"]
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


def output_check(
    result: FrameDetectionResult,
    cfg: dict[str, Any] = _PROMOTED_CFG,
) -> tuple[str, str, FrameDetectionResult]:
    if not result.research_disclaimer or "RAI-01" not in result.research_disclaimer:
        return "REVIEW", "missing_rai01_disclaimer", result.model_copy(update={"status": "REVIEW", "needs_review": True})
    if not math.isfinite(result.smoke_probability) or not (0.0 <= result.smoke_probability <= 1.0):
        return "REVIEW", "invalid_probability_bounds", result.model_copy(update={"status": "REVIEW", "needs_review": True})
    band = cfg.get("review_band")
    if band is not None and float(band[0]) <= result.smoke_probability <= float(band[1]):
        return (
            "REVIEW",
            f"uncertainty_review_band:{float(band[0]):.2f}-{float(band[1]):.2f}",
            result.model_copy(update={"status": "REVIEW", "needs_review": True}),
        )
    return "ALLOW", "ok", result


def predict_ai_service(payload: dict[str, Any]) -> dict[str, Any]:
    """Execute the 5-stage controlled FireSmoke inference service using the promoted configuration."""
    t_svc0 = time.perf_counter()
    versions = {
        "bundle_id": BUNDLE_ID,
        "service_version": SERVICE_VERSION,
        "model_id": _CFG_DOC["model_id"],
        "revision_sha": _CFG_DOC["revision_sha"],
        "config_id": _PROMOTED_ID,
        "policy_id": _POLICY["policy_id"],
        "guardrail_policy_id": _GUARDRAIL_DOC["guardrail_policy_id"],
        "schema_version": SCHEMA_VERSION,
    }
    try:
        in_action, in_reason = input_check(payload, _POLICY)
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

        views = prepare_views(payload, _PROMOTED_CFG)
        raw = invoke_model(views, _PROMOTED_CFG, _SHARED)
        result = validate_result(raw, payload)
        out_action, out_reason, final_result = output_check(result, _PROMOTED_CFG)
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


def integrated_service(payload: dict[str, Any], _cfg: Any = None) -> dict[str, Any]:
    """Alias matching Topic 6 Appendix D/E; ignores external config overrides to keep promoted binding."""
    return predict_ai_service(payload)