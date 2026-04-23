import re
import base64
import logging
from io import BytesIO
from pathlib import Path
from dataclasses import dataclass
from typing import List, Dict, Tuple, Optional

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════════════
#  Data Classes
# ════════════════════════════════════════════════════════════════════════

@dataclass
class OCRRegion:
    text: str
    bbox: list        # polygon [[x,y], ...]
    confidence: float
    page_idx: int = 0

    @property
    def bbox_xyxy(self) -> List[int]:
        xs = [p[0] for p in self.bbox]
        ys = [p[1] for p in self.bbox]
        return [min(xs), min(ys), max(xs), max(ys)]

    @property
    def center_x(self) -> float:
        x1, _, x2, _ = self.bbox_xyxy
        return (x1 + x2) / 2

    @property
    def center_y(self) -> float:
        _, y1, _, y2 = self.bbox_xyxy
        return (y1 + y2) / 2

    @property
    def height(self) -> int:
        _, y1, _, y2 = self.bbox_xyxy
        return y2 - y1


@dataclass
class LayoutRegion:
    region_id: int
    region_type: str
    bbox: list        # [x1, y1, x2, y2]
    confidence: float
    page_idx: int


# ════════════════════════════════════════════════════════════════════════
#  Image utilities
# ════════════════════════════════════════════════════════════════════════

def pil_to_base64(img: Image.Image) -> str:
    buf = BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def crop_region(pil_image: Image.Image, bbox: list, padding: int = 12) -> Image.Image:
    """Pad the bounding box slightly out so characters aren't cut off at the edges."""
    x1, y1, x2, y2 = bbox
    x1 = max(0, x1 - padding)
    y1 = max(0, y1 - padding)
    x2 = min(pil_image.width,  x2 + padding)
    y2 = min(pil_image.height, y2 + padding)
    return pil_image.crop((x1, y1, x2, y2))


# ════════════════════════════════════════════════════════════════════════
#  OCR  (CPU-only, no GPU needed)
# ════════════════════════════════════════════════════════════════════════

def run_ocr(pil_images: List[Image.Image]) -> List[OCRRegion]:
    """PaddleOCR 2.x API — uses .ocr() and returns [[box,(text,conf)], ...]"""
    from paddleocr import PaddleOCR
    ocr = PaddleOCR(use_angle_cls=True, lang='en', show_log=False, use_gpu=False)
    regions: List[OCRRegion] = []

    for page_idx, img in enumerate(pil_images):
        logger.info(f"OCR page {page_idx + 1}/{len(pil_images)}")
        # 2.x API: returns list-of-pages; each page = list of [box, (text, conf)]
        result = ocr.ocr(np.array(img), cls=True)
        if not result or result[0] is None:
            continue
        for line in result[0]:
            if line is None:
                continue
            box, (text, score) = line
            # box is [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
            if isinstance(box, np.ndarray):
                box = box.astype(int).tolist()
            box = [[int(p[0]), int(p[1])] for p in box]
            regions.append(OCRRegion(
                text=str(text).strip(), bbox=box,
                confidence=float(score), page_idx=page_idx
            ))
    return regions


# ════════════════════════════════════════════════════════════════════════
#  Reading order  (pure Python, no PyTorch)
# ════════════════════════════════════════════════════════════════════════

def get_reading_order(ocr_regions: List[OCRRegion]) -> List[int]:
    """Group into horizontal bands then sort L→R. No ML required."""
    if not ocr_regions:
        return []

    items = [(r.bbox_xyxy[1], r.bbox_xyxy[0], i) for i, r in enumerate(ocr_regions)]
    items.sort(key=lambda t: t[0])

    ROW_TOL = 15
    bands, band = [], [items[0]]
    for item in items[1:]:
        if abs(item[0] - band[0][0]) <= ROW_TOL:
            band.append(item)
        else:
            bands.append(sorted(band, key=lambda t: t[1]))
            band = [item]
    bands.append(sorted(band, key=lambda t: t[1]))

    order = [0] * len(ocr_regions)
    rank = 0
    for b in bands:
        for _, _, orig in b:
            order[orig] = rank
            rank += 1
    return order


