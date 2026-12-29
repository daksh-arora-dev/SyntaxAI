from ..config import settings
from ..database.supabase_client import require
from .ollama_inference import local


async def embed(text):
    result = await local("/api/embed", {"model": settings.text_embedding_model, "input": text})
    vector = result["embeddings"][0]
    require(len(vector) == 768, "Expected a 768-dimensional text embedding.")
    return vector
