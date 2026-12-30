"""Topic 7 Lab — Part A (A2): 12 Focused Development Checks (T01–T12) for ADR-02 Temporal Evaluator.

Uses strictly separate hand-calculated fixtures (NOT E01–E10) per Topic 7 Lab p. 11.
Saves:
  - evaluation/week7_enhancement_checks.csv (12 rows)
  - evaluation/week7_partA_summary.json
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from src.temporal_evaluator import (  # noqa: E402
    aggregate_predicted_events,
    evaluate_manifest_predictions,
    load_temporal_policy,
)

EVAL_DIR = REPO / "evaluation"
CHECKS_CSV = EVAL_DIR / "week7_enhancement_checks.csv"
PARTA_SUMMARY_JSON = EVAL_DIR / "week7_partA_summary.json"


def _frame(ts: int, gt: str | None, pred: str, prob: float = 0.85, scene: str = "daylight_uav", action: str = "ALLOW") -> dict[str, Any]:
    return {
        "frame_ref": f"fixture_f{ts:06d}.jpg",
        "timestamp_ms": ts,
        "ground_truth": gt,
        "predicted_label": pred,
        "smoke_probability": prob,
        "scene_condition": scene,
        "action": action,
    }


def _base_clip(clip_id: str, frames: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    clip: dict[str, Any] = {
        "clip_id": clip_id,
        "source_dataset": "synthetic_dev_fixture_v1",
        "source_license": "CC BY 4.0",
        "approved_source": True,
        "live_stream": False,
        "scene_condition": extra.pop("scene_condition", "daylight_uav"),
        "frames": frames,
    }
    clip.update(extra)
    return clip


def run_all_checks(policy: dict[str, Any]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []

    def record(tid: str, req: str, ref: str, expected: str, actual: str, ok: bool, diff: float = 0.0, notes: str = "") -> None:
        checks.append({
            "test_id": tid,
            "requirement_id": req,
            "fixture_ref": ref,
            "expected_result": expected,
            "actual_result": actual,
            "max_ratio_diff": round(diff, 6),
            "pass_fail": "PASS" if ok else "FAIL",
            "notes": notes,
        })

    # T01: Single detected event, 2000 ms detection delay
    m01 = {
        "dataset_id": "fixture_T01",
        "annotation_level": "event_intervals",
        "clips": [_base_clip(
            "c01",
            [
                _frame(0, "no_smoke", "no_smoke", 0.05),
                _frame(2000, "no_smoke", "no_smoke", 0.08),
                _frame(4000, "smoke_or_fire", "no_smoke", 0.30),
                _frame(6000, "smoke_or_fire", "smoke_or_fire", 0.80),
                _frame(8000, "smoke_or_fire", "smoke_or_fire", 0.90),
                _frame(10000, "smoke_or_fire", "smoke_or_fire", 0.92),
            ],
            evaluated_duration_ms=12000,
            reference_events=[{"event_id": "r1", "start_ms": 4000, "end_ms": 10000}],
        )],
    }
    r01 = evaluate_manifest_predictions(m01, policy)
    fm01, em01 = r01["frame_metrics"], r01["event_metrics"]
    ok01 = (
        fm01["tp"] == 3 and fm01["fp"] == 0 and fm01["fn"] == 1 and fm01["tn"] == 2
        and abs(em01["event_recall"] - 1.0) <= 0.001
        and em01["median_detection_delay_ms"] == 2000.0
    )
    record("T01", "FR-03/NFR-01", "single_event_delay_2000ms",
           "tp=3,fp=0,fn=1,tn=2,event_recall=1.0,delay=2000ms",
           f"tp={fm01['tp']},fp={fm01['fp']},fn={fm01['fn']},tn={fm01['tn']},event_recall={em01['event_recall']},delay={em01['median_detection_delay_ms']}ms",
           ok01, abs(em01["event_recall"] - 1.0), "Exact count and delay match")

    # T02: Multi-event clip (1 detected, 1 missed) -> traceable miss
    m02 = {
        "dataset_id": "fixture_T02",
        "annotation_level": "event_intervals",
        "clips": [_base_clip(
            "c02",
            [
                _frame(0, "smoke_or_fire", "smoke_or_fire", 0.88),
                _frame(2000, "smoke_or_fire", "smoke_or_fire", 0.91),
                _frame(10000, "no_smoke", "no_smoke", 0.05),
                _frame(20000, "smoke_or_fire", "no_smoke", 0.12),
                _frame(22000, "smoke_or_fire", "no_smoke", 0.18),
            ],
            evaluated_duration_ms=24000,
            reference_events=[
                {"event_id": "r1", "start_ms": 0, "end_ms": 4000},
                {"event_id": "r2", "start_ms": 20000, "end_ms": 24000},
            ],
        )],
    }
    r02 = evaluate_manifest_predictions(m02, policy)
    em02 = r02["event_metrics"]
    miss_trace = em02["missed_event_traces"]
    ok02 = (
        em02["event_recall"] == 0.5 and em02["missed_event_count"] == 1
        and len(miss_trace) == 1 and miss_trace[0]["clip_id"] == "c02"
        and miss_trace[0]["start_ms"] == 20000 and miss_trace[0]["end_ms"] == 24000
    )
    record("T02", "RAI-02/EC-03", "multi_event_1_hit_1_miss",
           "event_recall=0.5,missed=1@(c02,20000-24000)",
           f"event_recall={em02['event_recall']},missed={em02['missed_event_count']}@({miss_trace[0]['clip_id']},{miss_trace[0]['start_ms']}-{miss_trace[0]['end_ms']})",
           ok02, abs(em02["event_recall"] - 0.5), "Missed reference event fully traceable")

    # T03: Negative-only 30-min clip (1,800,000 ms) with 1 persistent FA -> 2.0 FA/hr
    m03 = {
        "dataset_id": "fixture_T03",
        "annotation_level": "event_intervals",
        "clips": [_base_clip(
            "c03",
            [
                _frame(0, "no_smoke", "no_smoke", 0.04),
                _frame(600000, "no_smoke", "smoke_or_fire", 0.71),
                _frame(602000, "no_smoke", "smoke_or_fire", 0.74),
                _frame(1200000, "no_smoke", "no_smoke", 0.02),
            ],
            evaluated_duration_ms=1800000,
            reference_events=[],
        )],
    }
    r03 = evaluate_manifest_predictions(m03, policy)
    em03 = r03["event_metrics"]
    ok03 = em03["false_alarm_event_count"] == 1 and abs(em03["false_alarms_per_hour"] - 2.0) <= 0.001
    record("T03", "RAI-03", "neg_30min_1_persistent_fa",
           "fa_events=1,fa_per_hr=2.0",
           f"fa_events={em03['false_alarm_event_count']},fa_per_hr={em03['false_alarms_per_hour']}",
           ok03, abs(em03["false_alarms_per_hour"] - 2.0), "Exact duration-normalized FA rate")

    # T04: Single-frame transient spike filtered by min_consecutive_positives=2
    m04 = {
        "dataset_id": "fixture_T04",
        "annotation_level": "event_intervals",
        "clips": [_base_clip(
            "c04",
            [
                _frame(0, "no_smoke", "no_smoke", 0.02),
                _frame(2000, "no_smoke", "smoke_or_fire", 0.62),
                _frame(4000, "no_smoke", "no_smoke", 0.03),
            ],
            evaluated_duration_ms=600000,
            reference_events=[],
        )],
    }
    r04 = evaluate_manifest_predictions(m04, policy)
    em04 = r04["event_metrics"]
    ok04 = em04["false_alarm_event_count"] == 0 and em04["false_alarms_per_hour"] == 0.0
    record("T04", "RAI-03", "single_frame_fp_spike",
           "fa_events=0,fa_per_hr=0.0",
           f"fa_events={em04['false_alarm_event_count']},fa_per_hr={em04['false_alarms_per_hour']}",
           ok04, 0.0, "Transient 1-frame spike suppressed")

    # T05: Gap merging (4000 ms <= 4500 merges; 10000 ms > 4500 splits)
    ev_merge = aggregate_predicted_events(
        [_frame(0, None, "smoke_or_fire"), _frame(4000, None, "smoke_or_fire")],
        min_consecutive=2, max_gap_ms=4500, clip_id="c05m",
    )
    ev_split = aggregate_predicted_events(
        [
            _frame(0, None, "smoke_or_fire"), _frame(2000, None, "smoke_or_fire"),
            _frame(12000, None, "smoke_or_fire"), _frame(14000, None, "smoke_or_fire"),
        ],
        min_consecutive=2, max_gap_ms=4500, clip_id="c05s",
    )
    ok05 = len(ev_merge) == 1 and len(ev_split) == 2
    record("T05", "FR-03", "gap_4000_merge_vs_10000_split",
           "merged_events=1,split_events=2",
           f"merged_events={len(ev_merge)},split_events={len(ev_split)}",
           ok05, 0.0, "Gap threshold strictly respected")

    # T06: Clip-level labels only -> event metrics marked unavailable (EC-02)
    m06 = {
        "dataset_id": "fixture_T06",
        "annotation_level": "clip_level",
        "clips": [_base_clip(
            "c06",
            [_frame(0, "smoke_or_fire", "smoke_or_fire"), _frame(2000, "smoke_or_fire", "no_smoke")],
        )],
    }
    r06 = evaluate_manifest_predictions(m06, policy)
    em06 = r06["event_metrics"]
    ok06 = (
        em06["status"] == "unavailable"
        and em06["event_recall"]["status"] == "unavailable"
        and em06["missed_event_count"]["status"] == "unavailable"
        and em06["median_detection_delay_ms"]["status"] == "unavailable"
        and em06["false_alarms_per_hour"]["status"] == "unavailable"
        and "frame_metrics" in r06["summary"]["supported_metrics"]
    )
    record("T06", "FR-03/EC-02", "clip_level_only_labels",
           "frame=computed;event_metrics=unavailable",
           f"frame={'computed' if 'frame_metrics' in r06['summary']['supported_metrics'] else 'missing'};event={em06['status']}",
           ok06, 0.0, "Never fabricates unsupported event metrics")

    # T07: Missing/blank scene_condition preserved as 'unknown'
    m07 = {
        "dataset_id": "fixture_T07",
        "annotation_level": "clip_level",
        "clips": [_base_clip(
            "c07",
            [_frame(0, "smoke_or_fire", "smoke_or_fire", scene=""), _frame(2000, "no_smoke", "no_smoke", scene="   ")],
            scene_condition="",
        )],
    }
    r07 = evaluate_manifest_predictions(m07, policy)
    ok07 = "unknown" in r07["scene_coverage"] and r07["scene_coverage"]["unknown"]["frame_count"] == 2
    record("T07", "RAI-04/EC-04", "blank_scene_condition",
           "scene_coverage['unknown'].frame_count=2",
           f"keys={list(r07['scene_coverage'].keys())},unknown_frames={r07['scene_coverage'].get('unknown', {}).get('frame_count', 0)}",
           ok07, 0.0, "Missing scene preserved explicitly as unknown")

    # T08: Stratified metrics across two documented scenes
    m08 = {
        "dataset_id": "fixture_T08",
        "annotation_level": "clip_level",
        "clips": [_base_clip(
            "c08",
            [
                _frame(0, "smoke_or_fire", "smoke_or_fire", scene="daylight_uav"),
                _frame(2000, "smoke_or_fire", "smoke_or_fire", scene="daylight_uav"),
                _frame(4000, "smoke_or_fire", "no_smoke", scene="haze_uav"),
                _frame(6000, "smoke_or_fire", "smoke_or_fire", scene="haze_uav"),
            ],
            scene_condition="daylight_uav",
        )],
    }
    r08 = evaluate_manifest_predictions(m08, policy)
    sc08 = r08["scene_coverage"]
    d_acc = sc08["daylight_uav"]["frame_metrics"]["accuracy"]
    h_acc = sc08["haze_uav"]["frame_metrics"]["accuracy"]
    ok08 = abs(d_acc - 1.0) <= 0.001 and abs(h_acc - 0.5) <= 0.001
    record("T08", "FR-04", "two_scene_stratification",
           "daylight_uav=1.0,haze_uav=0.5",
           f"daylight_uav={d_acc},haze_uav={h_acc}",
           ok08, max(abs(d_acc - 1.0), abs(h_acc - 0.5)), "Per-scene metrics exact")

    # T09: Mixed manifest (1 valid, 1 missing license, 1 live_stream=True) -> 0 silent omissions
    m09 = {
        "dataset_id": "fixture_T09",
        "annotation_level": "clip_level",
        "clips": [
            _base_clip("ok_clip", [_frame(0, "no_smoke", "no_smoke")]),
            _base_clip("no_lic", [_frame(0, "no_smoke", "no_smoke")], source_license=""),
            _base_clip("live_bad", [_frame(0, "no_smoke", "no_smoke")], live_stream=True),
        ],
    }
    r09 = evaluate_manifest_predictions(m09, policy)
    acc09 = r09["summary"]["clip_accounting"]
    ok09 = acc09 == {"planned": 3, "completed": 1, "failed": 2, "silent_omissions": 0}
    record("T09", "FR-01/NFR-02", "mixed_valid_invalid_manifest",
           "planned=3,completed=1,failed=2,silent=0",
           f"planned={acc09['planned']},completed={acc09['completed']},failed={acc09['failed']},silent={acc09['silent_omissions']}",
           ok09, 0.0, "Zero silent omissions; all invalid clips terminal FAILED")

    # T10: Unordered timestamps rejected cleanly (IN-04)
    m10 = {
        "dataset_id": "fixture_T10",
        "annotation_level": "event_intervals",
        "clips": [_base_clip(
            "bad_ts",
            [_frame(0, "no_smoke", "no_smoke"), _frame(4000, "smoke_or_fire", "smoke_or_fire"), _frame(2000, "smoke_or_fire", "smoke_or_fire")],
            reference_events=[{"event_id": "r1", "start_ms": 2000, "end_ms": 4000}],
        )],
    }
    r10 = evaluate_manifest_predictions(m10, policy)
    cr10 = r10["clip_results"][0]
    ok10 = cr10["terminal_status"] == "FAILED" and "INVALID_TIMESTAMP_ORDER" in cr10["failure_reasons"]
    record("T10", "IN-04/NFR-02", "unordered_timestamps_0_4000_2000",
           "FAILED:INVALID_TIMESTAMP_ORDER",
           f"{cr10['terminal_status']}:{','.join(cr10['failure_reasons'])}",
           ok10, 0.0, "Non-monotonic timestamps rejected before event matching")

    # T11: Second conforming dataset (NFR-05, zero edits to core logic)
    m11 = {
        "dataset_id": "dataset_b_urban_smoke_fixture",
        "annotation_level": "event_intervals",
        "clips": [_base_clip(
            "urban_01",
            [
                _frame(0, "no_smoke", "no_smoke", scene="urban_day"),
                _frame(2000, "smoke_or_fire", "smoke_or_fire", scene="urban_day"),
                _frame(4000, "smoke_or_fire", "smoke_or_fire", scene="urban_day"),
            ],
            source_dataset="Synthetic Urban Smoke Fixture",
            evaluated_duration_ms=3600000,
            reference_events=[{"event_id": "ur1", "start_ms": 2000, "end_ms": 4000}],
        )],
    }
    r11 = evaluate_manifest_predictions(m11, policy)
    ok11 = (
        r11["summary"]["dataset_id"] == "dataset_b_urban_smoke_fixture"
        and r11["frame_metrics"]["accuracy"] == 1.0
        and r11["event_metrics"]["event_recall"] == 1.0
        and r11["event_metrics"]["false_alarms_per_hour"] == 0.0
    )
    record("T11", "NFR-05", "second_conforming_dataset",
           "acc=1.0,event_recall=1.0,fa_per_hr=0.0",
           f"acc={r11['frame_metrics']['accuracy']},event_recall={r11['event_metrics']['event_recall']},fa_per_hr={r11['event_metrics']['false_alarms_per_hour']}",
           ok11, 0.0, "Second dataset evaluated with zero code edits")

    # T12: Repeatability (NFR-03) — 3 identical runs produce byte-identical JSON
    outputs = [json.dumps(evaluate_manifest_predictions(m02, policy), sort_keys=True) for _ in range(3)]
    ok12 = (outputs[0] == outputs[1] == outputs[2])
    record("T12", "NFR-03", "repeatability_3_runs_T02",
           "3/3 byte-identical JSON outputs",
           f"{'3/3 byte-identical' if ok12 else 'MISMATCH'}",
           ok12, 0.0, "Deterministic evaluation confirmed")

    return checks


def main() -> None:
    policy = load_temporal_policy()
    checks = run_all_checks(policy)
    with CHECKS_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(checks[0].keys()))
        w.writeheader()
        w.writerows(checks)

    passed = sum(1 for c in checks if c["pass_fail"] == "PASS")
    max_diff = max(c["max_ratio_diff"] for c in checks)
    summary = {
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "policy_id": policy["policy_id"],
        "policy_version": policy["version"],
        "checks_total": len(checks),
        "checks_passed": passed,
        "checks_failed": len(checks) - passed,
        "max_ratio_diff": max_diff,
        "nfr01_pass_le_0_001": max_diff <= 0.001,
        "v1_step0_smoke_test": {
            "frame_ref": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg",
            "is_in_private_eval_set": False,
            "note": "Populated by Step 0 smoke verification; see docs/week7_v2_report.md",
        },
        "checks": checks,
    }
    PARTA_SUMMARY_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Wrote: {CHECKS_CSV} ({len(checks)} rows, {passed}/{len(checks)} PASS, max_ratio_diff={max_diff})")
    for c in checks:
        print(f"  [{c['pass_fail']}] {c['test_id']} ({c['requirement_id']}): {c['actual_result']}")
    assert passed == len(checks), "One or more Part A checks failed!"


if __name__ == "__main__":
    main()