from functools import lru_cache
from io import BytesIO

from PIL import Image

from ..config import settings
from ..workflows.monitoring import record_call
from ..database.supabase_client import require


@lru_cache(maxsize=1)
def siglip():
    from transformers import AutoImageProcessor, AutoModel
    model = settings.image_embedding_model
    return AutoImageProcessor.from_pretrained(model), AutoModel.from_pretrained(model).eval()


def visual_embedding(content):
    import torch
    processor, model = siglip()
    with Image.open(BytesIO(content)) as image, torch.inference_mode():
        features = model.get_image_features(**processor(images=image, return_tensors="pt"))
        tensor = getattr(features, "pooler_output", features)
        vector = tensor[0].tolist()
        record_call(settings.image_embedding_model)
    require(len(vector) == 768, "Expected 768 SigLIP dimensions.")
    return vector
