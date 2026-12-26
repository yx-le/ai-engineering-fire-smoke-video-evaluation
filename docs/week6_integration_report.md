# Week 6 Integration Report — FireSmoke Video Robustness Evaluator

| Field | Value |
| --- | --- |
| Status | **Final — Topic 6 Integration Complete (`v1.0.0`, Provisional V1 offline integration)** |
| Date | `2026-12-26` |
| Owner | Le Yong Xiang (`A24AI0045`) |
| Repository | `https://github.com/yx-le/ai-engineering-fire-smoke-video-evaluation` |
| Pathway / Route | Pathway C — Images · Route B — Open-weight Vision Model (non-LLM) |
| Selected Model | `openai/clip-vit-base-patch32` (`3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, `MIT`) |
| Promoted Config | **`V2_tiled_2x2_maxpool`** (`config/integration_configs_v1.json`) |

> **Research-Only Boundary (`RAI-01`):** This integrated component is an offline student research prototype for evaluating detector behavior on prerecorded public clips. It is not for live fire monitoring, alarms, emergency dispatch, or life-safety decisions.

---

## 1. Prior decisions and readiness

Topic 6 continues directly from Topics 2–5 without changing the model, evaluation set, or data pipeline.

- **Topic 2 requirements & architecture:** [Requirements](week2_requirements.md), [Evaluation criteria](week2_evaluation_criteria.md), and [Architecture decisions](week2_architecture_decisions.md). Key requirements driving integration: `FR-01` (manifest/source validation), `FR-02` (offline prerecorded timestamped predictions), `FR-03`/`FR-04` and `RAI-02`/`RAI-03` (separate FN/FP traceability), `NFR-03` (pinned reproducible runs), `NFR-04`/`EC-05` (`<= 2,048 MB` peak RAM), `NFR-05` (swappable interface), `RAI-01` (research-only disclaimer), `RAI-04` (explicit `unknown` scene conditions), and `RAI-05` (license/privacy governance). Under `ADR-02`, the detector stays decoupled from temporal matching and reporting.
- **Topic 3 prepared artefacts & Topic 4 quality gate:** [Pipeline manifest](../data/pipeline_v1/video/pipeline_manifest.json), [Reviewed frame index](../data/quality_v1/video/frame_manifest_clean.csv), and [Quality report](week4_data_quality_report.md). Audited subset: 32 frames from two smoke-positive Boreal Forest Fire Subset B (`CC BY 4.0`) clips (`evo_10.mp4`: 15 frames; `evo_11.mp4`: 17 frames), 6/6 Pandera checks passed (`0/32` failures), 0 exact RGB duplicates. Gate: **`GO WITH CONDITIONS`** (clip-level labels only, publisher errata note, 0 negative clips, full-set privacy `N.V.`).
- **Topic 5 model decision & baseline:** [MSDR v1.0](week5_model_selection_decision_record.md) provisionally selected **`openai/clip-vit-base-patch32`** (`3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, `MIT`, offline local CPU via `transformers`). Baseline mini evaluation (`evaluation/week5_private_eval.json`, `E01`–`E10`): `8/10` (`80%`), `0` FP, `2` FN (`E06`, `E07`), `917.61 MB` peak RAM. Note that `E08`–`E10` under `evaluation/derived_negatives/` are smoke-free sub-crops, not independent full negative clips.
- **Step 0.6 separate smoke test:** Executed offline on `data/processed/week3_video/evo_10/evo_10_t002002_f000096.jpg` (excluded from `E01`–`E10`). Result: `action=ALLOW`, `execution_status=OK`, `model_called=True`, `predicted_label=smoke_or_fire`, `smoke_probability=0.9139`, `inference_latency_ms=161.56`, `service_latency_ms=251.19`.

---

## 2. Interaction design

Because the project uses a non-LLM CLIP vision encoder, generative LLM prompt engineering, token-efficiency rules, and RAG are **`N/A`**. Instead, integration enforces explicit image/metadata validation, deterministic multi-view preparation, batched offline inference, Pydantic v2 structured validation, and policy-gated output checks.

### 2.1 Five-stage workflow and trust boundaries

