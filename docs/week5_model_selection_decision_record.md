# Model Selection Decision Record (MSDR) — FireSmoke Video Robustness Evaluator

| Field | Value |
| --- | --- |
| Document Version | `MSDR v1.0` |
| Date | `2026-12-20` |
| Project | FireSmoke Video Robustness Evaluator (Individual Project) |
| Repository | `https://github.com/yx-le/ai-engineering-fire-smoke-video-evaluation` |
| Owner | Le Yong Xiang (`A24AI0045`) |
| Reviewer | Pending course lecturer review |
| Decision Status | **Provisional — Selected for V1 Offline Integration** (not production-ready or safety-certified) |
| Selected Model | Candidate B: `openai/clip-vit-base-patch32` (`3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, MIT) |

> **Research-Only Boundary (`RAI-01`):** This decision covers an offline student research prototype for reviewing detector behavior on prerecorded, permitted public clips. It does **not** certify any model for live fire monitoring, alarms, emergency dispatch, or protection of life or property.

---

## 1. Decision context and traceability

The FireSmoke Video Robustness Evaluator (`O1`–`O3`) needs one baseline video-frame smoke/fire detector to connect into the V1 offline evaluation workflow. Per [ADR-02](week2_architecture_decisions.md), the baseline detector is decoupled from the temporal matcher and reporting layer so that detector outputs remain inspectable and swappable.

This decision traces directly to prior coursework artefacts:

- **Topic 2 — Requirements & Criteria:** [Requirements](week2_requirements.md), [Evaluation criteria](week2_evaluation_criteria.md), and [Architecture decisions](week2_architecture_decisions.md). Key drivers:
  - `FR-02`: Process prerecorded clips offline and emit timestamped predictions with recorded configuration (no live camera stream).
  - `FR-03` / `FR-04` / `RAI-02` / `RAI-03`: Keep false negatives (missed events) and false positives (false alarms) separately measurable and traceable to clip and timestamp.
  - `NFR-03`: Reproducible outputs across repeated runs using pinned detector versions and fixed settings.
  - `NFR-04` / `EC-05`: Incremental processing with peak host process memory `<= 2,048 MB` (`2 GB`) including the loaded detector.
  - `NFR-05`: Maintainable interface enabling future datasets or detector swaps without changing core metric logic.
  - `RAI-01` / `RAI-04` / `RAI-05`: Offline research-only framing, explicit coverage/unknowns, and strict license/privacy governance.
- **Topic 3 & Topic 4 — Data Readiness & Quality Gate:** [Data inventory](week3_data_inventory.md), [Pipeline manifest](../data/pipeline_v1/video/pipeline_manifest.json), [Quality report](week4_data_quality_report.md), and [Reviewed frame index](../data/quality_v1/video/frame_manifest_clean.csv).
  - Audited subset: `32` sampled frames from `2` smoke-positive Boreal Forest Fire Subset B (`CC BY 4.0`) prescribed-burn UAV clips (`evo_10.mp4`: `15` frames; `evo_11.mp4`: `17` frames).
  - Structural checks: `6/6` Pandera rules passed (`0/32` failures); `0` exact decoded RGB duplicates.
  - Topic 4 Quality Gate: **`GO WITH CONDITIONS`** — clip-level labels only (no event start/end timestamps), publisher errata note requiring independent annotation review before benchmark scoring, `0` negative clips in the audited subset, and full-set privacy status `N.V.` (Not Verified).

---

## 2. Build / buy / adopt / adapt position

| Option | Position for V1 | Rationale tied to project constraints |
| --- | --- | --- |
| **Adopt** (pretrained open weights, unchanged) | **Selected for V1** | Delivers zero API charge, offline reproducibility (`NFR-03`), no external upload of frames with privacy status `N.V.` (`RAI-05`), and immediate integration behind `ADR-02`. |
| **Build** (train from scratch) | Excluded | Infeasible and unjustified on `2` clips / `32` frames without a GPU compute budget or labeled negative clips. |
| **Buy / Consume** (hosted vision API) | Rejected for V1 offline core | Fails offline execution and weight pinning (`H1`), introduces ongoing per-image fees, and requires uploading frames whose full-set privacy status is `N.V.` (`H3`). |
| **Adapt** (fine-tune / PEFT / LoRA) | Deferred | Deferred until Topic 4 conditions are met (independent negative clips, verified annotations, event intervals, and clip/incident-grouped splits) and a persistent gap remains after non-training controls. |

---

## 3. Candidate evidence

### 3.1 Evidence Source Registry (checked `2026-12-20`)

| ID | Source & URL | Verified facts extracted |
| --- | --- | --- |
| `S01` | Hugging Face: `pyronear/yolov11s` — `https://huggingface.co/pyronear/yolov11s` | Commit `de398b5192b2c1d5f8963aef56bf8df1f13c159e`; license `AGPL-3.0`; `best.pt` = `19,225,626` bytes (`18.33 MB`); single detection class `0: item` (`single_cls=true`); runs locally via `ultralytics`. |
| `S02` | `pyronear/yolov11s` `manifest.yaml` (same pinned commit) | `best.pt` SHA-256 `c4b5b846b957cef2465c4f02f657442ec05151b1c3f95cb2e5702c2aa25bc848`; trained `50` epochs at `imgsz=1024`, `AdamW`, on `pyro-dataset` `v4.7.0` (`40,367` files). |
| `S03` | Hugging Face: `openai/clip-vit-base-patch32` — `https://huggingface.co/openai/clip-vit-base-patch32` | Commit `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`; license `MIT`; downloaded snapshot (`pytorch_model.bin` + JSON/TXT configs) = `608,863,580` bytes (`580.66 MB`); ViT-B/32 `224x224` zero-shot image-text model via `transformers`. |
| `S04` | OpenAI API pricing & `gpt-4o-mini` vision docs — `https://openai.com/api/pricing/` | Hosted cloud-only Vision API; published rate `$0.15 / 1M` input tokens and `$0.60 / 1M` output tokens; requires paid API key and external image upload; unpinned endpoint alias unless a dated snapshot is used (still non-local). |
| `S05` | Project Topic 2 specifications | [Requirements](week2_requirements.md), [Evaluation criteria](week2_evaluation_criteria.md), [Architecture decisions](week2_architecture_decisions.md). |
| `S06` | Project Topic 3 & 4 artefacts | [Data inventory](week3_data_inventory.md), [Pipeline manifest](../data/pipeline_v1/video/pipeline_manifest.json), [Quality report](week4_data_quality_report.md). |
| `S07` | Week 5 local evaluation artefacts | [Model registry](../evaluation/week5_model_registry.json), [Private eval set](../evaluation/week5_private_eval.json), [Results CSV](../evaluation/week5_evaluation_results.csv), [Summary JSON](../evaluation/week5_summary.json), [Eval runner](../src/week5_eval_runner.py). |

### 3.2 Shortlisted Candidates

| Candidate | Model ID / Provider | Version / Revision | Weight / Size | License | Task Type |
| --- | --- | --- | --- | --- | --- |
| **A** | `pyronear/yolov11s` (Pyronear / HF) | `de398b5192b2c1d5f8963aef56bf8df1f13c159e` | `18.33 MB` (`best.pt`) | `AGPL-3.0` | Wildfire smoke object detector |
| **B** | `openai/clip-vit-base-patch32` (OpenAI / HF) | `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268` | `580.66 MB` snapshot | `MIT` | Zero-shot image-text classifier |
| **C** | `gpt-4o-mini` (OpenAI hosted API) | Hosted alias (non-local) | N/A (cloud API) | Proprietary ToS | Hosted multimodal Vision API |

---

## 4. Seven-axis comparison

Claims are tagged as **`Observed`** (directly measured or read from pinned artefact), **`Inferred risk`** (reasoned operational/domain risk), **`N.V.`** (Not Verified), or **`Not Tested`** (filtered out before execution).

| Axis | Candidate A — `pyronear/yolov11s` | Candidate B — `openai/clip-vit-base-patch32` | Candidate C — `gpt-4o-mini` |
| --- | --- | --- | --- |
| **1. Capability & task fit** | **`Observed` (`S01`, `S02`, `S07`):** Purpose-built smoke bounding-box detector (`single_cls`), but scored `3/10` (`0/7` positives, `3/3` negatives) at `imgsz=640`, `thr=0.25`. **`Inferred risk`:** Trained on fixed-tower horizon views (`imgsz=1024`), causing domain shift on top-down UAV clips. | **`Observed` (`S03`, `S07`):** General-purpose zero-shot image-text scorer (no bounding boxes). Scored `8/10` (`5/7` positives, `3/3` negatives) out of the box with 2-pos vs 2-neg fixed prompts. **`Inferred risk`:** Global `224x224` pooling underweights small/edge smoke wisps. | **`Not Tested` (`S04`):** Strong general vision understanding is expected, but performance on aerial smoke confounders is **`N.V.`** because it failed hard filters `H1` and `H3`. |
| **2. Deployment & offline portability** | **`Observed` (`S01`, `S07`):** Runs 100% offline on local CPU (`ultralytics`) with `HF_HUB_OFFLINE=1` and pinned commit SHA. | **`Observed` (`S03`, `S07`):** Runs 100% offline on local CPU (`transformers` PyTorch) with `HF_HUB_OFFLINE=1` and pinned commit SHA. | **`Observed` (`S04`):** Cloud-only HTTPS endpoint; cannot run offline or pin local weights. |
| **3. Latency & throughput** | **`Observed` (`S07`):** Median `99.54 ms`/frame (min `92.83`, max `214.69`), `60`-frame stream `6.747 s`, projected `33.73 s` per 10-min clip (`300` frames at `2.0 s` stride); setup+warm-up `2.963 s`. | **`Observed` (`S07`):** Median `157.47 ms`/frame (min `143.00`, max `206.73`), `60`-frame stream `8.843 s`, projected `44.22 s` per 10-min clip (`300` frames at `2.0 s` stride); setup+warm-up `1.253 s`. | **`Not Tested` (`S04`):** Depends on network latency, API rate limits, and provider queue load (**`N.V.`**). |
| **4. Memory & resource footprint** | **`Observed` (`S07`):** Isolated CPU peak RAM `481.99 MB` (`23.5%` of `2,048 MB` `H4` ceiling). Disk `18.33 MB`. | **`Observed` (`S07`):** Isolated CPU peak RAM `917.61 MB` (`44.8%` of `2,048 MB` `H4` ceiling). Disk `580.66 MB`. | **`Not Tested` (`S04`):** Minimal client RAM; compute runs remotely on vendor servers (**`N.V.`**). |
| **5. Cost & TCO** | **`Observed` (`S07`):** `$0.00` API charge. Local CPU TCO excludes student laptop energy, disk, setup, and maintenance. | **`Observed` (`S07`):** `$0.00` API charge. Local CPU TCO excludes student laptop energy, disk, setup, and maintenance. | **`Observed` (`S04`):** `$0.15 / 1M` input tokens, `$0.60 / 1M` output tokens (exact per-frame token bill depends on image tiling and prompt; **`N.V.`**). |
| **6. Licensing, privacy & governance** | **`Observed` (`S01`, `S06`):** `AGPL-3.0` strong copyleft; zero external frame upload keeps `N.V.` privacy footage local. **`Inferred risk`:** Copyleft obligations if later distributed as a network/software service. | **`Observed` (`S03`, `S06`):** Permissive `MIT` license; zero external frame upload keeps `N.V.` privacy footage local. Lowest downstream distribution friction. | **`Observed` (`S04`, `S06`):** Proprietary API ToS; requires uploading corpus frames externally despite Topic 4 privacy status `N.V.`. |
| **7. Maintainability & vendor lock-in** | **`Observed` (`S01`, `S02`):** Open weights + `ONNX`/`NCNN` exports in HF repo (`S01`); relies on `ultralytics` (`AGPL-3.0` ecosystem). No cloud vendor lock-in. | **`Observed` (`S03`):** Open weights, standard `transformers` interface, zero cloud lock-in; prompt set is plain config text editable without retraining. | **`Inferred risk` (`S04`):** High vendor lock-in; silent upstream endpoint/behavior changes threaten `NFR-03` reproducibility. |

---

## 5. Hard-filter results

Hard constraints (`H1`–`H4`) are mandatory pass/fail gates traced to Topic 2 and Topic 4. Soft priorities (`S1`–`S2`) differentiate eligible candidates after hard filtering.

| Filter | Requirement / Link | Pass Condition | Pre-eval Status (A / B / C) | Post-eval Status (A / B / C) |
| --- | --- | --- | --- | --- |
| **`H1`** Offline & pinned weights | `FR-02`, `NFR-03` | Runs locally without internet using version-pinned weights. | A: PASS / B: PASS / C: **FAIL** | A: PASS / B: PASS / C: **FAIL** |
| **`H2`** Research-compatible license | `RAI-05` | Documented public license permitting offline academic evaluation. | A: PASS / B: PASS / C: PASS | A: PASS / B: PASS / C: PASS |
| **`H3`** Cost & data privacy boundary | `RAI-05`, Topic 4 Privacy `N.V.` | `$0` mandatory API cost and zero external upload of corpus frames. | A: PASS / B: PASS / C: **FAIL** | A: PASS / B: PASS / C: **FAIL** |
| **`H4`** Peak process RAM ceiling | `NFR-04`, `EC-05` | Isolated CPU incremental run peak RAM `<= 2,048 MB`. | A: Pending / B: Pending / C: N/A | A: **PASS** (`481.99 MB`) / B: **PASS** (`917.61 MB`) / C: N/A |
| **Gate Decision** | — | Pass all `H1`–`H4` to be eligible for selection. | A: Eligible / B: Eligible / C: **Reject** | A: **Eligible** / B: **Eligible** / C: **Reject (`Not Tested`)** |

**Soft priorities used to rank Eligible candidates (A vs. B):**

- **`S1` (`FR-03`, `RAI-02`, `RAI-03`):** Higher balanced accuracy on `E01`–`E10` with visible false negatives and false positives — **Candidate B wins (`8/10` vs. `3/10`)**.
- **`S2` (`NFR-05`, `ADR-02`):** Permissive licensing and lower downstream compliance/integration overhead — **Candidate B wins (`MIT` vs. `AGPL-3.0`)**.

---

## 6. Private mini evaluation

### 6.1 Test Set Design (`evaluation/week5_private_eval.json`, v1.0)

Ten items (`E01`–`E10`) cover four categories derived from the two Topic 4 Boreal Forest Fire Subset B (`CC BY 4.0`) clips:

- `smoke_with_flame` (`E01`–`E02`, ordinary, `FR-02`, ground truth `smoke_or_fire`): dense smoke and visible orange flame from `evo_10.mp4`.
- `smoke_plume_only` (`E03`–`E05`, ordinary, `FR-03`, ground truth `smoke_or_fire`): clear white smoke plume over conifer canopy from `evo_11.mp4`.
- `edge_or_offset_smoke` (`E06`–`E07`, challenging, `RAI-02`, ground truth `smoke_or_fire`): far-left offset plume (`evo_10.mp4`) and pan-away top-border smoke wisp (`evo_11.mp4`).
- `derived_negative_confounder` (`E08`–`E10`, challenging, `RAI-03`, ground truth `no_smoke`): visually verified smoke-free sub-crops under `evaluation/derived_negatives/`.

> **Transparent Disclosure — Derived Negative Crops (`E08`–`E10`):** `E08` (`evo_10.mp4 [300,0,640,338]`), `E09` (`evo_11.mp4 [0,80,640,338]`), and `E10` (`evo_10.mp4 [0,0,220,145]`) are manually verified smoke-free sub-crops created as confounder probes for forest canopy, lake glare, and sunlit trees. They are **not** independent full negative video clips and do **not** close Topic 4's requirement to add reviewed negative clips before Topic 8 benchmark scoring.

**Scoring rubric:** Predefined binary exact-match rule: `quality_score = 1` if `predicted_label == ground_truth`, else `0`.

### 6.2 Controlled Runtime Environment & Fixed Configurations

- **Environment:** Python `3.12.7`, `Windows-11-10.0.26300-SP0`, `16`-core CPU (`CUDA: False`), strictly offline (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).
- **Measurement boundary:** Isolated subprocess per candidate; warm-up excluded from per-item inference timing; peak RAM measured via `psutil` `peak_wset` across the eval run plus a `60`-frame incremental streaming probe (`projected_10min_clip_s` scales `60` frames to `300` frames at `2.0 s` stride).
- **Candidate A config:** `ultralytics YOLO CPU imgsz=640 conf_log=0.05 decision_thr=0.25`.
- **Candidate B config:** `transformers CLIP CPU prompts=2pos_vs_2neg decision_thr=0.5`.

### 6.3 Summary Results & Acceptance Table

| Metric | Candidate A (`pyronear/yolov11s`) | Candidate B (`openai/clip-vit-base-patch32`) | Candidate C (`gpt-4o-mini`) |
| --- | --- | --- | --- |
| Planned / Completed / Errors | `10 / 10 / 0` | `10 / 10 / 0` | `Not Tested` |
| Overall Accuracy | **`3/10` (`30.0%`)** | **`8/10` (`80.0%`)** | `Not Tested` |
| Confusion Counts (`TP / FN / FP / TN`) | `0 / 7 / 0 / 3` | `5 / 2 / 0 / 3` | `Not Tested` |
| Positive Recall / Negative FPR | `0.0000` / `0.0000` | `0.7143` / `0.0000` | `Not Tested` |
| `smoke_with_flame` (`E01`–`E02`) | `0/2` | **`2/2`** | `Not Tested` |
| `smoke_plume_only` (`E03`–`E05`) | `0/3` | **`3/3`** | `Not Tested` |
| `edge_or_offset_smoke` (`E06`–`E07`) | `0/2` | `0/2` | `Not Tested` |
| `derived_negative_confounder` (`E08`–`E10`) | **`3/3`** | **`3/3`** | `Not Tested` |
| Median Latency (Min – Max) | **`99.54 ms`** (`92.83`–`214.69`) | `157.47 ms` (`143.00`–`206.73`) | `Not Tested` |
| Setup & Warm-up Time | `2.963 s` | **`1.253 s`** | `Not Tested` |
| 60-Frame Stream / Projected 10-Min Clip | **`6.747 s` / `33.73 s`** | `8.843 s` / `44.22 s` | `Not Tested` |
| Peak Process RAM (`H4 <= 2,048 MB`) | **`481.99 MB` (PASS)** | `917.61 MB` (PASS) | `Not Tested` |
| API Cost (Local Run) | `$0.00` | `$0.00` | `N.V.` (paid API) |

### 6.4 Per-Item Breakdown (`E01`–`E10`)

| ID | Category | Truth | A Pred (Conf) | A Score | B Pred (Prob) | B Score |
| --- | --- | --- | --- | --- | --- | --- |
| `E01` | `smoke_with_flame` | `smoke_or_fire` | `no_smoke` (`0.2263`) | `0` | `smoke_or_fire` (`0.8656`) | `1` |
| `E02` | `smoke_with_flame` | `smoke_or_fire` | `no_smoke` (`0.1056`) | `0` | `smoke_or_fire` (`0.9479`) | `1` |
| `E03` | `smoke_plume_only` | `smoke_or_fire` | `no_smoke` (`0.2442`) | `0` | `smoke_or_fire` (`0.9812`) | `1` |
| `E04` | `smoke_plume_only` | `smoke_or_fire` | `no_smoke` (`0.0000`) | `0` | `smoke_or_fire` (`0.9192`) | `1` |
| `E05` | `smoke_plume_only` | `smoke_or_fire` | `no_smoke` (`0.1374`) | `0` | `smoke_or_fire` (`0.9294`) | `1` |
| `E06` | `edge_or_offset_smoke` | `smoke_or_fire` | `no_smoke` (`0.0000`) | `0` | `no_smoke` (`0.0966`) | `0` |
| `E07` | `edge_or_offset_smoke` | `smoke_or_fire` | `no_smoke` (`0.0000`) | `0` | `no_smoke` (`0.0006`) | `0` |
| `E08` | `derived_negative_confounder` | `no_smoke` | `no_smoke` (`0.0000`) | `1` | `no_smoke` (`0.0091`) | `1` |
| `E09` | `derived_negative_confounder` | `no_smoke` | `no_smoke` (`0.0000`) | `1` | `no_smoke` (`0.0033`) | `1` |
| `E10` | `derived_negative_confounder` | `no_smoke` | `no_smoke` (`0.0000`) | `1` | `no_smoke` (`0.1002`) | `1` |

### 6.5 Failure Diagnosis & Evaluation Limitations

- **Candidate A (`3/10`):** Although it recorded `0/7` positives at `thr=0.25`, `4` of the `5` ordinary positive frames produced smoke boxes just below threshold (`E01: 0.2263`, `E02: 0.1056`, `E03: 0.2442`, `E05: 0.1374`), while all `3` clean crops scored `0.0000`. **`Inferred risk` / root cause:** cross-domain shift from fixed-tower horizon cameras trained at `imgsz=1024` (`pyro-dataset` `v4.7.0`, `S02`) to top-down UAV Boreal frames evaluated at `imgsz=640`.
- **Candidate B (`8/10`):** Detected all `5/5` ordinary smoke/flame frames with wide confidence separation (`0.8656`–`0.9812`) and rejected all `3/3` clean crops (`0.0033`–`0.1002`). It missed **only** `E06` (`0.0966`, plume shifted to the far-left third) and `E07` (`0.0006`, tiny top-border wisp) because global `224x224` ViT-B/32 pooling is dominated by green forest canopy.
- **Limitations:** Small sample (`n=10` frames from `2` clips, not statistically powered); no independent full negative clips; no event-level timestamps (so event recall, detection delay, and false alarms per hour remain unavailable / `N.V.`); single CPU hardware profile; fixed untuned thresholds and prompts.

---

## 7. Selected model and trade-offs

**Selection:** Select **Candidate B (`openai/clip-vit-base-patch32`, commit `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, MIT)** as the V1 baseline detector for offline pipeline integration (**Provisional pending Topic 8 independent negative and event-level validation**).

**What "Selected" means:** It means Candidate B is justified for **V1 offline coursework integration and robustness evaluation**. It is **not** production-ready, **not** validated across diverse indoor/urban/night scenes, and **not** suitable for live fire monitoring or life-safety decisions (`RAI-01`).

**Trade-offs accepted vs. Candidate A:**

- **Higher peak RAM:** `917.61 MB` vs. `481.99 MB`, accepted because it stays well below the `2,048 MB` `H4` limit (`44.8%`).
- **Slightly slower CPU latency:** `157.47 ms` vs. `99.54 ms` median (`44.22 s` vs. `33.73 s` projected per 10-min clip), accepted because offline batch runs remain under one minute per clip.
- **No bounding-box localization:** CLIP returns frame-level class probabilities rather than boxes, accepted because Topic 2 V1 frame/event evaluation requires binary presence scores over time (`FR-02`, `FR-03`) rather than box IoU.
- **Benefits gained:** `80%` vs. `30%` out-of-the-box accuracy, `5/5` ordinary smoke detection, `0/3` false positives on derived clean crops, zero external upload, and permissive `MIT` licensing (avoiding `AGPL-3.0` obligations). Candidate A is retained as the documented localization-capable alternative behind the `ADR-02` detector interface.

---

## 8. Adaptation / intervention decision

- **V1 strategy — Adopt unchanged weights:** Integrate `openai/clip-vit-base-patch32` (`3d74acf9...`) without retraining.
- **LLM prompting & RAG:** **Not applicable** to this video-frame vision detection component. CLIP uses fixed zero-shot class text prompts rather than generative LLM reasoning or document retrieval.
- **Low-cost non-training interventions before any fine-tuning (Topic 7/8):**
  1. **Spatial tiling / multi-crop pooling** (e.g., `2x2` overlapping tiles plus full frame) to address the `E06`/`E07` global-pooling misses.
  2. **Temporal persistence aggregation** inside the `ADR-02` temporal matcher to reduce isolated frame flickers once full clips and event intervals exist.
  3. **Domain calibration check for Candidate A** at its native training size (`imgsz=1024`) and lower operating threshold on a held-out validation split.
- **Fine-tuning / PEFT / LoRA — Deferred:** Do not fine-tune until Topic 4's data conditions are closed (independent negative clips, verified annotations, clip/incident-grouped splits) and a persistent performance gap remains after non-training controls.

---

## 9. Revisit / swap triggers

| Trigger | Measurable Signal | Planned Action |
| --- | --- | --- |
| **`T1` — False alarms on independent negatives** | False positives `> 10%` of negative frames or unacceptable false alarms/hour in Topic 8. | Tune CLIP decision threshold / prompt set on a held-out validation split, or compare against calibrated Candidate A or another open-weight model. |
| **`T2` — Small / edge smoke recall gap** | Recall on edge/small-plume subsets remains `< 50%` on expanded scenes. | Evaluate `2x2` tiled CLIP inference or `imgsz=1024` domain-calibrated Candidate A (`pyronear/yolov11s`). |
| **`T3` — Bounding-box localization need** | Future evaluation requirements need spatial boxes/IoU instead of frame scores. | Swap behind `ADR-02` to Candidate A at `imgsz=1024` (checking `AGPL-3.0` terms) or an `MIT`/`Apache-2.0` detector. |
| **`T4` — Resource / runtime ceiling** | Peak RAM approaches `2,048 MB` (`H4`) or 10-min clip runtime becomes impractical on target CPU. | Test ONNX Runtime / INT8 quantization or switch to Candidate A's `onnx_cpu.tar.gz` export (`S01`). |
| **`T5` — Upstream governance or corpus shift** | License/deprecation change, dataset errata update, or addition of indoor/urban/night clips. | Re-run hard filters (`H1`–`H4`) and [week5_eval_runner.py](../src/week5_eval_runner.py) on the updated evaluation set. |

---

## 10. Decision version

- **Version:** `MSDR v1.0` (`2026-12-20`)
- **Owner:** Le Yong Xiang (`A24AI0045`)
- **Status:** Provisional — Candidate B (`openai/clip-vit-base-patch32`, `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, `MIT`) selected for V1 offline integration pending Topic 8 independent negative and event-level validation.
- **Reviewer:** Pending course lecturer review.
- **Supporting artefacts:**
  - [Model registry](../evaluation/week5_model_registry.json)
  - [Private mini eval set (v1.0)](../evaluation/week5_private_eval.json)
  - [Evaluation results CSV](../evaluation/week5_evaluation_results.csv)
  - [Aggregated summary JSON](../evaluation/week5_summary.json)
  - [Offline evaluation runner](../src/week5_eval_runner.py)
  - [Reproducible notebook](../notebooks/week5_model_selection.ipynb)
  - [Topic 2 requirements](week2_requirements.md) · [Architecture decisions](week2_architecture_decisions.md) · [Topic 4 quality report](week4_data_quality_report.md)
