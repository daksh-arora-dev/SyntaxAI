import json

import httpx

from ..config import settings
from ..workflows.monitoring import record_call
from ..database.supabase_client import require
from .prompt_templates import system_prompt


class Writer:
    def __init__(self, records=None):
        self.calls = []
        self.records = records

    async def ask(self, task, data, schema, model=None, image_url=None):
        key = settings.groq_api_key.get_secret_value()
        model = model or settings.groq_reasoning_model
        require(key and model, "Configure Groq credentials and models.", 503)
        instruction = system_prompt(task, schema)
        content = json.dumps(data, ensure_ascii=False)
        if image_url:
            content = [{"type": "text", "text": content},
                       {"type": "image_url", "image_url": {"url": image_url}}]
        payload = {"model": model, "response_format": {"type": "json_object"},
                   "messages": [{"role": "system", "content": instruction},
                                {"role": "user", "content": content}]}
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                settings.groq_base_url.rstrip("/") + "/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
        record_call(model, instruction, result.get("usage", {}).get("total_tokens", 0))
        self.calls.append({"model": model, "tokens": result.get("usage", {}).get("total_tokens", 0)})
        # Signed media links have temporary credentials. Only record text-only requests.
        if self.records is not None and not image_url:
            self.records.append({"type": "chat", "request": payload,
                                 "response": result["choices"][0]["message"]["content"],
                                 "usage": result.get("usage")})
        return schema.model_validate_json(result["choices"][0]["message"]["content"])