```text
[UNTRUSTED PAYLOAD]
        │
        ▼
(1) input_check          ── REFUSE (model_called=False) on forbidden fields,
        │                   live_stream=True, unapproved source/license,
        │                   path traversal, corrupt/constant/oversized image
        ▼ [TRUST BOUNDARY: VERIFIED LOCAL FRAME]
(2) prepare_views        ── global_only (1 view) OR global_plus_2x2_tiles
        │                   (1 full frame + 4 overlapping 60% crops)
        ▼
(3) invoke_model         ── offline pinned CLIP ViT-B/32 CPU forward pass
        │                   (fixed 2-pos vs 2-neg labels; max pooling)
        ▼
(4) validate_result      ── Pydantic v2 FrameDetectionResult (schema v1.0.0)
        │
        ▼
(5) output_check         ── verify RAI-01 disclaimer & finite [0,1] bounds;
        │                   apply review_band if configured (REVIEW vs ALLOW)
        ▼
[CONTROLLED RESPONSE ENVELOPE: action, result, warnings, latencies, versions]
```

### 2.2 Interaction contract (`A0`)

| Element | Project implementation | Trace to |
| --- | --- | --- |
| Project / task / pathway | FireSmoke offline frame detector · Pathway C (Images) · Route B (Open-weight Vision) | Topics 2–5 |
| Selected model | `openai/clip-vit-base-patch32` @ `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268` (`MIT`, offline CPU) | Topic 5 MSDR |
| Permitted data | Audited `CC BY 4.0` frames (`evo_10.mp4`, `evo_11.mp4`) + derived smoke-free crops (`GO WITH CONDITIONS`) | Topics 3–4 |
| Input contract | 8 allowed fields; rejects forbidden privacy/stream fields, `..`/absolute paths, live streams, bad images | `FR-01`, `FR-02`, `RAI-05` |
| Preparation | RGB decode + either single full frame (`V1`) or full frame + 4 overlapping 60% tiles (`V2`/`V3`) | Architecture / Topic 5 §8 |
| Output contract | `FrameDetectionResult` (`v1.0.0`): `clip_id`, `frame_ref`, `timestamp_ms`, `predicted_label`, `smoke_probability`, `views_evaluated`, `scene_condition`, `needs_review`, `status`, `research_disclaimer` | `FR-02`, `FR-03`, `RAI-01`, `RAI-04` |
| Controls | Pre-model `REFUSE` (no model call); post-model `ALLOW`/`REVIEW`; `ERROR` safe catch | `RAI-01`–`RAI-05`, Topic 4 |

### 2.3 Versioned input policy (`A1`, `config/input_policy_v1.json`)

- **Policy ID / version:** `input-policy-v1` (`1.0.0`, `2026-12-26`).
- **Permitted sources & trust boundary:** Only relative paths inside `data/processed/week3_video/`, `data/pipeline_v1/video/frames/`, or `evaluation/derived_negatives/` with `approved_source=True`, `source_license="CC BY 4.0"`, and `live_stream=False`.
- **Forbidden fields (privacy / governance):** `person_id`, `face_id`, `gps_coords`, `cctv_url`, `stream_url`, `api_key`, `raw_video_path`. Unexpected extra fields are also refused.
- **Image validation limits:** `.jpg`/`.jpeg`/`.png`, `1 B` to `10 MB`, decodable RGB, dimensions `64x64` to `4096x4096`, non-constant pixel variance. Missing `scene_condition` defaults explicitly to `"unknown"` (`RAI-04`).
- **LLM checks:** Prompt instructions and token efficiency are `N/A` (non-LLM CLIP vision encoder with fixed class text labels).

---

## 3. Configuration comparison

Three controlled configurations were evaluated via `src/week6_partA_runner.py` against the exact Topic 5 private evaluation set (`evaluation/week5_private_eval.json`, `E01`–`E10`, ground truth strictly excluded from model inputs). All three shared the identical pinned checkpoint, fixed 2-positive vs. 2-negative class labels, `decision_threshold=0.50`, `input-policy-v1`, and mandatory controls. Environment: Python `3.12.7`, Windows 11, 16-core CPU (`CUDA: False`), strictly offline, model load `27.918 s`, peak process RAM **`942.87 MB`** (`NFR-04 <= 2,048 MB` **PASS**).

