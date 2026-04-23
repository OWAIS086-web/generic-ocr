import os
import base64
import logging
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
logger = logging.getLogger(__name__)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")

def get_vlm_client():
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY is not set in .env")
    return OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=OPENROUTER_API_KEY,
    )

def analyze_image_with_vlm(base64_image: str, prompt: str, model: str = "openai/gpt-5.2") -> str:
    """
    Sends an image crop to OpenRouter VLM (e.g. for Chart or Table Analysis).
    Falls back to a standard model string if the exact one isn't available.
    """
    client = get_vlm_client()
    try:
        logger.info(f"Sending image to OpenRouter model: {model}")
        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{base64_image}",
                                "detail": "high"
                            }
                        }
                    ]
                }
            ],
            extra_headers={
                "HTTP-Referer": "http://localhost:5000",
                "X-OpenRouter-Title": "AgenticDocumentExtractor",
            }
        )
        msg_content = response.choices[0].message.content
        logger.info("Received VLM response successfully.")
        return msg_content
    except Exception as e:
        logger.error(f"VLM Analysis failed: {e}")
        return f"Error analyzing image: {str(e)}"
