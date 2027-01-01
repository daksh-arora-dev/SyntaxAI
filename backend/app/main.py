from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .api import (
    approval_routes,
    brand_routes,
    business_routes,
    campaign_routes,
    customer_routes,
    dashboard_routes,
    delivery_routes,
    policy_routes,
    memory_routes,
    learning_routes,
    studio_routes,
    session_routes,
    inbox_routes,
)
from .config import settings

app = FastAPI(title="AI Marketing Manager", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)
app.include_router(business_routes.router)
app.include_router(brand_routes.router)
app.include_router(campaign_routes.router)
app.include_router(approval_routes.router)
app.include_router(memory_routes.router)
app.include_router(learning_routes.router)
app.include_router(studio_routes.router)
app.include_router(dashboard_routes.router)
app.include_router(delivery_routes.router)
app.include_router(policy_routes.router)
app.include_router(customer_routes.router)
app.include_router(inbox_routes.router)
app.include_router(session_routes.router)


class Health(BaseModel):
    status: str = "ok"


@app.get("/health", tags=["service"])
def health() -> Health:
    """Report process health without calling external providers."""
    return Health()
