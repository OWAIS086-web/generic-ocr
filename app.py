"""
Agentic OCR – Flask Backend
Endpoints:
  POST /upload              – upload PDF/image, run full pipeline
  GET  /results/<id>        – OCR + layout + extraction results
  GET  /region/<id>/<key>   – serve a cropped region PNG
  GET  /debug/<id>          – list all saved debug crops
  POST /export/<id>/<fmt>   – export extracted data as JSON or CSV
"""

import os
import csv
import json
import uuid
import base64
import logging
import traceback
from pathlib import Path
from typing import Dict, Any
from io import BytesIO, StringIO

from flask import Flask, request, jsonify, send_file, render_template
from flask_cors import CORS
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()

# ── App setup ─────────────────────────────────────────────────────────
app = Flask(__name__)
CORS(app)

UPLOAD_FOLDER = Path("uploads")
DEBUG_FOLDER  = Path("debug")    # saved crops live here

for d in (UPLOAD_FOLDER, DEBUG_FOLDER):
    d.mkdir(exist_ok=True)

app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024   # 50 MB

ALLOWED = {"pdf", "png", "jpg", "jpeg", "tiff", "bmp", "webp"}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

_jobs: Dict[str, Any] = {}   # in-memory store


# ── Helpers ───────────────────────────────────────────────────────────

