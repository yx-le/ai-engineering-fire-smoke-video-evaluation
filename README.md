# FireSmoke Video Robustness Evaluator

> A proposed offline evaluation tool for reviewing how video-based fire and smoke detectors behave across public research clips and difficult scenes.

**Status** — Week 6 AI integration complete (`src/ai_service.py` v1.0.0 binding `openai/clip-vit-base-patch32` with promoted `V2_tiled_2x2_maxpool`, Pydantic v2 validation, and input/output guardrails). Formal system evaluation on independent negative clips and event-level timestamps remains future Topic 8 work.

## Problem Statement

Video fire and smoke detectors can behave differently when the visible fire is small or distant, when the background is moving, or when scene conditions vary. Students evaluating these systems need to see how detector errors change across clips and over time.

## Evidence of the Problem

- A 2024 literature review surveyed 153 papers and 17 public datasets and organized video-detection scenarios by fire size and background activity. This supports scenario-based evaluation, but does not prove that a particular model is reliable. [Source](https://www.sciencedirect.com/science/article/pii/S0957417424016506)
- The Aalto Boreal Forest Fire resource provides annotated smoke videos and imagery from prescribed burns, illustrating both the value and narrow coverage of public research data. [Source](https://research.aalto.fi/en/datasets/boreal-forest-fire-uav-collected-wildfire-detection-and-smoke-seg/)

## Proposed project

Build a small offline tool that runs a baseline video detector on a limited, publicly documented evaluation set. It will summarize frame-level and event-level results, highlight false detections and missed events, and compare performance across available scene labels. The first version will focus on video only. Sensor fusion is a possible future extension, outside the current scope.

The tool is for student research and model evaluation. It will not connect to live cameras, trigger alarms, advise people during emergencies, or claim that a model is suitable to protect life or property. It does not replace certified smoke alarms or official emergency procedures.

## Initial Related Work / Existing Approaches

1. **Fire and smoke detection from videos: a literature review under a novel taxonomy** — surveys video-detection methods and datasets, and groups scenarios by fire size and background activity. [Source](https://www.sciencedirect.com/science/article/pii/S0957417424016506). Limitation: it is a review and dataset analysis, not a small student-facing evaluation tool.
2. **Boreal Forest Fire video dataset** — offers annotated video and images of smoke from prescribed burns. [Source](https://research.aalto.fi/en/datasets/boreal-forest-fire-uav-collected-wildfire-detection-and-smoke-seg/). Limitation: the setting is narrow (wildland smoke from four Finnish burn events), so it cannot represent all indoor or urban fire scenes.
3. **FireAndSmoke open dataset** — contains annotated fire/smoke imagery drawn from video sequences and difficult negative cases. [Source](https://www.mdpi.com/1424-8220/24/17/5597). Limitation: its main released benchmark is image-based, so it does not alone measure temporal event behaviour.
4. **NIST smoke-alarm performance research** — documents controlled testing of physical smoke alarms. [Source](https://www.nist.gov/publications/performance-new-and-aged-residential-fire-smoke-detectors). Limitation: those results do not validate camera-based AI detectors; this project will use it only as safety context.

## Engineering Gap / Limitation

Published video datasets and evaluation papers provide useful test material, but a small FYP-aligned workflow can make temporal behaviour easier to inspect: how long an event takes to detect, whether detections persist across frames, and where false alarms or misses occur. The project will test a limited offline evaluation pipeline and clearly report dataset coverage and uncertainty.

## Project Objectives

- **O1:** To select a small set of publicly accessible, appropriately licensed fire/smoke video or video-derived sources and document their labels, conditions and limits.
- **O2:** To build an offline evaluation workflow that samples prerecorded clips, runs a baseline video detector, aggregates detections over time, and presents errors with source clips or frames.
- **O3:** To evaluate event recall, false alarms, missed events, detection delay, and performance across available scene conditions; compare frame-only scoring with temporal aggregation where feasible.

## Target users

Student researchers developing or evaluating video-based fire and smoke detectors, including the author of the related FYP.

## Data Sources

- **Source 1:** Boreal Forest Fire annotated video dataset — [Aalto University research portal](https://research.aalto.fi/en/datasets/boreal-forest-fire-uav-collected-wildfire-detection-and-smoke-seg/).
- **Source 2:** FireAndSmoke dataset paper and public dataset description — [open-access article](https://www.mdpi.com/1424-8220/24/17/5597). Its released benchmark is mainly image-based, so it may support difficult-negative analysis but not temporal scoring by itself.
- **Source 3:** Video fire/smoke detection literature review — [ScienceDirect article](https://www.sciencedirect.com/science/article/pii/S0957417424016506), for identifying public video datasets and evaluation conditions.
- **Source 4:** NIST smoke-alarm performance report — [NIST publication](https://www.nist.gov/publications/performance-new-and-aged-residential-fire-smoke-detectors), used only for safety context, not computer-vision validation.

Before selecting a dataset for implementation, verify its access terms, research-use license, annotation format, and whether its scenes match the intended evaluation. Do not commit restricted video or third-party data without permission.

## Similar to EduAdvisor

Both projects use a defined evidence base, make their limits visible, and evaluate output quality against a manually reviewed reference set.

## Different from EduAdvisor

This project evaluates video detections and temporal behaviour rather than answering questions over academic documents. It is an offline research tool, not a deployed safety system.

## Responsible AI and safety risks

- **Missed fire/smoke event:** users could over-trust a high benchmark score. Mitigation: report misses and dataset limits; make no real-world safety claim.
- **False detection:** non-fire visuals may be flagged in the research report. Mitigation: measure false alarms and inspect difficult negative examples.
- **Dataset coverage bias:** results may not transfer across indoor, outdoor, day/night, camera or sensor conditions. Mitigation: stratify by available conditions and state missing coverage.
- **Privacy and licensing:** surveillance video may contain identifiable people or restricted footage. Mitigation: use only permitted public research data; do not collect private CCTV.
- **Future sensor fusion:** sensors may be considered later, but are excluded from this version so their reliability and integration risks are not implied.

## Initial evaluation plan

Use a manually checked, video-level split to avoid placing near-identical neighboring frames in both training and evaluation sets. Report event recall, false alarms per evaluated duration, missed events, detection delay, and class-wise precision/recall where labels support them. Include error examples and document the dataset's scene coverage. Do not interpret these research metrics as certification or operational readiness.

## Week 1 repository checklist

- [x] Individual project name and initial scope drafted.
- [x] Create the individual GitHub repository and publish this README and the three Week 1 files in `docs/`.
- [x] Copy the group's Part A observation sheet and approved Part B system-map PNG into `docs/`; keep three supporting screenshots in `docs/group_evidence/evidence/`.
- [ ] Submit the individual repository URL on the course portal.

## Weekly Progress

| Week | Focus | Deliverable | Status |
| --- | --- | --- | --- |
| W1 | System map + project scope | README + docs | Complete |
| W2 | Requirements, evaluation criteria, architecture | docs/week2_*.md, architecture PNG and Draw.io source | Complete in GitHub |
| W3 | Data source selection, preparation, and pipeline | Inventory + executed Colab notebook + pipeline artifacts | Parts A, B, and C executed; video pipeline repeatability passed; artifacts and docs synced |
| W4 | Data quality, bias, and governance | [Quality report](docs/week4_data_quality_report.md) | GO WITH CONDITIONS for pipeline integration |
| W5 | Model selection (Build/Buy/Adopt/Adapt & mini evaluation) | [Model selection decision record](docs/week5_model_selection_decision_record.md) + eval artefacts | Candidate B (`openai/clip-vit-base-patch32`, `MIT`) selected for V1 offline integration; Candidate A alternative; Candidate C rejected |
| W6 | AI integration (configs, schema, guardrails, security & service) | [Integration report](docs/week6_integration_report.md) + [ai_service.py](src/ai_service.py) + [bundle](config/integration_bundle_v1.json) | Complete: `V2_tiled_2x2_maxpool` promoted (`9/10`, `0` FP); `6/6` schema tests; `6/6` security tests (`0/4` violations, `0/2` false refusals) |

## Week 3 evidence

- Part A records source selection and inspection. [Data inventory](docs/week3_data_inventory.md)
- Part B records frame preparation and the source-to-output hashes. [Preparation record](docs/week3_partB_preparation.md) · [Prepared exports](data/processed/week3_video/) · [Lineage manifest](data/week3_manifest.json)
- Part C records the workflow and its repeatability check. [Pipeline decisions](docs/week3_pipeline_decisions.md) · [Pipeline diagram](docs/week3_pipeline_diagram.png) · [Run outputs](data/pipeline_v1/video/) · [Executed notebook](notebooks/week3_pipeline.ipynb)
- The reading and PDF inspection exercise is recorded separately. [PDF preparation notes](docs/week3_pdf_inspection.md)

### Open the prepared frames

Extract both ZIPs in each folder into the destination shown below. Extract the contents directly so the archive's `evo_10/` or `evo_11/` directory appears immediately under the destination.

| Archives | Extraction destination |
| --- | --- |
| Part B under `data/processed/week3_video/` | `data/processed/week3_video/` |
| Part C under `data/pipeline_v1/video/` | `data/pipeline_v1/video/frames/` |

After extraction, resolve the `prepared_image` column from the repository root. For a fresh Colab run, download the source files listed in the inventory and upload `evo_10.mp4`, `evo_11.mp4`, and the original semicolon-delimited `video-ground-truths.csv` into `/content/week3_project/data/raw/` after running the setup cell.

## Week 4 reviewed corpus for Topic 7 (Week 9)

Use the [reviewed frame index](data/quality_v1/video/frame_manifest_clean.csv) and [frame provenance JSONL](data/quality_v1/video/prepared_frames_clean.jsonl) as the Topic 7 inputs. The index still resolves images through the verified Week 3 frame ZIPs. For code using the course record interface, load the [course JSONL](data/prepared_chunks_clean.jsonl) or the [matching PKL](data/chunks_clean.pkl) from this repository.

The [executed notebook](notebooks/week4_quality.ipynb) documents validation and coverage. The [quality report](docs/week4_data_quality_report.md) records the conditions for using this subset in later evaluation.

## Week 5 model selection evidence

- **Decision record (MSDR v1.0):** [Model selection decision record](docs/week5_model_selection_decision_record.md) — selects Candidate B (`openai/clip-vit-base-patch32`, commit `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, `MIT`) for V1 offline integration (`8/10` accuracy, `917.61 MB` peak RAM, `H4` PASS). Candidate A (`pyronear/yolov11s`, `de398b51`, `AGPL-3.0`) is retained as the localization-capable alternative (`3/10`, `481.99 MB`, `H4` PASS). Candidate C (`gpt-4o-mini`) is rejected at hard filters (`H1`, `H3`; `Not Tested`).
- **Evaluation artefacts:** [Model registry](evaluation/week5_model_registry.json) · [Private mini eval set (v1.0)](evaluation/week5_private_eval.json) · [Results CSV](evaluation/week5_evaluation_results.csv) · [Summary JSON](evaluation/week5_summary.json) · [Offline eval runner](src/week5_eval_runner.py) · [Notebook](notebooks/week5_model_selection.ipynb)
- **Unresolved Topic 4 / Topic 8 actions:** Add independent reviewed negative clips (the Week 5 `E08`–`E10` sub-crops under `evaluation/derived_negatives/` are smoke-free confounder probes only, not full negative clips), verify source annotations and publisher errata, add event-level timestamps for temporal scoring, and keep related frames grouped by clip/incident when splitting data.

## Topic 6 — AI integration

- **Model / configuration:** `openai/clip-vit-base-patch32` (`3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, `MIT`, local offline CPU) + promoted **`V2_tiled_2x2_maxpool`** ([integration_configs_v1.json](config/integration_configs_v1.json))
- **Service:** [src/ai_service.py](src/ai_service.py) (`predict_ai_service` / `integrated_service`, v1.0.0) with [version bundle](config/integration_bundle_v1.json)
- **Policies & schema:** [input_policy_v1.json](config/input_policy_v1.json) · [output_schema_v1.json](config/output_schema_v1.json) · [guardrail_policy_v1.json](config/guardrail_policy_v1.json)
- **Report:** [Integration report](docs/week6_integration_report.md)
- **Evidence:** [30-case config comparison CSV](evaluation/week6_configuration_comparison.csv) · [Security tests CSV](evaluation/week6_security_tests.csv) · [16-case integration CSV](evaluation/week6_integration_results.csv) · [Notebook](notebooks/week6_ai_integration.ipynb)
- **Status / limitations:** `9/10` integrated baseline (`0` errors, `0/3` clean-crop FP, `1/2` edge recovered via `E06`), `6/6` schema checks, `6/6` security checks (`0/4` violations, `0/2` false refusals, `0/6` leakage). Not production-ready or safety-certified (`RAI-01`); `E01`–`E10` is reused development evidence without independent negative clips or event-level timestamps.
- **Next milestone (Showcase / Topic 8):** Build the `ADR-02` temporal matcher and CLI batch evaluator, add independent negative clips and event-level timestamps, and evaluate `2x2` tiling on expanded clips before any formal benchmark claims (Topic 7 RAG/agentic retrieval is `N/A` for this non-LLM vision detector).

## Repository Structure

```text
README.md
submission_url.txt
docs/
  week1_observation_sheet.md
  week1_system_map.png
  week1_project_scope.md
  week2_requirements.md
  week2_evaluation_criteria.md
  week2_architecture_decisions.md
  week3_data_inventory.md
  week3_partB_preparation.md
  week3_partB_manual_steps.md
  week3_partA_manual_steps.md
  week3_pipeline_decisions.md
  week3_partC_manual_steps.md
  week3_pipeline_diagram.drawio
  week3_pipeline_diagram.png
  week4_data_quality_report.md
  week4_validation_failures.csv
  week4_duplicate_review.csv
  week4_coverage_by_source.png
  week5_model_selection_decision_record.md
  week6_integration_report.md
  group_evidence/
    README.md
    evidence/
    part_b/
      week1_system_map.drawio
      week1_system_map_notes.md
config/
  input_policy_v1.json
  integration_configs_v1.json
  output_schema_v1.json
  guardrail_policy_v1.json
  integration_bundle_v1.json
data/
  .gitkeep
  pipeline_v1/
    video/
      evo_10_frames.zip
      evo_11_frames.zip
      frame_manifest.csv
      pipeline_manifest.json
  quality_v1/
    video/
      frame_manifest_clean.csv
      prepared_frames_clean.jsonl
src/
  .gitkeep
  week5_eval_runner.py
  week6_partA_runner.py
  week6_partB_security.py
  week6_partC_integrate.py
  ai_service.py
notebooks/
  week3_pipeline.ipynb
  week4_quality.ipynb
  week5_model_selection.ipynb
  week6_ai_integration.ipynb
  .gitkeep
evaluation/
  .gitkeep
  derived_negatives/
  week5_model_registry.json
  week5_private_eval.json
  week5_evaluation_results.csv
  week5_summary.json
  week6_configuration_comparison.csv
  week6_partA_summary.json
  week6_security_tests.csv
  week6_partB_summary.json
  week6_integration_results.csv
  week6_partC_summary.json
prompts/
  .gitkeep
```

The Week 3 Part C outputs contain prepared frames and provenance metadata only. Raw videos remain outside the repository; follow the source dataset's access and redistribution terms.