def get_ordered_text(ocr_regions: List[OCRRegion], reading_order: List[int]) -> List[Dict]:
    indexed = [(reading_order[i], i, ocr_regions[i]) for i in range(len(ocr_regions))]
    indexed.sort(key=lambda x: x[0])
    return [
        {"position": pos, "text": r.text,
         "confidence": r.confidence, "bbox": r.bbox_xyxy, "page_idx": r.page_idx}
        for pos, _, r in indexed
    ]


# ════════════════════════════════════════════════════════════════════════
#  Layout Detection  (CPU-only PaddleOCR)
# ════════════════════════════════════════════════════════════════════════

def run_layout_detection(pil_images: List[Image.Image]) -> List[LayoutRegion]:
    """PaddleOCR 2.x layout detection via PPStructure."""
    all_regions: List[LayoutRegion] = []
    region_id = 0

    try:
        from paddleocr import PPStructure
        # layout=True, table=False, ocr=False → only layout detection, fast on CPU
        engine = PPStructure(layout=True, table=False, ocr=False, show_log=False, use_gpu=False)

        for page_idx, img in enumerate(pil_images):
            logger.info(f"Layout detection page {page_idx + 1}/{len(pil_images)}")
            result = engine(np.array(img))
            page_r = []
            for item in result:
                rtype = item.get('type', 'unknown')
                bbox  = item.get('bbox', [])
                score = item.get('score', 1.0)
                if len(bbox) == 4:
                    page_r.append(LayoutRegion(
                        region_id=region_id,
                        region_type=str(rtype),
                        bbox=[int(x) for x in bbox],   # [x1,y1,x2,y2]
                        confidence=float(score),
                        page_idx=page_idx,
                    ))
                    region_id += 1
            page_r.sort(key=lambda r: r.bbox[1])
            all_regions.extend(page_r)

    except Exception as e:
        logger.warning(f"Layout detection failed ({e}), returning empty regions.")

    return all_regions


# ════════════════════════════════════════════════════════════════════════
#  KEY-VALUE EXTRACTION  (pure Python, no LLM)
# ════════════════════════════════════════════════════════════════════════

