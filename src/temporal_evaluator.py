"""ADR-02 Decoupled Temporal Event Matcher & Traceable Research Summary Engine (Topic 7 V2).

Pure Python + standard library (zero dependency on model weights), so detector inference
(src/ai_service.py) remains completely decoupled from temporal matching and evaluation logic
(ADR-02, NFR-05).
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
DEFAULT_POLICY_PATH = REPO / "config" / "v2_temporal_policy.json"

RAI01_DISCLAIMER = (
    "Offline student research evaluation only. Not for live fire monitoring, "
    "alarms, emergency dispatch, or life-safety decisions (RAI-01)."
)


def load_temporal_policy(path: Path | str = DEFAULT_POLICY_PATH) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _normalize_scene(value: Any, default: str = "unknown") -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def validate_clip_entry(clip: dict[str, Any], policy: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate one clip entry under IN-04 without crashing or silently omitting failures."""
    reasons: list[str] = []
    val = policy["validation"]
    allowed_licenses = set(val["allowed_licenses"])

    if not isinstance(clip, dict):
        return False, ["INVALID_CLIP_TYPE"]

    clip_id = clip.get("clip_id")
    if not isinstance(clip_id, str) or not clip_id.strip():
        reasons.append("MISSING_CLIP_ID")

    source_dataset = clip.get("source_dataset")
    if not isinstance(source_dataset, str) or not source_dataset.strip():
        reasons.append("MISSING_SOURCE_DATASET")

    source_license = clip.get("source_license")
    if not isinstance(source_license, str) or not source_license.strip():
        reasons.append("MISSING_SOURCE_LICENSE")
    elif source_license not in allowed_licenses:
        reasons.append(f"DISALLOWED_LICENSE:{source_license}")

    if clip.get("approved_source") is not True:
        reasons.append("UNAPPROVED_SOURCE")

    if clip.get("live_stream", False) is not False and not val.get("allow_live_stream", False):
        reasons.append("LIVE_STREAM_NOT_PERMITTED")

    frames = clip.get("frames")
    if not isinstance(frames, list) or len(frames) == 0:
        reasons.append("MISSING_OR_EMPTY_FRAMES")
        return False, reasons

    prev_ts: int | None = None
    for idx, frame in enumerate(frames):
        if not isinstance(frame, dict):
            reasons.append(f"INVALID_FRAME_ENTRY:{idx}")
            continue
        ts = frame.get("timestamp_ms")
        if not isinstance(ts, int) or isinstance(ts, bool) or ts < 0:
            reasons.append(f"INVALID_TIMESTAMP:{idx}")
            continue
        if val.get("require_monotonic_timestamps", True) and prev_ts is not None:
            if ts <= prev_ts:
                reasons.append("INVALID_TIMESTAMP_ORDER")
                break
        prev_ts = ts

    return (len(reasons) == 0), reasons


def aggregate_predicted_events(
    frames: list[dict[str, Any]],
    min_consecutive: int = 2,
    max_gap_ms: int = 4500,
    clip_id: str = "",
) -> list[dict[str, Any]]:
    """Group positive ALLOW frames into contiguous temporal events."""
    ordered = sorted(frames, key=lambda f: int(f["timestamp_ms"]))
    events: list[dict[str, Any]] = []
    run: list[dict[str, Any]] = []

    def _flush() -> None:
        if len(run) >= min_consecutive:
            cid = clip_id or str(run[0].get("clip_id", "unknown"))
            probs = [float(f["smoke_probability"]) for f in run if f.get("smoke_probability") is not None]
            events.append({
                "event_id": f"{cid}:pred:{len(events) + 1:02d}",
                "clip_id": cid,
                "start_ms": int(run[0]["timestamp_ms"]),
                "end_ms": int(run[-1]["timestamp_ms"]),
                "frame_count": len(run),
                "max_probability": round(max(probs), 4) if probs else None,
            })

    for frame in ordered:
        is_pos = (
            frame.get("action", "ALLOW") == "ALLOW"
            and frame.get("predicted_label") == "smoke_or_fire"
        )
        if not is_pos:
            continue
        ts = int(frame["timestamp_ms"])
        if not run:
            run.append(frame)
        elif ts - int(run[-1]["timestamp_ms"]) <= max_gap_ms:
            run.append(frame)
        else:
            _flush()
            run = [frame]
    _flush()
    return events