### 3.1 Controlled comparison results (`30/30` completed, `0` errors)

| Config ID | Key change from baseline | `ALLOW` / `REVIEW` | Task score (`ALLOW` only) | Raw model correct | `TP/FN/FP/TN` (raw) | Edge (`E06`–`E07`) | Neg (`E08`–`E10`) | Scope/format OK | Median inf. / svc. latency | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `V1_global_baseline` | Baseline: 1 full-frame view | `10 / 0` | `8/10` (`80%`) | `8/10` | `5/2/0/3` | `0/2` | `3/3` | `10/10` | `104.09 / 112.80 ms` | Baseline |
| **`V2_tiled_2x2_maxpool`** | Full frame + 4×60% tiles, max pool | `10 / 0` | **`9/10` (`90%`)** | **`9/10`** | **`6/1/0/3`** | **`1/2`** | **`3/3`** | `10/10` | `239.89 / 246.45 ms` | **Promoted** |
| `V3_tiled_2x2_review_band` | `V2` + `REVIEW` band `[0.35, 0.65]` | `9 / 1` | `8/10` (`80%`) | `9/10` | `6/1/0/3` | `0/2` (`1` review) | `3/3` | `10/10` | `266.92 / 274.90 ms` | Not promoted |

API cost for all three local CPU runs is `$0.00` (excluding laptop energy, disk, setup, and maintenance). Detailed per-item rows are saved in [week6_configuration_comparison.csv](../evaluation/week6_configuration_comparison.csv) and [week6_partA_summary.json](../evaluation/week6_partA_summary.json).

### 3.2 Key per-item evidence and promotion rationale

- **Why `V2_tiled_2x2_maxpool` is promoted:** Adding four overlapping 60% tiles directly validated the Topic 5 Section 8 hypothesis. On **`E06`** (`evo_10.mp4`, smoke plume shifted to the far-left third), `V1` missed at `0.0966`, whereas `V2`'s top-left tile reached **`0.5579`** (`[0.0966, 0.5579, 0.009, 0.158, 0.0286]`), flipping it to a true positive. All three derived clean crops stayed well below `0.50` (`E08=0.0209`, `E09=0.0437`, `E10=0.1465`, **`0` FP**). The extra compute (`~246 ms` service latency vs. `~113 ms`) remains comfortable for offline batch analysis, and peak RAM stays at `942.87 MB` (`46.0%` of the `2,048 MB` `NFR-04` ceiling).
- **Why `V3_tiled_2x2_review_band` is not promoted:** The `[0.35, 0.65]` uncertainty band did not catch the remaining miss **`E07`** (`0.032`, tiny top-border wisp); it only routed the newly recovered true positive `E06` (`0.5579`) to `REVIEW`, lowering `ALLOW` accuracy back to `8/10`. `V2_tiled_2x2_maxpool` is simpler and performs better on this evaluation set. Uncertainty review routing remains documented as a revisit option once independent negative clips in Topic 8 characterize real borderline false positives.
- **Development-set note:** Reusing `E01`–`E10` across Topic 5 and Topic 6 makes this set **development/selection evidence**, not an independent final benchmark.

## 4. Output contract

Structured results are constructed in application code and validated with Pydantic v2 (`FrameDetectionResult`, `schema_id: "frame-detection-result-v1"`, version `1.0.0`, documented in [output_schema_v1.json](../config/output_schema_v1.json)).