def extract_all_data_vlm(
    ocr_regions: List[OCRRegion],
    ordered_text: List[Dict],
) -> tuple[List[Dict], List[Dict]]:
    """
    Extract BOTH key-value pairs and tables using OpenRouter VLM to intuitively understand the document.
    Spatially maps the LLM's returned keys/values/tables back to PaddleOCR bounding boxes to maintain crop precision.
    Returns (kv_pairs, tables).
    """
    import json
    from vlm_helper import get_vlm_client
    
    kv_results = []
    table_results = []
    seen_keys = set()
    client = get_vlm_client() # Throws if OPENROUTER_API_KEY lacks
    
    # Process page by page
    by_page: Dict[int, List[OCRRegion]] = {}
    page_text: Dict[int, str] = {}
    for r in ocr_regions:
        by_page.setdefault(r.page_idx, []).append(r)
    for t in ordered_text:
        pg = t.get("page_idx", 0)
        page_text[pg] = page_text.get(pg, "") + t.get("text", "") + "\n"

    for page_idx, boxes in by_page.items():
        text_content = page_text.get(page_idx, "")
        if len(text_content.strip()) < 5:
            continue
            
        system_prompt = (
            "You are an expert data extraction agent. "
            "Read the following raw OCR text in reading order from a document page, "
            "and extract all logical Key-Value pairs AND all Tables. "
            "Return ONLY a strictly valid JSON object with the following schema:\n"
            "{\n"
            "  \"key_values\": [{\"key\": \"string\", \"value\": \"string\"}],\n"
            "  \"tables\": [{\"headers\": [\"col1\"], \"rows\": [[\"val1\"]]}]\n"
            "}\n"
            "Do NOT include any markdown formatting or backticks. Just the raw JSON object."
        )
        
        try:
            logger.info(f"Requesting KV and Table extraction from VLM agent for Page {page_idx+1}...")
            response = client.chat.completions.create(
                model="openai/gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text_content}
                ]
            )
            raw_response = response.choices[0].message.content.strip()
            if raw_response.startswith('```json'):
                raw_response = raw_response[7:-3].strip()
            elif raw_response.startswith('```'):
                raw_response = raw_response[3:-3].strip()
                
            extracted_data = json.loads(raw_response)
        except Exception as e:
            logger.warning(f"VLM Data Extraction failed ({e}), skipping page {page_idx+1}")
            continue

        # ── Map KV Pairs ──
        for item in extracted_data.get("key_values", []):
            key_text = str(item.get("key", "")).strip()
            val_text = str(item.get("value", "")).strip()
            if not key_text or not val_text:
                continue
                
            # Naive text search: find boxes that contain parts of the key or value
            k_parts = key_text.lower().split()
            v_parts = val_text.lower().split()
            
            matched_boxes = []
            for b in boxes:
                btxt = b.text.lower()
                # If this OCR box matches part of the key or value, include it
                if any(kp in btxt for kp in k_parts) or any(vp in btxt for vp in v_parts):
                    matched_boxes.append(b)
            
            if not matched_boxes:
                continue
                
            # Merge bounds of matched boxes to create a crop that captures the KV pair
            box_l = matched_boxes[0].bbox_xyxy
            merged_bbox = [
                min(b.bbox_xyxy[0] for b in matched_boxes), 
                min(b.bbox_xyxy[1] for b in matched_boxes),
                max(b.bbox_xyxy[2] for b in matched_boxes), 
                max(b.bbox_xyxy[3] for b in matched_boxes)
            ]
            
            uid = f"{page_idx}:{key_text.lower()}"
            if uid not in seen_keys:
                seen_keys.add(uid)
                kv_results.append({
                    "key": key_text,
                    "value": val_text,
                    "page_idx": page_idx,
                    "confidence": 0.99, # LLM confidence
                    "strategy": "vlm_agent",
                    "bbox": merged_bbox,
                })

        # ── Map Tables ──
        for tbl_idx, tbl in enumerate(extracted_data.get("tables", [])):
            headers = tbl.get("headers", [])
            rows = tbl.get("rows", [])
            if not headers and not rows:
                continue
                
            # Collect all text to find bounds
            all_text_parts = [str(h).lower() for h in headers if len(str(h))>2]
            for r in rows:
                for cell in r:
                    if len(str(cell))>2: all_text_parts.append(str(cell).lower())
                    
            matched_boxes = []
            for b in boxes:
                btxt = b.text.lower()
                # If any cell fragment exists in OCR box
                if any(p in btxt or btxt in p for p in all_text_parts):
                    matched_boxes.append(b)
                    
            if len(matched_boxes) > 0:
                merged_bbox = [
                    min(b.bbox_xyxy[0] for b in matched_boxes) - 5, 
                    min(b.bbox_xyxy[1] for b in matched_boxes) - 5,
                    max(b.bbox_xyxy[2] for b in matched_boxes) + 5, 
                    max(b.bbox_xyxy[3] for b in matched_boxes) + 5
                ]
                # Keep it positive
                merged_bbox = [max(0, x) for x in merged_bbox]
            else:
                merged_bbox = [0,0,10,10] # Fallback if nothing matches
                
            table_results.append({
                "region_id": f"vlm_tbl_{tbl_idx}",
                "page_idx": page_idx,
                "headers": headers,
                "rows": rows,
                "confidence": 0.99,
                "heuristic": False,
                "bbox": merged_bbox
            })

    # Sort by page then appearance order
    kv_results.sort(key=lambda x: x["page_idx"])
    return kv_results, table_results


# ════════════════════════════════════════════════════════════════════════
#  TABLE EXTRACTION  (pure Python spatial clustering, no LLM)
# ════════════════════════════════════════════════════════════════════════

def _ocr_in_bbox(
    ocr_regions: List[OCRRegion], bbox: List[int], page_idx: int
) -> List[OCRRegion]:
    """Return OCR boxes that sit inside bbox on the given page."""
    rx1, ry1, rx2, ry2 = bbox
    return [
        r for r in ocr_regions
        if r.page_idx == page_idx
        and not (r.bbox_xyxy[2] < rx1 or r.bbox_xyxy[0] > rx2
                 or r.bbox_xyxy[3] < ry1 or r.bbox_xyxy[1] > ry2)
    ]


def _cluster_into_rows(boxes: List[OCRRegion], tol: int = 10) -> List[List[OCRRegion]]:
    """Cluster boxes into rows by Y-center proximity."""
    if not boxes:
        return []
    boxes_sorted = sorted(boxes, key=lambda r: r.center_y)
    rows, row = [], [boxes_sorted[0]]
    for b in boxes_sorted[1:]:
        if abs(b.center_y - row[0].center_y) <= tol:
            row.append(b)
        else:
            rows.append(sorted(row, key=lambda r: r.center_x))
            row = [b]
    rows.append(sorted(row, key=lambda r: r.center_x))
    return rows


