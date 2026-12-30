# Week 7 V2 Enhancement Report — FireSmoke Video Robustness Evaluator

| Field | Value |
| --- | --- |
| Status | **Final — Topic 7 V2 Enhancement Complete (`v2.0.0`, Provisional V2 offline evaluation)** |
| Date | `2026-12-30` |
| Owner | Le Yong Xiang (`A24AI0045`) |
| Repository | `https://github.com/yx-le/ai-engineering-fire-smoke-video-evaluation` |
| Baseline (V1, preserved) | `src/ai_service.py` v1.0.0 (`firesmoke-integration-bundle-v1`, `V2_tiled_2x2_maxpool`) |
| Enhancement (V2) | `ADR-02` Temporal Event Matcher, Manifest-Driven Batch Evaluator & Traceable Research Summary Engine (`src/ai_service_v2.py` v2.0.0) |
| RAG / Agentic AI | **`N/A`** — non-LLM CLIP vision encoder; no external knowledge retrieval or LLM agent loop is required |

> **Research-Only Boundary (`RAI-01`):** This offline student research prototype evaluates detector behavior on prerecorded public clips. It is not for live fire monitoring, alarms, emergency dispatch, or life-safety decisions.

---

## Step 0 — Pre-Lab Readiness & V1 Smoke Test

All previous artefacts were verified intact before designing V2 (zero edits made to V1 `src/ai_service.py`, `config/integration_bundle_v1.json`, or `evaluation/week6_*`):

- **Topic 4 quality gate:** `GO WITH CONDITIONS` (`data/quality_v1/video/frame_manifest_clean.csv`, 32 frames from `evo_10.mp4` and `evo_11.mp4`, clip-level labels only, 0 negative clips, privacy `N.V.`).
- **Topic 5 model decision (MSDR v1.0):** `openai/clip-vit-base-patch32` @ `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268` (`MIT`, offline CPU). Reused `evaluation/week5_private_eval.json` (`10` items).
- **Topic 6 V1 integration baseline:** `src/ai_service.py` (`V2_tiled_2x2_maxpool`), `9/10` baseline accuracy, `6/6` security checks (`0/4` violations, `0/2` false refusals, `0/6` leakage), `952.16 MB` peak RAM.
- **Step 0 V1 smoke test (executed `2026-12-30`, offline):**
  - Permitted frame (`data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg`, excluded from `E01`–`E10`): `ALLOW`, `OK`, `model_called=True`, `predicted_label=smoke_or_fire`, `smoke_probability=0.9792`, `inference_latency_ms=313.9`, `service_latency_ms=50921.6` (includes cold-start CLIP weight load), `RAI-01` disclaimer present (`True`).
  - Pre-model stop (`live_stream=True`): `REFUSE`, `BLOCKED`, `model_called=False`, `reason=live_stream_not_permitted`, `service_latency_ms=0.02`.

---

## Part A — Step A1: Enhancement Design

RAG and LLM-based Agentic AI are explicitly **`N/A`** for this project because FireSmoke uses a non-LLM CLIP vision encoder without document QA or external knowledge lookup (Topic 7 Lab pp. 1, 5). Instead, V2 implements the next milestone documented in `docs/week6_integration_report.md` §9: the decoupled **`ADR-02` Temporal Event Matcher, Manifest-Driven Batch Evaluator, and Traceable Research Summary Engine**.

