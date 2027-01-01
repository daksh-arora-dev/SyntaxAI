import logging
from time import monotonic
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .api import (
    approval_routes,
    ingestion_routes,
    monitoring_routes,
    onboarding_routes,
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
app.include_router(onboarding_routes.router)
app.include_router(monitoring_routes.router)
app.include_router(ingestion_routes.router)
app.include_router(ingestion_routes.hooks)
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


@app.middleware("http")
async def api_audit(request: Request, call_next):
    start = monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unknown")
        business = request.scope.get("path_params", {}).get("business_id")
        try:
            business = UUID(str(business)) if business else None
        except ValueError:
            business = None
        actor = getattr(request.state, "actor", None)
        if business and actor and (status >= 400 or request.method != "GET" or
                any(item in route for item in ("assets", "memory", "export", "jobs", "inbox"))):
            from .database.database_operations import Store
            try:
                await Store(business).insert("access_audit", dict(actor=actor, resource=route,
                                             operation=request.method, status=status))
            except Exception:
                logging.warning("Access audit unavailable for business %s", business)
        logging.getLogger("uvicorn.error").log(
            logging.WARNING if status >= 400 else logging.INFO,
            "api method=%s route=%s business=%s status=%s ms=%s", request.method, route,
            business, status, int((monotonic() - start) * 1000))


class Health(BaseModel):
    status: str = "ok"


@app.get("/health", tags=["service"])
def health() -> Health:
    """Report process health without calling external providers."""
    return Health()
