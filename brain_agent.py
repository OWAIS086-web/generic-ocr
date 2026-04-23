import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageOps
import logging

logger = logging.getLogger(__name__)

class DocumentBrainAgent:
    """
    A local, LLM-free "Brain" that mimics agentic reasoning.
    It analyzes the document spatially and visually before OCR, 
    making intelligent decisions about formatting, preprocessing, and routing.
    """
    def __init__(self):
        self.thoughts = []
        
    def think(self, thought: str):
        self.thoughts.append(thought)
        logger.info(f"🧠 [Brain Agent] {thought}")

    def evaluate_image(self, pil_img: Image.Image):
        """Analyzes a single page to determine its properties."""
        img_cv = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
        
        # 1. Compute Blur (Variance of Laplacian)
        laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()
        is_blurry = laplacian_var < 500
        
        # 2. Compute Contrast (Standard Deviation)
        std_dev = np.std(gray)
        is_low_contrast = std_dev < 45
        
        # 3. Detect Layout Type via Line Density (Hough Transform)
        edges = cv2.Canny(gray, 50, 150, apertureSize=3)
        lines = cv2.HoughLinesP(edges, 1, np.pi/180, 100, minLineLength=100, maxLineGap=10)
        line_count = len(lines) if lines is not None else 0
        
        if line_count > 20:
            doc_type = "Table-Heavy / Spreadsheet"
        elif line_count > 5:
            doc_type = "Structured Form / Invoice"
        else:
            doc_type = "Plain Text / Paragraphs"
            
        # 4. Aspect Ratio
        h, w = gray.shape
        orientation = "Portrait" if h > w else "Landscape"
        
        return {
            "blur_score": laplacian_var,
            "is_blurry": is_blurry,
            "contrast_score": std_dev,
            "is_low_contrast": is_low_contrast,
            "line_count": line_count,
            "doc_type": doc_type,
            "orientation": orientation,
            "width": w,
            "height": h
        }

    def analyze_and_plan(self, pil_images: list[Image.Image]) -> dict:
        self.thoughts = []
        self.think(f"Initiating visual analysis on {len(pil_images)} page(s).")
        
        page_plans = []
        processed_images = []
        
        for idx, img in enumerate(pil_images):
            self.think(f"Scanning Page {idx+1} layout and quality...")
            stats = self.evaluate_image(img)
            
            self.think(f"Page {idx+1} is {stats['orientation']} format. Categorized as: '{stats['doc_type']}'.")
            
            # Formulate action plan for this image
            actions = []
            final_img = img.copy().convert("RGB")
            
            if stats['is_low_contrast']:
                self.think(f"Low contrast detected (score: {stats['contrast_score']:.1f}). Applying auto-contrast equalization.")
                final_img = ImageOps.autocontrast(final_img, cutoff=1)
                actions.append("contrasted")
                
            if stats['is_blurry']:
                self.think(f"Blur detected (score: {stats['blur_score']:.1f}). Applying localized edge sharpening.")
                enhancer = ImageEnhance.Sharpness(final_img)
                final_img = enhancer.enhance(2.0)
                actions.append("sharpened")
                
            if stats['width'] < 1200:
                self.think(f"Resolution too low for optimal OCR ({stats['width']}px). Upscaling 2x via LANCZOS.")
                final_img = final_img.resize((final_img.width * 2, final_img.height * 2), Image.Resampling.LANCZOS)
                actions.append("upscaled")
                
            if not actions:
                self.think("Image quality is optimal. No aggressive preprocessing required.")
                actions.append("none")
                
            page_plans.append({
                "stats": stats,
                "actions": actions
            })
            processed_images.append(final_img)
            
        self.think("Visual processing complete. Outputting optimized images to the extraction engine.")
        
        return {
            "thoughts": self.thoughts,
            "page_plans": page_plans,
            "processed_images": processed_images
        }