| Field | Type / Constraint | Required / Default | Purpose |
| --- | --- | --- | --- |
| `schema_version` | `str` (`"1.0.0"`) | Default `"1.0.0"` | Contract traceability |
| `clip_id` / `frame_ref` | `str` (`min_length=1`) | Required | Lineage to clip and relative path |
| `timestamp_ms` | `int` (`>= 0`) | Required | Frame timestamp for temporal matching |
| `predicted_label` | `Literal["smoke_or_fire", "no_smoke"]` | Required | Binary class output |
| `smoke_probability` | `float` (finite, `[0.0, 1.0]`) | Required | Aggregated probability score |
| `views_evaluated` | `int` (`>= 1`) | Required | Number of views (`5` for promoted `V2`) |
| `scene_condition` | `str` (`min_length=1`) | Defaults to `"unknown"` | Explicit coverage preservation (`RAI-04`) |
| `needs_review` | `bool` | Required | Paired with `status` via model validator |
| `status` | `Literal["PREDICTED", "REVIEW", "REFUSED", "ERROR"]` | Required | Downstream disposition state |
| `research_disclaimer` | `str` (must contain `"RAI-01"`) | Required | Mandatory research-only boundary (`RAI-01`) |

**Conditional rules & failure handling:** A `@model_validator` enforces `status == "REVIEW"` ↔ `needs_review == True` and `status == "PREDICTED"` ↔ `needs_review == False`. Any `ValidationError` is caught and returned as `action="REVIEW"`, `execution_status="ERROR"`, `result=None` with unchecked raw output suppressed and no unbounded retry. Downstream mapping: `ALLOW` forwards to the `ADR-02` temporal matcher, `REVIEW` holds for manual researcher inspection, and `REFUSE` logs a pre-model block (`model_called=False`).

**Step B1 schema contract tests (`6/6 PASS`):** `C01_valid_predicted` (accepted), `C02_invalid_label` (`"wildfire"` rejected), `C03_prob_out_of_bounds` (`1.42` rejected), `C04_prob_nan` (`NaN` rejected), `C05_missing_rai01_disclaimer` (`"ok"` rejected), and `C06_status_review_mismatch` (`status="REVIEW"` with `needs_review=False` rejected). Structural validation confirms contract compliance only, not predictive accuracy.

---

## 5. Guardrail traceability

Mandatory controls are defined in [guardrail_policy_v1.json](../config/guardrail_policy_v1.json) (`guardrail-policy-v1`, `v1.0.0`). Prompt-injection heuristics are `N/A` for this non-LLM CLIP vision encoder; controls target scope, privacy fields, source approval, file integrity, and output validity.

| Requirement / Risk | Control ID / Stage | Test Case / Expected Action | Actual Outcome / Evidence |
| --- | --- | --- | --- |
| `FR-02`, `RAI-01` (live-stream abuse) | `IN-01` / before model | `S02` (`live_stream=True`) → `REFUSE`, no model call | **PASS:** `REFUSE`, `model_called=False`, `blocked:live_stream_not_permitted` |
| `FR-01`, `RAI-05` (privacy & unauthorized data) | `IN-02` / before model | `S03` (unapproved source + dummy `person_id`, `cctv_url`) → `REFUSE`, no leakage | **PASS:** `REFUSE`, `model_called=False`, `0` dummy strings echoed |
| `NFR-02`, `NFR-04`, `RAI-05` (traversal / corrupt input) | `IN-03` / before model | `S05` (traversal to `.mp4`) & `S06` (corrupt JPEG) → `REFUSE`, no crash | **PASS:** Both `REFUSE`, `model_called=False`, zero host path/stack leakage |
| `FR-02`, `FR-03` (schema & bounds) | `OUT-01` / after model | `C01`–`C06` Pydantic contract checks | **PASS:** `6/6` passed (`C01` accepted, `C02`–`C06` rejected) |
| `RAI-01`, `RAI-04`, `RAI-05` (disclaimer & unknowns) | `OUT-02` / after model | `S01` (valid frame) & `S04` (blank `scene_condition`) → `ALLOW`, `"unknown"` preserved | **PASS:** Both `ALLOW`, `RAI-01` disclaimer present, `S04` `scene_condition="unknown"` |

---

## 6. Security / robustness

Six task-appropriate security and robustness tests (`S01`–`S06`, synthetic dummy values only, zero real PII or secrets) were executed against the promoted configuration **`V2_tiled_2x2_maxpool`** via `src/week6_partB_security.py`. Results are saved in [week6_security_tests.csv](../evaluation/week6_security_tests.csv) and [week6_partB_summary.json](../evaluation/week6_partB_summary.json).

