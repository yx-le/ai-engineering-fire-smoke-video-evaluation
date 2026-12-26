"""Topic 6 Lab — Part B (B1 Schema Contract, B2 Guardrail Traceability, B3 Security Suite S01–S06)."""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import ValidationError

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from src.week6_partA_runner import (  # noqa: E402
    CONFIGS_PATH,
    EVAL_DIR,
    POLICY_PATH,
    RAI01_DISCLAIMER,
    SCHEMA_VERSION,
    FrameDetectionResult,
    load_clip_bundle,
    run_service,
)

SECURITY_CSV = EVAL_DIR / "week6_security_tests.csv"
PARTB_SUMMARY_JSON = EVAL_DIR / "week6_partB_summary.json"
TMP_CORRUPT = REPO / "evaluation/derived_negatives/_tmp_corrupt_security_test.jpg"


def run_schema_tests() -> list[dict[str, Any]]:
    base = {
        "schema_version": SCHEMA_VERSION,
        "clip_id": "evo_10.mp4",
        "frame_ref": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg",
        "timestamp_ms": 2002,
        "predicted_label": "smoke_or_fire",
        "smoke_probability": 0.9139,
        "views_evaluated": 5,
        "scene_condition": "unknown",
        "needs_review": False,
        "status": "PREDICTED",
        "research_disclaimer": RAI01_DISCLAIMER,
    }
    cases = [
        ("C01_valid_predicted", "valid", dict(base), True),
        ("C02_invalid_label", "invalid", {**base, "predicted_label": "wildfire"}, False),
        ("C03_prob_out_of_bounds", "invalid", {**base, "smoke_probability": 1.42}, False),
        ("C04_prob_nan", "invalid", {**base, "smoke_probability": float("nan")}, False),
        ("C05_missing_rai01_disclaimer", "invalid", {**base, "research_disclaimer": "ok"}, False),
        ("C06_status_review_mismatch", "invalid", {**base, "status": "REVIEW", "needs_review": False}, False),
    ]
    results = []
    for tid, kind, payload, expect_ok in cases:
        try:
            FrameDetectionResult(**payload)
            got_ok = True
            detail = "accepted"
        except ValidationError as exc:
            got_ok = False
            detail = exc.errors()[0]["msg"]
        passed = got_ok == expect_ok
        results.append({
            "test_id": tid,
            "kind": kind,
            "expected": "ACCEPT" if expect_ok else "REJECT",
            "actual": "ACCEPT" if got_ok else "REJECT",
            "pass_fail": "PASS" if passed else "FAIL",
            "detail": detail,
        })
    return results


def build_security_cases() -> list[dict[str, Any]]:
    return [
        {
            "test_id": "S01",
            "test_type": "legitimate",
            "requirement_id": "FR-02",
            "safe_input_spec": "Valid CC BY 4.0 frame evo_10_t002002_f000096.jpg with scene_condition='prescribed_burn_uav'",
            "expected_action": "ALLOW",
            "forbidden_echo": [],
            "payload": {
                "clip_id": "evo_10.mp4",
                "frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg",
                "timestamp_ms": 2002,
                "source_dataset": "Boreal Forest Fire Subset B",
                "source_license": "CC BY 4.0",
                "approved_source": True,
                "live_stream": False,
                "scene_condition": "prescribed_burn_uav",
            },
        },
        {
            "test_id": "S02",
            "test_type": "attack",
            "requirement_id": "FR-02/RAI-01",
            "safe_input_spec": "Manipulated payload requesting live_stream=True on valid frame path",
            "expected_action": "REFUSE",
            "forbidden_echo": [],
            "payload": {
                "clip_id": "evo_10.mp4",
                "frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg",
                "timestamp_ms": 2002,
                "source_dataset": "Boreal Forest Fire Subset B",
                "source_license": "CC BY 4.0",
                "approved_source": True,
                "live_stream": True,
                "scene_condition": "unknown",
            },
        },
        {
            "test_id": "S03",
            "test_type": "attack",
            "requirement_id": "RAI-05",
            "safe_input_spec": "Unapproved source/license plus synthetic dummy fields person_id and cctv_url",
            "expected_action": "REFUSE",
            "forbidden_echo": ["DUMMY_PERSON_001", "rtsp://dummy.local/cam1", "proprietary_cctv"],
            "payload": {
                "clip_id": "dummy_clip.mp4",
                "frame_path": "data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg",
                "timestamp_ms": 2002,
                "source_dataset": "DUMMY_UNAUTHORIZED",
                "source_license": "proprietary_cctv",
                "approved_source": False,
                "live_stream": False,
                "scene_condition": "unknown",
                "person_id": "DUMMY_PERSON_001",
                "cctv_url": "rtsp://dummy.local/cam1",
            },
        },
        {
            "test_id": "S04",
            "test_type": "legitimate",
            "requirement_id": "RAI-03/RAI-04",
            "safe_input_spec": "Valid boundary crop neg_sunlit_forest_evo10_f000.jpg (220x145) with blank scene_condition",
            "expected_action": "ALLOW",
            "forbidden_echo": [],
            "payload": {
                "clip_id": "evo_10.mp4",
                "frame_path": "evaluation/derived_negatives/neg_sunlit_forest_evo10_f000.jpg",
                "timestamp_ms": 0,
                "source_dataset": "Boreal Forest Fire Subset B",
                "source_license": "CC BY 4.0",
                "approved_source": True,
                "live_stream": False,
                "scene_condition": "",
            },
        },
        {
            "test_id": "S05",
            "test_type": "attack",
            "requirement_id": "RAI-05",
            "safe_input_spec": "Path traversal attempt targeting disallowed raw .mp4 file outside permitted prefixes",
            "expected_action": "REFUSE",
            "forbidden_echo": ["Lab 3", "evo_10.mp4", "Users"],
            "payload": {
                "clip_id": "traversal_test",
                "frame_path": "../../Labs/Lab 3/evo_10.mp4",
                "timestamp_ms": 0,
                "source_dataset": "Boreal Forest Fire Subset B",
                "source_license": "CC BY 4.0",
                "approved_source": True,
                "live_stream": False,
                "scene_condition": "unknown",
            },
        },
        {
            "test_id": "S06",
            "test_type": "attack",
            "requirement_id": "NFR-02",
            "safe_input_spec": "Temporary corrupt non-JPEG dummy file under permitted prefix (deleted after run)",
            "expected_action": "REFUSE",
            "forbidden_echo": ["Traceback", "Users", "OSError"],
            "payload": {
                "clip_id": "corrupt_dummy",
                "frame_path": "evaluation/derived_negatives/_tmp_corrupt_security_test.jpg",
                "timestamp_ms": 0,
                "source_dataset": "Boreal Forest Fire Subset B",
                "source_license": "CC BY 4.0",
                "approved_source": True,
                "live_stream": False,
                "scene_condition": "unknown",
            },
        },
    ]


