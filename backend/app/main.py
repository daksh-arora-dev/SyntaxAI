from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .businesses import router as businesses_router
from .config import settings

app = FastAPI(title="AI Marketing Manager", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip().rstrip("/") for origin in settings.frontend_origins.split(",")],
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(businesses_router)


class Health(BaseModel):
    status: str = "ok"


@app.get("/health", tags=["service"])
def health() -> Health:
    """Report process health without calling external providers."""
    return Health()