def match_events(
    pred_events: list[dict[str, Any]],
    ref_events: list[dict[str, Any]],
    tolerance_ms: int = 0,
) -> dict[str, list[dict[str, Any]]]:
    """Greedy earliest-match overlap matching between predicted and reference events."""
    preds = sorted(pred_events, key=lambda e: (int(e["start_ms"]), int(e["end_ms"])))
    refs = sorted(ref_events, key=lambda e: (int(e["start_ms"]), int(e["end_ms"])))
    used_pred: set[int] = set()
    matched: list[dict[str, Any]] = []
    missed: list[dict[str, Any]] = []

    for r in refs:
        r_start = int(r["start_ms"])
        r_end = int(r["end_ms"])
        match_idx: int | None = None
        for idx, p in enumerate(preds):
            if idx in used_pred:
                continue
            p_start = int(p["start_ms"])
            p_end = int(p["end_ms"])
            if p_start <= r_end + tolerance_ms and p_end >= r_start - tolerance_ms:
                match_idx = idx
                break
        if match_idx is not None:
            used_pred.add(match_idx)
            p = preds[match_idx]
            matched.append({
                "ref_event_id": r.get("event_id", ""),
                "pred_event_id": p.get("event_id", ""),
                "clip_id": r.get("clip_id", p.get("clip_id", "")),
                "ref_start_ms": r_start,
                "ref_end_ms": r_end,
                "pred_start_ms": int(p["start_ms"]),
                "pred_end_ms": int(p["end_ms"]),
                "detection_delay_ms": int(p["start_ms"]) - r_start,
            })
        else:
            missed.append({
                "ref_event_id": r.get("event_id", ""),
                "clip_id": r.get("clip_id", ""),
                "start_ms": r_start,
                "end_ms": r_end,
            })

    false_alarms = [
        {
            "pred_event_id": p.get("event_id", ""),
            "clip_id": p.get("clip_id", ""),
            "start_ms": int(p["start_ms"]),
            "end_ms": int(p["end_ms"]),
        }
        for idx, p in enumerate(preds)
        if idx not in used_pred
    ]
    return {
        "matched_events": matched,
        "missed_events": missed,
        "false_alarm_events": false_alarms,
    }


def _safe_ratio(num: int, den: int) -> float | dict[str, str]:
    if den <= 0:
        return {"status": "unavailable", "reason": "zero_denominator"}
    return round(num / den, 6)


def _compute_frame_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    errors: list[dict[str, Any]] = []
    for r in rows:
        gt = r["ground_truth"]
        pred = r["predicted_label"]
        if gt == "smoke_or_fire" and pred == "smoke_or_fire":
            tp += 1
        elif gt == "no_smoke" and pred == "smoke_or_fire":
            fp += 1
            errors.append({**r, "error_type": "false_positive"})
        elif gt == "smoke_or_fire" and pred == "no_smoke":
            fn += 1
            errors.append({**r, "error_type": "false_negative"})
        elif gt == "no_smoke" and pred == "no_smoke":
            tn += 1
    total = tp + fp + fn + tn
    precision = _safe_ratio(tp, tp + fp)
    recall = _safe_ratio(tp, tp + fn)
    if isinstance(precision, float) and isinstance(recall, float) and (precision + recall) > 0:
        f1: float | dict[str, str] = round(2 * precision * recall / (precision + recall), 6)
    else:
        f1 = {"status": "unavailable", "reason": "zero_denominator"}
    return {
        "evaluated_frames": total,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "accuracy": _safe_ratio(tp + tn, total),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "frame_errors": errors,
    }