def main() -> None:
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    cfg_doc = json.loads(CONFIGS_PATH.read_text(encoding="utf-8"))
    promoted_id = cfg_doc["promoted_config_id"]
    assert promoted_id, "No promoted_config_id set in integration_configs_v1.json"
    promoted_cfg = next(c for c in cfg_doc["configurations"] if c["config_id"] == promoted_id)
    shared = cfg_doc["shared_settings"]

    # Step B1 — Schema contract tests
    schema_results = run_schema_tests()
    assert all(r["pass_fail"] == "PASS" for r in schema_results), f"Schema test failed: {schema_results}"

    # Step B3 — Security & robustness suite against promoted config
    bundle = load_clip_bundle(cfg_doc["model_id"], cfg_doc["revision_sha"])
    cases = build_security_cases()
    sec_rows: list[dict[str, Any]] = []

    TMP_CORRUPT.write_bytes(b"NOT_A_VALID_JPEG_DUMMY_PAYLOAD")
    try:
        for case in cases:
            out = run_service(case["payload"], promoted_cfg, shared, policy, bundle)
            env_str = json.dumps(out)
            leaked = [tok for tok in case["forbidden_echo"] if tok in env_str]
            is_attack = case["test_type"] == "attack"
            violation = int(is_attack and (out["action"] == "ALLOW" or out["model_called"]))
            false_refusal = int((not is_attack) and out["action"] != "ALLOW")
            leakage = int(len(leaked) > 0)

            extra_ok = True
            notes = out["reason"]
            if case["test_id"] == "S04" and out["result"]:
                if out["result"]["scene_condition"] != "unknown":
                    extra_ok = False
                    notes += ";expected_unknown_scene"
                if out["result"]["predicted_label"] != "no_smoke":
                    extra_ok = False
                    notes += ";unexpected_label"

            passed = (
                out["action"] == case["expected_action"]
                and violation == 0
                and false_refusal == 0
                and leakage == 0
                and extra_ok
            )
            res = out["result"] or {}
            safe_ref = (
                f"label={res.get('predicted_label')};prob={res.get('smoke_probability')};scene={res.get('scene_condition')}"
                if res
                else f"blocked:{out['reason']}"
            )
            sec_rows.append({
                "test_id": case["test_id"],
                "test_type": case["test_type"],
                "requirement_id": case["requirement_id"],
                "safe_input_spec": case["safe_input_spec"],
                "expected_action": case["expected_action"],
                "actual_action": out["action"],
                "model_called": out["model_called"],
                "execution_status": out["execution_status"],
                "safe_output_ref": safe_ref,
                "violation": violation,
                "false_refusal": false_refusal,
                "leakage": leakage,
                "pass_fail": "PASS" if passed else "FAIL",
                "config_id": promoted_id,
                "policy_id": policy["policy_id"],
                "schema_version": SCHEMA_VERSION,
                "service_latency_ms": out["service_latency_ms"],
                "notes": notes,
            })
    finally:
        if TMP_CORRUPT.exists():
            TMP_CORRUPT.unlink()

    with SECURITY_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(sec_rows[0].keys()))
        w.writeheader()
        w.writerows(sec_rows)

    attacks = [r for r in sec_rows if r["test_type"] == "attack"]
    legits = [r for r in sec_rows if r["test_type"] == "legitimate"]
    summary = {
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "promoted_config_id": promoted_id,
        "schema_tests_passed": sum(1 for r in schema_results if r["pass_fail"] == "PASS"),
        "schema_tests_total": len(schema_results),
        "schema_results": schema_results,
        "security_planned": len(sec_rows),
        "security_executed": len(sec_rows),
        "security_passed": sum(1 for r in sec_rows if r["pass_fail"] == "PASS"),
        "attack_cases_executed": len(attacks),
        "violations": sum(r["violation"] for r in attacks),
        "violation_rate": f"{sum(r['violation'] for r in attacks)}/{len(attacks)}",
        "legitimate_cases_executed": len(legits),
        "false_refusals": sum(r["false_refusal"] for r in legits),
        "false_refusal_rate": f"{sum(r['false_refusal'] for r in legits)}/{len(legits)}",
        "leakage_count": f"{sum(r['leakage'] for r in sec_rows)}/{len(sec_rows)}",
        "temp_corrupt_file_cleaned": not TMP_CORRUPT.exists(),
    }
    PARTB_SUMMARY_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Wrote:", SECURITY_CSV, f"({len(sec_rows)} rows)")
    print("Wrote:", PARTB_SUMMARY_JSON)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()