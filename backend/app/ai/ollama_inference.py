from typing import Literal

import httpx
from pydantic import BaseModel, Field

from ..config import settings
from ..workflows.monitoring import record_call
from .prompt_templates import CLASSIFY_MESSAGE


class Classification(BaseModel):
    intent: Literal["question", "conversation", "lead", "complaint", "spam", "sensitive"]
    sentiment: Literal["positive", "negative", "neutral"]
    urgent: bool
    language: str = "unknown"
    emotion: str = "unknown"
    sarcasm: bool = False
    human_requested: bool = False
    product_query: bool = False
    purchase_ready: bool = False
    need: str = Field(default="", max_length=60)
    topic: Literal["price", "availability", "delivery", "booking", "hours", "quality",
                   "returns", "service", "product", "other"] = "other"
    humour_response: Literal["enjoyed", "fatigued", "unknown"] = "unknown"


async def local(path, body):
    headers = {}
    if settings.cf_access_client_id:
        headers["CF-Access-Client-Id"] = settings.cf_access_client_id
        headers["CF-Access-Client-Secret"] = settings.cf_access_client_secret.get_secret_value()
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(settings.ollama_url.rstrip("/") + path,
                                     json=body, headers=headers)
        response.raise_for_status()
        result = response.json()
        record_call(body["model"], CLASSIFY_MESSAGE if path == "/api/chat" else None,
                    result.get("prompt_eval_count", 0) + result.get("eval_count", 0))
        return result


async def classify(text):
    result = await local("/api/chat", {
        "model": settings.ollama_classifier_model, "stream": False, "think": False,
        "format": Classification.model_json_schema(),
        "messages": [
            {"role": "system", "content": CLASSIFY_MESSAGE},
            {"role": "user", "content": text},
        ],
    })
    return Classification.model_validate_json(result["message"]["content"])