def _rows_to_grid(rows: List[List[OCRRegion]]) -> List[List[str]]:
    """
    Convert spatial rows into a 2-D grid using column clustering.
    Each row's boxes are assigned to columns by X-center quantisation.
    """
    if not rows:
        return []

    # Collect all x-centers across all rows
    all_x = sorted(set(int(b.center_x) for row in rows for b in row))

    # Merge nearby x-centers into column buckets (tolerance = 20 px)
    COL_TOL = 20
    col_centers = []
    for x in all_x:
        if not col_centers or abs(x - col_centers[-1]) > COL_TOL:
            col_centers.append(x)

    num_cols = len(col_centers)

    def nearest_col(x: float) -> int:
        return min(range(num_cols), key=lambda c: abs(col_centers[c] - x))

    grid = []
    for row in rows:
        cells = [""] * num_cols
        for box in row:
            col = nearest_col(box.center_x)
            cells[col] = (cells[col] + " " + box.text).strip() if cells[col] else box.text
        grid.append(cells)

    return grid


def extract_tables(
    ocr_regions: List[OCRRegion],
    layout_regions: List[LayoutRegion],
) -> List[Dict]:
    """
    For every table region detected by LayoutDetection:
      1. Pull all OCR boxes inside that region
      2. Cluster into rows by Y position
      3. Assign to columns by X position
      4. Treat first row as header if it looks like labels
    Returns list of {region_id, page_idx, headers, rows, bbox}.
    """
    tables = []
    table_layout = [r for r in layout_regions if r.region_type.lower() == "table"]

    # Also do a full-page heuristic scan for tables if none detected by layout
    if not table_layout:
        return _heuristic_table_scan(ocr_regions)

    for lr in table_layout:
        boxes = _ocr_in_bbox(ocr_regions, lr.bbox, lr.page_idx)
        if len(boxes) < 4:
            continue

        rows = _cluster_into_rows(boxes, tol=int(max(r.height for r in boxes) * 0.6))
        grid = _rows_to_grid(rows)
        if not grid:
            continue

        # Decide if first row is a header (all non-numeric, reasonably short)
        def _looks_like_header(row: List[str]) -> bool:
            return all(
                len(c) <= 40 and (not c or not c.replace('.', '').replace(',', '').replace('%','').isnumeric())
                for c in row
            )

        headers = grid[0] if _looks_like_header(grid[0]) else []
        data_rows = grid[1:] if headers else grid

        tables.append({
            "region_id": lr.region_id,
            "page_idx":  lr.page_idx,
            "bbox":      lr.bbox,
            "headers":   headers,
            "rows":      data_rows,
            "confidence": lr.confidence,
        })

    return tables


def _heuristic_table_scan(ocr_regions: List[OCRRegion]) -> List[Dict]:
    """
    Fallback: scan entire page for grid-like text patterns.
    Detects if a group of lines share consistent column x-positions.
    """
    tables = []
    by_page: Dict[int, List[OCRRegion]] = {}
    for r in ocr_regions:
        by_page.setdefault(r.page_idx, []).append(r)

    for page_idx, boxes in by_page.items():
        rows = _cluster_into_rows(boxes, tol=14)
        # Keep only rows that have ≥ 3 boxes (likely table rows)
        table_rows = [r for r in rows if len(r) >= 3]
        if len(table_rows) < 2:
            continue

        merged_bbox = [float('inf'), float('inf'), float('-inf'), float('-inf')]
        for row in table_rows:
            for b in row:
                bx = b.bbox_xyxy
                merged_bbox = [
                    min(merged_bbox[0], bx[0]), min(merged_bbox[1], bx[1]),
                    max(merged_bbox[2], bx[2]), max(merged_bbox[3], bx[3])
                ]

        grid = _rows_to_grid(table_rows)
        if not grid:
            continue

        headers = grid[0]
        data_rows = grid[1:]
        tables.append({
            "region_id": None,
            "page_idx":  page_idx,
            "bbox":      merged_bbox,
            "headers":   headers,
            "rows":      data_rows,
            "confidence": None,
            "heuristic":  True,
        })

    return tables
