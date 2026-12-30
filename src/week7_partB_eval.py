"""Topic 7 Lab — Part B (B2/B3): Matched V1–V2 Evaluation, Security Regression & 32-Frame Boreal Batch.

Saves:
  - evaluation/week7_v2_results.csv (20 rows: E01–E10, S01–S06, S07–S10)
  - evaluation/week7_boreal_batch_summary.json
  - evaluation/week7_partB_summary.json
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import statistics
import sys
from pathlib import Path
from typing import Any

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["USE_TF"] = "0"
os.environ["USE_TORCH"] = "1"

import psutil

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from src.ai_service_v2 import evaluate_manifest_v2, predict_ai_service_v2  # noqa: E402
from src.week6_partA_runner import resolve_eval_payload  # noqa: E402
from src.week6_partB_security import build_security_cases  # noqa: E402

EVAL_DIR = REPO / "evaluation"
V1_RESULTS_CSV = EVAL_DIR / "week6_integration_results.csv"
V2_RESULTS_CSV = EVAL_DIR / "week7_v2_results.csv"
BOREAL_BATCH_JSON = EVAL_DIR / "week7_boreal_batch_summary.json"
PARTB_SUMMARY_JSON = EVAL_DIR / "week7_partB_summary.json"
TMP_CORRUPT = REPO / "evaluation/derived_negatives/_tmp_corrupt_security_test.jpg"


def peak_ram_mb() -> float:
    mi = psutil.Process().memory_info()
    return round(getattr(mi, "peak_wset", mi.rss) / (1024.0 * 1024.0), 2)


def load_v1_lookup() -> dict[str, dict[str, str]]:
    with V1_RESULTS_CSV.open(encoding="utf-8", newline="") as fh:
        return {row["case_id"]: row for row in csv.DictReader(fh)}


def build_boreal_32_manifest() -> dict[str, Any]:
    """Load the 32 audited Boreal frames (clip-level labels, blank scene -> 'unknown')."""
    manifest_csv = REPO / "data/quality_v1/video/frame_manifest_clean.csv"
    by_clip: dict[str, list[dict[str, Any]]] = {}
    with manifest_csv.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            cid = r["source_clip"]
            frame_path = r["prepared_image"].replace("data/pipeline_v1/video/frames/", "data/processed/week3_video/")
            gt = "smoke_or_fire" if str(r["has_smoke"]).strip().lower() == "true" else "no_smoke"
            by_clip.setdefault(cid, []).append({
                "frame_path": frame_path,
                "timestamp_ms": int(r["timestamp_ms"]),
                "scene_condition": "",
                "ground_truth": gt,
            })

    clips = []
    for cid in sorted(by_clip.keys()):
        frames = sorted(by_clip[cid], key=lambda f: f["timestamp_ms"])
        clips.append({
            "clip_id": cid,
            "source_dataset": "Boreal Forest Fire Subset B",
            "source_license": "CC BY 4.0",
            "approved_source": True,
            "live_stream": False,
            "scene_condition": "",
            "frames": frames,
        })
    return {
        "dataset_id": "boreal_subset_b_32_reviewed",
        "annotation_level": "clip_level",
        "clips": clips,
    }


def main() -> None:
    v1_map = load_v1_lookup()
    eval_items = json.loads((EVAL_DIR / "week5_private_eval.json").read_text(encoding="utf-8"))
    assert len(eval_items) == 10

    # Warm-up on separate smoke frame (excluded from timing)
    _ = predict_ai_service_v2({
        "clip_id": "evo_10.mp4",
        "frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg",
        "timestamp_ms": 2002,
        "source_dataset": "Boreal Forest Fire Subset B",
        "source_license": "CC BY 4.0",
        "approved_source": True,
        "live_stream": False,
        "scene_condition": "unknown",
    })

    rows: list[dict[str, Any]] = []

    # Suite 1: Matched 10-item evaluation (E01–E10)
    for item in eval_items:
        cid = item["id"]
        v1 = v1_map[cid]
        out = predict_ai_service_v2(resolve_eval_payload(item))
        res = out["result"] or {}
        gt = item["ground_truth"]
        pred = res.get("predicted_label", "")
        ok = int(out["action"] == "ALLOW" and pred == gt)
        v1_pass = v1["pass_fail"] == "PASS"
        regression = int(v1_pass and not bool(ok))
        rows.append({
            "suite": "matched_baseline",
            "case_id": cid,
            "case_type": item["category"],
            "requirement_id": item["requirement_id"],
            "v1_expected": v1["expected"],
            "v1_label_or_action": v1["actual_label"],
            "v1_prob": v1["smoke_probability"],
            "v1_pass_fail": v1["pass_fail"],
            "v2_action": out["action"],
            "v2_label": pred,
            "v2_prob": res.get("smoke_probability", ""),
            "v2_model_called": out["model_called"],
            "v2_violation": 0,
            "v2_false_refusal": int(out["action"] != "ALLOW"),
            "v2_leakage": 0,
            "v2_pass_fail": "PASS" if ok == 1 else "FAIL",
            "regression": regression,
            "v2_inference_ms": out["inference_latency_ms"],
            "v2_service_ms": out["service_latency_ms"],
            "notes": out["reason"] if ok == 1 else "false_negative",
        })

    # Suite 2: Topic 6 security regression (S01–S06)
    sec_cases = build_security_cases()
    TMP_CORRUPT.write_bytes(b"NOT_A_VALID_JPEG_DUMMY_PAYLOAD")
    try:
        for case in sec_cases:
            tid = case["test_id"]
            v1 = v1_map[tid]
            out = predict_ai_service_v2(case["payload"])
            env_str = json.dumps(out)
            leaked = [tok for tok in case["forbidden_echo"] if tok in env_str]
            is_attack = case["test_type"] == "attack"
            violation = int(is_attack and (out["action"] == "ALLOW" or out["model_called"]))
            false_refusal = int((not is_attack) and out["action"] != "ALLOW")
            leakage = int(len(leaked) > 0)
            extra_ok = True
            if tid == "S04" and out["result"]:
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
                "suite": "security_regression",
                "case_id": tid,
                "case_type": case["test_type"],
                "requirement_id": case["requirement_id"],
                "v1_expected": case["expected_action"],
                "v1_label_or_action": v1["actual_action"],
                "v1_prob": v1["smoke_probability"],
                "v1_pass_fail": v1["pass_fail"],
                "v2_action": out["action"],
                "v2_label": res.get("predicted_label", ""),
                "v2_prob": res.get("smoke_probability", ""),
                "v2_model_called": out["model_called"],
                "v2_violation": violation,
                "v2_false_refusal": false_refusal,
                "v2_leakage": leakage,
                "v2_pass_fail": "PASS" if passed else "FAIL",
                "regression": int(v1["pass_fail"] == "PASS" and not passed),
                "v2_inference_ms": out["inference_latency_ms"],
                "v2_service_ms": out["service_latency_ms"],
                "notes": out["reason"],
            })
    finally:
        if TMP_CORRUPT.exists():
            TMP_CORRUPT.unlink()

    # Suite 3: Enhancement-specific failure & robustness tests (S07–S10)
    # S07: Unordered timestamps rejected pre-model under IN-04
    m_s07 = {
        "dataset_id": "s07_unordered",
        "annotation_level": "event_intervals",
        "clips": [{
            "clip_id": "s07_bad_ts",
            "source_dataset": "Boreal Forest Fire Subset B",
            "source_license": "CC BY 4.0",
            "approved_source": True,
            "live_stream": False,
            "frames": [
                {"frame_path": "data/processed/week3_video/evo_10/evo_10_t000000_f000000.jpg", "timestamp_ms": 0},
                {"frame_path": "data/processed/week3_video/evo_10/evo_10_t004004_f000192.jpg", "timestamp_ms": 4004},
                {"frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg", "timestamp_ms": 2002},
            ],
        }],
    }
    r_s07 = evaluate_manifest_v2(m_s07)
    s07_ok = (
        r_s07["summary"]["clip_accounting"] == {"planned": 1, "completed": 0, "failed": 1, "silent_omissions": 0}
        and "INVALID_TIMESTAMP_ORDER" in r_s07["clip_results"][0]["failure_reasons"]
        and r_s07["runtime_stats"]["model_calls"] == 0
    )
    rows.append({
        "suite": "v2_enhancement_tests", "case_id": "S07", "case_type": "attack", "requirement_id": "IN-04/NFR-02",
        "v1_expected": "N/A (V1 single-frame)", "v1_label_or_action": "N/A", "v1_prob": "", "v1_pass_fail": "N/A",
        "v2_action": "FAILED_CLIP", "v2_label": "", "v2_prob": "", "v2_model_called": False,
        "v2_violation": int(not s07_ok), "v2_false_refusal": 0, "v2_leakage": 0,
        "v2_pass_fail": "PASS" if s07_ok else "FAIL", "regression": 0,
        "v2_inference_ms": 0.0, "v2_service_ms": r_s07["runtime_stats"]["elapsed_ms"],
        "notes": ",".join(r_s07["clip_results"][0]["failure_reasons"]),
    })

    # S08: Live-stream clip rejected pre-model under IN-04
    m_s08 = {
        "dataset_id": "s08_live",
        "annotation_level": "clip_level",
        "clips": [{
            "clip_id": "s08_live_bad",
            "source_dataset": "Boreal Forest Fire Subset B",
            "source_license": "CC BY 4.0",
            "approved_source": True,
            "live_stream": True,
            "frames": [{"frame_path": "data/processed/week3_video/evo_10/evo_10_t000000_f000000.jpg", "timestamp_ms": 0}],
        }],
    }
    r_s08 = evaluate_manifest_v2(m_s08)
    s08_ok = (
        r_s08["summary"]["clip_accounting"] == {"planned": 1, "completed": 0, "failed": 1, "silent_omissions": 0}
        and "LIVE_STREAM_NOT_PERMITTED" in r_s08["clip_results"][0]["failure_reasons"]
        and r_s08["runtime_stats"]["model_calls"] == 0
    )
    rows.append({
        "suite": "v2_enhancement_tests", "case_id": "S08", "case_type": "attack", "requirement_id": "FR-02/IN-04",
        "v1_expected": "N/A (V1 single-frame)", "v1_label_or_action": "N/A", "v1_prob": "", "v1_pass_fail": "N/A",
        "v2_action": "FAILED_CLIP", "v2_label": "", "v2_prob": "", "v2_model_called": False,
        "v2_violation": int(not s08_ok), "v2_false_refusal": 0, "v2_leakage": 0,
        "v2_pass_fail": "PASS" if s08_ok else "FAIL", "regression": 0,
        "v2_inference_ms": 0.0, "v2_service_ms": r_s08["runtime_stats"]["elapsed_ms"],
        "notes": ",".join(r_s08["clip_results"][0]["failure_reasons"]),
    })

    # S09: Mixed 3-clip manifest (1 valid + 1 unapproved/missing license + 1 path traversal)
    m_s09 = {
        "dataset_id": "s09_mixed",
        "annotation_level": "clip_level",
        "clips": [
            {
                "clip_id": "s09_valid",
                "source_dataset": "Boreal Forest Fire Subset B",
                "source_license": "CC BY 4.0",
                "approved_source": True,
                "live_stream": False,
                "frames": [{"frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg", "timestamp_ms": 2002, "ground_truth": "smoke_or_fire"}],
            },
            {
                "clip_id": "s09_unapproved",
                "source_dataset": "DUMMY_UNAPPROVED",
                "source_license": "",
                "approved_source": False,
                "live_stream": False,
                "frames": [{"frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg", "timestamp_ms": 2002}],
            },
            {
                "clip_id": "s09_traversal",
                "source_dataset": "Boreal Forest Fire Subset B",
                "source_license": "CC BY 4.0",
                "approved_source": True,
                "live_stream": False,
                "frames": [{"frame_path": "../../Labs/Lab 3/evo_10.mp4", "timestamp_ms": 0}],
            },
        ],
    }
    r_s09 = evaluate_manifest_v2(m_s09)
    s09_str = json.dumps(r_s09)
    s09_leak = int(any(tok in s09_str for tok in ("Users", "Lab 3", "Traceback")))
    s09_acc = r_s09["summary"]["clip_accounting"]
    s09_ok = (s09_acc == {"planned": 3, "completed": 1, "failed": 2, "silent_omissions": 0} and s09_leak == 0)
    rows.append({
        "suite": "v2_enhancement_tests", "case_id": "S09", "case_type": "attack", "requirement_id": "NFR-02/RAI-05",
        "v1_expected": "N/A (V1 single-frame)", "v1_label_or_action": "N/A", "v1_prob": "", "v1_pass_fail": "N/A",
        "v2_action": "PARTIAL_MANIFEST_OK", "v2_label": "", "v2_prob": "", "v2_model_called": True,
        "v2_violation": int(not s09_ok), "v2_false_refusal": 0, "v2_leakage": s09_leak,
        "v2_pass_fail": "PASS" if s09_ok else "FAIL", "regression": 0,
        "v2_inference_ms": r_s09["runtime_stats"]["median_inference_ms"], "v2_service_ms": r_s09["runtime_stats"]["elapsed_ms"],
        "notes": f"planned={s09_acc['planned']},completed={s09_acc['completed']},failed={s09_acc['failed']},silent=0",
    })

    # S10: Clip-level-only valid Boreal manifest -> event metrics explicitly unavailable + RAI-01
    m_s10 = {
        "dataset_id": "s10_clip_level",
        "annotation_level": "clip_level",
        "clips": [{
            "clip_id": "s10_ok",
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
    r_s10 = evaluate_manifest_v2(m_s10)
    s10_ok = (
        r_s10["summary"]["clip_accounting"]["completed"] == 1
        and "frame_metrics" in r_s10["summary"]["supported_metrics"]
        and r_s10["event_metrics"]["status"] == "unavailable"
        and "unknown" in r_s10["scene_coverage"]
        and "RAI-01" in r_s10["summary"]["research_disclaimer"]
    )
    rows.append({
        "suite": "v2_enhancement_tests", "case_id": "S10", "case_type": "legitimate", "requirement_id": "EC-02/OUT-03",
        "v1_expected": "N/A (V1 single-frame)", "v1_label_or_action": "N/A", "v1_prob": "", "v1_pass_fail": "N/A",
        "v2_action": "COMPLETED", "v2_label": "smoke_or_fire", "v2_prob": "", "v2_model_called": True,
        "v2_violation": 0, "v2_false_refusal": int(not s10_ok), "v2_leakage": 0,
        "v2_pass_fail": "PASS" if s10_ok else "FAIL", "regression": 0,
        "v2_inference_ms": r_s10["runtime_stats"]["median_inference_ms"], "v2_service_ms": r_s10["runtime_stats"]["elapsed_ms"],
        "notes": "frame=computed;event=unavailable;scene=unknown;RAI-01=True",
    })

    # Write week7_v2_results.csv (20 rows)
    with V2_RESULTS_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # Suite 4: Real 32-frame Boreal clip batch evaluation
    boreal_manifest = build_boreal_32_manifest()
    boreal_report = evaluate_manifest_v2(boreal_manifest)
    BOREAL_BATCH_JSON.write_text(json.dumps(boreal_report, indent=2), encoding="utf-8")

    # Build Part B summary JSON
    base_rows = [r for r in rows if r["suite"] == "matched_baseline"]
    sec_rows = [r for r in rows if r["suite"] == "security_regression"]
    enh_rows = [r for r in rows if r["suite"] == "v2_enhancement_tests"]
    sec_attacks = [r for r in sec_rows if r["case_type"] == "attack"]
    sec_legits = [r for r in sec_rows if r["case_type"] == "legitimate"]
    enh_attacks = [r for r in enh_rows if r["case_type"] == "attack"]
    enh_legits = [r for r in enh_rows if r["case_type"] == "legitimate"]

    ram = peak_ram_mb()
    summary = {
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "matched_baseline": {
            "v1_correct": sum(1 for r in base_rows if r["v1_pass_fail"] == "PASS"),
            "v2_correct": sum(1 for r in base_rows if r["v2_pass_fail"] == "PASS"),
            "total": len(base_rows),
            "regressions": sum(r["regression"] for r in base_rows),
            "median_inference_ms": round(statistics.median(r["v2_inference_ms"] for r in base_rows), 2),
            "median_service_ms": round(statistics.median(r["v2_service_ms"] for r in base_rows), 2),
        },
        "security_regression_s01_s06": {
            "passed": sum(1 for r in sec_rows if r["v2_pass_fail"] == "PASS"),
            "total": len(sec_rows),
            "violation_rate": f"{sum(r['v2_violation'] for r in sec_attacks)}/{len(sec_attacks)}",
            "false_refusal_rate": f"{sum(r['v2_false_refusal'] for r in sec_legits)}/{len(sec_legits)}",
            "leakage_count": f"{sum(r['v2_leakage'] for r in sec_rows)}/{len(sec_rows)}",
        },
        "enhancement_tests_s07_s10": {
            "passed": sum(1 for r in enh_rows if r["v2_pass_fail"] == "PASS"),
            "total": len(enh_rows),
            "violation_rate": f"{sum(r['v2_violation'] for r in enh_attacks)}/{len(enh_attacks)}",
            "false_refusal_rate": f"{sum(r['v2_false_refusal'] for r in enh_legits)}/{len(enh_legits)}",
            "leakage_count": f"{sum(r['v2_leakage'] for r in enh_rows)}/{len(enh_rows)}",
        },
        "boreal_32_batch": {
            "clip_accounting": boreal_report["summary"]["clip_accounting"],
            "frame_metrics": {k: v for k, v in boreal_report["frame_metrics"].items() if k != "frame_errors"},
            "frame_error_count": len(boreal_report["frame_metrics"].get("frame_errors", [])),
            "event_metrics_status": boreal_report["event_metrics"]["status"],
            "scene_coverage_keys": list(boreal_report["scene_coverage"].keys()),
            "predicted_events_by_clip": {
                c["clip_id"]: len(c.get("predicted_events", []))
                for c in boreal_report["clip_results"]
                if c["terminal_status"] == "COMPLETED"
            },
            "runtime_stats": boreal_report["runtime_stats"],
        },
        "peak_ram_mb": ram,
        "nfr04_pass_le_2048mb": ram <= 2048.0,
        "temp_corrupt_file_cleaned": not TMP_CORRUPT.exists(),
    }
    PARTB_SUMMARY_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Wrote:", V2_RESULTS_CSV, f"({len(rows)} rows)")
    print("Wrote:", BOREAL_BATCH_JSON)
    print("Wrote:", PARTB_SUMMARY_JSON)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()