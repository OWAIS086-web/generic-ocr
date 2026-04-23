# AgenticOCR — 100% Local Document AI

> Upload any **PDF or image**, extract text with **PaddleOCR**, detect layout regions, determine reading order, and **chat with a fully local AI agent** — no API keys, no internet, everything runs on your machine.

---

## ✨ What It Does

| Pipeline Stage | Technology | Local? |
|---|---|---|
| PDF → Images | `pdf2image` (poppler) | ✅ |
| OCR + Bounding Boxes | PaddleOCR 2.9 | ✅ |
| Reading Order | LayoutReader (LayoutLMv3) | ✅ |
| Layout Detection | PaddleOCR LayoutDetection | ✅ |
| Visual Region Analysis (tables/charts) | **Ollama + LLaVA** (local) | ✅ |
| Document Q&A Agent | **Ollama + LLaMA 3.2** (local) | ✅ |
| Web UI | Flask + Vanilla JS | ✅ |

---

## 🐍 Recommended Python Version

**Python 3.10.11** — all packages (PaddlePaddle, PyTorch, Transformers) have pre-built wheels for this version.

Download: https://www.python.org/downloads/release/python-31011/
> ✅ Tick **"Add Python to PATH"** during install.

---

## 🚀 Quick Start

### Step 1 — Install Ollama (local AI runtime)
Download and install from **https://ollama.com/download**

After install, open a terminal and pull the two models:
```bat
ollama pull llava       # Vision model for tables/charts (~4 GB)
ollama pull llama3.2    # Text model for Q&A (~2 GB)
```
Keep Ollama running in the background (it starts automatically on Windows).

### Step 2 — Run the app
```bat
start.bat
```
The script will:
- Create a Python virtual environment
- Install all dependencies automatically
- Start Flask at **http://localhost:5000**

---

## 📁 Project Structure
```
agentic-ocr/
├── app.py                        # Flask backend & REST API
├── ocr_pipeline.py               # Full pipeline (OCR → layout → agent)
├── helpers/
│   └── layoutreader_helpers.py   # LayoutLMv3 reading-order helpers
├── templates/
│   └── index.html                # Single-page UI
├── static/
│   ├── style.css                 # Dark glassmorphism design
│   └── app.js                    # Frontend logic
├── uploads/                      # Temp uploaded files
├── results/                      # Reserved for persistence
├── .env                          # Ollama settings (no API keys!)
├── requirements.txt
├── start.bat                     # Windows launcher
└── start.sh                      # Linux/macOS launcher
```

---

## 🔌 REST API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/upload` | Upload PDF/image, run full pipeline |
| `GET`  | `/results/<job_id>` | Get OCR + layout results |
| `GET`  | `/region/<job_id>/<key>` | Serve a cropped region as PNG |
| `POST` | `/analyze_region` | Analyze region with local LLaVA |
| `POST` | `/chat` | Ask the document agent (local LLaMA 3.2) |

---

## ⚙️ Configuration (`.env`)
```ini
OLLAMA_HOST=http://localhost:11434
OLLAMA_VISION_MODEL=llava        # change to llava-phi3, llava:13b, etc.
OLLAMA_TEXT_MODEL=llama3.2       # change to mistral, gemma3, etc.
```
No `GOOGLE_API_KEY` or any other cloud credentials needed.

---

## 📝 Notes
- **First run** downloads PaddleOCR models (~300 MB) and optionally LayoutReader (~500 MB from HuggingFace). Subsequent runs are fast.
- If LayoutReader fails (low RAM), the system auto-falls back to simple top-to-bottom reading order.
- Ollama must be **running** before you use the chat or region-analysis features. OCR and layout detection work without it.

---

## 📖 Inspired By
- [Building Agentic Document Understanding with OCR and LLMs](https://damimartinez.github.io/building-agentic-document-understanding-with-ocr-and-llms/) — Damian Martinez
- [Document AI: From OCR to Agentic Doc Extraction](https://learn.deeplearning.ai/courses/document-ai-from-ocr-to-agentic-doc-extraction/) — DeepLearning.AI