def allowed(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED


def load_images(filepath: Path):
    from PIL import Image
    ext = filepath.suffix.lower()
    if ext == ".pdf":
        try:
            from pdf2image import convert_from_path
            pages = convert_from_path(str(filepath), dpi=250)
            return pages
        except Exception as e:
            logger.warning(f"pdf2image failed ({e}), trying Pillow")
            img = Image.open(filepath)
            pages = []
            try:
                while True:
                    pages.append(img.copy().convert("RGB"))
                    img.seek(img.tell() + 1)
            except EOFError:
                pass
            return pages or [img.convert("RGB")]
    else:
        return [Image.open(filepath).convert("RGB")]


def save_debug_crops(job_id: str, pil_images, layout_regions, region_images: dict,
                     ordered_text: list = None):
    """
    Save every cropped region as a PNG in debug/<job_id>/.
    Also write a manifest JSON listing what was saved.
    """
    job_debug = DEBUG_FOLDER / job_id
    job_debug.mkdir(parents=True, exist_ok=True)

    # Save full pages for workspace overlay
    for page_idx, pimg in enumerate(pil_images):
        pimg.save(job_debug / f"page{page_idx+1}_full.png", "PNG")

    manifest = []
    for key, data in region_images.items():
        img_bytes = base64.b64decode(data["base64"])
        rtype     = data.get("type", "unknown")
        page      = data.get("page_idx", 0)
        rid       = str(data.get("region_id", key))
        safe_rid  = "".join(c for c in rid if c.isalnum() or c in "_-").strip()
        fname     = f"page{page+1}_{rtype}_r{safe_rid}.png"
        fpath     = job_debug / fname

        with open(fpath, "wb") as f:
            f.write(img_bytes)

        manifest.append({
            "file":       fname,
            "path":       str(fpath),
            "key":        key,
            "type":       rtype,
            "page_idx":   page,
            "region_id":  rid,
            "confidence": data.get("confidence"),
            "bbox":       data.get("bbox"),
        })
        logger.debug(f"Saved debug crop: {fpath}")

    # Write manifest
    with open(job_debug / "manifest.json", "w") as f:
        json.dump(manifest, f, indent=2)

    logger.info(f"[{job_id}] Saved {len(manifest)} debug crops → {job_debug}")
    return str(job_debug), manifest


# ── Pipeline runner ────────────────────────────────────────────────────

def run_pipeline(filepath: Path, job_id: str) -> Dict:
    from ocr_pipeline import (
        run_ocr, get_reading_order, get_ordered_text,
        run_layout_detection, crop_region, pil_to_base64,
        extract_all_data_vlm,
    )
    from brain_agent import DocumentBrainAgent

    # 1. Images
    logger.info(f"[{job_id}] Loading document …")
    raw_pil_images = load_images(filepath)
    
    # 2. Agentic Brain Pre-Processing
    logger.info(f"[{job_id}] Engaging Brain Agent …")
    brain = DocumentBrainAgent()
    brain_results = brain.analyze_and_plan(raw_pil_images)
    pil_images = brain_results["processed_images"]
    brain_thoughts = brain_results["thoughts"]

    logger.info(f"[{job_id}] {len(pil_images)} page(s) ready")

    # 2. OCR
    logger.info(f"[{job_id}] OCR …")
    ocr_regions = run_ocr(pil_images)
    logger.info(f"[{job_id}] {len(ocr_regions)} OCR regions")

    # 3. Reading order (pure Python)
    logger.info(f"[{job_id}] Reading order …")
    reading_order = get_reading_order(ocr_regions)
    ordered_text  = get_ordered_text(ocr_regions, reading_order)

    # 4. Layout detection
    logger.info(f"[{job_id}] Layout detection …")
    layout_regions = run_layout_detection(pil_images)
    logger.info(f"[{job_id}] {len(layout_regions)} layout regions")

    # 5. Crop every region + page thumbnails
    logger.info(f"[{job_id}] Cropping regions …")
    regions_by_page = {i: [] for i in range(len(pil_images))}
    for r in layout_regions:
        regions_by_page[r.page_idx].append(r)

    region_images: Dict[str, Dict] = {}
    for page_idx, pil_img in enumerate(pil_images):
        for r in regions_by_page[page_idx]:
            key     = f"page_{page_idx}_region_{r.region_id}"
            cropped = crop_region(pil_img, r.bbox)
            region_images[key] = {
                "base64":     pil_to_base64(cropped),
                "type":       r.region_type,
                "bbox":       r.bbox,
                "page_idx":   page_idx,
                "region_id":  r.region_id,
                "confidence": r.confidence,
            }

    page_thumbnails = []
    for img in pil_images:
        thumb = img.copy()
        thumb.thumbnail((400, 600))
        page_thumbnails.append(pil_to_base64(thumb))

    # 4 & 5. Extract Key-Values and Tables via VLM using raw OCR text
    logger.info(f"[{job_id}] Extracting Data via VLM LLM...")
    kv_pairs, tables = extract_all_data_vlm(ocr_regions, ordered_text)
    for i, kv in enumerate(kv_pairs):
        bbox = kv.get("bbox")
        if bbox and len(bbox) == 4 and bbox[2] > bbox[0] and bbox[3] > bbox[1]:
            pg = kv["page_idx"]
            cropped = crop_region(pil_images[pg], bbox)
            region_images[f"kv_{i}"] = {
                "base64":     pil_to_base64(cropped),
                "type":       "kv_pair",
                "bbox":       bbox,
                "page_idx":   pg,
                "region_id":  f"kv_{i}",
                "confidence": kv["confidence"],
            }

    # 7. Add Table Crops
    logger.info(f"[{job_id}] Processing VLM table bounding boxes ...")
    for i, tbl in enumerate(tables):
        bbox = tbl.get("bbox")
        if bbox and len(bbox) == 4 and bbox[2] > bbox[0] and bbox[3] > bbox[1]:
            pg = tbl["page_idx"]
            cropped = crop_region(pil_images[pg], bbox)
            region_images[f"table_ext_{i}"] = {
                "base64":     pil_to_base64(cropped),
                "type":       "table_extracted",
                "bbox":       bbox,
                "page_idx":   pg,
                "region_id":  f"tbl_{i}",
                "confidence": tbl.get("confidence", 1.0),
            }

    # 8. Save debug crops to disk
    logger.info(f"[{job_id}] Saving debug crops …")
    debug_dir, debug_manifest = save_debug_crops(
        job_id, pil_images, layout_regions, region_images, ordered_text
    )

    return {
        "job_id":              job_id,
        "num_pages":           len(pil_images),
        "ocr_region_count":    len(ocr_regions),
        "layout_region_count": len(layout_regions),
        "ordered_text":        ordered_text,
        "layout_regions": [
            {
                "region_id":  r.region_id,
                "region_type": r.region_type,
                "bbox":       r.bbox,
                "confidence": r.confidence,
                "page_idx":   r.page_idx,
            }
            for r in layout_regions
        ],
        "region_images":   region_images,
        "page_thumbnails": page_thumbnails,
        "kv_pairs":        kv_pairs,
        "tables":          tables,
        "debug_dir":       debug_dir,
        "debug_manifest":  debug_manifest,
        "brain_thoughts":  brain_thoughts,
    }


# ── Routes ────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files["file"]
    if not file.filename or not allowed(file.filename):
        return jsonify({"error": "Invalid file"}), 400

    job_id   = str(uuid.uuid4())
    filename = secure_filename(file.filename)
    filepath = UPLOAD_FOLDER / f"{job_id}_{filename}"
    file.save(str(filepath))

    try:
        results = run_pipeline(filepath, job_id)
        _jobs[job_id] = results
        return jsonify({
            "job_id":              job_id,
            "num_pages":           results["num_pages"],
            "ocr_region_count":    results["ocr_region_count"],
            "layout_region_count": results["layout_region_count"],
            "kv_count":            len(results["kv_pairs"]),
            "table_count":         len(results["tables"]),
            "debug_dir":           results["debug_dir"],
            "status":              "done",
        })
    except Exception as e:
        logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 500


@app.route("/results/<job_id>")
def get_results(job_id: str):
    if job_id not in _jobs:
        return jsonify({"error": "Job not found"}), 404
    data = _jobs[job_id]
    return jsonify({
        "job_id":              job_id,
        "num_pages":           data["num_pages"],
        "ocr_region_count":    data["ocr_region_count"],
        "layout_region_count": data["layout_region_count"],
        "ordered_text":        data["ordered_text"],
        "layout_regions":      data["layout_regions"],
        "page_thumbnails":     data["page_thumbnails"],
        "kv_pairs":            data["kv_pairs"],
        "tables":              data["tables"],
        "debug_dir":           data["debug_dir"],
        "brain_thoughts":      data.get("brain_thoughts", []),
    })


@app.route("/region/<job_id>/<path:region_key>")
def get_region_image(job_id: str, region_key: str):
    if job_id not in _jobs:
        return jsonify({"error": "Job not found"}), 404
    region_data = _jobs[job_id]["region_images"].get(region_key)
    if not region_data:
        return jsonify({"error": "Region not found"}), 404
    img_bytes = base64.b64decode(region_data["base64"])
    return send_file(BytesIO(img_bytes), mimetype="image/png")


@app.route("/debug/<job_id>")
def list_debug(job_id: str):
    """Return manifest of saved debug crops."""
    if job_id not in _jobs:
        return jsonify({"error": "Job not found"}), 404
    return jsonify({
        "debug_dir":  _jobs[job_id]["debug_dir"],
        "files":      _jobs[job_id]["debug_manifest"],
    })


@app.route("/debug/<job_id>/<filename>")
def serve_debug_file(job_id: str, filename: str):
    """Serve a single saved debug crop image."""
    debug_dir = DEBUG_FOLDER / job_id
    fpath = debug_dir / filename
    if not fpath.exists():
        return jsonify({"error": "File not found"}), 404
    return send_file(str(fpath), mimetype="image/png")


@app.route("/export/<job_id>/<fmt>")
def export(job_id: str, fmt: str):
    """Export extracted data. fmt = json | csv"""
    if job_id not in _jobs:
        return jsonify({"error": "Job not found"}), 404

    data = _jobs[job_id]

    if fmt == "json":
        payload = {
            "job_id":   job_id,
            "kv_pairs": data["kv_pairs"],
            "tables":   data["tables"],
        }
        buf = BytesIO(json.dumps(payload, indent=2, ensure_ascii=False).encode())
        buf.seek(0)
        return send_file(buf, mimetype="application/json",
                         download_name=f"extraction_{job_id[:8]}.json",
                         as_attachment=True)

    if fmt == "csv":
        si = StringIO()
        w  = csv.writer(si)
        # KV sheet
        w.writerow(["Section", "Key", "Value", "Page", "Strategy", "Confidence"])
        for kv in data["kv_pairs"]:
            w.writerow(["kv",
                        kv["key"], kv["value"],
                        kv["page_idx"] + 1,
                        kv.get("strategy", ""),
                        f'{kv["confidence"]:.2f}'])
        w.writerow([])
        # Tables
        for i, tbl in enumerate(data["tables"]):
            w.writerow([f"Table {i+1} — page {tbl['page_idx']+1}"])
            if tbl["headers"]:
                w.writerow(tbl["headers"])
            for row in tbl["rows"]:
                w.writerow(row)
            w.writerow([])

        buf = BytesIO(si.getvalue().encode())
        buf.seek(0)
        return send_file(buf, mimetype="text/csv",
                         download_name=f"extraction_{job_id[:8]}.csv",
                         as_attachment=True)

    return jsonify({"error": "Unknown format, use json or csv"}), 400


if __name__ == "__main__":
    app.run(debug=True, port=5000)
