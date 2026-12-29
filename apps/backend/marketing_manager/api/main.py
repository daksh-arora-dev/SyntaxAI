from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="AI Marketing Manager", version="0.1.0")


class Health(BaseModel):
    status: str = "ok"


@app.get("/health", tags=["service"])
def health() -> Health:
    """Report process health without calling external providers."""
    return Health()