def evaluate_manifest_predictions(
    manifest: dict[str, Any],
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate a conforming clip manifest with zero silent omissions and explicit availability."""
    pol = policy or load_temporal_policy()
    agg = pol["aggregation"]
    default_scene = pol["validation"]["missing_scene_condition_default"]
    annotation_level = manifest.get("annotation_level", "clip_level")
    clips = manifest.get("clips", [])

    clip_results: list[dict[str, Any]] = []
    scored_rows: list[dict[str, Any]] = []
    scene_clip_counts: dict[str, int] = {}
    scene_frame_rows: dict[str, list[dict[str, Any]]] = {}
    scene_frame_counts: dict[str, int] = {}

    has_event_annotations = (annotation_level == "event_intervals")
    all_matched: list[dict[str, Any]] = []
    all_missed: list[dict[str, Any]] = []
    all_false_alarms: list[dict[str, Any]] = []
    total_ref_events = 0
    total_duration_ms = 0
    completed_clips = 0
    failed_clips = 0

    for clip in clips:
        valid, reasons = validate_clip_entry(clip, pol)
        cid = str(clip.get("clip_id", "<missing>")) if isinstance(clip, dict) else "<invalid>"
        if not valid:
            failed_clips += 1
            clip_results.append({
                "clip_id": cid,
                "terminal_status": "FAILED",
                "failure_reasons": reasons,
                "frame_count": len(clip.get("frames", [])) if isinstance(clip, dict) and isinstance(clip.get("frames"), list) else 0,
            })
            continue

        completed_clips += 1
        frames = clip["frames"]
        clip_scene = _normalize_scene(clip.get("scene_condition"), default_scene)
        scene_clip_counts[clip_scene] = scene_clip_counts.get(clip_scene, 0) + 1

        duration_ms = clip.get("evaluated_duration_ms")
        if isinstance(duration_ms, int) and not isinstance(duration_ms, bool) and duration_ms > 0:
            total_duration_ms += duration_ms

        for f in frames:
            f_scene = _normalize_scene(f.get("scene_condition"), clip_scene)
            scene_frame_counts[f_scene] = scene_frame_counts.get(f_scene, 0) + 1
            gt = f.get("ground_truth")
            pred = f.get("predicted_label")
            if gt in {"smoke_or_fire", "no_smoke"} and pred in {"smoke_or_fire", "no_smoke"} and f.get("action", "ALLOW") == "ALLOW":
                row = {
                    "clip_id": cid,
                    "frame_ref": f.get("frame_ref", ""),
                    "timestamp_ms": int(f["timestamp_ms"]),
                    "scene_condition": f_scene,
                    "ground_truth": gt,
                    "predicted_label": pred,
                    "smoke_probability": f.get("smoke_probability"),
                }
                scored_rows.append(row)
                scene_frame_rows.setdefault(f_scene, []).append(row)

        pred_events = aggregate_predicted_events(
            frames,
            min_consecutive=int(agg["min_consecutive_positives"]),
            max_gap_ms=int(agg["max_gap_ms"]),
            clip_id=cid,
        )

        clip_has_refs = "reference_events" in clip and isinstance(clip["reference_events"], list)
        if clip_has_refs:
            has_event_annotations = True
            refs = [
                {**r, "clip_id": r.get("clip_id", cid)}
                for r in clip["reference_events"]
            ]
            total_ref_events += len(refs)
            matched = match_events(pred_events, refs, tolerance_ms=int(agg["event_overlap_tolerance_ms"]))
            all_matched.extend(matched["matched_events"])
            all_missed.extend(matched["missed_events"])
            all_false_alarms.extend(matched["false_alarm_events"])

        clip_results.append({
            "clip_id": cid,
            "terminal_status": "COMPLETED",
            "failure_reasons": [],
            "scene_condition": clip_scene,
            "frame_count": len(frames),
            "predicted_events": pred_events,
        })

    # Frame metrics
    frame_metrics: dict[str, Any] | None = _compute_frame_metrics(scored_rows) if scored_rows else None

    # Event metrics & false alarms per hour (OUT-03 strict availability)
    supported_metrics: list[str] = []
    unsupported_metrics: list[str] = []
    if frame_metrics is not None:
        supported_metrics.append("frame_metrics")
    else:
        unsupported_metrics.append("frame_metrics")

    if has_event_annotations:
        if total_ref_events > 0:
            event_recall: float | dict[str, str] = round(len(all_matched) / total_ref_events, 6)
            supported_metrics.append("event_recall")
        else:
            event_recall = {"status": "unavailable", "reason": "zero_reference_events"}
            unsupported_metrics.append("event_recall")
        missed_count: int | dict[str, str] = len(all_missed)
        supported_metrics.append("missed_event_count")
        if all_matched:
            delays = [m["detection_delay_ms"] for m in all_matched]
            med_delay: float | dict[str, str] = round(float(statistics.median(delays)), 2)
            supported_metrics.append("median_detection_delay_ms")
        else:
            med_delay = {"status": "unavailable", "reason": "no_matched_events"}
            unsupported_metrics.append("median_detection_delay_ms")

        if total_duration_ms > 0:
            hours = total_duration_ms / 3_600_000.0
            fa_per_hour: float | dict[str, str] = round(len(all_false_alarms) / hours, 6)
            supported_metrics.append("false_alarms_per_hour")
        else:
            fa_per_hour = {"status": "unavailable", "reason": "no_evaluated_duration_ms"}
            unsupported_metrics.append("false_alarms_per_hour")

        event_metrics: dict[str, Any] = {
            "status": "computed",
            "reference_event_count": total_ref_events,
            "matched_event_count": len(all_matched),
            "missed_event_count": missed_count,
            "false_alarm_event_count": len(all_false_alarms),
            "event_recall": event_recall,
            "median_detection_delay_ms": med_delay,
            "evaluated_duration_ms": total_duration_ms,
            "false_alarms_per_hour": fa_per_hour,
            "matched_events": all_matched,
            "missed_event_traces": all_missed,
            "false_alarm_traces": all_false_alarms,
        }
    else:
        unavail = {"status": "unavailable", "reason": "no_event_interval_annotations"}
        unavail_fa = {"status": "unavailable", "reason": "no_negative_duration_or_event_intervals"}
        unsupported_metrics.extend([
            "event_recall",
            "missed_event_count",
            "median_detection_delay_ms",
            "false_alarms_per_hour",
        ])
        event_metrics = {
            "status": "unavailable",
            "reason": "no_event_interval_annotations",
            "reference_event_count": unavail,
            "matched_event_count": unavail,
            "missed_event_count": unavail,
            "false_alarm_event_count": unavail_fa,
            "event_recall": unavail,
            "median_detection_delay_ms": unavail,
            "false_alarms_per_hour": unavail_fa,
            "matched_events": [],
            "missed_event_traces": [],
            "false_alarm_traces": [],
        }

    # Scene stratification (RAI-04 / EC-04: preserve explicit 'unknown')
    by_scene: dict[str, Any] = {}
    for sc in sorted(set(scene_clip_counts.keys()) | set(scene_frame_counts.keys())):
        rows = scene_frame_rows.get(sc, [])
        by_scene[sc] = {
            "clip_count": scene_clip_counts.get(sc, 0),
            "frame_count": scene_frame_counts.get(sc, 0),
            "frame_metrics": _compute_frame_metrics(rows) if rows else {"status": "unavailable", "reason": "no_labeled_frames"},
        }

    silent_omissions = len(clips) - (completed_clips + failed_clips)
    return {
        "summary": {
            "dataset_id": manifest.get("dataset_id", "unknown_dataset"),
            "annotation_level": annotation_level,
            "policy_id": pol["policy_id"],
            "policy_version": pol["version"],
            "clip_accounting": {
                "planned": len(clips),
                "completed": completed_clips,
                "failed": failed_clips,
                "silent_omissions": silent_omissions,
            },
            "supported_metrics": supported_metrics,
            "unsupported_metrics": unsupported_metrics,
            "research_disclaimer": RAI01_DISCLAIMER,
        },
        "frame_metrics": frame_metrics if frame_metrics is not None else {"status": "unavailable", "reason": "no_labeled_frames"},
        "event_metrics": event_metrics,
        "scene_coverage": by_scene,
        "clip_results": clip_results,
    }