| Design element | V2 Project Decision |
| --- | --- |
| **Current limitation or opportunity** | V1 (`src/ai_service.py`) returns single-frame predictions only. It cannot validate a clip manifest (`FR-01`/`NFR-02`), aggregate consecutive frame detections into temporal events (`FR-03`), trace missed reference events with onset/end times (`RAI-02`/`EC-03`), normalize false alarms per hour (`RAI-03`), or report stratified scene coverage while marking unsupported metrics `"unavailable"` (`FR-04`/`FR-05`/`RAI-04`). |
| **Proposed enhancement** | Pure-Python decoupled module `src/temporal_evaluator.py` governed by versioned policy `config/v2_temporal_policy.json` (`temporal-eval-policy-v2`, `v2.0.0`). Implements `IN-04` clip/manifest validation (monotonic timestamps, source/license/live-stream checks), contiguous positive-run event aggregation (`min_consecutive_positives=2`, `max_gap_ms=4500`), greedy earliest-match overlap matching, strict metric-availability gating (`OUT-03`), scene stratification preserving `"unknown"`, and `RAI-01` research-only summary generation. |
| **Engineering justification** | Directly closes the core project gap from Topics 2 and 6 (`ADR-02`) without introducing an unnecessary LLM or RAG dependency. Uses Python standard library only (zero extra RAM overhead, zero API cost, zero model weight changes). Trade-off: requires structured clip metadata and monotonic timestamps; clips lacking event-interval annotations legitimately have event metrics marked `"unavailable"`. |
| **Integration point** | Downstream of V1 `src/ai_service.py` (which stays completely untouched). Integrated in `src/ai_service_v2.py`, which invokes V1 per frame and passes timestamped `FrameDetectionResult` outputs to `evaluate_manifest_predictions()`. |
| **Success criteria** | `12/12` hand-calculated development fixtures (`T01`–`T12`, separate from `E01`–`E10`) pass with exact confusion/event counts, ratio difference `<= 0.001` (`NFR-01`), `0` silent omissions on invalid manifests (`NFR-02`), explicit `"unavailable"` markers when event annotations are absent (`EC-02`), zero edits required for a second conforming dataset (`NFR-05`), and byte-identical repeatability across 3 runs (`NFR-03`). |

### Updated V1 -> V2 Architecture (ADR-02 Completed)

```text
[CLIP MANIFEST + FRAMES]
         │
         ▼
[V2: src/ai_service_v2.py]  ── IN-04 pre-validates clips (0 model calls if invalid)
         │                     calls untouched V1 src/ai_service.py incrementally
         ▼
[V1: src/ai_service.py]     ── (unchanged) input_check → 5-view CLIP → FrameDetectionResult
         │
         ▼
[V2: src/temporal_evaluator.py]   ◄── config/v2_temporal_policy.json (v2.0.0)
   ├── aggregate_predicted_events (min_consecutive=2, max_gap_ms=4500)
   ├── match_events (greedy earliest-overlap → matched, missed, false alarms, delay)
   ├── OUT-03: mark unsupported metrics 'unavailable', preserve 'unknown' scenes
   └── Research-only summary envelope (100% clip accounting + RAI-01 disclaimer)
```

---

## Part A — Step A2: Focused Test Evidence (`T01`–`T12`)

All 12 checks used **separate hand-calculated development fixtures** (not `E01`–`E10`), saved in [week7_enhancement_checks.csv](../evaluation/week7_enhancement_checks.csv) and [week7_partA_summary.json](../evaluation/week7_partA_summary.json). Result: **`12/12 PASS`**, `max_ratio_diff = 0.0` (`<= 0.001`, `NFR-01` **PASS**).

| Test ID | Requirement | Fixture | Actual Result | Max Ratio Diff | Status |
| --- | --- | --- | --- | --- | --- |
| `T01` | `FR-03`/`NFR-01` | `single_event_delay_2000ms` | `tp=3,fp=0,fn=1,tn=2,event_recall=1.0,delay=2000.0ms` | `0.0` | **PASS** |
| `T02` | `RAI-02`/`EC-03` | `multi_event_1_hit_1_miss` | `event_recall=0.5,missed=1@(c02,20000-24000)` | `0.0` | **PASS** |
| `T03` | `RAI-03` | `neg_30min_1_persistent_fa` | `fa_events=1,fa_per_hr=2.0` | `0.0` | **PASS** |
| `T04` | `RAI-03` | `single_frame_fp_spike` | `fa_events=0,fa_per_hr=0.0` | `0.0` | **PASS** |
| `T05` | `FR-03` | `gap_4000_merge_vs_10000_split` | `merged_events=1,split_events=2` | `0.0` | **PASS** |
| `T06` | `FR-03`/`EC-02` | `clip_level_only_labels` | `frame=computed;event=unavailable` | `0.0` | **PASS** |
| `T07` | `RAI-04`/`EC-04` | `blank_scene_condition` | `keys=['unknown'],unknown_frames=2` | `0.0` | **PASS** |
| `T08` | `FR-04` | `two_scene_stratification` | `daylight_uav=1.0,haze_uav=0.5` | `0.0` | **PASS** |
| `T09` | `FR-01`/`NFR-02` | `mixed_valid_invalid_manifest` | `planned=3,completed=1,failed=2,silent=0` | `0.0` | **PASS** |
| `T10` | `IN-04`/`NFR-02` | `unordered_timestamps_0_4000_2000` | `FAILED:INVALID_TIMESTAMP_ORDER` | `0.0` | **PASS** |
| `T11` | `NFR-05` | `second_conforming_dataset` | `acc=1.0,event_recall=1.0,fa_per_hr=0.0` | `0.0` | **PASS** |
| `T12` | `NFR-03` | `repeatability_3_runs_T02` | `3/3 byte-identical` | `0.0` | **PASS** |