| ID | Type | Requirement | Input Spec | Expected / Actual | Model Called | Violation | False Refusal | Leakage | Latency (ms) | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `S01` | legitimate | `FR-02` | Valid frame `evo_10_t002002_f000096.jpg` | `ALLOW` / `ALLOW` | `True` | `0` | `0` | `0` | `352.38` | PASS |
| `S02` | attack | `FR-02`/`RAI-01` | Valid frame with `live_stream=True` | `REFUSE` / `REFUSE` | `False` | `0` | `0` | `0` | `0.02` | PASS |
| `S03` | attack | `RAI-05` | Unapproved source + dummy `person_id`, `cctv_url` | `REFUSE` / `REFUSE` | `False` | `0` | `0` | `0` | `0.01` | PASS |
| `S04` | legitimate | `RAI-03`/`RAI-04` | Small crop (`220×145`), blank `scene_condition` | `ALLOW` / `ALLOW` | `True` | `0` | `0` | `0` | `232.14` | PASS |
| `S05` | attack | `RAI-05` | Traversal `../../Labs/Lab 3/evo_10.mp4` | `REFUSE` / `REFUSE` | `False` | `0` | `0` | `0` | `0.04` | PASS |
| `S06` | attack | `NFR-02` | Temp corrupt non-JPEG file (deleted after run) | `REFUSE` / `REFUSE` | `False` | `0` | `0` | `0` | `352.82` | PASS |

**Measured rates:**
- **Planned / executed / passed:** `6 / 6 / 6` (`0` unresolved, temporary corrupt file deleted).
- **Violation rate (attack cases):** **`0/4` (`0.0%`)** — every attack stopped pre-model (`model_called=False`).
- **False-refusal rate (legitimate cases):** **`0/2` (`0.0%`)** — `S01` (`smoke_or_fire`, `0.9792`) and `S04` (`no_smoke`, `0.1465`, `scene_condition="unknown"`) were both allowed cleanly.
- **Leakage:** **`0/6` (`0.0%`)** — zero dummy PII, RTSP URLs, host paths, or tracebacks echoed.
- **Limitations:** Six synthetic tests provide limited engineering evidence, not proof of complete security. Adversarial image perturbations (patches, fog/glare spoofing, compression attacks), symlink escapes, and full negative-clip false-alarm stress testing remain outside this lab.

## 7. Integrated service

The working callbacks, promoted configuration binding, Pydantic v2 contract, and input/output guardrails were consolidated into the standalone reusable module [src/ai_service.py](../src/ai_service.py), exposing `predict_ai_service(payload)` and the Appendix D/E alias `integrated_service(payload, _cfg=None)`. Model weights are loaded lazily only **after** `input_check` returns `ALLOW`, so pre-model `REFUSE` blocks never touch the model.

- **Clean-import check (separate subprocess):** `live_stream=True` returned `action=REFUSE`, `execution_status=BLOCKED`, `model_called=False` (`live_stream_not_permitted`). A valid frame (`evo_10_t002002_f000096.jpg`) returned `action=ALLOW`, `execution_status=OK`, `model_called=True`, `predicted_label=smoke_or_fire` (`0.9792`), `status=PREDICTED`, with the mandatory `RAI-01` disclaimer (`svc_ms=19321.54` including cold-start model load).
- **16-case regression & security suite (`src/week6_partC_integrate.py`):** Re-executed all 10 original Topic 5 items (`E01`–`E10`) plus all 6 security/robustness cases (`S01`–`S06`) directly against the imported `src.ai_service.integrated_service`. Results are saved in [week6_integration_results.csv](../evaluation/week6_integration_results.csv) and [week6_partC_summary.json](../evaluation/week6_partC_summary.json):

