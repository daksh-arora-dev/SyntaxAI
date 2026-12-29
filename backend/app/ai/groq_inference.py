import json

import httpx

from ..config import settings
from ..database.supabase_client import require
from .prompt_templates import system_prompt


class Writer:
    def __init__(self):
        self.calls = []

    async def ask(self, task, data, schema, model=None, image_url=None):
        key = settings.groq_api_key.get_secret_value()
        model = model or settings.groq_reasoning_model
        require(key and model, "Configure Groq credentials and models.", 503)
        instruction = system_prompt(task, schema)
        content = json.dumps(data, ensure_ascii=False)
        if image_url:
            content = [{"type": "text", "text": content},
                       {"type": "image_url", "image_url": {"url": image_url}}]
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                settings.groq_base_url.rstrip("/") + "/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json={"model": model, "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": instruction},
                                   {"role": "user", "content": content}]},
            )
            response.raise_for_status()
            result = response.json()
        self.calls.append({"model": model, "tokens": result.get("usage", {}).get("total_tokens", 0)})
        return schema.model_validate_json(result["choices"][0]["message"]["content"])