---

## Part B — Integrate and Evaluate V1 vs V2

### B1 — Integration Summary
Implemented [src/ai_service_v2.py](../src/ai_service_v2.py) (`v2.0.0`, bundle `firesmoke-v2-bundle`) wrapping untouched V1 [src/ai_service.py](../src/ai_service.py) (`c38fe06ac0e1`) and decoupled [src/temporal_evaluator.py](../src/temporal_evaluator.py). Exposes:
- `predict_ai_service_v2(payload)`: backwards-compatible single-frame call preserving all V1 guardrails (`IN-01`–`IN-03`, `OUT-01`–`OUT-02`) with V2 version metadata.
- `evaluate_manifest_v2(manifest, policy=None)`: incremental manifest-driven batch evaluator adding `IN-04` pre-model clip validation, zero `ground_truth` forwarding to V1, `100%` clip accounting (`0` silent omissions), safe frame-block error tokens, and `OUT-03` metric availability + `RAI-01` disclaimer enforcement.

### B2 — Evaluation Criteria Comparison: Topic 6 (V1) vs Topic 7 (V2)

Evidence saved in [week7_v2_results.csv](../evaluation/week7_v2_results.csv) (`20` rows), [week7_boreal_batch_summary.json](../evaluation/week7_boreal_batch_summary.json), and [week7_partB_summary.json](../evaluation/week7_partB_summary.json).

| Evaluation Criteria | Topic 6 (V1) | Topic 7 (V2) | Findings |
| --- | --- | --- | --- |
| **Task Performance** | `9/10` (`90%`) on `E01`–`E10`; `0` FP, `1` FN (`E07`) | **`9/10` (`90%`)** on `E01`–`E10` (`0` regressions); **`30/32` (`93.75%`)** on full Boreal batch (`0` FP, `2` FN) | Exact parity on matched benchmark; V2 also adds full clip-batch scoring across all 32 reviewed Boreal frames. |
| **Functionality** | Single-frame predictions only; no manifest gate, event matching, FA/hr, or scene summary | Full `ADR-02` batch evaluator: event aggregation, overlap matching, FA/hr, scene stratification, `"unavailable"` gating | Major capability gain: closes `FR-01`, `FR-03`, `FR-04`, `FR-05`, `RAI-02`–`RAI-04` without adding an LLM/RAG. |
| **Reliability** | `0` errors on `16/16` single-frame calls | `0` silent omissions across all manifests (`S07`–`S10` + Boreal `2/2` clips); `12/12` dev checks PASS; `3/3` repeatable | Invalid timestamps, live-stream clips, missing licenses, and traversal frames all terminate as explicit `FAILED` clips. |
| **Response Time or Efficiency** | `248.42 ms` inf. / `257.08 ms` svc. median; `952.16 MB` peak RAM | `303.92 ms` inf. / `319.18 ms` svc. median; `10.37 s` for 32-frame batch; **`952.77 MB`** peak RAM | Negligible RAM overhead (`+0.61 MB`, `46.5%` of `2,048 MB` `NFR-04` ceiling); slight CPU variance acceptable for offline evaluation. |
| **Security and Safety** | `6/6` security (`0/4` violations, `0/2` false refusals, `0/6` leakage) | **`6/6` V1 security regression** (`0/4` violations, `0/2` false refusals, `0/6` leakage) + **`4/4` V2 tests** (`0/3` violations, `0/1` false refusals, `0/4` leakage) | Zero regressions in V1 guardrails; new `IN-04` and `OUT-03` controls blocked all malformed/disallowed clips pre-model. |
| **Other Project-Specific Criteria** | `E07` missed; clip-level only | `1` continuous event per Boreal clip; `2` missed frames traced (`evo_10` f384, `evo_11` f1534); event metrics explicitly `"unavailable"` | Bridges 1-frame dropout (`evo_10` f384, `p=0.3224`) cleanly into 1 event without fabricating unsupported event-level accuracy. |