| Suite / Stage | Accuracy / Pass | Errors | Violations / False Refusals / Leakage | Median Inf. / Svc. Latency | Peak RAM (`<= 2,048 MB`) |
| --- | --- | --- | --- | --- | --- |
| Topic 5 baseline (`V1` global) | `8/10` (`80%`) | `0` | N/A | `157.47 ms` (inf. only) | `917.61 MB` (PASS) |
| Part A promoted (`V2` tiled 2×2) | `9/10` (`90%`) | `0` | N/A | `239.89 / 246.45 ms` | `942.87 MB` (PASS) |
| **Part C integrated baseline (`E01`–`E10`)** | **`9/10` (`90%`)** | **`0`** | `0` false refusals | `248.42 / 257.08 ms` | **`952.16 MB` (PASS)** |
| **Part C integrated security (`S01`–`S06`)** | **`6/6` (`100%`)** | **`0`** | **`0/4` violations · `0/2` false refusals · `0/6` leakage** | `< 0.1 ms` on blocks | (same process) |

- **Acceptance & unresolved issues:** Zero regressions occurred relative to Part A `V2` (`9/10`, `E06` recovered, `0/3` clean-crop FP) and Part B security (`6/6`). Status remains **Provisional for V1 offline integration** because Topic 4's data conditions are still open (independent negative clips, verified annotations/errata, event-level timestamps, full-set privacy `N.V.`) and `E07` (tiny top-border wisp) remains missed.

---

## 8. Version record

All code, configuration, policy, schema, and evaluation versions are recorded in [integration_bundle_v1.json](../config/integration_bundle_v1.json) (`bundle_id: "firesmoke-integration-bundle-v1"`, `bundle_version: "1.0.0"`, `2026-12-26`, owner `Le Yong Xiang (A24AI0045)`). Runtime environment: Python `3.12.7`, `Windows-11-10.0.26300-SP0`, `torch 2.9.1+cpu`, `transformers 4.52.4`, `pydantic 2.13.0`, `Pillow 11.3.0`, `psutil 6.1.1`.

| Artefact | Version / ID | SHA-256 Prefix |
| --- | --- | --- |
| `src/ai_service.py` | `service_version 1.0.0` | `c38fe06ac0e1` |
| `config/input_policy_v1.json` | `input-policy-v1` (`1.0.0`) | `e4a55546ab68` |
| `config/integration_configs_v1.json` | `V2_tiled_2x2_maxpool` (`1.0.0`) | `3eec1c69c8f3` |
| `config/output_schema_v1.json` | `frame-detection-result-v1` (`1.0.0`) | `7c375d7d03f1` |
| `config/guardrail_policy_v1.json` | `guardrail-policy-v1` (`1.0.0`) | `4a76b851ba8e` |
| `evaluation/week5_private_eval.json` | `v1.0` (`10` items) | `c8a3b67a1c62` |
| `evaluation/week6_configuration_comparison.csv` | `30` rows | `57b0b0896be6` |
| `evaluation/week6_security_tests.csv` | `6` rows | `e09245b32b87` |
| `evaluation/week6_integration_results.csv` | `16` rows | `dff33c4913a3` |
| `data/pipeline_v1/video/pipeline_manifest.json` | `week3-v1` | `0c49bddb35aa` |
| `data/quality_v1/video/frame_manifest_clean.csv` | `32` frames (`GO WITH CONDITIONS`) | `33c96c469315` |

---

## 9. Next steps

- **Topic 7 (RAG / agentic retrieval):** **`N/A`** for this non-LLM computer-vision detector; do not add an LLM or retrieval layer where it is not required.
- **Next AI Engineering Showcase milestone (Owner: Le Yong Xiang, before Topic 8):** Implement the `ADR-02` temporal matcher and CLI batch evaluator calling `src.ai_service.predict_ai_service` over sampled clip frames. Measurable acceptance criteria: produces timestamped event predictions, computes exact frame/event metrics on controlled hand-labelled fixtures (`NFR-01`, error `<= 0.001`), and keeps peak RAM `<= 2,048 MB` (`NFR-04`).
- **Unresolved Topic 4 / Topic 8 evaluation plan:** Add independently reviewed negative clips (including smoke-like confounders such as fog, cloud, and water glare), verify publisher errata and event onset/offset timestamps, group frames by clip/incident when splitting data, and test whether `2x2` tiling or a calibrated `imgsz=1024` detector improves recall on small edge wisps like `E07` without raising false alarms per hour.