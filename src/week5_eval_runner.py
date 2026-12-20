"""Controlled offline Lab 5 Part B evaluation runner (isolated subprocess per candidate)."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import platform
import statistics
import tempfile
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["USE_TF"] = "0"
os.environ["USE_TORCH"] = "1"
os.environ.setdefault("YOLO_CONFIG_DIR", os.path.join(tempfile.gettempdir(), "ultralytics_cfg"))
os.makedirs(os.environ["YOLO_CONFIG_DIR"], exist_ok=True)

import psutil
from PIL import Image

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVAL_DIR = os.path.join(REPO, "evaluation")
REG_PATH = os.path.join(EVAL_DIR, "week5_model_registry.json")
EVAL_PATH = os.path.join(EVAL_DIR, "week5_private_eval.json")
CSV_OUT = os.path.join(EVAL_DIR, "week5_evaluation_results.csv")
SUMMARY_OUT = os.path.join(EVAL_DIR, "week5_summary.json")

CLIP_PROMPTS = [
    "aerial photograph of forest wildfire smoke plume",
    "forest fire flames and dense white smoke",
    "clear green forest canopy with lake and road, no smoke",
    "aerial photograph of green trees and water without fire or smoke",
]
YOLO_THRESHOLD = 0.25
YOLO_LOG_CONF = 0.05
CLIP_THRESHOLD = 0.50
STREAM_FRAMES = 60  # 2 min at 2.0 s stride; projected to 300 frames (10 min at 2.0 s stride)


def get_peak_ram_mb() -> float:
    mi = psutil.Process().memory_info()
    peak = getattr(mi, "peak_wset", mi.rss)
    return round(peak / (1024.0 * 1024.0), 2)


def run_candidate_a(reg: dict, items: list[dict]) -> dict:
    from ultralytics import YOLO

    t_setup_0 = time.perf_counter()
    from huggingface_hub import hf_hub_download
    weights = hf_hub_download(reg["model_id"], reg["weights_file"], revision=reg["revision_sha"], local_files_only=True)
    model = YOLO(weights)
    class_names = dict(model.names) if hasattr(model, "names") else {}
    config_summary = f"ultralytics YOLO CPU imgsz=640 conf_log={YOLO_LOG_CONF} decision_thr={YOLO_THRESHOLD}"

    # Warm-up (excluded from timing)
    warm_path = os.path.join(REPO, items[0]["input_reference"])
    _ = model.predict(source=warm_path, imgsz=640, conf=YOLO_LOG_CONF, device="cpu", verbose=False)
    setup_s = round(time.perf_counter() - t_setup_0, 3)

    rows = []
    for it in items:
        img_path = os.path.join(REPO, it["input_reference"])
        t0 = time.perf_counter()
        status = "OK"
        err_type = ""
        pred_label = ""
        max_conf = 0.0
        detail = ""
        try:
            res = model.predict(source=img_path, imgsz=640, conf=YOLO_LOG_CONF, device="cpu", verbose=False)[0]
            boxes = res.boxes
            n_boxes = len(boxes) if boxes is not None else 0
            if n_boxes > 0:
                confs = [float(c) for c in boxes.conf.tolist()]
                clss = [class_names.get(int(cid), str(int(cid))) for cid in boxes.cls.tolist()]
                max_conf = max(confs)
                detail = f"boxes={n_boxes};top_class={clss[confs.index(max_conf)]};all_confs={[round(x,4) for x in confs]}"
            else:
                detail = "boxes=0"
            pred_label = "smoke_or_fire" if max_conf >= YOLO_THRESHOLD else "no_smoke"
        except Exception as exc:
            status = "ERROR"
            err_type = type(exc).__name__
            detail = str(exc)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        score = int(pred_label == it["ground_truth"]) if status == "OK" else 0
        rows.append({
            "model_id": reg["model_id"],
            "revision_sha": reg["revision_sha"],
            "item_id": it["id"],
            "requirement_id": it["requirement_id"],
            "category": it["category"],
            "difficulty_or_risk": it["difficulty_or_risk"],
            "source_clip": it["source_clip"],
            "timestamp_ms": it["timestamp_ms"],
            "ground_truth": it["ground_truth"],
            "status": status,
            "predicted_label": pred_label,
            "confidence": round(max_conf, 4),
            "quality_score": score,
            "latency_ms": latency_ms,
            "error_type": err_type if err_type else ("" if score == 1 else ("false_negative" if it["ground_truth"] == "smoke_or_fire" else "false_positive")),
            "config_summary": config_summary,
            "raw_output_detail": detail,
        })

    # Incremental streaming memory probe (no frame accumulation)
    t_stream = time.perf_counter()
    for i in range(STREAM_FRAMES):
        p = os.path.join(REPO, items[i % len(items)]["input_reference"])
        _ = model.predict(source=p, imgsz=640, conf=YOLO_LOG_CONF, device="cpu", verbose=False)
    stream_s = round(time.perf_counter() - t_stream, 3)

    return {
        "candidate": "A",
        "model_id": reg["model_id"],
        "revision_sha": reg["revision_sha"],
        "license": reg["license"],
        "source_url": reg["source_url"],
        "class_names": class_names,
        "config_summary": config_summary,
        "setup_and_warmup_s": setup_s,
        "stream_frames_tested": STREAM_FRAMES,
        "stream_elapsed_s": stream_s,
        "projected_10min_clip_s": round(stream_s * (300.0 / STREAM_FRAMES), 2),
        "peak_ram_mb": get_peak_ram_mb(),
        "h4_pass_le_2048mb": get_peak_ram_mb() <= 2048.0,
        "rows": rows,
    }


def run_candidate_b(reg: dict, items: list[dict]) -> dict:
    import torch
    from transformers import CLIPModel, CLIPProcessor

    t_setup_0 = time.perf_counter()
    from huggingface_hub import snapshot_download
    clip_dir = snapshot_download(reg["model_id"], revision=reg["revision_sha"], local_files_only=True, allow_patterns=reg["downloaded_patterns"])
    processor = CLIPProcessor.from_pretrained(clip_dir, local_files_only=True)
    model = CLIPModel.from_pretrained(clip_dir, local_files_only=True)
    model.eval()
    config_summary = f"transformers CLIP CPU prompts=2pos_vs_2neg decision_thr={CLIP_THRESHOLD}"

    # Warm-up (excluded from timing)
    warm_img = Image.open(os.path.join(REPO, items[0]["input_reference"])).convert("RGB")
    with torch.no_grad():
        wi = processor(text=CLIP_PROMPTS, images=warm_img, return_tensors="pt", padding=True)
        _ = model(**wi)
    setup_s = round(time.perf_counter() - t_setup_0, 3)

    rows = []
    for it in items:
        img_path = os.path.join(REPO, it["input_reference"])
        t0 = time.perf_counter()
        status = "OK"
        err_type = ""
        pred_label = ""
        smoke_prob = 0.0
        detail = ""
        try:
            with Image.open(img_path) as im:
                rgb = im.convert("RGB")
                inputs = processor(text=CLIP_PROMPTS, images=rgb, return_tensors="pt", padding=True)
            with torch.no_grad():
                outputs = model(**inputs)
                probs = outputs.logits_per_image.softmax(dim=1)[0].tolist()
            smoke_prob = float(probs[0] + probs[1])
            pred_label = "smoke_or_fire" if smoke_prob >= CLIP_THRESHOLD else "no_smoke"
            detail = f"probs={[round(x,4) for x in probs]}"
        except Exception as exc:
            status = "ERROR"
            err_type = type(exc).__name__
            detail = str(exc)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        score = int(pred_label == it["ground_truth"]) if status == "OK" else 0
        rows.append({
            "model_id": reg["model_id"],
            "revision_sha": reg["revision_sha"],
            "item_id": it["id"],
            "requirement_id": it["requirement_id"],
            "category": it["category"],
            "difficulty_or_risk": it["difficulty_or_risk"],
            "source_clip": it["source_clip"],
            "timestamp_ms": it["timestamp_ms"],
            "ground_truth": it["ground_truth"],
            "status": status,
            "predicted_label": pred_label,
            "confidence": round(smoke_prob, 4),
            "quality_score": score,
            "latency_ms": latency_ms,
            "error_type": err_type if err_type else ("" if score == 1 else ("false_negative" if it["ground_truth"] == "smoke_or_fire" else "false_positive")),
            "config_summary": config_summary,
            "raw_output_detail": detail,
        })

    # Incremental streaming memory probe
    t_stream = time.perf_counter()
    for i in range(STREAM_FRAMES):
        p = os.path.join(REPO, items[i % len(items)]["input_reference"])
        with Image.open(p) as im:
            rgb = im.convert("RGB")
            inputs = processor(text=CLIP_PROMPTS, images=rgb, return_tensors="pt", padding=True)
        with torch.no_grad():
            _ = model(**inputs)
    stream_s = round(time.perf_counter() - t_stream, 3)

    return {
        "candidate": "B",
        "model_id": reg["model_id"],
        "revision_sha": reg["revision_sha"],
        "license": reg["license"],
        "source_url": reg["source_url"],
        "prompts": CLIP_PROMPTS,
        "config_summary": config_summary,
        "setup_and_warmup_s": setup_s,
        "stream_frames_tested": STREAM_FRAMES,
        "stream_elapsed_s": stream_s,
        "projected_10min_clip_s": round(stream_s * (300.0 / STREAM_FRAMES), 2),
        "peak_ram_mb": get_peak_ram_mb(),
        "h4_pass_le_2048mb": get_peak_ram_mb() <= 2048.0,
        "rows": rows,
    }


def summarize_candidate(data: dict) -> dict:
    rows = data["rows"]
    planned = len(rows)
    completed = sum(1 for r in rows if r["status"] == "OK")
    errors = sum(1 for r in rows if r["status"] != "OK")
    correct = sum(r["quality_score"] for r in rows if r["status"] == "OK")
    lats = [r["latency_ms"] for r in rows if r["status"] == "OK"]

    by_cat: dict[str, dict] = {}
    for r in rows:
        c = by_cat.setdefault(r["category"], {"correct": 0, "total": 0})
        c["total"] += 1
        c["correct"] += r["quality_score"]

    pos = [r for r in rows if r["ground_truth"] == "smoke_or_fire"]
    neg = [r for r in rows if r["ground_truth"] == "no_smoke"]
    tp = sum(1 for r in pos if r["predicted_label"] == "smoke_or_fire")
    fn = sum(1 for r in pos if r["predicted_label"] != "smoke_or_fire")
    fp = sum(1 for r in neg if r["predicted_label"] == "smoke_or_fire")
    tn = sum(1 for r in neg if r["predicted_label"] == "no_smoke")

    return {
        "candidate": data["candidate"],
        "model_id": data["model_id"],
        "revision_sha": data["revision_sha"],
        "license": data["license"],
        "config_summary": data["config_summary"],
        "planned": planned,
        "attempted": planned,
        "completed": completed,
        "scored": completed,
        "execution_errors": errors,
        "correct": correct,
        "accuracy": round(correct / planned, 4) if planned else 0.0,
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "tn": tn,
        "positive_recall": round(tp / len(pos), 4) if pos else None,
        "negative_fpr": round(fp / len(neg), 4) if neg else None,
        "by_category": by_cat,
        "median_latency_ms": round(statistics.median(lats), 2) if lats else None,
        "min_latency_ms": round(min(lats), 2) if lats else None,
        "max_latency_ms": round(max(lats), 2) if lats else None,
        "setup_and_warmup_s": data["setup_and_warmup_s"],
        "stream_frames_tested": data["stream_frames_tested"],
        "stream_elapsed_s": data["stream_elapsed_s"],
        "projected_10min_clip_s": data["projected_10min_clip_s"],
        "peak_ram_mb": data["peak_ram_mb"],
        "h4_pass_le_2048mb": data["h4_pass_le_2048mb"],
        "cost_api_usd": 0.0,
        "tco_note": "Local CPU open-weight execution ($0 API charge; excludes student laptop energy, disk, setup & maintenance).",
    }


def aggregate() -> None:
    raw_a = json.load(open(os.path.join(EVAL_DIR, "week5_raw_A.json"), encoding="utf-8"))
    raw_b = json.load(open(os.path.join(EVAL_DIR, "week5_raw_B.json"), encoding="utf-8"))
    all_rows = raw_a["rows"] + raw_b["rows"]
    fieldnames = list(all_rows[0].keys())
    with open(CSV_OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(all_rows)

    summary = {
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "device": "cpu",
            "offline_mode": True,
            "measurement_boundary": "Single-image inference timed after warm-up; model load excluded from per-item latency; peak RAM measured per candidate in isolated subprocess via psutil peak_wset.",
        },
        "eval_spec": "evaluation/week5_private_eval.json",
        "eval_items_count": len(raw_a["rows"]),
        "candidates": {
            "A": summarize_candidate(raw_a),
            "B": summarize_candidate(raw_b),
            "C": {
                "candidate": "C",
                "model_id": "gpt-4o-mini",
                "status": "Not Tested",
                "reason": "Rejected at Part A hard filters (H1: cloud-only unpinned endpoint; H3: paid API key + external frame upload with corpus privacy N.V.).",
            },
        },
    }
    with open(SUMMARY_OUT, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    print("Wrote CSV:", CSV_OUT, f"({len(all_rows)} rows)")
    print("Wrote summary:", SUMMARY_OUT)
    print(json.dumps(summary["candidates"], indent=2))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", choices=["A", "B"])
    ap.add_argument("--aggregate", action="store_true")
    args = ap.parse_args()

    if args.aggregate:
        aggregate()
        return
    if not args.candidate:
        raise SystemExit("Specify --candidate A|B or --aggregate")

    registry = json.load(open(REG_PATH, encoding="utf-8"))
    items = json.load(open(EVAL_PATH, encoding="utf-8"))
    if args.candidate == "A":
        res = run_candidate_a(registry["candidates"]["A"], items)
    else:
        res = run_candidate_b(registry["candidates"]["B"], items)
    out = os.path.join(EVAL_DIR, f"week5_raw_{args.candidate}.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=2)
    print(f"Candidate {args.candidate} complete: peak_ram_mb={res['peak_ram_mb']}, h4_pass={res['h4_pass_le_2048mb']}, stream_s={res['stream_elapsed_s']}, out={out}")


if __name__ == "__main__":
    main()