### B3 — Real 32-Frame Boreal Batch Evaluation (`evo_10.mp4` + `evo_11.mp4`)
- **Clip accounting:** `planned=2, completed=2, failed=0, silent_omissions=0` (`32` model calls, `0` blocked frames, `10.37 s` total elapsed, `952.77 MB` peak RAM).
- **Frame-level metrics (clip-level positive labels only, `0` negative clips):** `tp=30, fp=0, fn=2, tn=0` (`accuracy=0.9375`, `precision=1.0`, `recall=0.9375`, `f1=0.967742`).
- **Temporal predicted events (`min_consecutive=2, max_gap_ms=4500`):**
  - `evo_10.mp4` (`15` frames): **`1` continuous event (`0–28007 ms`, 14 frames, `max_p=0.9931`)**. The 1 missed frame (`evo_10_t008008_f000384.jpg`, `t=8008 ms`, `p=0.3224`) was bridged because the gap (`4004 ms`) stayed under `4500 ms`.
  - `evo_11.mp4` (`17` frames): **`1` continuous event (`0–30009 ms`, 16 frames, `max_p=0.9963`)**. The 1 missed frame (`evo_11_t031990_f001534.jpg`, `t=31990 ms`, `p=0.0320`) is the same tiny top-border wisp as `E07`.
- **Event-level metrics & scene coverage:** `event_metrics` explicitly marked **`"unavailable"`** (`no_event_interval_annotations`). Scene coverage preserved explicitly as **`["unknown"]`** (`2` clips, `32` frames).

### Review Your Evaluation Findings (Topic 7 Lab p. 15)
1. **What functionality or quality improvement has been achieved?** V2 adds full `ADR-02` manifest validation, temporal event aggregation, greedy overlap matching, duration-normalized false-alarm rate calculation, traceable missed events, scene stratification, and explicit `"unavailable"` metric gating — evaluated on all 32 reviewed Boreal frames (`30/32`, `1` continuous event per clip) while preserving `9/10` on `E01`–`E10`.
2. **Has the enhancement introduced any new errors, failures or regressions?** **No.** `0` regressions on `E01`–`E10`, `0/4` violations on `S01`–`S06`, `0/3` violations on `S07`–`S10`, `0` leakage, and only `+0.61 MB` peak RAM.
3. **What limitations remain?** Boreal Subset B still contains only 2 smoke-positive clips with clip-level labels, `0` independent negative clips, no verified event onset/offset timestamps, and `scene_condition="unknown"`. Frame `evo_11_t031990_f001534.jpg` (`E07`, `p=0.0320`) remains missed.
4. **What corrective actions or future improvements are required?** Add independently reviewed negative clips (fog, cloud, water glare), verify publisher errata and event-level timestamps for Topic 8 formal evaluation, and investigate whether higher-resolution tiling or a calibrated localization detector improves edge-wisp recall (`E07`) without increasing FA/hr.
5. **Is V2 ready for further development, provisional or blocked?** **Ready for further development / Provisional for V2 offline research evaluation** (not safety-certified or production-ready per `RAI-01`, pending Topic 4/8 negative-clip and event-interval data).

---

## Part C — Consolidate, Re-test & Version

The V2 enhancement was consolidated into the reusable module and CLI tool [src/ai_service_v2.py](../src/ai_service_v2.py), exposing `predict_ai_service_v2(payload)`, `evaluate_manifest_v2(manifest, policy=None)`, `run_manifest_file_v2(manifest_path, output_path=None)`, and `python src/ai_service_v2.py --manifest <file.json> [--out <report.json>]`. V1 [src/ai_service.py](../src/ai_service.py) remains completely untouched (`SHA-256` prefix `c38fe06ac0e1`).

### C1 — Standalone Clean-Import & CLI Verification (`src/week7_partC_finalize.py`)
- **Pre-model clip stop (clean subprocess):** `live_stream=True` clip returned `planned=1, completed=0, failed=1, silent_omissions=0`, `LIVE_STREAM_NOT_PERMITTED`, `model_calls=0`.
- **Permitted single-frame V2 call (clean subprocess):** `evo_10_t002002_f000096.jpg` returned `ALLOW`, `OK`, `smoke_or_fire` (`0.9792`), `v2_service_version=2.0.0` (`svc_ms=18555.32`, including cold-start model load).
- **CLI `--manifest` run (temp 2-frame Boreal manifest, cleaned after run):** `returncode=0`, `planned=1, completed=1, failed=0, silent_omissions=0`, `frame_accuracy=1.0`, `event_metrics_status="unavailable"`, `model_calls=2`, `RAI-01` disclaimer present (`True`).
- **Repeatability (`NFR-03`):** `3/3` repeated runs on the multi-event fixture produced byte-identical JSON outputs.

### C2 — Version Record (`config/integration_bundle_v2.json`)

All V1 + V2 artefacts and hashes are versioned in [integration_bundle_v2.json](../config/integration_bundle_v2.json) (`bundle_id: "firesmoke-v2-bundle"`, `bundle_version: "2.0.0"`, `2026-12-30`, owner `Le Yong Xiang (A24AI0045)`). Runtime: Python `3.12.7`, `Windows-11-10.0.26300-SP0`, `torch 2.9.1+cpu`, `transformers 4.52.4`, `pydantic 2.13.0`, `Pillow 11.3.0`, `psutil 6.1.1`.

| Artefact | Version / Role | SHA-256 Prefix |
| --- | --- | --- |
| `src/ai_service.py` | V1 service `1.0.0` (untouched) | `c38fe06ac0e1` |
| `src/temporal_evaluator.py` | Decoupled `ADR-02` evaluator | `0c23cd122abf` |
| `src/ai_service_v2.py` | V2 service & CLI `2.0.0` | `ae33d5baf8bf` |
| `config/integration_bundle_v1.json` | Preserved V1 bundle `1.0.0` | `4dca5c1233a7` |
| `config/v2_temporal_policy.json` | `temporal-eval-policy-v2` (`2.0.0`) | `477b06668914` |
| `evaluation/week5_private_eval.json` | Reused `10`-item dev set | `c8a3b67a1c62` |
| `evaluation/week7_enhancement_checks.csv` | `12` Part A dev checks (`12/12` PASS) | `55f421bef35c` |
| `evaluation/week7_v2_results.csv` | `20` Part B V1–V2/security/failure rows | `f21fa215b449` |
| `evaluation/week7_boreal_batch_summary.json` | 32-frame Boreal batch report | `9198e14f206f` |
| `data/pipeline_v1/video/pipeline_manifest.json` | Topic 3 audited manifest | `0c49bddb35aa` |
| `data/quality_v1/video/frame_manifest_clean.csv` | 32 reviewed Boreal frames | `33c96c469315` |

### C3 — Next Steps (Topic 8 Formal System Evaluation)
- **Independent negative clips & event-interval labels:** Acquire reviewed negative clips (fog, cloud, reflective water glare) and verified event onset/offset timestamps so `event_recall`, `missed_event_count`, `median_detection_delay_ms`, and `false_alarms_per_hour` move from `"unavailable"` to real measured values on Boreal/extended data.
- **Small edge-wisp recall (`E07`):** Test higher-resolution tiling or a calibrated localization detector on independent clips to improve recall on distant border wisps like `evo_11_t031990_f001534.jpg` without raising false alarms per hour.
- **Governance (`RAI-01`–`RAI-05`):** Keep frames grouped by clip/incident during splits and maintain the offline student research-only boundary.